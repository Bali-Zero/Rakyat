"use client";

/**
 * The agent's own tab: what the agent's channel invoiced and was paid, and the transfers set aside
 * for the agent, each with Undo. The set-aside rows are loaded here, for the page's period.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Loader2 } from "lucide-react";
import { Money } from "@balizero/core";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { logger } from "@/lib/logger";
import {
  accountingApi,
  type AgentChannelInvoice,
  type AgentChannelResponse,
  type BankTransaction,
} from "@/lib/api/workspace/accounting.api";
import {
  accountingMessage,
  TRANSFER_REOPENED,
  UNDO_FAILED,
} from "./accountingMessages";
import { useAccountingPeriod } from "./accountingPeriod";
import { ccShort } from "./ccFormat";
import { TRANSFER_LIST_LIMIT } from "./listLimits";
import { appendUnique, countOrNull, hasMore, LOAD_MORE, pageIsCurrent, useLoadMoreFocus } from "./pagedList";
import type { AgentChannelStatus } from "./useAgentChannel";

const WRAP = "min-w-0 [overflow-wrap:anywhere]";

const STATUS_CHIP: Record<string, { text: string; tone: string }> = {
  paid: { text: "Paid", tone: "text-[var(--state-success)]" },
  partial: { text: "Partly paid", tone: "text-[var(--state-warning)]" },
  unpaid: { text: "Unpaid", tone: "text-[var(--cc-tx-2)]" },
};

function Figure({
  testId,
  title,
  children,
  note,
}: {
  testId: string;
  title: string;
  children: React.ReactNode;
  note?: string;
}) {
  return (
    <div
      data-testid={testId}
      className="min-w-0 rounded-[12px] border border-[var(--cc-edge)] px-4 py-3"
    >
      <p className="text-xs font-semibold text-[var(--cc-tx-2)]">{title}</p>
      <p className="mt-1 font-serif text-lg font-semibold [overflow-wrap:anywhere]">
        {children}
      </p>
      {note && <p className="text-xs text-[var(--cc-tx-2)]">{note}</p>}
    </div>
  );
}

function InvoiceRow({ invoice }: { invoice: AgentChannelInvoice }) {
  const chip = STATUS_CHIP[invoice.status] ?? STATUS_CHIP.unpaid;
  return (
    <li data-testid={`agent-invoice-${invoice.invoice_id}`}>
      <Link
        href={`/process/${invoice.practice_id}`}
        className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 rounded-md border p-2 hover:bg-[var(--cc-sel)]"
      >
        <span className={`${WRAP} flex-1 basis-48`}>
          <span className="block text-sm font-medium">
            {invoice.invoice_number}
          </span>
          <span className="block text-xs text-[var(--cc-tx-2)]">
            {[invoice.client_name, ccShort(invoice.issued_on)]
              .filter((part) => part !== "")
              .join(" · ")}
          </span>
        </span>
        <span className="flex items-center gap-3 text-sm tabular-nums">
          <Money value={invoice.amount_idr} />
          <span
            data-testid={`agent-invoice-status-${invoice.invoice_id}`}
            className={`text-xs font-semibold ${chip.tone}`}
          >
            {chip.text}
          </span>
        </span>
      </Link>
    </li>
  );
}

export function AgentChannelView({
  label,
  data,
  status,
  onRetry,
  locked,
  exclusive,
  version,
  onChanged,
}: {
  label: string;
  data: AgentChannelResponse | null;
  status: AgentChannelStatus;
  onRetry: () => void;
  /** True while any write of the page is pending or a dialog is open. */
  locked: boolean;
  /** Shared runner: returns at once when a write is pending, else runs and clears the flag. */
  exclusive: (fn: () => Promise<unknown>) => Promise<unknown>;
  /** The page's one refresh signal: the set-aside list reloads whenever it changes (and with the period). */
  version: number;
  /** A transfer was put back: the page refreshes its counts and this tab's figures. */
  onChanged: () => void;
}) {
  const { error, success } = useToast();
  const period = useAccountingPeriod();
  const [rows, setRows] = useState<BankTransaction[]>([]);
  // The answer came back full: older set-aside transfers were not sent.
  const [rowsCut, setRowsCut] = useState(false);
  // How many set-aside transfers the period holds; null when the count could not be read.
  const [rowsTotal, setRowsTotal] = useState<number | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [moreFailed, setMoreFailed] = useState(false);
  const [rowsStatus, setRowsStatus] = useState<"loading" | "ok" | "failed">(
    "loading",
  );
  const [rowError, setRowError] = useState<{
    id: number;
    message: string;
  } | null>(null);
  const [rowsSeen, setRowsSeen] = useState(false);
  const loadReq = useRef(0);
  // How many rows the list holds now; and where focus goes once a Load more has added its page.
  const heldRef = useRef(0);
  const focus = useLoadMoreFocus();
  useEffect(() => {
    heldRef.current = rows.length;
  }, [rows]);

  const loadRows = useCallback(async () => {
    const token = ++loadReq.current;
    setRowsStatus("loading");
    try {
      const [res, total] = await Promise.all([
        accountingApi.getBankTransactions({
          reconciledStatus: "set_aside",
          period,
          limit: TRANSFER_LIST_LIMIT,
        }),
        countOrNull(() =>
          accountingApi.countBankTransactions({
            reconciledStatus: "set_aside",
            period,
          }),
        ),
      ]);
      if (loadReq.current !== token) return;
      setRows([...res].sort((a, b) => b.id - a.id));
      setRowsCut(res.length >= TRANSFER_LIST_LIMIT);
      setRowsTotal(total);
      setMoreFailed(false);
      setRowsStatus("ok");
      setRowsSeen(true);
    } catch (err) {
      if (loadReq.current !== token) return;
      setRowsStatus("failed");
      logger.error("accounting set-aside load failed", {}, err as Error);
    }
  }, [period]);

  useEffect(() => {
    void loadRows();
  }, [loadRows, version]);

  const loadMore = async () => {
    const sent = { token: loadReq.current, offset: rows.length };
    setLoadingMore(true);
    setMoreFailed(false);
    try {
      const next = await accountingApi.getBankTransactions({
        reconciledStatus: "set_aside",
        period,
        limit: TRANSFER_LIST_LIMIT,
        offset: sent.offset,
      });
      // a refresh, another period or a removed row meanwhile: this page is for a list no longer shown
      if (!pageIsCurrent(sent, { token: loadReq.current, offset: heldRef.current })) return;
      const held = new Set(rows.map((r) => r.id));
      const merged = appendUnique(rows, next).sort((a, b) => b.id - a.id);
      focus.request(merged.filter((r) => !held.has(r.id)).map((r) => r.id));
      setRows(merged);
      setRowsCut(next.length >= TRANSFER_LIST_LIMIT);
      // an empty page ends the list, whatever the count said
      if (next.length === 0) setRowsTotal(null);
    } catch (err) {
      if (!pageIsCurrent(sent, { token: loadReq.current, offset: heldRef.current })) return;
      setMoreFailed(true);
      logger.error("accounting set-aside load more failed", {}, err as Error);
    } finally {
      setLoadingMore(false);
    }
  };

  const putBack = (id: number) =>
    exclusive(async () => {
      setRowError(null);
      try {
        await accountingApi.reopenTransaction(id);
        success(TRANSFER_REOPENED);
        // the row leaves at once; onChanged bumps the page's version, which reloads the list once
        setRows((cur) => cur.filter((r) => r.id !== id));
        loadReq.current += 1;
        onChanged();
      } catch (err) {
        const detail = accountingMessage(err);
        setRowError({ id, message: detail });
        error(UNDO_FAILED, detail);
        logger.error(`accounting put back failed txn=${id}`, {}, err as Error);
      }
    });

  const retry = () => {
    void loadRows();
    onRetry();
  };

  // either load failing is shown, whatever data was kept from an earlier success
  const failed = status === "failed" || rowsStatus === "failed";
  const loading =
    !failed &&
    ((data === null && status === "loading") ||
      !rowsSeen);

  let body: React.ReactNode;
  if (failed) {
    body = (
      <div role="alert" className="mt-5 text-sm text-[var(--cc-tx-2)]">
        <p className={WRAP}>{`Could not load ${label}'s tab. Try again.`}</p>
        <Button className="mt-2" size="sm" variant="outline" onClick={retry}>
          Try again
        </Button>
      </div>
    );
  } else if (loading || data === null) {
    body = (
      <p className="mt-5 flex items-center text-sm text-[var(--cc-tx-2)]">
        <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading…
      </p>
    );
  } else {
    body = (
      <>
        <div className="mt-5 grid grid-cols-1 gap-3 sm:grid-cols-3">
          <Figure testId="agent-figure-invoiced" title="Invoiced">
            <Money value={data.totals.invoiced_idr} />
          </Figure>
          <Figure testId="agent-figure-paid" title="Paid">
            <Money value={data.totals.paid_idr} />
          </Figure>
          <Figure
            testId="agent-figure-set-aside"
            title="Set aside"
            note={`${data.totals.set_aside_count} transfer${data.totals.set_aside_count === 1 ? "" : "s"}`}
          >
            <Money value={data.totals.set_aside_idr} />
          </Figure>
        </div>

        <h3 className="mt-6 text-base font-semibold">Invoices</h3>
        {!data.configured ? (
          <p data-testid="agent-not-configured" className={`mt-2 text-sm text-[var(--cc-tx-2)] ${WRAP}`}>
            {`The team of ${label} is not set yet, so their clients' invoices cannot be shown.`}
          </p>
        ) : data.invoices.length === 0 ? (
          <p className="mt-2 text-sm text-[var(--cc-tx-2)]">
            No invoice in this period.
          </p>
        ) : (
          <>
            <ul className="mt-2 space-y-2">
              {data.invoices.map((invoice) => (
                <InvoiceRow key={invoice.invoice_id} invoice={invoice} />
              ))}
            </ul>
            {data.truncated === true && data.invoices_count !== undefined && (
              <p
                data-testid="agent-invoices-cut"
                className="mt-2 text-sm text-[var(--cc-tx-2)]"
              >
                {`Showing the newest ${data.invoices.length} of ${data.invoices_count} invoices. The figures above cover all of them.`}
              </p>
            )}
          </>
        )}

        <h3
          ref={focus.fallbackRef}
          tabIndex={-1}
          className="mt-6 text-base font-semibold"
        >
          Transfers set aside
        </h3>
        {rows.length === 0 ? (
          <p className="mt-2 text-sm text-[var(--cc-tx-2)]">
            No transfer set aside in this period.
          </p>
        ) : (
          <div className="mt-2 space-y-2">
            {rows.map((r) => (
              <div
                key={r.id}
                data-testid={`linked-row-${r.id}`}
                tabIndex={-1}
                ref={focus.rowRef(r.id)}
                className="rounded-md border p-2"
              >
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="min-w-0 flex-1 basis-48">
                    <p className={`text-sm font-medium ${WRAP}`}>
                      {r.description ?? "(no memo)"}
                    </p>
                    <p className="text-xs text-[var(--cc-tx-2)] tabular-nums">
                      {r.txn_date} · <Money value={r.amount_idr} />
                    </p>
                    {r.ignore_note && (
                      <p
                        data-testid="set-aside-reason"
                        className={`text-xs text-[var(--cc-tx-2)] ${WRAP}`}
                      >
                        Reason: {r.ignore_note}
                      </p>
                    )}
                  </div>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={locked}
                    onClick={() => putBack(r.id)}
                  >
                    Undo
                  </Button>
                </div>
                {rowError?.id === r.id && (
                  <p role="alert" className="mt-1 text-sm text-[var(--state-danger)]">
                    {rowError.message}
                  </p>
                )}
              </div>
            ))}
          </div>
        )}
        {hasMore(rows.length, rowsTotal, rowsCut) && (
          <div className="mt-2">
            <p
              data-testid="set-aside-cut"
              className="text-sm text-[var(--cc-tx-2)]"
            >
              {rowsTotal !== null
                ? `Showing ${rows.length} of ${rowsTotal} transfers set aside.`
                : `Showing the newest ${rows.length}. Older transfers set aside may not be listed here.`}
            </p>
            {moreFailed && (
              <p role="alert" className="text-sm text-[var(--state-danger)]">
                Could not load more. Try again.
              </p>
            )}
            <Button
              className="mt-1"
              ref={focus.buttonRef}
              size="sm"
              variant="outline"
              disabled={loadingMore || rowsStatus === "loading"}
              onClick={() => void loadMore()}
            >
              {loadingMore ? "Loading…" : LOAD_MORE}
            </Button>
          </div>
        )}
      </>
    );
  }

  return (
    <div
      data-testid="cc-agent"
      className="mt-5 min-w-0 rounded-[14px] border border-[var(--cc-edge)] bg-[var(--cc-card)] px-7 py-[26px] text-[var(--cc-tx)] max-md:px-4"
    >
      <h2 className={`text-xl font-semibold ${WRAP}`}>{label}</h2>
      <p className={`mt-1 text-sm text-[var(--cc-tx-2)] ${WRAP}`}>
        {`Clients of ${label}'s team and the transfers set aside for ${label}. Nothing here is in your daily work.`}
      </p>
      {body}
    </div>
  );
}
