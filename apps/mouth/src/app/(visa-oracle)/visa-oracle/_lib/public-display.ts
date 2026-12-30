import { useLayoutEffect, useRef } from "react";
import { flushSync } from "react-dom";
import { SOURCELESS_NO_PATH_CODES } from "./engine-adapter";
import { nextBaliMidnight } from "./tree";
import { isCurrentAssessment } from "./evaluation-expiry";
import { definitiveWindow, displayBudget } from "./source-window";
import type { OutcomeViewModel as Outcome } from "./outcome-view-model";
import type { VisaOracleEvaluateResponse as Response } from "./visa-oracle-contract";

function definitive(out: Outcome) {
  return (
    out.provenance === "ENGINE" &&
    (out.state === "SUPPORTED_CANDIDATES" || out.state === "NO_SUPPORTED_PATH")
  );
}

// A lease retains the same handle. No timing authority survives serialization,
// copying an assessment or a change of identity.
export type RuleOrigin = Readonly<{
  key: string;
  left: () => number;
  close: () => void;
}>;
const clocks = new WeakMap<Outcome, RuleOrigin>();

// Keep only the public identity and the independent timer. This closure
// must not capture an assessment, a quote, the answers or a response.
function clockFor(
  key: string,
  remaining: ReturnType<typeof displayBudget>,
  prior: number,
  origin: number,
  closed: boolean,
): RuleOrigin {
  return {
    key,
    left() {
      if (closed) return 0;
      const left = remaining(Date.now(), prior + (performance.now() - origin));
      if (!left) closed = true;
      return left;
    },
    close() {
      closed = true;
    },
  };
}

export function liveOrigin(out: Outcome | null) {
  return out && displayTime(out) > 0 ? (clocks.get(out) ?? null) : null;
}

type Reference = Outcome | RuleOrigin;

export function differentPacks(before: Reference | null, current: Outcome) {
  if (!before) return false;
  const previous = "left" in before ? before : clocks.get(before);
  const next = clocks.get(current);
  return !!previous && !!next && previous.key !== next.key;
}

// Start at acceptance, before hashing and any queued transition.
// Each retry keeps this measurement with the already prepared identity.
export function markAttempt(at: Date) {
  const started = at.getTime();
  const origin = performance.now();
  let wall = started;
  let tick = origin;
  let closed = !Number.isFinite(tick) || tick < 0;
  let stop = Math.min(started + 1_800_000, nextBaliMidnight(at));
  // Once either clock has led, a stall must not give back that margin.
  // Stable offsets (not accumulated per-sample rounding) keep the ordinary
  // 30-minute case exact when both clocks run together.
  let wallLead = 0;
  let tickLead = 0;
  function age(now: number, counter: number) {
    if (
      closed ||
      !Number.isSafeInteger(now) ||
      !Number.isFinite(counter) ||
      now < wall ||
      counter < tick
    ) {
      closed = true;
      return Infinity;
    }
    wall = now;
    tick = counter;
    const w = wall - started;
    const t = tick - origin;
    wallLead = Math.max(wallLead, w - t);
    tickLead = Math.max(tickLead, t - w);
    return Math.max(w + tickLead, t + wallLead);
  }
  return {
    started,
    origin,
    age,
    left(sent = started) {
      if (!Number.isSafeInteger(sent) || sent > started) {
        closed = true;
        return 0;
      }
      stop = Math.min(stop, sent + 1_800_000, nextBaliMidnight(new Date(sent)));
      const left =
        stop - started - Math.ceil(age(Date.now(), performance.now()));
      if (!(left > 0)) closed = true;
      return closed ? 0 : left;
    },
    close() {
      closed = true;
    },
  };
}

export function beginAttempt(
  createdAtIso: string,
  accepted: ReturnType<typeof markAttempt> | null,
) {
  return {
    sent: Date.parse(createdAtIso),
    started: accepted?.started ?? Date.now(),
    origin: accepted?.origin ?? performance.now(),
    age: accepted?.age,
  };
}

export function receiveAttempt(begin: ReturnType<typeof beginAttempt>) {
  const { sent, started, origin, age } = begin;
  const received = Date.now();
  const receiptTick = performance.now();
  const elapsed = age?.(received, receiptTick) ?? receiptTick - origin;
  return { sent, started, origin, received, receiptTick, elapsed };
}

// After response validation, product guards and projection. Never substitute
// a recommendation for a hold or present unknown metadata as a network error.
export function bindDisplay(
  response: Response,
  out: Outcome,
  attempt: ReturnType<typeof receiveAttempt>,
) {
  if (!definitive(out)) return out;
  const { decision: d } = response;
  const a = out.assessment,
    r = a?.ruleset,
    p = d.rule_pack;
  if (
    !a ||
    !r ||
    !p ||
    out.state !== d.state ||
    a.evaluatedAtIso !== d.evaluated_at ||
    a.observedAtIso !== d.observed_at ||
    a.effectiveAtIso !== d.effective_at ||
    r.sequence !== p.sequence ||
    r.id !== p.rule_pack_id ||
    r.version !== p.version ||
    r.digest !== p.payload_sha256
  )
    return;
  const window = definitiveWindow(response, SOURCELESS_NO_PATH_CODES);
  if (!window) return;
  if (!Number.isSafeInteger(attempt.sent)) return;
  const absoluteStop = Math.min(
    window.displayUntilMs,
    a.displayUntilMs ?? Infinity,
    nextBaliMidnight(new Date(attempt.sent)),
  );
  const displayUntilMs = Math.min(absoluteStop, attempt.sent + 30 * 60_000);
  const bounds = { ...window, displayUntilMs: absoluteStop };
  const { sent, started, origin, received, receiptTick } = attempt;
  // Carry only the excess already consumed while preparing or waiting.
  const prior =
    started - sent + Math.max(0, attempt.elapsed - (receiptTick - origin));
  const remaining = displayBudget(
    bounds,
    sent,
    received,
    prior + (receiptTick - origin),
  );
  const closed = !(
    Number.isSafeInteger(started) &&
    sent <= started &&
    started <= received &&
    origin >= 0 &&
    receiptTick >= origin
  );
  const result = { ...out, assessment: { ...a, displayUntilMs } } as Outcome;
  const key = JSON.stringify([
    p.sequence,
    p.rule_pack_id,
    p.version,
    p.payload_sha256,
  ]);
  clocks.set(result, clockFor(key, remaining, prior, origin, closed));
  return result;
}

export function displayTime(out: Reference | ReturnType<typeof markAttempt>) {
  if ("left" in out) return out.left();
  if (!definitive(out)) return Infinity;
  const clock = clocks.get(out);
  if (!clock) return 0;
  if (!isCurrentAssessment(out, Date.now())) clock.close();
  return clock.left();
}

// Call in a layout effect after every commit. A timer may be delayed while
// the tab sleeps. Check synchronously before printing or returning to it.
export function useDisplayExpiry(
  out: Reference | ReturnType<typeof markAttempt> | null,
  withdraw: () => void,
  pending = false,
) {
  const recheck = useRef<(() => void) | null>(null);
  useLayoutEffect(() => {
    if (!pending && (!out || (!("left" in out) && !definitive(out)))) return;
    let disposed = false,
      timer: number,
      due = Infinity;
    // A long task can delay the timer until after the next paint. Keep one
    // pending frame callback only while this definitive result is mounted.
    let frame: number | undefined;
    function stopWatching() {
      clearTimeout(timer);
      if (frame !== undefined) window.cancelAnimationFrame(frame);
    }
    function beforePaint() {
      if (disposed || !out) return;
      if (!displayTime(out)) {
        check(undefined, true);
        return;
      }
      frame = window.requestAnimationFrame(beforePaint);
    }
    const check = (event?: Event, sync = false) => {
      if (disposed) return;
      const disconnected =
        event?.type === "freeze" ||
        (event && "persisted" in event && event.persisted === true);
      // Do not accept a reply from an interrupted attempt on a restored page.
      if (!disconnected && !out) return;
      const left = disconnected || !out ? 0 : displayTime(out);
      if (!left) {
        disposed = true;
        stopWatching();
        if (out) {
          if ("left" in out) out.close();
          else {
            clocks.get(out)?.close();
            clocks.delete(out);
          }
        }
        if (event || sync) flushSync(withdraw);
        else withdraw();
      } else {
        const deadline = performance.now() + left;
        if (deadline >= due) return;
        due = deadline;
        clearTimeout(timer);
        timer = window.setTimeout(() => {
          due = Infinity;
          check(undefined, true);
        }, left);
      }
    };
    if (out && typeof window.requestAnimationFrame === "function") {
      frame = window.requestAnimationFrame(beforePaint);
    }
    recheck.current = check;
    const events = [
      "pageshow",
      "pagehide",
      "beforeprint",
      "afterprint",
      "focus",
    ];
    for (const name of events)
      window.addEventListener(name, check, name !== "focus");
    document.addEventListener("visibilitychange", check, true);
    document.addEventListener("freeze", check, true);
    return () => {
      disposed = true;
      recheck.current = null;
      stopWatching();
      for (const name of events)
        window.removeEventListener(name, check, name !== "focus");
      document.removeEventListener("visibilitychange", check, true);
      document.removeEventListener("freeze", check, true);
    };
  }, [out, withdraw, pending]);
  useLayoutEffect(() => {
    recheck.current?.();
  });
}
