"use client";

/**
 * Collapsed list of transfers linked or ignored, each with an Undo button. The set-aside
 * transfers live in the agent's tab. An ignored row can move there with the reason
 * "Client of <label>": a first tap asks, in one line, what the move does; the second moves it
 * (no form). The row then leaves and a line says so.
 *
 * The list is newest first by the bank's date, and one box finds a row by a word of the bank
 * line or of the reason, by its amount or by its date, each in the ways she may write it.
 */

import { useAccountingPeriod } from "./accountingPeriod";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { ChevronDown, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { logger } from "@/lib/logger";
import {
  accountingMessage,
  TRANSFER_REOPENED,
  UNDO_FAILED,
} from "./accountingMessages";
import { setAsideReason } from "./useSetAsideLabel";
import { TRANSFER_LIST_LIMIT } from "./listLimits";
import {
  appendUnique,
  countOrNull,
  hasMore,
  LOAD_MORE,
  pageIsCurrent,
  useLoadMoreFocus,
} from "./pagedList";
import { ccDayDate, ccFull } from "./ccFormat";
import { Money } from "@balizero/core";
import {
  accountingApi,
  type BankTransaction,
} from "@/lib/api/workspace/accounting.api";

const STATUS_WORD = (r: BankTransaction) =>
  r.reconciled_status === "ignored" ? "Ignored" : "Linked";

/** Newest first by the bank's date; two rows of one day keep the later entry first. */
const newestFirst = (a: BankTransaction, b: BankTransaction) =>
  (b.txn_date ?? "").localeCompare(a.txn_date ?? "") || b.id - a.id;

const dots = (digits: string) => digits.replace(/\B(?=(\d{3})+(?!\d))/g, ".");

const amountDigits = (r: BankTransaction) =>
  String(Math.round(Math.abs(Number(r.amount_idr))));

/** The month in full, as she may type it in English or in Indonesian. */
const MONTH_NAMES = [
  "january januari",
  "february februari",
  "march maret",
  "april",
  "may mei",
  "june juni",
  "july juli",
  "august agustus",
  "september",
  "october oktober",
  "november",
  "december desember",
];

/** The bank's date in the other ways she may type it: the month in full, day/month/year with a slash, a dash or a dot. */
function dateWords(value: string | null | undefined): string {
  const found = /^(\d{4})-(\d{2})-(\d{2})/.exec(value ?? "");
  if (!found) return "";
  const [, year, month, day] = found;
  return [
    MONTH_NAMES[Number(month) - 1] ?? "",
    `${day}/${month}/${year}`,
    `${Number(day)}/${Number(month)}/${year}`,
    `${day}-${month}-${year}`,
    `${day}.${month}.${year}`,
    `${Number(day)}.${Number(month)}.${year}`,
  ].join(" ");
}

/**
 * Everything she can type to find a row, in lower case: the bank line, the reason, the status
 * word, the date as the row shows it, as the bank writes it and as people write it, the amount
 * bare, with dots and with commas.
 */
function searchText(r: BankTransaction): string {
  const amount = amountDigits(r);
  return [
    r.description,
    r.ignore_note,
    STATUS_WORD(r),
    ccFull(r.txn_date),
    r.txn_date,
    dateWords(r.txn_date),
    amount,
    dots(amount),
    dots(amount).replace(/\./g, ","),
  ]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();
}

/** "Rp", "Rp." or "IDR" in front of an amount, or alone: never the start of another word. */
const CURRENCY = /^(rp[.,]?|idr)(?=\d|$)/;
/** ",-" after an amount is the Indonesian way to write "no cents". */
const NO_CENTS = /[.,]-{1,2}$/;
/** A dot, a comma, a semicolon or a colon that closes a word is not part of it. */
const CLOSING = /[.,;:]+$/;
const MONEY = /^\d[\d.,]*$/;

/**
 * A typed amount with separators, as the digits a row's amount can be. One or two digits after
 * the last separator are cents (one while she is still typing them). The list keeps whole
 * rupiah, because the bank import rounds: the row is then the whole part, or one more when the
 * cents are not zero.
 */
function amountReadings(word: string): string[] {
  const cents = /^(.*\d)[.,](\d{1,2})$/.exec(word);
  if (!cents) return [word.replace(/[.,]/g, "")];
  const whole = cents[1].replace(/[.,]/g, "");
  return Number(cents[2]) === 0 ? [whole] : [whole, String(Number(whole) + 1)];
}

/**
 * Every word typed must be in the row. An amount written with separators or cents, as a bank
 * file or another country writes it, is read as its digits and looked for in the row's amount
 * only: the amount is exactly those digits, or holds them when they are three or more.
 */
function matches(r: BankTransaction, typed: string): boolean {
  const words = typed
    .toLowerCase()
    .split(/\s+/)
    .map((w) => w.replace(NO_CENTS, "").replace(CLOSING, "").replace(CURRENCY, ""))
    .filter(Boolean);
  if (words.length === 0) return true;
  const text = searchText(r);
  const amount = amountDigits(r);
  return words.every((w) => {
    if (text.includes(w)) return true;
    if (!MONEY.test(w)) return false;
    return amountReadings(w).some(
      (digits) => amount === digits || (digits.length >= 3 && amount.includes(digits)),
    );
  });
}

export function LinkedIgnoredSection({
  version,
  setAsideLabel = null,
  locked,
  exclusive,
  onReopened,
}: {
  /** True while any write of the tab is pending or the confirm dialog is open. */
  locked: boolean;
  /** Shared runner: returns at once when a write is pending, else runs and clears the flag. */
  exclusive: (fn: () => Promise<unknown>) => Promise<unknown>;
  /** Bumped by the inbox after a write: the open list reloads. */
  version: number;
  /** The label of the set-aside place; null hides every "Set aside" button. */
  setAsideLabel?: string | null;
  /**
   * After any write here (Undo, move to the agent's tab): the page refreshes through its one
   * helper. `linkUndone` is true when the write was the Undo of a linked row: its invoice has
   * room again, so the invoices the page read for the open transfer are no longer true.
   */
  onReopened: (linkUndone: boolean) => void;
}) {
  const { error, success } = useToast();
  // Closed until the person taps it, and only a tap changes it: when it opened by itself as the
  // rows arrived, a tap aimed at the closed header landed on an open one and closed it.
  const [open, setOpen] = useState(false);
  const period = useAccountingPeriod();
  const [rows, setRows] = useState<BankTransaction[]>([]);
  // Which of the two answers came back full: older rows of that kind were not sent.
  const [cut, setCut] = useState({ linked: false, ignored: false });
  // How many of each the period holds; null when that count could not be read.
  const [totals, setTotals] = useState<{
    linked: number | null;
    ignored: number | null;
  }>({ linked: null, ignored: null });
  const [loadingMore, setLoadingMore] = useState(false);
  const [moreFailed, setMoreFailed] = useState(false);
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
  // How many rows the list holds now; and where focus goes once a Load more has added its page.
  const heldRef = useRef(0);
  const focus = useLoadMoreFocus();
  useEffect(() => {
    heldRef.current = rows.length;
  }, [rows]);

  const [movedTo, setMovedTo] = useState<string | null>(null);

  const load = useCallback(async () => {
    const token = ++loadReq.current;
    setLoadStatus("loading");
    try {
      const count = (reconciledStatus: "manual" | "ignored") =>
        countOrNull(() =>
          accountingApi.countBankTransactions({ reconciledStatus, period }),
        );
      const [linked, ignored, linkedTotal, ignoredTotal] = await Promise.all([
        accountingApi.getBankTransactions({
          reconciledStatus: "manual",
          period,
          limit: TRANSFER_LIST_LIMIT,
        }),
        accountingApi.getBankTransactions({
          reconciledStatus: "ignored",
          period,
          limit: TRANSFER_LIST_LIMIT,
        }),
        count("manual"),
        count("ignored"),
      ]);
      if (loadReq.current !== token) return;
      setRows([...linked, ...ignored].sort(newestFirst));
      setTotals({ linked: linkedTotal, ignored: ignoredTotal });
      setMoreFailed(false);
      setCut({
        linked: linked.length >= TRANSFER_LIST_LIMIT,
        ignored: ignored.length >= TRANSFER_LIST_LIMIT,
      });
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

  // The next page of each kind that still has older rows, from the rows already held.
  const loadMore = async () => {
    const sent = { token: loadReq.current, offset: rows.length };
    setLoadingMore(true);
    setMoreFailed(false);
    const loaded = (status: "manual" | "ignored") =>
      rows.filter(
        (r) => (r.reconciled_status === "ignored") === (status === "ignored"),
      ).length;
    const page = (status: "manual" | "ignored", wanted: boolean) =>
      wanted
        ? accountingApi.getBankTransactions({
            reconciledStatus: status,
            period,
            limit: TRANSFER_LIST_LIMIT,
            offset: loaded(status),
          })
        : Promise.resolve(null);
    try {
      const [linked, ignored] = await Promise.all([
        page("manual", hasMore(loaded("manual"), totals.linked, cut.linked)),
        page(
          "ignored",
          hasMore(loaded("ignored"), totals.ignored, cut.ignored),
        ),
      ]);
      // a refresh, another period or a removed row meanwhile: these pages are for a list no longer shown
      if (!pageIsCurrent(sent, { token: loadReq.current, offset: heldRef.current })) return;
      const held = new Set(rows.map((r) => r.id));
      const merged = appendUnique(rows, [
        ...(linked ?? []),
        ...(ignored ?? []),
      ]).sort(newestFirst);
      // focus is placed after the commit, against the search as it is then
      focus.request(merged.filter((r) => !held.has(r.id)).map((r) => r.id));
      setRows(merged);
      // an empty page ends that kind, whatever the count said
      setCut((c) => ({
        linked: linked ? linked.length >= TRANSFER_LIST_LIMIT : c.linked,
        ignored: ignored ? ignored.length >= TRANSFER_LIST_LIMIT : c.ignored,
      }));
      setTotals((t) => ({
        linked: linked && linked.length === 0 ? null : t.linked,
        ignored: ignored && ignored.length === 0 ? null : t.ignored,
      }));
    } catch (err) {
      if (!pageIsCurrent(sent, { token: loadReq.current, offset: heldRef.current })) return;
      setMoreFailed(true);
      logger.error(
        "accounting linked/ignored load more failed",
        {},
        err as Error,
      );
    } finally {
      setLoadingMore(false);
    }
  };

  // The header says how many rows are ignored, open or closed: an ignored transfer is never
  // out of sight. The number is not part of the button's name; it is its description.
  const ignoredCount = rows.filter(
    (row) => row.reconciled_status === "ignored",
  ).length;
  const linkedCount = rows.length - ignoredCount;
  const moreLinked = hasMore(linkedCount, totals.linked, cut.linked);
  const moreIgnored = hasMore(ignoredCount, totals.ignored, cut.ignored);
  const cutKinds = [moreLinked && "linked", moreIgnored && "ignored"].filter(Boolean);
  const partOf = (n: number, total: number | null) =>
    total === null ? `${n}` : `${n} of ${total}`;
  const titleId = useId();
  const linkedId = useId();
  const ignoredId = useId();
  const describedBy =
    [linkedCount > 0 ? linkedId : null, ignoredCount > 0 ? ignoredId : null]
      .filter(Boolean)
      .join(" ") || undefined;

  // The ignored row whose move to the agent's tab is being asked about.
  const [asking, setAsking] = useState<number | null>(null);

  // What she typed to find a row. It hides rows, it never changes the counts on the header.
  const [find, setFind] = useState("");
  const shown = rows.filter((r) => matches(r, find));
  // The year is said only when the list holds more than one.
  const years = new Set(rows.map((r) => (r.txn_date ?? "").slice(0, 4)));
  const day = (value: string) =>
    years.size > 1 ? ccFull(value) : ccDayDate(value);

  const reopen = (id: number, linked: boolean) =>
    exclusive(async () => {
      setRowError(null);
      // a question left open on this row does not come back with it
      setAsking((cur) => (cur === id ? null : cur));
      setMovedTo(null);
      try {
        await accountingApi.reopenTransaction(id);
        success(TRANSFER_REOPENED);
        // the reopened row leaves at once; the refresh then replaces the list
        setRows((cur) => cur.filter((r) => r.id !== id));
        // invalidate every refresh in flight and start the new one right here
        loadReq.current += 1;
        void load();
        onReopened(linked);
      } catch (err) {
        const detail = accountingMessage(err);
        setRowError({ id, message: detail });
        error(UNDO_FAILED, detail);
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
        // only an ignored row can be set aside, and it held no invoice
        onReopened(false);
      } catch (err) {
        const detail = accountingMessage(err);
        setRowError({ id, message: detail });
        error("Set aside failed", detail);
        logger.error(`accounting set aside failed txn=${id}`, {}, err as Error);
      }
    });

  const card = (r: BankTransaction) => {
    const status = STATUS_WORD(r);
    return (
      <div
        key={r.id}
        data-testid={`linked-row-${r.id}`}
        tabIndex={-1}
        ref={focus.rowRef(r.id)}
        className="rounded-md border p-2"
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0 flex-1 basis-48">
            <p className="truncate text-sm font-medium">
              {r.description ?? "(no memo)"}
            </p>
            <p className="text-xs text-[var(--bz-text-2)] tabular-nums">
              {day(r.txn_date)} · {status} · <Money value={r.amount_idr} />
            </p>
            {r.reconciled_status === "ignored" && r.ignore_note && (
                <p
                  data-testid="ignore-reason"
                  className="break-words text-xs text-[var(--bz-text-2)]"
                >
                  Reason: {r.ignore_note}
                </p>
              )}
            {r.reconciled_status === "ignored" &&
              setAsideLabel !== null &&
              (asking === r.id ? (
                <div
                  role="group"
                  aria-label={`Set this transfer aside for ${setAsideLabel}`}
                  className="mt-1 space-y-2 rounded-md border p-2 text-xs [overflow-wrap:anywhere]"
                >
                  <p>{`It moves to the ${setAsideLabel} tab. No money moves. Undo there puts it back in your to-do list, not in Ignored.`}</p>
                  <div className="flex flex-wrap gap-3">
                    <button
                      type="button"
                      data-testid={`set-aside-confirm-${r.id}`}
                      disabled={locked}
                      onClick={() => {
                        setAsking(null);
                        moveToSetAside(r.id);
                      }}
                      className="rounded-md border px-3 py-2 font-semibold disabled:opacity-50"
                    >
                      Set aside
                    </button>
                    <button
                      type="button"
                      onClick={() => setAsking(null)}
                      className="px-3 py-2 underline underline-offset-4"
                    >
                      Keep it
                    </button>
                  </div>
                </div>
              ) : (
                <button
                  type="button"
                  disabled={locked}
                  onClick={() => setAsking(r.id)}
                  className="block max-w-full py-2 text-left text-xs text-[var(--bz-text-2)] underline underline-offset-4 disabled:opacity-50 [overflow-wrap:anywhere]"
                >
                  Set aside for {setAsideLabel}
                </button>
              ))}
          </div>
          <div className="ml-auto flex flex-wrap gap-2">
            <Button
              size="sm"
              variant="outline"
              disabled={locked}
              onClick={() => reopen(r.id, r.reconciled_status !== "ignored")}
            >
              Undo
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
        aria-labelledby={titleId}
        aria-describedby={describedBy}
        onClick={() => setOpen((cur) => !cur)}
        className="flex w-full items-center justify-between gap-3 p-3 text-left text-sm font-medium hover:bg-[var(--bz-card-hover)]/30"
      >
        {/* the counts may drop under the title on a narrow panel; the chevron stays at the right */}
        <span className="flex min-w-0 flex-1 flex-wrap items-baseline gap-x-3">
          <span id={titleId}>Linked and ignored</span>
          {(linkedCount > 0 || ignoredCount > 0) && (
            <span className="font-normal tabular-nums text-[var(--bz-text-2)]">
              {linkedCount > 0 && (
                <span className="inline-block" id={linkedId} data-testid="linked-count">
                  {`${moreLinked && totals.linked === null ? "newest " : ""}${moreLinked ? partOf(linkedCount, totals.linked) : linkedCount} linked`}
                </span>
              )}
              {linkedCount > 0 && ignoredCount > 0 && ", "}
              {ignoredCount > 0 && (
                <span className="inline-block" id={ignoredId} data-testid="ignored-count">
                  {`${moreIgnored && totals.ignored === null ? "newest " : ""}${moreIgnored ? partOf(ignoredCount, totals.ignored) : ignoredCount} ignored`}
                </span>
              )}
            </span>
          )}
        </span>
        <ChevronDown
          aria-hidden="true"
          data-testid="linked-ignored-chevron"
          className={`h-4 w-4 shrink-0 text-[var(--bz-text-2)] transition-transform${open ? " rotate-180" : ""}`}
        />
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
            <>
              <label className="block text-sm">
                <span className="font-medium">Find a transfer</span>
                <input
                  type="search"
                  data-testid="linked-find"
                  ref={focus.fallbackRef}
                  // Not the "border" class: inside .cc-done that class is given the page's
                  // hairline colour, which is no boundary for a field.
                  className="mt-1 block h-10 w-full rounded-[10px] border-[1px] border-[var(--cc-line-control)] bg-[var(--cc-card)] px-3"
                  placeholder="A word, an amount or a date"
                  value={find}
                  maxLength={80}
                  onChange={(e) => setFind(e.target.value)}
                />
              </label>
              {find.trim() !== "" && (
                <p
                  role="status"
                  data-testid="linked-find-count"
                  className="text-sm text-[var(--bz-text-2)]"
                >
                  {shown.length === 0
                    ? "Nothing here matches. Try one word, or the amount."
                    : `${shown.length} of ${rows.length} shown`}
                </p>
              )}
              {shown.map(card)}
              {cutKinds.length > 0 && (
                <div>
                  <p
                    data-testid="linked-cut"
                    className="text-sm text-[var(--bz-text-2)]"
                  >
                    {totals.linked !== null && totals.ignored !== null
                      ? `Showing ${cutKinds
                          .map((kind) =>
                            kind === "linked"
                              ? `${linkedCount} of ${totals.linked} linked`
                              : `${ignoredCount} of ${totals.ignored} ignored`,
                          )
                          .join(
                            " and ",
                          )} transfers. The search does not reach the others until they are loaded.`
                      : `Showing the newest ${cutKinds
                          .map(
                            (kind) =>
                              `${kind === "linked" ? linkedCount : ignoredCount} ${kind}`,
                          )
                          .join(
                            " and the newest ",
                          )} transfers. Older ones may not be listed here, and the search does not reach them.`}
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
                    ref={focus.buttonRef}
                    size="sm"
                    variant="outline"
                    disabled={loadingMore || loadStatus === "loading"}
                    onClick={() => void loadMore()}
                  >
                    {loadingMore ? "Loading…" : LOAD_MORE}
                  </Button>
                </div>
              )}
            </>
          )}
        </div>
      )}
    </section>
  );
}
