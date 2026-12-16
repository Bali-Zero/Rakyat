"use client";

/**
 * The live monthly-bonus plate at the opening of /dashboard. The figure moves only between two
 * server answers (observeHrUpdates); nothing is optimistic. Read-only, no storage, no amounts logged.
 */
import React, { useEffect, useRef, useState } from "react";
import { ApiError } from "@/lib/api/error-handler";
import { getMyHrOverview, getPersonOverview } from "@/lib/api/hr/hr";
import {
  acceptResponse,
  useSessionIdentity,
  type SessionIdentity,
} from "@/lib/auth/session-identity";
import { observeHrUpdates } from "@/lib/hr/observe-hr-updates";
import {
  diffBonus,
  instantDigits,
  formatRp as rp,
  SOURCE_LABEL,
  stepPath,
  summarizeBonuses,
  type BonusSummary,
} from "@/lib/hr/bonus-hero";
import { EYEBROW, MICRO_LABEL, SERIF } from "@/components/workspace/r19/tokens";
import type { DeskMember } from "./DeliveryBonusDesk";
import css from "./BonusHero.module.css";

const MOTION = "(prefers-reduced-motion: reduce)";
const POSE = "rotateX(4deg) rotateY(-10deg)";
const tf = (...t: string[]) => t.map((transform) => ({ transform }));
const SETTLE = tf(`rotateX(16deg) rotateY(-16deg) translateY(-8px)`, POSE);
const DIP = tf(
  POSE,
  "rotateX(0) rotateY(-6deg) translateZ(36px) scale(1.04)",
  POSE,
);
const PRESS = tf("scale(1.08)", "none");
const DRAW = [1, 0].map((strokeDashoffset) => ({ strokeDashoffset }));
const FADE = [0, 1].map((opacity) => ({ opacity }));
const SWEEP = [
  { transform: "skewX(-20deg)", opacity: 0 },
  { opacity: 1, offset: 0.5 },
  { transform: "skewX(-20deg) translateX(700%)", opacity: 0 },
];

/** Each digit is a 0-9 strip keyed from the right, so an unchanged digit never moves. */
function RollingAmount({ value, still }: { value: number; still: boolean }) {
  const text = Math.round(value).toLocaleString("id-ID");
  // a carry (or borrow) digit would roll against the direction of the change: it swaps instead
  const last = useRef({ value, jump: new Set<number>() });
  if (last.current.value !== value)
    last.current = { value, jump: instantDigits(last.current.value, value) };
  const jump = last.current.jump;
  return (
    <span className="inline-flex">
      {[...text].map((ch, i) => {
        const digits = text.slice(i + 1).replace(/\D/g, "").length; // digits to the right
        return still || !/\d/.test(ch) ? (
          <span key={text.length - i}>{ch}</span>
        ) : (
          <span key={text.length - i} className={K.digit}>
            <span
              style={{
                transform: `translateY(-${+ch * 10}%)`,
                // the ordinary roll lives in the stylesheet, so prefers-reduced-motion wins even mid-roll
                transition: jump.has(digits) ? "none" : undefined,
              }}
            >
              {[0, 1, 2, 3, 4, 5, 6, 7, 8, 9].map((d) => (
                <span key={d}>{d}</span>
              ))}
            </span>
          </span>
        );
      })}
    </span>
  );
}

const SUB = "text-[var(--tx-secondary)]";
const B = "border border-[var(--bz-border)]";
// The plate composes on its OWN width (a size container, see the stylesheet), never on the
// viewport. Its height is one fixed rem box per layout, identical for plate and skeleton.
const K = {
  plate: `${css.plate} ${SUB} ${B} rounded-lg text-[12px]`,
  stage: `${css.stage} relative grid justify-items-center pt-1.5 [perspective:1000px]`,
  card: `${css.card} relative z-[1] aspect-[1.586] overflow-hidden rounded-[14px] p-4 text-[9px] font-[650] tracking-[0.24em]`,
  sweep: `${css.sweep} pointer-events-none absolute inset-y-0 left-[-30%] w-1/4 opacity-0`,
  digit: `${css.digit} inline-block h-[1.1em] w-[1ch] overflow-hidden`,
  mono: "absolute bottom-2 right-[18px] text-[4.75rem] not-italic tracking-normal",
  fig: `${css.fig} flex items-baseline gap-[0.12em] whitespace-nowrap leading-[1.1] text-[var(--tx-pure)]`,
  seal: `ml-2 flex-none rounded-[2px] ${B} px-1.5 text-[9px] font-[650] tracking-[0.16em]`,
};

const bare = (n: number) => Math.round(n).toLocaleString("id-ID");

/** Each amount has a compact label. Zero amounts use an em dash. */
function MicroGrid({ cells }: { cells: [string, number][] }) {
  return (
    <div className={`${css.cells} border-t border-[var(--bz-border)] pt-2`}>
      {cells.map(([label, v]) => (
        <div key={label} className="min-w-0">
          <div className={`${MICRO_LABEL} truncate`}>{label}</div>
          {/* an amount never truncates: the eyebrow and the figure state the currency */}
          <div className={`${css.amount} font-[650] text-[var(--tx-primary)]`}>
            {v > 0 ? (
              <>
                <span className="sr-only">Rp </span>
                {bare(v)}
              </>
            ) : (
              "—"
            )}
          </div>
        </div>
      ))}
    </div>
  );
}

type Props = { summary: BonusSummary; name?: string | null };

export function BonusHeroPlate({ summary: s, name }: Props) {
  const [still, setStill] = useState(
    () => !!globalThis.matchMedia?.(MOTION).matches,
  );
  const stillNow = useRef(still);
  const anims = useRef<Animation[]>([]);
  const [said, setSaid] = useState("");
  const root = useRef<HTMLElement>(null);
  const before = useRef<BonusSummary | null>(null);
  const [tag, setTag] = useState<{ text: string; n: number } | null>(null);
  const paid = !!s.previous?.paid;
  const wasPaid = useRef(paid);
  const go = (fx: string, frames: Keyframe[], o: KeyframeAnimationOptions) => {
    const el = root.current?.querySelector<HTMLElement>(`[data-fx=${fx}]`);
    if (stillNow.current) return;
    const a = el?.animate?.(frames, {
      easing: "cubic-bezier(.2,.8,.2,1)",
      ...o,
    });
    if (a) anims.current.push(a);
  };
  const stopAll = () => {
    for (const a of anims.current) a.cancel?.();
    anims.current = [];
  };

  useEffect(() => {
    // the OS setting can turn on while the page is open: stop what runs and re-render static
    const mq = globalThis.matchMedia?.(MOTION);
    const onChange = () => {
      stillNow.current = !!mq?.matches;
      if (mq?.matches) stopAll();
      setStill(!!mq?.matches);
    };
    mq?.addEventListener?.("change", onChange);
    return () => {
      mq?.removeEventListener?.("change", onChange);
      stopAll();
    };
  }, []);

  useEffect(() => {
    stillNow.current = still;
  }, [still]);

  useEffect(() => {
    go("card", SETTLE, { duration: 1000 });
    go("sweep", SWEEP, { duration: 800, delay: 900 });
  }, [still]);

  useEffect(() => {
    const was = before.current;
    before.current = s;
    const d = was && diffBonus(was, s);
    if (!d) return;
    setSaid(`${s.month} bonus now ${rp(s.total)}`); // announced only once a change has settled
    const text = d.tag; // a settled change that is not an increment drops the tag at once
    setTag((t) => (text ? { text, n: (t?.n ?? 0) + 1 } : null));
    if (d.delta > 0 && d.big) {
      go("card", DIP, { duration: 520 });
      go("sweep", SWEEP, { duration: 800 });
    }
    go("line", DRAW, { duration: 700 });
    go("area", FADE, { duration: 700 });
  }, [s]);

  useEffect(() => {
    if (paid && !wasPaid.current) go("seal", PRESS, { duration: 300 });
    wasPaid.current = paid;
  }, [paid]);

  useEffect(() => {
    if (!tag) return;
    go("tag", FADE, { duration: 300 });
    const t = setTimeout(() => setTag(null), 4000);
    return () => clearTimeout(t);
  }, [tag]);

  const c = stepPath(s, 100, 100);
  const mon = s.month.slice(0, 3);
  const eyebrow = `${name ? `${name}'s` : "Your"} ${s.month} bonus · live`;
  const bySrc = new Map(s.sources.map((x) => [x.source, x.total]));
  const state: [string, number][] = [
    ["Approved", s.approved],
    ["In review", s.pending],
    ["Paid", s.paid],
  ];
  const sources: [string, number][] = (
    ["delivery", "editorial", "manual"] as const
  ).map((k) => [SOURCE_LABEL[k], bySrc.get(k) ?? 0]);
  if (bySrc.has("impact"))
    sources.push([SOURCE_LABEL.impact, bySrc.get("impact") ?? 0]);
  return (
    <div className={css.box}>
      <section
        ref={root}
        aria-label={`${s.month} bonus`}
        className={`sentry-block ${K.plate}`}
        data-sentry-block=""
      >
        <div aria-hidden className={K.stage}>
          <div data-fx="card" className={K.card}>
            <i data-fx="sweep" className={K.sweep} />
            <b className="absolute left-4 top-4">BALI ZERO</b>
            <em className={K.mono} style={SERIF}>
              Rp
            </em>
            <span className="absolute bottom-4 left-4 uppercase">
              {s.month} {s.year}
            </span>
          </div>
        </div>
        <div className={`${css.copy} grid min-w-0 gap-1`}>
          <p className={`${EYEBROW} truncate`}>{eyebrow}</p>
          <div aria-hidden className={K.fig} style={SERIF}>
            <small className="text-[0.5em]">Rp</small>
            <RollingAmount value={s.total} still={still} />
          </div>
          <p className="sr-only">{rp(s.total)}</p>
          <div aria-live="polite" className="sr-only">
            {said}
          </div>
          {/* a reserved single-line slot: hidden, never absent, so a tag never moves the plate */}
          <div
            data-fx="tag"
            className="h-5 whitespace-nowrap font-[650] leading-5 text-[var(--bz-copper-text)]"
            style={{ visibility: tag ? "visible" : "hidden" }}
          >
            {tag ? tag.text : "\u00a0"}
          </div>
          <MicroGrid cells={state} />
          <MicroGrid cells={sources} />
          {/* the previous month wraps (an amount is never cut); the seal stays on the first line */}
          <p className="flex min-h-[1.125rem] items-start leading-[1.125rem]">
            <span className="min-w-0">{s.previous?.line ?? "\u00a0"}</span>
            {paid && (
              <span data-fx="seal" className={K.seal}>
                PAID
              </span>
            )}
          </p>
        </div>
        <div aria-hidden className={`${css.chartRow} text-[9px]`}>
          <div className={css.chart}>
            <svg
              viewBox="0 0 100 100"
              preserveAspectRatio="none"
              className="size-full"
            >
              <path data-fx="area" className={css.area} d={c.area} />
              <path
                data-fx="line"
                className={css.line}
                d={c.d}
                pathLength={1}
                vectorEffect="non-scaling-stroke"
              />
            </svg>
            <i
              className={css.tip}
              style={{ "--x": c.x, "--y": c.y } as React.CSSProperties}
            />
          </div>
          <div className="mt-1.5 flex justify-between border-t border-[var(--bz-border)] pt-1">
            <span>1 {mon}</span>
            <span>
              {s.days} {mon}
            </span>
          </div>
        </div>
      </section>
    </div>
  );
}

type Slot =
  | { kind: "loading" }
  | { kind: "hidden" }
  | { kind: "ready"; summary: BonusSummary; name: string | null };
type ReaderProps = { identity: SessionIdentity; member?: DeskMember };

export function BonusHero({ member }: { member?: DeskMember } = {}) {
  const identity = useSessionIdentity();
  const key = `${identity?.sub}:${identity?.epoch}:${member?.id ?? "me"}`;
  return identity ? (
    <HeroReader key={key} identity={identity} member={member} />
  ) : null;
}

function HeroReader({ identity, member }: ReaderProps) {
  const id = member?.id;
  const [slot, setSlot] = useState<Slot>({ kind: "loading" });
  useEffect(() => {
    let live = true;
    const read = async () => {
      let next: Slot | null = { kind: "hidden" }; // a refused or unbound read hides the plate
      try {
        const res = await (id ? getPersonOverview(id) : getMyHrOverview());
        const me = "person" in res.data ? res.data.person : res.data;
        // bound like the People page: the answer names the bearer it was read for
        const owner =
          "person" in res.data
            ? res.data.viewer_team_member_id
            : me.team_member_id;
        // the answer must have the shape that was asked for, and name its owner
        const shaped = "person" in res.data === Boolean(id);
        const bound =
          shaped &&
          typeof owner === "string" &&
          owner !== "" &&
          acceptResponse(res, identity, owner);
        if (
          bound &&
          me.team_member_id === (id ?? me.team_member_id) &&
          me.card &&
          me.card.on_payroll !== false
        ) {
          const summary = summarizeBonuses(me.bonuses ?? [], Date.now());
          next = {
            kind: "ready",
            summary,
            name: id
              ? me.card.full_name?.trim() ||
                member?.name?.trim() ||
                "Unnamed member"
              : null,
          };
        }
      } catch (err) {
        // like hr/me: a transient failure keeps the last good plate, so nothing re-mounts or shifts
        const transient =
          !(err instanceof ApiError) ||
          err.statusCode === 0 ||
          err.statusCode === 429 ||
          err.statusCode >= 500;
        if (transient) next = null;
      }
      if (live && next) setSlot(next);
      else if (live)
        setSlot((p) => (p.kind === "ready" ? p : { kind: "hidden" }));
    };
    const stop = observeHrUpdates(read);
    return () => {
      live = false;
      stop();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [identity, id]);

  if (slot.kind === "hidden") return null;
  if (slot.kind === "loading")
    return (
      <div className={css.box}>
        <div
          aria-hidden
          className={`sentry-block ${css.plate} ${B} rounded-lg`}
          data-sentry-block=""
        />
      </div>
    );
  return <BonusHeroPlate summary={slot.summary} name={slot.name} />;
}
