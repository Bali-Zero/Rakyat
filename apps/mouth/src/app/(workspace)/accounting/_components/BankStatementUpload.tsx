"use client";

/**
 * IDR statement upload for the reconciliation inbox. The server detects the format.
 *
 * Two steps, one File: choosing a file calls preview (stores nothing) and shows
 * the report; Import then sends THE SAME File object that was previewed. Import
 * is blocked when the statement's running balance does not add up. The backend
 * import is idempotent, so a repeated upload stores nothing new.
 */

import { useRef, useState } from "react";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { logger } from "@/lib/logger";
import { formatStatementAmount } from "./formatStatementAmount";
import { CcGlyph, CC_SECONDARY } from "./CcGlyph";
import { accountingMessage } from "./accountingMessages";
import {
  accountingApi,
  type BankStatementImportOutcome,
  type BankStatementPreview,
} from "@/lib/api/workspace/accounting.api";

type Phase = "idle" | "previewing" | "ready" | "importing" | "done";

export const BANK_FILE_INPUT_ID = "bank-statement-file";

// A missing reply can follow a successful write. Only a fresh preview can tell.
const UNCONFIRMED_SAVE =
  "Kita could not confirm the save. Select the same file again to preview it. Check which transactions are already in Kita before importing.";

// The tall preview can collapse above the scroll position after a failed save.
// A stable ref checks the new alert once, without moving focus on later renders.
function revealStatementAlert(node: HTMLParagraphElement | null) {
  if (!node) return;
  const { top, bottom, left, width } = node.getBoundingClientRect();
  const covered = (y: number) => {
    const hit = document.elementFromPoint?.(left + width / 2, y);
    return hit && !node.contains(hit);
  };
  if (
    top < 0 ||
    bottom > window.innerHeight ||
    covered(top + 1) ||
    covered(bottom - 1)
  ) {
    node.scrollIntoView?.({ block: "center", inline: "nearest", behavior: "instant" });
  }
}

/** Every statement the importer reads; the day-one card says the same line. */
export const BANK_STATEMENT_FORMATS =
  "CIMB Niaga, Bank Mandiri and BNIdirect Transaction Inquiry CSV files, or Bank Mandiri, BNI and Bank Permata PDF statements (IDR).";

function readable(report: BankStatementPreview) {
  return report.partial
    ? report.balance_check.ok === null && !!report.company && !!report.account.number
    : report.balance_check.ok === true;
}

function alreadyStored(report: BankStatementPreview) {
  return readable(report) && report.stored?.rows === report.row_count && !report.balances_to_verify;
}

const baliDate = (options: Intl.DateTimeFormatOptions) =>
  new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Makassar", ...options });
const calendar = baliDate({
  year: "numeric",
  month: "numeric",
  day: "numeric",
});
const day = baliDate({ weekday: "short", day: "numeric", month: "short" });
const clock = baliDate({
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});
const shortDay = (date: Date) => day.format(date).replace(",", "");

function transactionCount(count: number, isNew = false) {
  const noun = count === 1 ? "transaction" : "transactions";
  return `${count} ${isNew ? "new " : ""}${noun}`;
}

function storedDetails(stored: BankStatementPreview["stored"]) {
  const at = stored.uploaded_at && new Date(stored.uploaded_at);
  const who = stored.uploaded_by?.split("@")[0];
  const when =
    at &&
    (calendar.format(at) === calendar.format(new Date())
      ? "today"
      : `on ${shortDay(at)}`);
  return (
    (at ? ` ${when} at ${clock.format(at)}` : "") +
    (who ? ` by ${who.charAt(0).toUpperCase()}${who.slice(1)}` : "")
  );
}

function bankTime(timestamp: string) {
  // posted_at is the bank's wall time, without a UTC offset.
  const date = new Date(timestamp + "+08:00");
  return `${shortDay(date)} ${clock.format(date)}`;
}

function Stat({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div>
      <dt className="text-xs text-[var(--bz-text-2)]">{label}</dt>
      <dd className="text-sm font-medium tabular-nums">{children}</dd>
    </div>
  );
}

export function BankStatementUpload({
  onImported,
  onRecognised,
  selectedCompany,
  locked = false,
  exclusive,
  title,
  status,
  action,
  hideTrigger = false,
}: {
  onImported: (key: string | null | undefined) => void;
  onRecognised?: (key: string | null | undefined) => void;
  selectedCompany?: { key: string; company_name: string } | null;
  /** Another write of the tab is pending or a dialog is open: Import waits. */
  locked?: boolean;
  /** Shared one-write-at-a-time runner of the tab. */
  exclusive?: (fn: () => Promise<unknown>) => Promise<unknown>;
  title?: string;
  status?: React.ReactNode;
  /** A second button of the header, before Upload statement. */
  action?: React.ReactNode;
  hideTrigger?: boolean;
}) {
  const { error } = useToast();
  const [phase, setPhase] = useState<Phase>("idle");
  // The chosen file and its report: truth in a ref (Import reads it at click
  // time), mirrored to state for rendering.
  const chosenRef = useRef<{
    file: File | null;
    report: BankStatementPreview | null;
  }>({ file: null, report: null });
  const [report, setReportState] = useState<BankStatementPreview | null>(null);
  const [confirmed, setConfirmed] = useState<BankStatementPreview | null>(null);
  const setChosen = (file: File | null, rep: BankStatementPreview | null) => {
    setConfirmed(null);
    chosenRef.current = { file, report: rep };
    setReportState(rep);
  };
  const [outcome, setOutcome] = useState<BankStatementImportOutcome | null>(
    null,
  );
  const [selection, setSelection] = useState<typeof selectedCompany>(null);
  const [message, setMessage] = useState<string | null>(null);
  // Synchronous guard: a second click can land before React re-renders.
  const inFlight = useRef(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const busy = phase === "previewing" || phase === "importing";

  const reset = () => {
    if (inFlight.current) return;
    setPhase("idle");
    setChosen(null, null);
    setOutcome(null);
    setMessage(null);
  };

  const fail = (action: "preview" | "import", err: unknown) => {
    const detail = accountingMessage(
      err,
      action === "import" ? UNCONFIRMED_SAVE : undefined,
    );
    const title =
      detail === UNCONFIRMED_SAVE
        ? "Statement save unconfirmed"
        : `Statement ${action} failed`;
    setMessage(detail);
    setChosen(null, null);
    setPhase("idle");
    error(title, detail);
    logger.error(`accounting bank statement ${title}`, {}, err as Error);
  };

  const handleChoose = async (chosen: File | undefined) => {
    if (!chosen || inFlight.current) return;
    inFlight.current = true;
    setChosen(chosen, null);
    setSelection(selectedCompany);
    setOutcome(null);
    setMessage(null);
    setPhase("previewing");
    try {
      const res = await accountingApi.previewBankStatement(chosen);
      setChosen(chosen, res);
      if (alreadyStored(res)) {
        setPhase("done");
        onRecognised?.(res.company === null ? null : res.company?.key);
      } else {
        setPhase("ready");
      }
    } catch (err) {
      fail("preview", err);
    } finally {
      inFlight.current = false;
    }
  };

  const handleImport = async () => {
    // Decide on the refs, at click time.
    const { file, report: rep } = chosenRef.current;
    if (!file || !rep || !readable(rep) || inFlight.current || locked) return;
    if (rep.partial && confirmed !== rep) return;
    // The flag is set only when the request really starts (inside what the runner
    // calls): an import the lock refuses leaves nothing set.
    const run = async () => {
      inFlight.current = true;
      setPhase("importing");
      try {
        const res = rep.partial
          ? await accountingApi.importBankStatement(file, rep.account.number)
          : await accountingApi.importBankStatement(file);
        setOutcome(res.import);
        setPhase("done");
        onImported(res.import.company === null ? null : res.import.company?.key);
      } catch (err) {
        fail("import", err);
      } finally {
        inFlight.current = false;
      }
    };
    if (exclusive) await exclusive(run);
    else await run();
  };

  const mismatches = report?.balance_check.mismatch_positions.length ?? 0;
  const valid = report && readable(report);

  // A backend one release behind sends none of company, stored and gaps: the card then says
  // nothing about them rather than something false.
  const storedRows = report?.stored?.rows ?? 0;
  const allStored = report && (outcome ? outcome.nothing_new : alreadyStored(report));
  const evidenceOnly = !!report?.balances_to_verify && storedRows === report.row_count;
  const history = outcome ?? report;
  const gaps = history?.gaps ?? [];
  const panel = phase !== "idle" || message || report || outcome;

  return (
    <>
      <div
        data-testid="cc-header"
        className="flex min-h-11 flex-wrap items-center gap-x-[18px] gap-y-2 max-md:gap-x-2 max-md:gap-y-1"
      >
        {/* On a phone the header is two lines: the title with the buttons, then the bank date. */}
        {title && (
          <h1 className="font-serif text-[26px] font-medium leading-none tracking-[-0.02em] text-[var(--cc-tx)] max-md:mr-auto max-[360px]:text-[18px]">
            {title}
          </h1>
        )}
        <div className="ml-auto flex flex-wrap items-center gap-3.5 max-md:contents">
          {status && (
            <div className="max-md:order-last max-md:basis-full">{status}</div>
          )}
          {(action || !hideTrigger) && (
            <div className="ml-auto flex shrink-0 flex-nowrap items-center gap-3.5 max-md:gap-2">
              {action}
              {!hideTrigger && (
                <button
                  type="button"
                  className={CC_SECONDARY}
                  onClick={() => inputRef.current?.click()}
                  disabled={busy}
                >
                  <CcGlyph name="upload" className="h-4 w-4" />
                  <span className="max-md:sr-only">Upload statement</span>
                </button>
              )}
            </div>
          )}
        </div>
      </div>
      <input
        ref={inputRef}
        id={BANK_FILE_INPUT_ID}
        type="file"
        accept=".csv,text/csv,.pdf,application/pdf"
        disabled={busy}
        className="sr-only"
        tabIndex={-1}
        aria-label="Upload bank statement (CSV or PDF)"
        data-testid="bank-statement-input"
        onChange={(e) => {
          void handleChoose(e.target.files?.[0]);
          e.target.value = "";
        }}
      />

      {!panel && !hideTrigger && (
        <p
          data-testid="cc-bank-formats"
          className="mt-2 text-xs text-[var(--bz-text-2)] max-md:hidden"
        >
          {BANK_STATEMENT_FORMATS}
        </p>
      )}

      {panel && (
        <section
          className="mt-5 space-y-3 rounded-[14px] border border-[var(--cc-edge)] bg-[var(--cc-card)] p-5"
          aria-label="Bank statement"
        >
          {phase === "previewing" && (
            <p className="flex items-center text-sm text-[var(--bz-text-2)]">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Reading
              statement…
            </p>
          )}

          {message && (
            <p
              ref={revealStatementAlert}
              role="alert"
              className="text-sm text-[var(--state-danger)]"
            >
              {message}
            </p>
          )}

          {report && (
            <div className="space-y-3">
              {report.partial ? (
                <p className="text-sm text-[var(--state-warning)]">
                  Partial export from BNIdirect. This CSV has no account number or
                  balances. Only the listed transactions are included.
                </p>
              ) : report.company !== undefined && (
                <p className="text-sm">
                  {report.company
                    ? `Statement of ${report.company.name}.` +
                      (selection && selection.key !== report.company.key
                        ? ` You had ${selection.company_name} selected: this file belongs to ${report.company.name}.`
                        : "")
                    : "This account is not one of the four company accounts: it is kept under Other."}
                </p>
              )}
              <dl className="grid grid-cols-2 gap-3 md:grid-cols-4">
                <Stat label={report.partial && !outcome ? "Proposed account" : "Account"}>
                  {report.account.number}
                  {report.account.name ? ` · ${report.account.name}` : ""}
                </Stat>
                <Stat label="Period">
                  {report.period.first.replace("T", " ")} to{" "}
                  {report.period.last.replace("T", " ")}
                </Stat>
                <Stat label="Transactions">{report.row_count}</Stat>
                <Stat label="Balance check">
                  {report.partial
                    ? "Unavailable"
                    : report.balance_check.ok
                    ? "OK"
                    : `${mismatches} mismatch${mismatches === 1 ? "" : "es"}`}
                </Stat>
                <Stat label="Total debit">
                  {formatStatementAmount(report.total_debit)}
                </Stat>
                <Stat label="Total credit">
                  {formatStatementAmount(report.total_credit)}
                </Stat>
                <Stat label="Opening balance">
                  {report.opening_balance ? formatStatementAmount(report.opening_balance) : "—"}
                </Stat>
                <Stat label="Closing balance">
                  {report.closing_balance ? formatStatementAmount(report.closing_balance) : "—"}
                </Stat>
              </dl>

              {!valid && (
                <p
                  role="alert"
                  className="rounded-md bg-[color-mix(in_srgb,var(--state-warning)_10%,transparent)] p-2 text-xs text-[var(--state-warning)]"
                >
                  {report.partial
                    ? "The BNI account could not be verified. Upload the original PDF."
                    : "The statement’s running balance does not add up, so it cannot be imported."}
                </p>
              )}

              <table className="w-full text-sm">
                <thead className="text-left text-xs uppercase text-[var(--bz-text-2)]">
                  <tr>
                    <th className="py-1 font-medium">Kind</th>
                    <th className="py-1 text-right font-medium">Count</th>
                    <th className="py-1 text-right font-medium">Sum</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {Object.entries(report.kinds).map(([kind, v]) => (
                    <tr key={kind}>
                      <td className="py-1">{kind.replace(/_/g, " ")}</td>
                      <td className="py-1 text-right tabular-nums">
                        {v.count}
                      </td>
                      <td className="py-1 text-right tabular-nums">
                        {formatStatementAmount(v.total)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>

              {!outcome && storedRows > 0 && storedRows < report.row_count && (
                <p className="text-sm">
                  {transactionCount(report.row_count - storedRows, true)},{" "}
                  {storedRows} already in Kita.
                </p>
              )}
              {!!report.balances_to_verify && valid && !outcome && (
                <p className="text-sm">
                  This full statement can verify {report.balances_to_verify}{" "}
                  {report.balances_to_verify === 1 ? "missing balance" : "missing balances"}.
                  {evidenceOnly && " No new transactions will be added."}
                </p>
              )}
              {report.partial && valid && !allStored && !outcome && (
                <label className="flex items-start gap-2 text-sm">
                  <input
                    type="checkbox"
                    className="mt-1"
                    disabled={busy || locked}
                    checked={confirmed === report}
                    onChange={(e) => setConfirmed(e.target.checked ? report : null)}
                  />
                  I confirm this IDR file is for BNI account {report.account.number}
                  {" · "}{report.company?.name}.
                </label>
              )}
              {(phase === "ready" || phase === "importing") && (
                <div className="flex justify-end gap-2">
                  <Button variant="outline" onClick={reset} disabled={busy}>
                    Cancel
                  </Button>
                  <Button
                    onClick={handleImport}
                    disabled={busy || locked || !valid || (report.partial && confirmed !== report)}
                  >
                    {phase === "importing" && (
                      <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                    )}
                    {evidenceOnly
                      ? "Save full statement"
                      : `Import ${transactionCount(report.row_count - storedRows, storedRows > 0)}`}
                  </Button>
                </div>
              )}
            </div>
          )}

          {allStored && (
            <div
              className="space-y-2 text-sm text-[var(--cc-confirm-ink)]"
              role="status"
            >
              <p>
                Already in Kita.{" "}
                {report.row_count === 1
                  ? "The transaction in this file was stored"
                  : `All ${report.row_count} transactions of this file were stored`}
                {outcome ? "" : storedDetails(report.stored)}.
                Nothing to do.
              </p>
              <Button variant="outline" onClick={reset}>
                Close
              </Button>
            </div>
          )}
          {outcome && !allStored && !!outcome.balances_verified && (
            <p className="text-sm" role="status">
              Full statement saved. {outcome.balances_verified}{" "}
              {outcome.balances_verified === 1 ? "balance" : "balances"} verified.
              {outcome.rows_inserted === 0 && " No new transactions added."}
            </p>
          )}
          {outcome && !allStored && outcome.rows_inserted > 0 && (
            <p className="text-sm" role="status">
              {transactionCount(outcome.rows_inserted)} added
              {outcome.company === undefined
                ? ""
                : ` to ${outcome.company?.name ?? "Other"}`}
              .
              {outcome.rows_duplicate > 0 &&
                ` ${outcome.rows_duplicate} ${outcome.rows_duplicate === 1 ? "was" : "were"} already in Kita.`}
            </p>
          )}
          {(outcome || allStored) && gaps.length > 0 && (
            <div
              className="space-y-1 text-sm text-[var(--state-warning)]"
              role="status"
            >
              {gaps.slice(0, 3).map((gap) => (
                <p key={gap.before}>
                  Missing from this account&apos;s history: nothing between{" "}
                  {bankTime(gap.after)} and {bankTime(gap.before)}. Download
                  that period from the bank and upload it.
                </p>
              ))}
              {gaps.length > 3 && <p>and {gaps.length - 3} more</p>}
            </div>
          )}
          {(outcome || allStored) &&
            (history?.history_segments ?? 0) - 1 > gaps.length && (
            <p className="text-sm text-[var(--state-warning)]" role="status">
              Part of this account&apos;s history is missing. Download the full
              period from the bank and upload it.
            </p>
          )}
        </section>
      )}
    </>
  );
}
