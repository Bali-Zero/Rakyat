import { Loader2 } from "lucide-react";
import type { DoneTodayResponse } from "@/lib/api/workspace/accounting.api";
import type {
  DoneDayNav,
  DoneTodayStatus,
  DoneTodayUndo,
} from "./DoneTodaySection";
import { DoneTodayList, dayInWords } from "./DoneTodaySection";
import { CalmArt, DayOneArt } from "./CcArt";
import { CcGlyph, CC_PRIMARY, CC_SECONDARY } from "./CcGlyph";
import { ccDayDate } from "./ccFormat";
import type { BankDateState } from "./useBankDate";
import { BANK_STATEMENT_FORMATS } from "./BankStatementUpload";

export type CentreView =
  | "done"
  | "agent"
  | "loading"
  | "failed"
  | "dayone"
  | "companyEmpty"
  | "calm"
  | "work";

const EMPTY_CARD =
  "mt-5 flex h-[470px] flex-col items-center justify-center rounded-[14px] border border-[var(--cc-edge)] bg-[var(--cc-card)] text-[var(--cc-tx-2)]";

export function ReconciliationBody({
  view,
  work,
  bankDate,
  hasPartialExport,
  done,
  doneStatus,
  doneUnavailable,
  linkedIgnored,
  agent = null,
  companyEmpty,
  onRetryInbox,
  onRetryDone,
  onShowDone,
  onUpload,
  undo,
  dayNav,
}: {
  view: CentreView;
  work: React.ReactNode;
  bankDate: BankDateState;
  hasPartialExport?: boolean;
  done: DoneTodayResponse | null;
  doneStatus: DoneTodayStatus;
  doneUnavailable: boolean;
  linkedIgnored: React.ReactNode;
  /** The agent's tab, shown when its tab is active. */
  agent?: React.ReactNode;
  /** The company filter emptied the list while other companies still wait: its name and how many wait there. */
  companyEmpty?: { name: string | null; waiting: number };
  onRetryInbox: () => void;
  onRetryDone: () => void;
  onShowDone: () => void;
  onUpload: () => void;
  undo?: DoneTodayUndo;
  /** The day control of the Done tab; its list shows `done` for the day it names. */
  dayNav?: DoneDayNav;
}) {
  if (view === "work") return work;
  if (view === "agent") return agent;
  if (view === "loading") {
    return (
      <div className={EMPTY_CARD}>
        <p className="flex items-center">
          <Loader2 className="mr-2 h-5 w-5 animate-spin" /> Loading your to-do list…
        </p>
      </div>
    );
  }
  if (view === "failed") {
    return (
      <div className={EMPTY_CARD}>
        <p>Could not load your to-do list.</p>
        <button
          type="button"
          className={`${CC_SECONDARY} mt-3`}
          onClick={onRetryInbox}
        >
          Try again
        </button>
      </div>
    );
  }
  if (view === "dayone") {
    return (
      <div
        data-testid="cc-dayone"
        className="mt-[30px] grid h-[470px] grid-cols-[340px_minmax(0,1fr)] overflow-hidden rounded-[14px] border border-[var(--cc-edge)] bg-[var(--cc-card)]"
      >
        <div className="flex items-center justify-center bg-[var(--cc-art-tile)]">
          <DayOneArt />
        </div>
        <div className="flex flex-col px-[52px] py-11 text-[var(--cc-tx)]">
          <h2 className="font-serif text-[26px] font-semibold leading-tight tracking-[-0.01em] text-[var(--cc-tx)]">
            Upload this morning’s bank statement
          </h2>
          <p className="mt-2 max-w-[560px] text-base text-[var(--cc-tx-2)]">
            Once it is in, open To do to review your incoming transfers.
          </p>
          <ol className="mt-[26px] flex flex-col gap-4">
            {[
              [
                "Export the statement from the bank",
                "In the bank's internet banking, export the account statement.",
              ],
              ["Upload the file here", "Uploading pays nothing."],
              [
                "Review each transfer",
                "You are done when your to-do list is empty.",
              ],
            ].map(([title, copy], index) => (
              <li
                key={title}
                className="grid grid-cols-[30px_minmax(0,1fr)] items-start gap-3.5"
              >
                <span className="flex h-[30px] w-[30px] items-center justify-center rounded-full border-[1.5px] border-[var(--cc-tx)] font-serif text-sm font-semibold">
                  {index + 1}
                </span>
                <span>
                  <b className="mt-[3px] block text-base">{title}</b>
                  <span className="text-sm text-[var(--cc-tx-2)]">{copy}</span>
                </span>
              </li>
            ))}
          </ol>
          <div className="mt-auto flex items-center gap-[18px]">
            <button type="button" className={CC_PRIMARY} onClick={onUpload}>
              <CcGlyph name="upload" className="h-4 w-4" /> Upload bank
              statement
            </button>
            <p className="max-w-[340px] text-sm text-[var(--cc-tx-2)]">
              {BANK_STATEMENT_FORMATS}
            </p>
          </div>
        </div>
      </div>
    );
  }
  if (view === "done") {
    return (
      <div
        data-testid="cc-done"
        className="cc-done mt-5 rounded-[14px] border border-[var(--cc-edge)] bg-[var(--cc-card)] px-7 py-[26px] text-[var(--cc-tx)]"
      >
        <h2 className="text-xl font-semibold">
          {dayNav && dayNav.day !== null
            ? `Done on ${dayInWords(dayNav.day)}`
            : "Done today"}
        </h2>
        <DoneTodayList
          data={done}
          status={doneStatus}
          onRetry={onRetryDone}
          undo={undo}
          dayNav={dayNav}
        />
        <div className="mt-6 border-t border-[var(--cc-hair)] pt-6">
          {linkedIgnored}
        </div>
      </div>
    );
  }
  if (view === "companyEmpty") {
    const waiting = companyEmpty?.waiting ?? 0;
    return (
      <div
        data-testid="cc-company-empty"
        className={`${EMPTY_CARD} text-center`}
      >
        <CalmArt />
        <h2 className="mt-[26px] font-serif text-[26px] font-semibold leading-tight tracking-[-0.01em] text-[var(--cc-tx)]">
          Nothing waiting for {companyEmpty?.name ?? "this company"}
        </h2>
        <p className="mt-2 text-base">
          {waiting === 1
            ? "1 transfer waits in another company."
            : `${waiting} transfers wait in other companies.`}
        </p>
      </div>
    );
  }
  const handled = done?.counts.total;
  return (
    <div data-testid="cc-calm" className={`${EMPTY_CARD} text-center`}>
      <CalmArt />
      <h2 className="mt-[26px] font-serif text-[26px] font-semibold leading-tight tracking-[-0.01em] text-[var(--cc-tx)]">
        {hasPartialExport ? "No uploaded transfers waiting" : "All done for today"}
      </h2>
      <p className="mt-2 text-base">
        {handled !== undefined &&
          `${handled} transfer${handled === 1 ? "" : "s"} handled. `}
        {bankDate.status === "ok" &&
          (hasPartialExport
            ? `Includes partial exports. Latest transaction on ${ccDayDate(bankDate.date)}.`
            : `Bank data is in through ${ccDayDate(bankDate.date)}.`)}
      </p>
      {!doneUnavailable && (
        <button
          type="button"
          className={`${CC_SECONDARY} mt-[26px]`}
          onClick={onShowDone}
        >
          See what was done today
        </button>
      )}
    </div>
  );
}

export function ReconciliationMore({
  onOpenCashout,
}: {
  onOpenCashout: () => void;
}) {
  return (
    <section data-testid="cc-more" className="mt-6 grid grid-cols-2 gap-6">
      <div
        data-testid="cc-cashout-card"
        className="flex h-20 items-center gap-4 rounded-[14px] border border-[var(--cc-edge)] bg-[var(--cc-card)] px-6"
      >
        <span className="flex h-10 w-10 items-center justify-center rounded-[12px] bg-[var(--cc-wash)] text-[var(--cc-tx-2)]">
          <CcGlyph name="book" className="h-[18px] w-[18px]" />
        </span>
        <p className="text-sm font-semibold text-[var(--cc-tx-2)]">
          Cash book
        </p>
        <button
          type="button"
          className="ml-auto flex items-center gap-1 text-sm font-bold text-[var(--cc-tx)] underline decoration-1 underline-offset-4"
          onClick={onOpenCashout}
        >
          Open <CcGlyph name="arrow" className="h-3.5 w-3.5" />
        </button>
      </div>
    </section>
  );
}
