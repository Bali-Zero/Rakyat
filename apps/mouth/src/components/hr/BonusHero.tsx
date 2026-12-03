"use client";

/**
 * The live monthly-bonus plate at the opening of /dashboard. The figure moves only between two
 * server answers (observeHrUpdates); nothing is optimistic. Read-only, no storage, no amounts logged.
 */
import React, { useEffect, useRef, useState } from "react";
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
import { EYEBROW, SERIF } from "@/components/workspace/r19/tokens";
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
const DRAW = ["inset(0 100% 0 0)", "inset(0)"].map((clipPath) => ({
  clipPath,
}));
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
                ...(jump.has(digits) ? { transition: "none" } : null),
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
// One reserved height for the skeleton and the plate (measured with the previous-month line: 540px / 397px)
const H = "min-h-[33.75rem] md:min-h-[24.75rem]";
const K = {
  plate: `${css.plate} ${SUB} ${B} ${H} mb-5 grid gap-5 rounded-lg p-5 text-[12px] md:grid-cols-[1fr_320px] md:items-center md:p-7`,
  stage: `${css.stage} relative grid justify-items-center pb-[22px] pt-1.5 [perspective:1000px] md:col-start-2 md:row-start-1`,
  card: `${css.card} relative z-[1] aspect-[1.586] w-[232px] overflow-hidden rounded-[14px] p-4 text-[9px] font-[650] tracking-[0.24em] md:w-[296px] md:p-5`,
  sweep: `${css.sweep} pointer-events-none absolute inset-y-0 left-[-30%] w-1/4 opacity-0`,
  digit: `${css.digit} inline-block h-[1.1em] w-[1ch] overflow-hidden`,
  tip: `${css.tip} absolute size-[9px] -translate-x-1/2 -translate-y-1/2 rounded-full border-[1.5px] border-[var(--bz-copper-text)] bg-[var(--tx-pure)]`,
  mono: "absolute bottom-2 right-[18px] text-[76px] not-italic tracking-normal",
  fig: "flex items-baseline gap-[0.12em] text-[clamp(2.5rem,11vw,4rem)] leading-[1.1] text-[var(--tx-pure)]",
  skel: `${css.plate} ${B} ${H} mb-5 rounded-lg`,
  seal: `ml-2 rounded-[2px] ${B} px-1.5 text-[9px] font-[650] tracking-[0.16em]`,
};

type Props = { summary: BonusSummary; name?: string | null };

export function BonusHeroPlate({ summary: s, name }: Props) {
  const still = !!globalThis.matchMedia?.(MOTION).matches;
  const root = useRef<HTMLElement>(null);
  const before = useRef<BonusSummary | null>(null);
  const [tag, setTag] = useState<{ text: string; n: number } | null>(null);
  const paid = !!s.previous?.paid;
  const wasPaid = useRef(paid);
  const go = (fx: string, frames: Keyframe[], o: KeyframeAnimationOptions) => {
    const el = root.current?.querySelector<HTMLElement>(`[data-fx=${fx}]`);
    if (!still)
      el?.animate?.(frames, { easing: "cubic-bezier(.2,.8,.2,1)", ...o });
  };

  /* eslint-disable react-hooks/exhaustive-deps -- `go` only reads the root and `still` */
  useEffect(() => {
    go("card", SETTLE, { duration: 1000 });
    go("sweep", SWEEP, { duration: 800, delay: 900 });
  }, [still]);

  useEffect(() => {
    const was = before.current;
    before.current = s;
    const d = was && diffBonus(was, s);
    if (!d) return;
    const text = d.tag; // a settled change that is not an increment drops the tag at once
    setTag((t) => (text ? { text, n: (t?.n ?? 0) + 1 } : null));
    if (d.delta > 0 && d.big) {
      go("card", DIP, { duration: 520 });
      go("sweep", SWEEP, { duration: 800 });
    }
    go("chart", DRAW, { duration: 700 });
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
  /* eslint-enable react-hooks/exhaustive-deps */

  const c = stepPath(s, 100, 100);
  const mon = s.month.slice(0, 3);
  const eyebrow = `${name ? `${name}'s` : "Your"} ${s.month} bonus · live`;
  const state = `${rp(s.approved)} approved · ${rp(s.pending)} in review${s.paid > 0 ? ` · ${rp(s.paid)} paid` : ""}`;
  const split = s.sources.map(
    (x) => `${SOURCE_LABEL[x.source]} ${rp(x.total)}`,
  );
  return (
    <section ref={root} aria-label={`${s.month} bonus`} className={K.plate}>
      <div aria-hidden className={K.stage}>
        <div data-fx="card" className={K.card}>
          <i data-fx="sweep" className={K.sweep} />
          <b className="absolute left-4 top-4 md:left-5 md:top-5">BALI ZERO</b>
          <em className={K.mono} style={SERIF}>
            Rp
          </em>
          <span className="absolute bottom-4 left-4 uppercase md:bottom-5 md:left-5">
            {s.month} {s.year}
          </span>
        </div>
      </div>
      <div className="grid gap-1 md:col-start-1 md:row-start-1">
        <p className={EYEBROW}>{eyebrow}</p>
        <div aria-hidden className={K.fig} style={SERIF}>
          <small className="text-[0.5em]">Rp</small>
          <RollingAmount value={s.total} still={still} />
        </div>
        <p className="sr-only">{rp(s.total)}</p>
        <div aria-live="polite" className="sr-only">
          {s.month} bonus now {rp(s.total)}
        </div>
        <div className="min-h-5 font-[650] text-[var(--bz-copper-text)]">
          {tag && (
            <div data-fx="tag" key={tag.n}>
              {tag.text}
            </div>
          )}
        </div>
        <p className="text-[13px] text-[var(--tx-primary)]">{state}</p>
        <p>{split.join(" · ")}</p>
        {s.previous && (
          <p className="mt-3">
            {s.previous.line}
            {paid && (
              <span data-fx="seal" className={K.seal}>
                PAID
              </span>
            )}
          </p>
        )}
      </div>
      <div aria-hidden className="text-[9px] md:col-span-2">
        <div data-fx="chart" className="relative h-[72px] md:h-20">
          <svg
            viewBox="0 0 100 100"
            preserveAspectRatio="none"
            className="size-full"
          >
            <path className={css.area} d={c.area} />
            <path
              className={css.line}
              d={c.d}
              vectorEffect="non-scaling-stroke"
            />
          </svg>
          <i className={K.tip} style={{ left: `${c.x}%`, top: `${c.y}%` }} />
        </div>
        <div className="mt-1.5 flex justify-between border-t border-[var(--bz-border)] pt-1">
          <span>1 {mon}</span>
          <span>
            {s.days} {mon}
          </span>
        </div>
      </div>
    </section>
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
      let next: Slot = { kind: "hidden" }; // a refused, unbound or failed read hides the plate
      try {
        const res = await (id ? getPersonOverview(id) : getMyHrOverview());
        const me = "person" in res.data ? res.data.person : res.data;
        // bound like the People page: the answer names the bearer it was read for
        const owner =
          "person" in res.data
            ? res.data.viewer_team_member_id
            : me.team_member_id;
        const bound = acceptResponse(res, identity, owner);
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
            name: id ? (me.card.full_name ?? member?.name ?? null) : null,
          };
        }
      } catch {}
      if (live) setSlot(next);
    };
    const stop = observeHrUpdates(read);
    return () => {
      live = false;
      stop();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [identity, id]);

  if (slot.kind === "hidden") return null;
  if (slot.kind === "loading") return <div aria-hidden className={K.skel} />;
  return <BonusHeroPlate summary={slot.summary} name={slot.name} />;
}
