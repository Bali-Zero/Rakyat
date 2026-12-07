"use client";

/**
 * What was confirmed, linked or ignored on a WITA day: today, or an earlier day picked with the
 * day control. Every entry of any day can be undone (owner decision 2026-12-01): a confirmation
 * or a cash receipt through its log row, a link, an ignore or a set-aside by putting the
 * transfer back in the inbox. Two steps, the second says what goes back and what does not. The
 * service decides what may be undone; its refusals are shown in plain words.
 */

import { useAccountingPeriod } from "./accountingPeriod";
import { useCallback, useEffect, useRef, useState } from "react";
import { Loader2 } from "lucide-react";
import { logger } from "@/lib/logger";
import { Money } from "@balizero/core";
import {
  accountingApi,
  type DoneTodayCash,
  type DoneTodayItem,
  type DoneTodayResponse,
} from "@/lib/api/workspace/accounting.api";
import { NO_INVOICE_NUMBER } from "./CandidateIdentity";

/** "unsupported": the server answered another day than the one asked (an older backend). */
export type DoneTodayStatus = "loading" | "ok" | "failed" | "unsupported";

/** What the screen says when the answer is not the day asked for. */
export const DAY_UNSUPPORTED =
  "This day can't be shown yet. Reload the page in a minute.";

const isDoneToday = (body: unknown): body is DoneTodayResponse => {
  const b = body as Partial<DoneTodayResponse> | null | undefined;
  return Array.isArray(b?.items) && typeof b?.counts?.total === "number";
};

const isUnavailable = (err: unknown): boolean =>
  typeof err === "object" &&
  err !== null &&
  (err as { statusCode?: unknown }).statusCode === 404;

const DAY_PATTERN = /^(\d{4})-(\d{2})-(\d{2})$/;
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

/** Today's WITA calendar date, YYYY-MM-DD, for when the page has not heard from the server yet. */
export const witaToday = (): string =>
  new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Makassar" }).format(
    new Date(),
  );

/** The day before (-1) or after (+1) a YYYY-MM-DD day. */
export function shiftDay(day: string, by: number): string {
  const m = DAY_PATTERN.exec(day);
  if (!m) return day;
  const d = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]) + by));
  return d.toISOString().slice(0, 10);
}

/** "Wed 3 Dec": the day named in words. */
export function dayInWords(day: string): string {
  const m = DAY_PATTERN.exec(day);
  if (!m) return day;
  const d = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
  return `${WEEKDAYS[d.getUTCDay()]} ${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`;
}

/** A row's date in words, with its year when that is not the year of the day shown ("All dates"). */
export function rowDayInWords(day: string, shownDay: string): string {
  const words = dayInWords(day);
  const year = DAY_PATTERN.exec(day)?.[1];
  return year && year !== DAY_PATTERN.exec(shownDay)?.[1]
    ? `${words} ${year}`
    : words;
}

/**
 * Owns the load, the data, the status, "older backend" and the retry. `day` (YYYY-MM-DD, a WITA
 * day) asks for an earlier day; `enabled: false` loads nothing. Changing the day drops what was
 * shown, so the rows of one day never sit under the name of another.
 */
export function useDoneToday(
  version: number,
  opts: { day?: string; enabled?: boolean } = {},
) {
  const { day, enabled = true } = opts;
  const period = useAccountingPeriod();
  const [data, setData] = useState<DoneTodayResponse | null>(null);
  const [status, setStatus] = useState<DoneTodayStatus>("loading");
  const [unavailable, setUnavailable] = useState(false);
  // Token of the latest load: an older one answering late changes nothing.
  const loadReq = useRef(0);
  const unavailableRef = useRef(false);
  const loadedDay = useRef(day);

  const load = useCallback(async () => {
    const token = ++loadReq.current;
    if (loadedDay.current !== day) {
      loadedDay.current = day;
      setData(null);
    }
    setStatus("loading");
    try {
      const res = day
        ? await accountingApi.getDoneToday(period, day)
        : await accountingApi.getDoneToday(period);
      if (!isDoneToday(res)) throw new Error("done-today body malformed");
      if (loadReq.current !== token) return;
      if (day && res.day !== day) {
        // An older backend ignores ?day= and answers today: never show that under this day.
        setData(null);
        setStatus("unsupported");
        return;
      }
      setData(res);
      setStatus("ok");
    } catch (err) {
      logger.error("accounting done-today load failed", {}, err as Error);
      if (loadReq.current !== token) return;
      if (isUnavailable(err)) {
        unavailableRef.current = true;
        setUnavailable(true);
      } else {
        setStatus("failed");
      }
    }
  }, [period, day]);

  useEffect(() => {
    if (enabled && !unavailableRef.current) void load();
  }, [version, load, enabled]);

  // Switched off (the day control is back on today): forget the day, so coming back to it reads
  // afresh and shows neither its old rows nor a hidden failure.
  useEffect(() => {
    if (enabled) return;
    loadReq.current += 1;
    loadedDay.current = undefined;
    setData(null);
    setStatus("loading");
  }, [enabled]);

  return { data, status, unavailable, retry: load };
}

const LABELS = new Map<string, { text: string; tone: string }>([
  ["cash_received", { text: "Cash received", tone: "text-[var(--state-success)]" }],
  ["confirmed", { text: "Confirmed", tone: "text-[var(--state-success)]" }],
  ["linked", { text: "Linked", tone: "text-[var(--state-info)]" }],
  ["ignored", { text: "Ignored", tone: "text-[var(--bz-text-2)]" }],
  ["set_aside", { text: "Set aside", tone: "text-[var(--bz-text-2)]" }],
]);
const FALLBACK_LABEL = { text: "Done", tone: "text-[var(--bz-text-2)]" };

const timeOf = (doneAt: unknown): string | null => {
  const m = /^\d{4}-\d{2}-\d{2}T(\d{2}:\d{2})/.exec(String(doneAt));
  return m ? m[1] : null;
};

const filled = (v: unknown): v is string =>
  typeof v === "string" && v.trim() !== "";

/** What the page sends to undo one entry: the confirmation's own log id when it has one. */
export interface DoneUndoRef {
  /** Names the entry on screen: `txn-<id>` for a transfer, `cash-<log id>` for a cash receipt. */
  key: string;
  logId?: number;
  txnId?: number;
  /** A linked, ignored or set-aside transfer: the page reopens it instead of undoing a confirmation. */
  reopen?: boolean;
  /** The reopened entry was a link: only a link held money on an invoice. */
  linked?: boolean;
}

/** The entries that go back to the inbox by a reopen. */
const REOPENED = new Set(["linked", "ignored", "set_aside"]);

/** Undo for one entry of the day; absent when the page gives no way to undo. */
export interface DoneTodayUndo {
  onUndo: (ref: DoneUndoRef) => void;
  locked: boolean;
  error: { key: string; message: string } | null;
}

/** The day control: `day` null is today; `today` is the server's WITA date. */
export interface DoneDayNav {
  day: string | null;
  today: string;
  onChange: (day: string | null) => void;
  /** A write is running: the day does not change under it. */
  locked?: boolean;
}

const NAV_BUTTON =
  "rounded-md border border-[var(--bz-border)] px-2 py-1 text-xs font-semibold hover:bg-[var(--bz-card-hover)]/30 disabled:opacity-50 disabled:hover:bg-transparent";

function DayControl({ nav }: { nav: DoneDayNav }) {
  const shown = nav.day ?? nav.today;
  return (
    <div
      data-testid="done-day-nav"
      className="flex items-center justify-between gap-2"
    >
      <button
        type="button"
        data-testid="done-day-previous"
        disabled={nav.locked}
        className={NAV_BUTTON}
        onClick={() => nav.onChange(shiftDay(shown, -1))}
      >
        ‹ Previous day
      </button>
      <p
        data-testid="done-day-name"
        className="text-center text-sm font-medium text-[var(--bz-text-1)]"
      >
        {nav.day === null ? "Today · " : ""}
        {dayInWords(shown)}
      </p>
      <button
        type="button"
        data-testid="done-day-next"
        disabled={nav.day === null || nav.locked}
        className={NAV_BUTTON}
        onClick={() => {
          const next = shiftDay(shown, 1);
          nav.onChange(next >= nav.today ? null : next);
        }}
      >
        Next day ›
      </button>
    </div>
  );
}

type Entry =
  | { kind: "transfer"; item: DoneTodayItem }
  | { kind: "cash"; item: DoneTodayCash };

const refOf = (entry: Entry): DoneUndoRef =>
  entry.kind === "cash"
    ? { key: `cash-${entry.item.log_id}`, logId: entry.item.log_id }
    : REOPENED.has(entry.item.action)
      ? {
          key: `txn-${entry.item.txn_id}`,
          txnId: entry.item.txn_id,
          reopen: true,
          linked: entry.item.action === "linked",
        }
      : {
          key: `txn-${entry.item.txn_id}`,
          txnId: entry.item.txn_id,
          ...(typeof entry.item.log_id === "number"
            ? { logId: entry.item.log_id }
            : {}),
        };

/** What each Undo asks and says. `money`: a payment is taken back, so the case and email lines follow. */
const UNDO_WORDS = {
  cash: {
    question: "Undo this cash receipt",
    what: "The cash receipt is taken back: its cash book row is cancelled and the invoice's paid amount goes back to what it was before.",
    button: "Undo cash receipt",
    money: true,
  },
  confirmed: {
    question: "Undo this confirmation",
    what: "The transfer goes back to your to-do list, and the payment, the cash book row and the invoice's paid amount are taken back.",
    button: "Undo confirmation",
    money: true,
  },
  linked: {
    question: "Undo this link",
    what: "The transfer goes back to your to-do list and the link's cash book row is cancelled. The amount paid on the invoice stays, and a case the link started stays started.",
    button: "Undo link",
    money: false,
  },
  ignored: {
    question: "Put this transfer back",
    what: "The transfer goes back to your to-do list. No money moves.",
    button: "Put it back",
    money: false,
  },
  set_aside: {
    question: "Put this transfer back",
    what: "The transfer goes back to your to-do list. No money moves.",
    button: "Put it back",
    money: false,
  },
} as const;

function UndoControl({
  entry,
  undo,
  earlier,
}: {
  entry: Entry;
  undo: DoneTodayUndo;
  earlier: boolean;
}) {
  const [asking, setAsking] = useState(false);
  const ref = refOf(entry);
  const what = entry.kind === "cash" ? "cash" : entry.item.action;
  const words =
    UNDO_WORDS[what as keyof typeof UNDO_WORDS] ?? UNDO_WORDS.confirmed;
  const id = entry.kind === "cash" ? `cash-${entry.item.log_id}` : String(entry.item.txn_id);
  const failed = undo.error?.key === ref.key ? undo.error.message : null;
  if (!asking) {
    return (
      <div className="mt-1">
        <button
          type="button"
          data-testid={`done-today-undo-${id}`}
          disabled={undo.locked}
          onClick={() => setAsking(true)}
          className="text-xs font-semibold underline underline-offset-4 disabled:opacity-50"
        >
          Undo
        </button>
        {failed && (
          <p role="alert" className="text-xs text-[var(--state-danger)]">
            {failed}
          </p>
        )}
      </div>
    );
  }
  return (
    <div
      role="group"
      aria-label={words.question}
      className="mt-2 space-y-2 rounded-md border border-[var(--state-danger)] p-2 text-xs"
    >
      {words.money ? (
        <>
          <p>
            {words.what}{" "}
            {earlier
              ? "The case itself is left as it is."
              : "A case this payment started goes back to waiting for payment."}
          </p>
          <p>
            If this {entry.kind === "cash" ? "receipt" : "confirmation"} emailed
            the client that the payment arrived, that email is not taken back.
          </p>
        </>
      ) : (
        <p>{words.what}</p>
      )}
      <div className="flex gap-3">
        <button
          type="button"
          data-testid={`done-today-undo-confirm-${id}`}
          disabled={undo.locked}
          onClick={() => {
            setAsking(false);
            undo.onUndo(ref);
          }}
          className="rounded-md border border-[var(--state-danger)] px-2 py-1 font-semibold disabled:opacity-50"
        >
          {words.button}
        </button>
        <button
          type="button"
          onClick={() => setAsking(false)}
          className="px-2 py-1 underline underline-offset-4"
        >
          Keep it
        </button>
      </div>
    </div>
  );
}

function DoneTodayEntry({
  entry,
  undo,
  earlier,
  shownDay,
}: {
  entry: Entry;
  undo?: DoneTodayUndo;
  earlier: boolean;
  /** The day the list shows (YYYY-MM-DD): a row of another year names its year. */
  shownDay: string;
}) {
  const item = entry.item;
  const time = timeOf(item.done_at);
  const label = LABELS.get(item.action) ?? FALLBACK_LABEL;
  const shows =
    entry.kind === "cash" || item.action === "confirmed" || item.action === "linked";
  const other =
    entry.kind === "transfer" && item.action === "confirmed"
      ? item.other_company
      : null;
  const testId =
    entry.kind === "cash"
      ? `done-today-cash-${entry.item.log_id}`
      : `done-today-item-${entry.item.txn_id}`;
  const invoice = filled(item.invoice_number) ? item.invoice_number : null;
  const headline = !shows
    ? item.description
      ? item.description
      : "(no memo)"
    : filled(item.client_name)
      ? invoice
        ? `${item.client_name} · ${invoice}`
        : `${item.client_name} · ${NO_INVOICE_NUMBER}`
      : (invoice ?? NO_INVOICE_NUMBER);
  const date = rowDayInWords(item.txn_date, shownDay);
  return (
    <li data-testid={testId} className="rounded-md border p-2">
      {/* On a narrow phone or with enlarged text the amount drops under the words, never over them. */}
      <div
        data-testid="done-row-line"
        className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1"
      >
        <div className="min-w-0 flex-1 basis-40">
          <p
            data-testid="done-headline"
            className={
              shows
                ? "break-words text-sm font-medium"
                : "truncate text-sm font-medium"
            }
          >
            {headline}
          </p>
          <p className="text-xs text-[var(--bz-text-2)] tabular-nums">
            {time !== null && <span>{time} · </span>}
            <span className={label.tone}>{label.text}</span> ·{" "}
            {entry.kind === "cash" ? (
              <span className="whitespace-nowrap">{date}</span>
            ) : (
              <>
                <span className="whitespace-nowrap">bank date</span>{" "}
                <span className="whitespace-nowrap">{date}</span>
              </>
            )}
          </p>
          {shows && filled(item.description) && (
            <p
              data-testid="done-bank-line"
              title={item.description}
              className="truncate text-xs text-[var(--bz-text-2)]"
            >
              {item.description}
            </p>
          )}
          {other && (
            <p className="text-xs text-[var(--bz-text-2)]">
              Paid on {other.receiver}&apos;s account
            </p>
          )}
        </div>
        <span
          data-testid="done-amount"
          className="ml-auto shrink-0 text-sm tabular-nums"
        >
          <Money value={item.amount_idr} />
        </span>
      </div>
      {undo &&
        (entry.kind === "cash" ||
          item.action === "confirmed" ||
          REOPENED.has(item.action)) && (
          <UndoControl entry={entry} undo={undo} earlier={earlier} />
        )}
    </li>
  );
}

/** The transfers and the cash receipts of the day, newest first (the times share one offset). */
function entriesOf(data: DoneTodayResponse): Entry[] {
  const all: Entry[] = [
    ...data.items.map((item): Entry => ({ kind: "transfer", item })),
    ...(Array.isArray(data.cash_receipts) ? data.cash_receipts : []).map(
      (item): Entry => ({ kind: "cash", item }),
    ),
  ];
  // Array.sort is stable: a tie keeps the server's order.
  return all.sort((a, b) =>
    a.item.done_at < b.item.done_at ? 1 : a.item.done_at > b.item.done_at ? -1 : 0,
  );
}

/** The body of the section: loading, failure, or the day's entries. */
export function DoneTodayList({
  data,
  status,
  onRetry,
  undo,
  dayNav,
}: {
  data: DoneTodayResponse | null;
  status: DoneTodayStatus;
  onRetry: () => void;
  undo?: DoneTodayUndo;
  dayNav?: DoneDayNav;
}) {
  const period = useAccountingPeriod();
  const earlier = dayNav !== undefined && dayNav.day !== null;
  const control = dayNav && <DayControl nav={dayNav} />;
  // Rows are never shown under a day they are not of.
  if (data !== null && earlier && data.day !== dayNav?.day) data = null;
  if (data === null && status === "unsupported") {
    return (
      <div className="space-y-2">
        {control}
        <p role="alert" className="text-center text-sm text-[var(--bz-text-2)]">
          {DAY_UNSUPPORTED}
        </p>
      </div>
    );
  }
  if (data === null && status === "failed") {
    return (
      <div className="space-y-2">
        {control}
        <div className="text-center text-sm text-[var(--bz-text-2)]">
          <p>
            {earlier
              ? "Could not load what was done on this day."
              : "Could not load what was done today."}
          </p>
          <button
            type="button"
            className="mt-2 rounded-md border border-[var(--bz-border)] px-3 py-1 text-sm text-[var(--bz-text-1)] hover:bg-[var(--bz-card-hover)]/30"
            onClick={() => onRetry()}
          >
            Try again
          </button>
        </div>
      </div>
    );
  }
  if (data === null) {
    return (
      <div className="space-y-2">
        {control}
        <div className="flex items-center justify-center py-3 text-[var(--bz-text-2)]">
          <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading…
        </div>
      </div>
    );
  }
  const entries = entriesOf(data);
  return (
    <div className="space-y-2">
      {control ?? (
        <p className="text-xs text-[var(--bz-text-2)]">
          Today, {data.day} (WITA)
        </p>
      )}
      {entries.length === 0 ? (
        <p className="text-center text-sm text-[var(--bz-text-2)]">
          {earlier ? "Nothing was done on this day." : "Nothing done yet today."}
          {earlier && period !== undefined && (
            <span data-testid="done-day-period-note" className="block text-xs">
              The period chosen above may hide some transfers.
            </span>
          )}
        </p>
      ) : (
        <ul className="space-y-2">
          {entries.map((entry) => (
            <DoneTodayEntry
              key={refOf(entry).key}
              entry={entry}
              undo={undo}
              earlier={earlier}
              shownDay={data.day}
            />
          ))}
        </ul>
      )}
      {data.truncated && (
        <p className="text-xs text-[var(--bz-text-2)]">
          Showing the latest {data.items.length} of {data.counts.total}.
        </p>
      )}
    </div>
  );
}
