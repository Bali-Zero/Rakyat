"use client";

/**
 * Collapsed list of transfers linked or ignored, each with a Reopen button. The set-aside
 * transfers live in the agent's tab. An ignored row can move there in one tap with the reason
 * "Client of <label>" (no form: Reopen is one tap too); the row then leaves and a line says so.
 */

import { useAccountingPeriod } from "./accountingPeriod";
import { useCallback, useEffect, useRef, useState } from "react";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { logger } from "@/lib/logger";
import { accountingMessage } from "./accountingMessages";
import { setAsideReason } from "./useSetAsideLabel";
import { Money } from "@balizero/core";
import {
  accountingApi,
  type BankTransaction,
} from "@/lib/api/workspace/accounting.api";

export function LinkedIgnoredSection({
  version,
  setAsideLabel = null,
  locked,
  exclusive,
  onReopened,
  onMovedToAside,
}: {
  /** True while any write of the tab is pending or the confirm dialog is open. */
  locked: boolean;
  /** Shared runner: returns at once when a write is pending, else runs and clears the flag. */
  exclusive: (fn: () => Promise<unknown>) => Promise<unknown>;
  /** Bumped by the inbox after a write: the open list reloads. */
  version: number;
  /** The label of the set-aside place; null hides every "Set aside" button. */
  setAsideLabel?: string | null;
  onReopened: () => void;
  /** An ignored row moved to the agent's tab: its count refreshes. */
  onMovedToAside?: () => void;
}) {
  const { error, success } = useToast();
  // null: the person has not touched it yet, so it opens by itself when it holds ignored rows.
  const [userOpen, setUserOpen] = useState<boolean | null>(null);
  const period = useAccountingPeriod();
  const [rows, setRows] = useState<BankTransaction[]>([]);
  // Status of the LATEST STARTED refresh; with no rows it picks loading / empty / failure.
  const [loadStatus, setLoadStatus] = useState<"loading" | "ok" | "failed">(
    "loading",
  );
  const [rowError, setRowError] = useState<{
    id: number;
    message: string;
  } | null>(null);

  // Token of the latest refresh: an older one answering late never replaces the list.
  const loadReq = useRef(0);

  const [movedTo, setMovedTo] = useState<string | null>(null);

  const load = useCallback(async () => {
    const token = ++loadReq.current;
    setLoadStatus("loading");
    try {
      const [linked, ignored] = await Promise.all([
        accountingApi.getBankTransactions({
          reconciledStatus: "manual",
          period,
        }),
        accountingApi.getBankTransactions({
          reconciledStatus: "ignored",
          period,
        }),
      ]);
      if (loadReq.current !== token) return;
      setRows([...linked, ...ignored].sort((a, b) => b.id - a.id));
      setLoadStatus("ok");
    } catch (err) {
      if (loadReq.current !== token) return;
      setLoadStatus("failed");
      error("Failed to load linked and ignored transfers", "Please try again");
      logger.error("accounting linked/ignored load failed", {}, err as Error);
    }
  }, [error, period]);

  useEffect(() => {
    void load();
  }, [version, load]);

  const open =
    userOpen ?? rows.some((row) => row.reconciled_status === "ignored");

  const reopen = (id: number) =>
    exclusive(async () => {
      setRowError(null);
      setMovedTo(null);
      try {
        await accountingApi.reopenTransaction(id);
        success("Transfer reopened");
        // the reopened row leaves at once; the refresh then replaces the list
        setRows((cur) => cur.filter((r) => r.id !== id));
        // invalidate every refresh in flight and start the new one right here
        loadReq.current += 1;
        void load();
        onReopened();
      } catch (err) {
        const detail = accountingMessage(err);
        setRowError({ id, message: detail });
        error("Reopen failed", detail);
        logger.error(`accounting reopen failed txn=${id}`, {}, err as Error);
      }
    });

  const moveToSetAside = (id: number) =>
    exclusive(async () => {
      if (setAsideLabel === null) return;
      setRowError(null);
      try {
        await accountingApi.setAsideTransaction(
          id,
          setAsideReason(setAsideLabel),
        );
        success(`Set aside for ${setAsideLabel}`);
        // the row leaves at once, even if the refresh below fails
        setRows((prev) => prev.filter((r) => r.id !== id));
        setMovedTo(setAsideLabel);
        // invalidate every refresh in flight and start the new one right here
        loadReq.current += 1;
        void load();
        onMovedToAside?.();
        onReopened();
      } catch (err) {
        const detail = accountingMessage(err);
        setRowError({ id, message: detail });
        error("Set aside failed", detail);
        logger.error(`accounting set aside failed txn=${id}`, {}, err as Error);
      }
    });

  const card = (r: BankTransaction) => {
    const status = r.reconciled_status === "ignored" ? "Ignored" : "Linked";
    return (
      <div
        key={r.id}
        data-testid={`linked-row-${r.id}`}
        className="rounded-md border p-2"
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0 flex-1 basis-48">
            <p className="truncate text-sm font-medium">
              {r.description ?? "(no memo)"}
            </p>
            <p className="text-xs text-[var(--bz-text-2)] tabular-nums">
              {r.txn_date} · {status} · <Money value={r.amount_idr} />
            </p>
            {r.reconciled_status === "ignored" && r.ignore_note && (
                <p
                  data-testid="ignore-reason"
                  className="break-words text-xs text-[var(--bz-text-2)]"
                >
                  Reason: {r.ignore_note}
                </p>
              )}
          </div>
          <div className="flex flex-wrap gap-2">
            {r.reconciled_status === "ignored" && setAsideLabel !== null && (
              <Button
                size="sm"
                variant="outline"
                disabled={locked}
                onClick={() => moveToSetAside(r.id)}
                className="h-auto min-h-9 max-w-full min-w-0 whitespace-normal py-1 text-left [overflow-wrap:anywhere]"
              >
                Set aside for {setAsideLabel}
              </Button>
            )}
            <Button
              size="sm"
              variant="outline"
              disabled={locked}
              onClick={() => reopen(r.id)}
            >
              Reopen
            </Button>
          </div>
        </div>
        {rowError?.id === r.id && (
          <p role="alert" className="mt-1 text-sm text-[var(--state-danger)]">
            {rowError.message}
          </p>
        )}
      </div>
    );
  };

  return (
    <section className="rounded-lg border">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setUserOpen(!open)}
        className="w-full p-3 text-left text-sm font-medium hover:bg-[var(--bz-card-hover)]/30"
      >
        Linked and ignored
      </button>
      {movedTo !== null && (
        <p
          role="status"
          data-testid="moved-to-agent"
          className="border-t px-3 py-2 text-sm text-[var(--bz-text-2)] [overflow-wrap:anywhere]"
        >
          {`Moved to the ${movedTo} tab.`}
        </p>
      )}
      {open && (
        <div className="space-y-2 border-t p-3">
          {rows.length === 0 && loadStatus === "loading" ? (
            <div className="flex items-center justify-center py-3 text-[var(--bz-text-2)]">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading…
            </div>
          ) : rows.length === 0 && loadStatus === "failed" ? (
            <div className="text-center text-sm text-[var(--bz-text-2)]">
              <p>Could not load this list.</p>
              <Button
                className="mt-2"
                size="sm"
                variant="outline"
                onClick={() => void load()}
              >
                Try again
              </Button>
            </div>
          ) : rows.length === 0 ? (
            <p className="text-center text-sm text-[var(--bz-text-2)]">
              Nothing linked or ignored yet.
            </p>
          ) : (
            rows.map(card)
          )}
        </div>
      )}
    </section>
  );
}
