import type { DoneTodayResponse } from "@/lib/api/workspace/accounting.api";
import { CcGlyph } from "./CcGlyph";

export type Situation = "confirm" | "link" | "choose" | "nomatch";
export type ReconciliationTab = Situation | "done" | "agent";

export const SITUATIONS: Situation[] = ["confirm", "link", "choose", "nomatch"];

export const SITUATION_CLASS: Record<Situation, string> = {
  confirm: "cc-s-confirm",
  link: "cc-s-link",
  choose: "cc-s-choose",
  nomatch: "cc-s-nomatch",
};

const LABEL: Record<Situation, string> = {
  confirm: "To confirm",
  link: "To link",
  choose: "To choose",
  nomatch: "No match",
};

const TAB_BASE =
  "inline-flex h-[42px] items-center gap-2.5 rounded-[12px] px-4 text-base font-semibold";
const TAB_ACTIVE = "bg-[var(--cc-solid)] text-[var(--cc-on)]";
const TAB_EMPTY = "text-[var(--cc-tx-2)]";
const TAB_READY = "text-[var(--cc-tx)] hover:bg-[var(--cc-sel)]";
const BADGE_ACTIVE = "bg-[var(--cc-on)] text-[var(--cc-solid)]";
const BADGE_READY = "bg-[var(--cc-pill)] text-[var(--cc-tx)]";
const DONE_ACTIVE = "bg-[var(--cc-wash)] text-[var(--cc-tx)]";

export function ReconciliationTabs({
  active,
  counts,
  loaded,
  done,
  doneUnavailable,
  agentLabel = null,
  agentCount = null,
  onSelect,
  onOpenMoneyOut,
}: {
  active: ReconciliationTab | null;
  counts: Record<Situation, number>;
  loaded: boolean;
  done: DoneTodayResponse | null;
  doneUnavailable: boolean;
  /** The agent's label: with none there is no agent tab. */
  agentLabel?: string | null;
  /** Set-aside transfers plus invoices of the period; null until loaded. */
  agentCount?: number | null;
  onSelect: (tab: ReconciliationTab) => void;
  /** Opens the outgoings still to justify: another view, not a tab of this one. */
  onOpenMoneyOut: () => void;
}) {
  return (
    <div
      role="tablist"
      aria-label="Reconciliation"
      className="mt-[30px] flex flex-wrap items-center gap-1.5 max-md:mt-4"
    >
      {SITUATIONS.map((key) => {
        const count = counts[key];
        const selected = active === key;
        const empty = loaded && count === 0;
        return (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={selected}
            data-testid={`cc-tab-${key}`}
            disabled={!loaded || empty}
            onClick={() => onSelect(key)}
            className={`${SITUATION_CLASS[key]} ${TAB_BASE} ${
              selected ? TAB_ACTIVE : empty ? TAB_EMPTY : TAB_READY
            }`}
          >
            {LABEL[key]}
            {!loaded ? null : empty ? (
              <CcGlyph name="tick" className="h-4 w-4" />
            ) : (
              <span
                data-testid={`cc-count-${key}`}
                className={`inline-flex h-6 min-w-6 items-center justify-center rounded-[12px] px-[7px] font-serif text-sm font-semibold tabular-nums ${
                  selected ? BADGE_ACTIVE : BADGE_READY
                }`}
              >
                {count}
              </span>
            )}
          </button>
        );
      })}
      <span
        aria-hidden="true"
        className="mx-1.5 h-[22px] w-px bg-[var(--cc-edge)]"
      />
      <button
        type="button"
        data-testid="cc-money-out"
        onClick={onOpenMoneyOut}
        className={`${TAB_BASE} ${TAB_READY}`}
      >
        Money out <CcGlyph name="arrow" className="h-3.5 w-3.5" />
      </button>
      <span aria-hidden="true" className="flex-1" />
      <div
        data-testid="cc-tab-tail"
        className="ml-auto flex min-w-0 max-w-full items-center gap-1.5"
      >
      {agentLabel !== null && (
        <button
          type="button"
          role="tab"
          aria-selected={active === "agent"}
          data-testid="cc-tab-agent"
          onClick={() => onSelect("agent")}
          className={`${TAB_BASE} !h-auto !min-h-[42px] min-w-0 max-w-full py-1.5 text-left text-[var(--cc-tx-2)] [overflow-wrap:anywhere] ${active === "agent" ? DONE_ACTIVE : ""}`}
        >
          {agentLabel}
          {agentCount !== null && (
            <span
              data-testid="cc-count-agent"
              className="shrink-0 whitespace-nowrap font-serif text-sm font-semibold tabular-nums text-[var(--cc-tx)]"
            >
              {agentCount}
            </span>
          )}
        </button>
      )}
      {!doneUnavailable && (
        <button
          type="button"
          role="tab"
          aria-selected={active === "done"}
          data-testid="cc-tab-done"
          onClick={() => onSelect("done")}
          className={`${TAB_BASE} shrink-0 text-[var(--cc-tx-2)] ${active === "done" ? DONE_ACTIVE : ""}`}
        >
          Done today
          {done !== null && (
            <span
              data-testid="cc-count-done"
              className="font-serif text-sm font-semibold tabular-nums text-[var(--cc-tx)]"
            >
              {done.counts.total}
            </span>
          )}
        </button>
      )}
      </div>
    </div>
  );
}
