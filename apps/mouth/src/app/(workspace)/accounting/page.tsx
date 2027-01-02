"use client";

/**
 * Accounting — cash-control workspace for Asya (the agency accountant).
 *
 * Modelled on Asya's own "Weekly Cashout" Google Sheet, whose rows carry the
 * price decomposition (PNBP / URGENT / RPTKA-IMTA / MARGIN / FINAL PRICE). A
 * confirmed payment records no decomposition yet (its source is undecided), so
 * the page shows no margin total. Three surfaces:
 *   1. Weekly Cashout — the money-log table (read), grouped newest-first.
 *   2. Reconciliation inbox — unmatched incoming bank transfers; pick the
 *      matching invoice (candidate ranking from the backend matcher) and
 *      confirm. Confirm is the SINGLE writer of payment_status (superscar #9);
 *      paid in full, it starts a case waiting for payment (owner rule a).
 *   3. Outgoings — every bank debit, to justify or justified (justify, undo the same day).
 *
 * The default period is everything since 1 November 2026 by bank or cash movement
 * date. Single months from October 2026 use the Bali calendar.
 * All dates reopens the full history. The shared Sheets export
 * always covers all dates.
 *
 * RBAC is enforced server-side (403 → error boundary). Money is IDR.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Loader2,
  Wallet,
  ArrowDownToLine,
  ArrowUpFromLine,
  ArrowLeft,
  Sheet,
  Upload,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { logger } from "@/lib/logger";
import {
  AccountingPeriodContext,
  accountingMonths,
  monthEnd,
  OCTOBER_PERIOD,
  SINCE_NOVEMBER,
  useAccountingPeriod,
} from "./_components/accountingPeriod";
import { witaToday } from "./_components/DoneTodaySection";
import { ReconciliationInbox } from "./_components/ReconciliationInbox";
import { PaidInvoiceReview } from "./_components/PaidInvoiceReview";
import { PaymentProofs } from "./_components/PaymentProofs";
import "./control-centre.css";
import { formatIDR } from "@balizero/core/utils";
import { Money } from "@balizero/core";
import { OutgoingsView } from "./_components/OutgoingsView";
import { accountingMessage } from "./_components/accountingMessages";
import { CASH_BOOK_LIMIT } from "./_components/listLimits";
import {
  appendUnique,
  countOrNull,
  hasMore,
  LOAD_MORE,
  pageIsCurrent,
  useLoadMoreFocus,
} from "./_components/pagedList";
import { CashReceiptForm } from "./_components/CashReceiptForm";
import { SplitsLink } from "./_components/SplitsLink";
import {
  type PeriodChoice,
  periodChoiceFor,
  PERIOD_CHOICE_LABEL,
  receiptOutsideLine,
} from "./_components/receiptPeriod";
import {
  accountingApi,
  type CashoutRow,
  type CashbookSummary,
} from "@/lib/api/workspace/accounting.api";

type View = "centre" | "cashout" | "outgoings" | "cash-receipt";

function BackToCentre({ onClick }: { onClick: () => void }) {
  return (
    <button
      type="button"
      data-testid="back-to-centre"
      className="inline-flex items-center gap-1.5 text-sm font-semibold text-[var(--bz-text-2)] hover:text-[var(--bz-text-1)] max-sm:min-h-11"
      onClick={onClick}
    >
      <ArrowLeft className="h-4 w-4" /> Back to Accounting
    </button>
  );
}

// ── Summary cards ────────────────────────────────────────────────────────────

function SummaryCards({ summary }: { summary: CashbookSummary | null }) {
  const cards = [
    {
      label: "Received",
      value: summary?.income_idr ?? 0,
      icon: ArrowDownToLine,
      tone: "text-[var(--state-success)]",
    },
    {
      label: "Paid out",
      value: summary?.outgoing_idr ?? 0,
      icon: ArrowUpFromLine,
      tone: "text-[var(--state-danger)]",
    },
    {
      label: "Net",
      value: summary?.net_idr ?? 0,
      icon: Wallet,
      tone: "text-[var(--bz-text-1)]",
    },
    // No margin card: a confirmed payment carries no price decomposition, so a margin total
    // would read zero (or old worksheet data) whatever was earned. It returns once the
    // decomposition has a source.
  ];
  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
      {cards.map((c) => {
        const Icon = c.icon;
        return (
          <div
            key={c.label}
            className="rounded-lg border bg-[var(--bz-card)] p-4"
          >
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-[var(--bz-text-2)]">
                {c.label}
              </span>
              <Icon className={`h-4 w-4 ${c.tone}`} />
            </div>
            <p
              className={`mt-2 text-xl font-semibold tabular-nums ${c.tone}`}
              title={formatIDR(c.value)}
            >
              <Money compact value={c.value} />
            </p>
          </div>
        );
      })}
    </div>
  );
}

// ── Weekly Cashout table ─────────────────────────────────────────────────────

// A note the system wrote on rows it added itself is not for the accountant: migration 374
// added the cash book rows of transfers linked before PR 553, and a link made today writes none.
// The stored text stays as it is: it is the only mark of the rows 374 added (their recorded_by
// and recorded_at are the link's). Only the Note column leaves it out.
const SYSTEM_NOTES = new Set(["older link, added to the cash-out by migration 374"]);

function noteOf(r: CashoutRow): string {
  return r.description && !SYSTEM_NOTES.has(r.description) ? r.description : "";
}

// A row with no category and no service says its kind in words, never the stored type.
// A worksheet row says it with its badge just before this text.
function processOf(r: CashoutRow): string {
  if (r.category) return r.category;
  if (r.service_name) return r.service_name;
  if (r.type === "cashout_worksheet") return "";
  if (r.type === "invoice_payment") return "Invoice payment";
  const words = r.type.replace(/_/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function CashoutTable({
  rows,
  focus,
}: {
  rows: CashoutRow[];
  /** Where focus goes after a Load more: a new row, else the table itself. */
  focus: ReturnType<typeof useLoadMoreFocus>;
}) {
  if (rows.length === 0) {
    return (
      <div className="rounded-lg border p-10 text-center text-[var(--bz-text-2)]">
        Nothing in the cash book yet.
      </div>
    );
  }
  return (
    <div
      ref={focus.fallbackRef}
      tabIndex={-1}
      className="overflow-x-auto rounded-lg border max-sm:relative"
    >
      <table className="w-full text-sm">
        <thead className="bg-[var(--bz-surface)]/50 text-left text-xs uppercase text-[var(--bz-text-2)]">
          <tr>
            <th className="px-3 py-2 font-medium">Date</th>
            <th className="px-3 py-2 font-medium">Name</th>
            <th className="px-3 py-2 font-medium">Process</th>
            <th className="px-3 py-2 text-right font-medium">PNBP</th>
            <th className="px-3 py-2 text-right font-medium">Urgent</th>
            <th className="px-3 py-2 text-right font-medium">RPTKA-IMTA</th>
            <th className="px-3 py-2 text-right font-medium">Margin</th>
            <th className="px-3 py-2 text-right font-medium">Final price</th>
            <th className="px-3 py-2 font-medium">Note</th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {rows.map((r) => (
            <tr
              key={r.id}
              tabIndex={-1}
              ref={focus.rowRef(r.id)}
              className="hover:bg-[var(--bz-card-hover)]/30"
            >
              <td className="whitespace-nowrap px-3 py-2 tabular-nums text-[var(--bz-text-2)]">
                {r.movement_date ?? "—"}
              </td>
              <td className="px-3 py-2 font-medium">
                {r.client_name ?? r.counterparty ?? "—"}
                {r.payment_method === "cash" && (
                  <span className="block text-xs font-normal text-[var(--bz-text-2)]">
                    Cash{r.cash_company_name ? ` · ${r.cash_company_name}` : ""}
                  </span>
                )}
              </td>
              <td className="px-3 py-2 text-[var(--bz-text-2)]">
                {r.type === "cashout_worksheet" && (
                  <span
                    className="mr-1.5 inline-block rounded bg-[color-mix(in_srgb,var(--state-warning)_15%,transparent)] px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-[var(--state-warning)]"
                    title="Imported from Asya's worksheet PDF — not yet matched to the bank, so not in the totals above"
                  >
                    Worksheet
                  </span>
                )}
                {processOf(r)}
              </td>
              <td className="px-3 py-2 text-right tabular-nums">
                {r.pnbp_idr ? <Money value={r.pnbp_idr} /> : "—"}
              </td>
              <td className="px-3 py-2 text-right tabular-nums">
                {r.urgent_idr ? <Money value={r.urgent_idr} /> : "—"}
              </td>
              <td className="px-3 py-2 text-right tabular-nums">
                {r.rptka_imta_idr ? <Money value={r.rptka_imta_idr} /> : "—"}
              </td>
              <td className="px-3 py-2 text-right tabular-nums text-[var(--bz-accent)]">
                {r.margin_idr ? <Money value={r.margin_idr} /> : "—"}
              </td>
              <td
                className={`px-3 py-2 text-right font-medium tabular-nums${r.direction === "out" ? " text-[var(--state-danger)]" : ""}`}
                data-direction={r.direction}
              >
                {r.direction === "out" && (
                  <>
                    <span className="sr-only">Paid out: </span>
                    <span aria-hidden="true">−</span>
                  </>
                )}
                <Money value={r.final_price_idr || r.amount_idr} />
              </td>
              <td className="max-w-[200px] truncate px-3 py-2 text-[var(--bz-text-2)]">
                {noteOf(r)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// The backend refuses a 422 here only for more rows than one export carries (the cap is its own
// EXPORT_MAX_ROWS, not a number this screen can read), and writes nothing. One week at a time is not
// offered: this screen's button always exports the whole cash book.
const EXPORT_TOO_MANY =
  "There are too many rows to export at once, so nothing was written. Tell Zero.";

// ── Page ─────────────────────────────────────────────────────────────────────

type Choice = PeriodChoice | `month-${string}`;

export default function AccountingPage() {
  const [choice, setChoice] = useState<Choice>("since-november");
  const [view, setView] = useState<View>("centre");
  const period = useMemo(() => {
    if (choice === "october") return OCTOBER_PERIOD;
    if (choice === "since-november") return SINCE_NOVEMBER;
    if (choice === "archive") return undefined;
    return { month: choice.slice("month-".length) + "-01" };
  }, [choice]);
  return (
    <AccountingPeriodContext.Provider value={period}>
      <AccountingWorkspace
        key={choice}
        view={view}
        setView={setView}
        choice={choice}
        onChoice={setChoice}
      />
    </AccountingPeriodContext.Provider>
  );
}

function AccountingWorkspace({
  view,
  setView,
  choice,
  onChoice,
}: {
  view: View;
  setView: (view: View) => void;
  choice: Choice;
  onChoice: (choice: Choice) => void;
}) {
  const period = useAccountingPeriod();
  const [months, setMonths] = useState(() =>
    choice.startsWith("month-") ? accountingMonths(witaToday()) : [],
  );
  // Populate after hydration. Reopening the selector also picks up a new Bali month.
  const refreshMonths = useCallback(() => {
    const today = witaToday();
    setMonths((previous) =>
      previous[0]?.value === `month-${today.slice(0, 7)}` ? previous : accountingMonths(today),
    );
  }, []);
  useEffect(refreshMonths, [refreshMonths]);
  const { success, error } = useToast();
  const [summary, setSummary] = useState<CashbookSummary | null>(null);
  const [cashout, setCashout] = useState<CashoutRow[]>([]);
  // How many cash book rows the period holds; null when that count could not be read.
  const [cashTotal, setCashTotal] = useState<number | null>(null);
  // The last answer came back full: older rows may exist.
  const [cashFull, setCashFull] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [moreFailed, setMoreFailed] = useState(false);
  // Token of the latest load of the cash book: an older answer never replaces the list.
  const cashReq = useRef(0);
  // How many rows the cash book holds now; and where focus goes once a Load more has added its page.
  const cashHeld = useRef(0);
  const cashFocus = useLoadMoreFocus();
  useEffect(() => {
    cashHeld.current = cashout.length;
  }, [cashout]);
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState(false);
  const [importing, setImporting] = useState(false);
  // The day of a cash receipt just saved outside the period shown; the cash book says so until it is left.
  const [outsideDate, setOutsideDate] = useState<string | null>(null);
  // Bumped after every write of the Reconciliation tab: "Done today" reloads.
  const [doneVersion, setDoneVersion] = useState(0);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const loadCashout = useCallback(async () => {
    const token = ++cashReq.current;
    try {
      setLoading(true);
      const [s, rows, total] = await Promise.all([
        accountingApi.getSummary(
          period?.since
            ? { periodStart: period.since }
            : period?.month
              ? { periodStart: period.month, periodEnd: monthEnd(period.month) }
              : undefined,
        ),
        accountingApi.getCashout({ limit: CASH_BOOK_LIMIT, period }),
        countOrNull(() => accountingApi.countCashout({ period })),
      ]);
      if (cashReq.current !== token) return;
      setSummary(s);
      setCashout(rows);
      setCashTotal(total);
      setCashFull(rows.length >= CASH_BOOK_LIMIT);
      setMoreFailed(false);
    } catch (err) {
      if (cashReq.current !== token) return;
      error("Failed to load accounting", "Please try again");
      logger.error("accounting page load failed", {}, err as Error);
    } finally {
      if (cashReq.current === token) setLoading(false);
    }
  }, [error, period]);

  const loadMoreCash = async () => {
    const sent = { token: cashReq.current, offset: cashout.length };
    setLoadingMore(true);
    setMoreFailed(false);
    try {
      const next = await accountingApi.getCashout({
        limit: CASH_BOOK_LIMIT,
        offset: sent.offset,
        period,
      });
      // a reload, another period or a removed row meanwhile: this page is for a list no longer shown
      if (!pageIsCurrent(sent, { token: cashReq.current, offset: cashHeld.current })) return;
      const held = new Set(cashout.map((r) => r.id));
      const merged = appendUnique(cashout, next);
      cashFocus.request(merged.filter((r) => !held.has(r.id)).map((r) => r.id));
      setCashout(merged);
      setCashFull(next.length >= CASH_BOOK_LIMIT);
      // an empty page ends the list, whatever the count said
      if (next.length === 0) setCashTotal(null);
    } catch (err) {
      if (!pageIsCurrent(sent, { token: cashReq.current, offset: cashHeld.current })) return;
      setMoreFailed(true);
      logger.error("accounting cash book load more failed", {}, err as Error);
    } finally {
      setLoadingMore(false);
    }
  };

  useEffect(() => {
    loadCashout();
  }, [loadCashout]);

  const handleConfirmed = useCallback(() => {
    void loadCashout();
    setDoneVersion((v) => v + 1);
  }, [loadCashout]);

  const handleExport = async () => {
    setExporting(true);
    try {
      const res = await accountingApi.exportSheet();
      success(
        "Exported to Google Sheets",
        `${res.rows_exported} row(s) written: the whole cash book, every date.`,
      );
    } catch (err) {
      // 503 = sheet not configured yet (Zero must create + share it). The api
      // client throws the backend `detail` as the Error's `.message` (see
      // lib/api/client.ts), so read .message — not .detail (always undefined).
      // 422 = more rows than one export carries (the backend writes nothing then).
      const tooMany = (err as { statusCode?: unknown } | null)?.statusCode === 422;
      const detail = tooMany
        ? EXPORT_TOO_MANY
        : accountingMessage(
            err,
            "Export failed. The Google Sheet may not be ready yet; ask Zero.",
          );
      error("Export failed", detail);
      logger.error("accounting export-sheet failed", {}, err as Error);
    } finally {
      setExporting(false);
    }
  };

  const handleImportFile = async (file: File | undefined) => {
    if (!file) return;
    setImporting(true);
    try {
      const res = await accountingApi.importCashout(file);
      const weeks = res.weeks.length ? ` (${res.weeks.join(", ")})` : "";
      const replaced = res.replaced ? `, replaced ${res.replaced} prior` : "";
      success("Worksheet imported", `${res.imported} row(s)${weeks}${replaced}`);
      loadCashout();
    } catch (err) {
      // 422 = undated / non-cashout PDF; importCashout surfaces the backend
      // `detail` as the Error's `.message`.
      const detail = accountingMessage(
        err,
        "Import failed. Is this a GABUNGAN cashout PDF? Check the file and try again.",
      );
      error("Import failed", detail);
      logger.error("accounting import-cashout failed", {}, err as Error);
    } finally {
      setImporting(false);
    }
  };

  return (
    <div className={view === "centre" ? "px-4 pb-2 pt-1.5" : "p-6"}>
      <div className="my-2 flex flex-wrap items-center justify-between gap-x-4">
        <label className="flex items-center gap-2 text-sm text-[var(--bz-text-2)]">
          Period
          <select
            className="rounded border border-[var(--bz-border)] bg-[var(--bz-card)] px-2 py-1 max-sm:min-h-11 max-sm:text-base"
            value={choice}
            onFocus={refreshMonths}
            onChange={(event) => onChoice(event.target.value as Choice)}
          >
            <option value="since-november">From November 2026</option>
            {months.map(({ value, label }) => (
              <option key={value} value={value}>{label}</option>
            ))}
            <option value="october">October 2026</option>
            <option value="archive">All dates (history)</option>
          </select>
        </label>
        <SplitsLink />
      </div>
      {view === "centre" ? (
        <>
        <PaidInvoiceReview key={doneVersion} />
        <PaymentProofs />
        <ReconciliationInbox
          onConfirmed={handleConfirmed}
          doneVersion={doneVersion}
          onOpenCashout={() => setView("cashout")}
          onOpenOutgoings={() => setView("outgoings")}
          onRecordCash={() => {
            setOutsideDate(null);
            setView("cash-receipt");
          }}
        />
        </>
      ) : view === "cash-receipt" ? (
        <div className="space-y-6">
          <BackToCentre onClick={() => setView("centre")} />
          <CashReceiptForm
            onDone={(movementDate) => {
              void loadCashout();
              setOutsideDate(
                choice === "archive" ||
                (period?.month
                  ? movementDate.slice(0, 7) === period.month.slice(0, 7)
                  : periodChoiceFor(movementDate) === choice)
                  ? null
                  : movementDate,
              );
              setView("cashout");
            }}
            onCancel={() => setView("centre")}
          />
        </div>
      ) : view === "outgoings" ? (
        <div className="space-y-6">
          <BackToCentre onClick={() => setView("centre")} />
          <OutgoingsView />
        </div>
      ) : (
        <div className="space-y-6">
          <BackToCentre
            onClick={() => {
              setOutsideDate(null);
              setView("centre");
            }}
          />
          {outsideDate && (
            <p
              data-testid="receipt-outside-period"
              className="flex flex-wrap items-center gap-3 text-sm text-[var(--state-warning)]"
            >
              {receiptOutsideLine(outsideDate)}
              <Button
                variant="outline"
                className="max-sm:min-h-11"
                onClick={() => {
                  setOutsideDate(null);
                  onChoice(periodChoiceFor(outsideDate));
                }}
              >
                {`Show ${PERIOD_CHOICE_LABEL[periodChoiceFor(outsideDate)]}`}
              </Button>
            </p>
          )}
          <div className="flex items-center justify-between max-sm:flex-wrap max-sm:gap-3">
            <div className="flex items-center gap-2">
              <Wallet className="h-6 w-6 text-[var(--bz-accent)]" />
              <h1 className="text-2xl font-semibold tracking-tight">
                Cash book
              </h1>
            </div>
            <Button
              className="max-sm:min-h-11"
              variant="outline"
              onClick={() => {
                setOutsideDate(null);
                setView("cash-receipt");
              }}
            >
              Record cash received
            </Button>
            <div className="flex items-center gap-2 max-sm:w-full max-sm:flex-wrap max-sm:gap-2">
              <input
                ref={fileInputRef}
                type="file"
                accept="application/pdf,.pdf"
                className="hidden"
                onChange={(e) => {
                  void handleImportFile(e.target.files?.[0]);
                  e.target.value = "";
                }}
              />
              <Button
                className="max-sm:min-h-11"
                variant="outline"
                onClick={() => fileInputRef.current?.click()}
                disabled={importing}
                title="Import Asya's weekly cashout worksheet PDF (GABUNGAN)"
              >
                {importing ? (
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                ) : (
                  <Upload className="mr-2 h-4 w-4" />
                )}
                Import Cashout PDF
              </Button>
              <Button
                className="max-sm:min-h-11"
                variant="outline"
                onClick={handleExport}
                disabled={exporting}
              >
                {exporting ? (
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                ) : (
                  <Sheet className="mr-2 h-4 w-4" />
                )}
                Export to Sheets (all dates)
              </Button>
            </div>
          </div>

          <SummaryCards summary={summary} />
          {(() => {
            // Worksheet rows are Asya's planning draft (excluded from the totals
            // above) — surface how much pending money is sitting in that bucket so
            // the gap between "what's booked" and "what's confirmed in the bank" is
            // visible at a glance.
            const ws = summary?.by_type?.find(
              (t) => t.type === "cashout_worksheet",
            );
            if (!ws || !ws.n) return null;
            return (
              <p className="-mt-3 text-xs text-[var(--state-warning)]">
                {ws.n} worksheet draft(s) (<Money value={ws.total_idr} />)
                imported from Asya&apos;s PDF — not yet matched to the bank, so
                not in the totals above.
              </p>
            );
          })()}

          {loading ? (
            <div className="flex items-center justify-center p-10 text-[var(--bz-text-2)]">
              <Loader2 className="mr-2 h-5 w-5 animate-spin" /> Loading the cash book…
            </div>
          ) : (
            <>
              <CashoutTable rows={cashout} focus={cashFocus} />
              {hasMore(cashout.length, cashTotal, cashFull) && (
                <div className="-mt-3">
                  <p
                    data-testid="cashout-cut"
                    className="text-sm text-[var(--bz-text-2)]"
                  >
                    {cashTotal !== null
                      ? `Showing ${cashout.length} of ${cashTotal} rows. The totals above count the older confirmed rows. Worksheet drafts are never in the totals. Export to Sheets has every row.`
                      : `Showing the newest ${cashout.length} rows. Older rows may not be listed here, but the totals above count the older confirmed rows. Worksheet drafts are never in the totals. Export to Sheets has every row.`}
                  </p>
                  {moreFailed && (
                    <p
                      role="alert"
                      className="text-sm text-[var(--state-danger)]"
                    >
                      Could not load more. Try again.
                    </p>
                  )}
                  <Button
                    className="mt-1"
                    ref={cashFocus.buttonRef}
                    size="sm"
                    variant="outline"
                    disabled={loadingMore}
                    onClick={() => void loadMoreCash()}
                  >
                    {loadingMore ? "Loading…" : LOAD_MORE}
                  </Button>
                </div>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
