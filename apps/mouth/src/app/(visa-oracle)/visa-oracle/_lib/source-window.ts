import windows from "./source-windows.generated.json";
import { nextBaliMidnight } from "./tree";
import type { VisaOracleEvaluateResponse as Response } from "./visa-oracle-contract";

type Input = {
  mode: Response["mode"];
  decision: Pick<
    Response["decision"],
    | "state"
    | "schema_version"
    | "rule_pack"
    | "effective_at"
    | "observed_at"
    | "evaluated_at"
  >;
};

// Keep six digits for comparisons. Never let a host round an ISO fraction.
function utc(value: string) {
  const match =
    typeof value === "string" &&
    /^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,6}))?(?:Z|\+00:00)$/.exec(
      value,
    );
  if (!match || match[0] !== value) return null;
  const second = match[1] + ".000Z";
  const parsed = Date.parse(second);
  if (!Number.isFinite(parsed) || new Date(parsed).toISOString() !== second)
    return null;
  return match[1] + "." + (match[2] ?? "").padEnd(6, "0") + "Z";
}

function floorMs(instant: string) {
  return Date.parse(instant.slice(0, 23) + "Z");
}

/** Inclusive archive horizon. This does not attest activation or authorize a result. */
export function sourceCurrentThrough(input: Input): string | null {
  const d = input?.decision;
  const p = d?.rule_pack;
  if (
    !Array.isArray(windows) ||
    !p ||
    input.mode !== "ENGINE" ||
    d.schema_version !== "1.0.0" ||
    (d.state !== "SUPPORTED_CANDIDATES" && d.state !== "NO_SUPPORTED_PATH")
  )
    return null;
  const at = utc(d.evaluated_at);
  if (!at || utc(d.effective_at) !== at || utc(d.observed_at) !== at)
    return null;
  const [w, duplicate] = windows.filter((row) => row?.sequence === p.sequence);
  if (
    !w ||
    duplicate ||
    w.rule_pack_id !== p.rule_pack_id ||
    w.version !== p.version ||
    w.payload_sha256 !== p.payload_sha256
  )
    return null;
  const first = utc(w.from),
    last = utc(w.through);
  return first && last && first < last && first <= at && at <= last
    ? last
    : null;
}

type Bounds = Readonly<{ evaluatedCeilMs: number; displayUntilMs: number }>;

/** Run only on a validated public ENGINE decision that survived all product
 * guards. Pass the adapter's SOURCELESS_NO_PATH_CODES. Null withholds a
 * definitive result. Other states and the internal preview keep their policy. */
export function definitiveWindow(
  response: Response,
  sourceless: ReadonlySet<string>,
): Bounds | null {
  const through = sourceCurrentThrough(response);
  if (!through) return null;
  const { decision: d, display, sources } = response;
  const issued = utc(d.evaluated_at)!;
  const t = floorMs(issued);
  const start = t + (issued.slice(23, 26) === "000" ? 0 : 1);
  let stop = Math.min(
    floorMs(through),
    t + 30 * 60_000,
    nextBaliMidnight(new Date(t)),
  );
  const positive = d.state === "SUPPORTED_CANDIDATES";
  const rows = positive ? d.candidates : d.no_path_reasons;
  if (
    !rows.length ||
    display.candidates.length !== d.candidates.length ||
    (!positive && (d.candidates.length || d.quotes.length)) ||
    (positive && d.no_path_reasons.length)
  )
    return null;
  if (
    positive
      ? d.candidates.some((c) => !c.source_refs.length)
      : d.no_path_reasons.some(
          (r) => !r.source_refs.length && !sourceless.has(r.code),
        )
  )
    return null;

  const refs = new Set(rows.flatMap((r) => r.source_refs));
  for (const { availability: a } of display.candidates) {
    for (const axis of [
      a.operational_availability,
      a.bali_zero_service_availability,
    ]) {
      if (axis.status === "UNKNOWN") continue;
      if (!axis.source_refs.length) return null;
      for (const ref of axis.source_refs) refs.add(ref);
    }
  }
  const byId = new Map(sources.map((s) => [s.source_record_id, s]));
  if (byId.size !== sources.length) return null;
  for (const ref of refs) {
    const s = byId.get(ref);
    if (
      !s ||
      s.status !== "VERIFIED" ||
      !s.is_primary_authority ||
      s.applicability.status !== "APPLICABLE" ||
      s.freshness.status !== "CURRENT" ||
      utc(s.applicability.effective_at) !== issued ||
      utc(s.applicability.observed_at) !== issued ||
      utc(s.freshness.evaluated_at) !== issued
    )
      return null;
    const verified = utc(s.verified_at),
      retrieved = utc(s.retrieved_at);
    const legal = utc(s.legal_period_from),
      recorded = utc(s.recorded_period_from);
    if (
      !verified ||
      verified > issued ||
      utc(s.freshness.verified_at) !== verified ||
      !retrieved ||
      retrieved > verified ||
      !legal ||
      legal > issued ||
      !recorded ||
      recorded > issued
    )
      return null;
    const { max_age_seconds: age, reason_code } = s.freshness;
    if (reason_code === "SOURCE_FRESHNESS_NOT_TIME_BOUNDED") {
      if (age != null) return null;
    } else {
      if (
        reason_code !== "SOURCE_FRESHNESS_CURRENT" ||
        typeof age !== "number" ||
        !Number.isSafeInteger(age) ||
        age < 1
      )
        return null;
      stop = Math.min(stop, floorMs(verified) + age * 1000);
    }
    if (s.legal_period_to !== null) {
      const end = utc(s.legal_period_to);
      if (!end) return null;
      stop = Math.min(stop, floorMs(end));
    }
  }
  for (const q of d.quotes) {
    if (q.valid_until !== null) {
      const end = utc(q.valid_until);
      if (!end) return null;
      stop = Math.min(stop, floorMs(end));
    }
  }
  return start < stop ? { evaluatedCeilMs: start, displayUntilMs: stop } : null;
}

/** All timestamps are integral UTC milliseconds. Pass the original attempt's
 * start, first receipt and both high-water marks across retries. A caller must also
 * withdraw on any discontinuity and enforce stricter independent limits. */
export function remainingDisplayMs(
  bounds: Bounds | null,
  clock: Readonly<{
    sent: number;
    received: number;
    latest: number;
    now: number;
    latestElapsedMs: number;
    elapsedSinceSendMs: number;
  }>,
): number {
  if (!bounds) return 0;
  const { evaluatedCeilMs: issued, displayUntilMs: stop } = bounds;
  const { sent, received, latest, now, elapsedSinceSendMs: elapsed } = clock;
  if (
    ![issued, stop, sent, received, latest, now].every(Number.isSafeInteger) ||
    !Number.isFinite(clock.latestElapsedMs) ||
    clock.latestElapsedMs < 0 ||
    !Number.isFinite(elapsed) ||
    elapsed < clock.latestElapsedMs ||
    issued > received + 60_000 ||
    sent > received ||
    received > latest ||
    latest > now
  )
    return 0;
  const age = Math.max(now - sent, Math.ceil(elapsed));
  // The confirmation limit measures elapsed time. Only absolute cutoffs
  // need the conservative server estimate, including time in transport.
  // A cached assessment can predate the attempt. Distributed wall clocks
  // may stall independently, so anchor elapsed time on both sides.
  const absolute = stop - Math.max(now, sent + age, issued + age);
  return Math.max(0, Math.min(30 * 60_000 - age, absolute));
}

// Charge each interval to the clock that advanced further. A stall may
// alternate more than once. Keep fractions until the deadline comparison,
// including when a browser samples the same instant more than once.
export function observedAge(wall: number, tick: number) {
  let total = 0;
  let closed =
    !Number.isSafeInteger(wall) || !Number.isFinite(tick) || tick < 0;
  return (now: number, counter: number) => {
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
    total += Math.max(now - wall, counter - tick);
    wall = now;
    tick = counter;
    return total;
  };
}

// Anchor at the first receipt: already elapsed time belongs to this
// attempt once. Progress after receipt only consumes the remaining margin.
export function displayBudget(
  bounds: Bounds,
  sent: number,
  received: number,
  durationAtReceipt: number,
) {
  const prior = Math.max(received - sent, durationAtReceipt);
  const elapsed = observedAge(received, durationAtReceipt);
  let latest = received;
  let latestElapsedMs = prior;
  let closed = false;
  function remaining(now: number, elapsedSinceSendMs: number) {
    if (closed) return 0;
    const age = prior + elapsed(now, elapsedSinceSendMs);
    const left = remainingDisplayMs(bounds, {
      sent,
      received,
      latest,
      latestElapsedMs,
      now,
      elapsedSinceSendMs: age,
    });
    if (!left) closed = true;
    latest = now;
    latestElapsedMs = age;
    return left;
  }
  remaining(received, durationAtReceipt);
  return remaining;
}
