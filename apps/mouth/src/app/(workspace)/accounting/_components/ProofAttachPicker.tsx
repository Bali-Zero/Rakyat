"use client";

/**
 * Choosing what a payment proof is attached to, by what she types: an invoice by its number or the
 * client's name, or money received by an amount and a window of days. A proof may carry one
 * suggested amount: the money-received search then opens filtered on it, says so, and she checks
 * it on the image. Without one the page says why, and under the results it says which bank
 * movements are in Kita. Nothing is chosen or attached for her. Attaching is evidence only.
 */

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { Money } from "@balizero/core";
import { logger } from "@/lib/logger";
import {
  PROOF_CENTS,
  PROOF_EMPTY_AMOUNT,
  PROOF_EMPTY_DAYS,
  PROOF_FIRST_50,
  PROOF_FIRST_50_OF_AMOUNT,
  PROOF_NO_FILE,
  PROOF_NOT_READ,
  PROOF_SPAN_LEAD,
  PROOF_SPAN_UNKNOWN,
} from "./accountingMessages";

export type AttachTarget = { invoice_id: number } | { bank_txn_id: number };
export type Side = "invoice" | "bank_txn";

interface InvoiceHit {
  id: number;
  number: string;
  client: string | null;
  amount_idr: number;
  paid: boolean;
  day: string | null;
}
interface CreditHit {
  id: number;
  day: string;
  amount_idr: number;
  account: string;
}
interface SpanRow {
  account: string;
  first_day: string | null;
  last_day: string | null;
}
type Span = SpanRow[] | "loading" | "failed";

const BASE = "/api/crm/accounting/payment-proofs";
const DAY = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Makassar" });
const FIRST_SPAN = 3;
const MORE_DAYS = 7;
const MAX_SPAN = 30;
// The most rows the money-received search answers with.
const CREDIT_LIMIT = 50;

const GROUPED = new Intl.NumberFormat("id-ID");
/** A suggestion is a whole number of rupiah above zero; anything else is no suggestion. */
const usableSuggestion = (v: unknown) =>
  Number.isSafeInteger(v) && (v as number) > 0 ? (v as number) : null;

/** The typed amount in whole rupiah, null for none, "cents" when it has cents above zero. */
const rupiah = (typed: string): number | null | "cents" => {
  const text = typed.trim();
  const tail = /[.,](\d{1,2})$/.exec(text);
  if (tail && Number(tail[1]) !== 0) return "cents";
  const digits = (tail ? text.slice(0, tail.index) : text).replace(/\D/g, "");
  return Number(digits) > 0 ? Number(digits) : null;
};

const isDay = (v: unknown) => v === null || typeof v === "string";
const isSpan = (v: unknown): v is SpanRow[] =>
  Array.isArray(v) &&
  v.every(
    (r: Partial<SpanRow> | null) =>
      typeof r?.account === "string" && isDay(r.first_day) && isDay(r.last_day),
  );

// The days are printed as the server sends them: a Date would move them by the reader's time zone.
const spanOf = ({ account, first_day, last_day }: SpanRow) => {
  if (first_day && last_day) return `${account} ${first_day} to ${last_day}`;
  if (first_day) return `${account} from ${first_day}`;
  return last_day ? `${account} to ${last_day}` : `${account} none`;
};
const spanLine = (rows: SpanRow[]) =>
  PROOF_SPAN_LEAD + rows.map(spanOf).join("; ");

/** Asked once, the first time it is wanted. */
function useMovementSpan(wanted: boolean): Span {
  const [span, setSpan] = useState<Span>("loading");
  const asked = useRef(false);
  useEffect(() => {
    if (!wanted || asked.current) return;
    asked.current = true;
    const load = async () => {
      try {
        const rows = await api.get<unknown>(`${BASE}/movement-span`);
        setSpan(isSpan(rows) ? rows : "failed");
      } catch (err) {
        logger.error("accounting movement span load failed", {}, err as Error);
        setSpan("failed");
      }
    };
    void load();
  }, [wanted]);
  return span;
}

const around = (postedAt: string, span: number): [string, string] => {
  const [y, m, d] = DAY.format(new Date(postedAt)).split("-").map(Number);
  const at = (n: number) =>
    new Date(Date.UTC(y, m - 1, d + n)).toISOString().slice(0, 10);
  return [at(-span), at(span)];
};

type Found<T> =
  { status: "idle" | "loading" | "failed" } | { status: "ok"; rows: T[] };
const HINT = "text-sm text-[var(--bz-text-2)]";
const FIELD = "rounded border bg-transparent px-2 py-1 text-sm max-sm:min-h-11";

function useSearch<T>() {
  const [found, setFound] = useState<Found<T>>({ status: "idle" });
  const request = useRef(0);
  const run = useCallback(async (path: string) => {
    const mine = ++request.current;
    setFound({ status: "loading" });
    try {
      const rows = await api.get<T[]>(path);
      if (request.current !== mine) return;
      setFound(
        Array.isArray(rows) ? { status: "ok", rows } : { status: "failed" },
      );
    } catch (err) {
      logger.error("accounting proof picker search failed", {}, err as Error);
      if (request.current === mine) setFound({ status: "failed" });
    }
  }, []);
  return { found, run };
}

function Results<T>({
  found,
  empty,
  children,
}: {
  found: Found<T>;
  empty: string;
  children: (r: T) => React.ReactNode;
}) {
  if (found.status === "loading") return <p className={HINT}>Searching…</p>;
  if (found.status === "failed")
    return <p className="text-sm">The search could not be done. Try again.</p>;
  if (found.status !== "ok") return null;
  if (found.rows.length === 0) return <p className={HINT}>{empty}</p>;
  return <ul className="space-y-1">{found.rows.map(children)}</ul>;
}

const ROW =
  "flex flex-wrap items-center justify-between gap-2 rounded border p-2 text-sm";

function InvoicePicker({
  onPick,
  busy,
}: {
  onPick: (t: AttachTarget) => void;
  busy: boolean;
}) {
  const [term, setTerm] = useState("");
  const { found, run } = useSearch<InvoiceHit>();
  return (
    <div className="space-y-2">
      <form
        className="flex flex-wrap gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (term.trim().length >= 2)
            void run(`${BASE}/invoices?q=${encodeURIComponent(term.trim())}`);
        }}
      >
        <input
          className={FIELD}
          aria-label="Invoice number or client name"
          placeholder="Invoice number or client name"
          value={term}
          onChange={(e) => setTerm(e.target.value)}
        />
        <Button
          type="submit"
          variant="outline"
          size="sm"
          className="max-sm:min-h-11"
          disabled={term.trim().length < 2}
        >
          Search
        </Button>
      </form>
      <Results found={found} empty="No invoice matches.">
        {(i) => (
          <li key={i.id} className={ROW} data-testid="proof-invoice-hit">
            <span>
              {i.number} · {i.client ?? "Client not shown"} ·{" "}
              <Money value={i.amount_idr} /> · {i.paid ? "Paid" : "Open"}
            </span>
            <Button
              size="sm"
              className="max-sm:min-h-11"
              disabled={busy}
              aria-label={`Attach to invoice ${i.number}`}
              onClick={() => onPick({ invoice_id: i.id })}
            >
              Attach
            </Button>
          </li>
        )}
      </Results>
    </div>
  );
}

function CreditPicker({
  postedAt,
  suggestedAmountIdr,
  hasFile,
  movementSpan,
  onPick,
  busy,
}: {
  postedAt: string;
  suggestedAmountIdr?: number | null;
  hasFile: boolean;
  movementSpan: Span;
  onPick: (t: AttachTarget) => void;
  busy: boolean;
}) {
  const [suggested] = useState(() => usableSuggestion(suggestedAmountIdr));
  const prefill = suggested === null ? "" : GROUPED.format(suggested);
  const [amount, setAmount] = useState(prefill);
  const [searched, setSearched] = useState<number | null>(null);
  const [cents, setCents] = useState(false);
  const [span, setSpan] = useState(FIRST_SPAN);
  const { found, run } = useSearch<CreditHit>();
  const why = useId();
  const filtered = searched !== null;
  /** False when the typed amount has cents, so nothing was searched. */
  const search = useCallback(
    (days: number, typed: string) => {
      const value = rupiah(typed);
      setCents(value === "cents");
      if (value === "cents") return false;
      const [from, to] = around(postedAt, days);
      const money = value === null ? "" : `&amount_idr=${value}`;
      setSearched(value);
      void run(`${BASE}/credits?day_from=${from}&day_to=${to}${money}`);
      return true;
    },
    [postedAt, run],
  );
  useEffect(() => {
    search(FIRST_SPAN, prefill);
  }, [search, prefill]);
  const [from, to] = around(postedAt, span);
  return (
    <div className="space-y-2">
      {suggested === null && (
        <p id={why} className="text-sm">
          {hasFile ? PROOF_NOT_READ : PROOF_NO_FILE}
        </p>
      )}
      <form
        className="flex flex-wrap items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          search(span, amount);
        }}
      >
        <input
          className={FIELD}
          inputMode="numeric"
          aria-label="Amount received in rupiah"
          aria-describedby={suggested === null ? why : undefined}
          placeholder="Amount received in rupiah"
          value={amount}
          onChange={(e) => {
            setAmount(e.target.value);
            setCents(false);
          }}
        />
        <span className={HINT}>
          Days {from} to {to}
        </span>
        <Button
          type="submit"
          variant="outline"
          size="sm"
          className="max-sm:min-h-11"
        >
          Search
        </Button>
      </form>
      {cents && (
        <p role="alert" className="text-sm">
          {PROOF_CENTS}
        </p>
      )}
      {suggested !== null && (
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-sm" data-testid="proof-suggestion">
            The proof seems to show <Money value={suggested} />. Check it on the
            image.
          </p>
          {filtered && (
            <Button
              variant="outline"
              size="sm"
              className="max-sm:min-h-11"
              onClick={() => {
                setAmount("");
                search(span, "");
              }}
            >
              Show every amount
            </Button>
          )}
        </div>
      )}
      {searched !== null && found.status === "ok" && (
        <p className={HINT} data-testid="proof-searched">
          Searched: <Money value={searched} />
        </p>
      )}
      <Results
        found={found}
        empty={filtered ? PROOF_EMPTY_AMOUNT : PROOF_EMPTY_DAYS}
      >
        {(c) => (
          <li key={c.id} className={ROW} data-testid="proof-credit-hit">
            <span>
              {c.day} · <Money value={c.amount_idr} /> · {c.account}
            </span>
            <Button
              size="sm"
              className="max-sm:min-h-11"
              disabled={busy}
              aria-label={`Attach to the transfer of ${c.day}`}
              onClick={() => onPick({ bank_txn_id: c.id })}
            >
              Attach
            </Button>
          </li>
        )}
      </Results>
      {found.status === "ok" && found.rows.length === CREDIT_LIMIT && (
        <p className={HINT}>
          {filtered ? PROOF_FIRST_50_OF_AMOUNT : PROOF_FIRST_50}
        </p>
      )}
      <div aria-live="polite" className={HINT}>
        {found.status === "ok" &&
          (Array.isArray(movementSpan) ? (
            <p data-testid="proof-span">{spanLine(movementSpan)}</p>
          ) : (
            found.rows.length === 0 && <p>{PROOF_SPAN_UNKNOWN}</p>
          ))}
      </div>
      {span < MAX_SPAN && (
        <Button
          variant="outline"
          size="sm"
          className="max-sm:min-h-11"
          onClick={() => {
            const next = Math.min(MAX_SPAN, span + MORE_DAYS);
            if (search(next, amount)) setSpan(next);
          }}
        >
          Show more days
        </Button>
      )}
    </div>
  );
}

export function ProofAttachPicker({
  postedAt,
  suggestedAmountIdr,
  hasFile,
  sides,
  busy,
  onPick,
}: {
  postedAt: string;
  suggestedAmountIdr?: number | null;
  hasFile: boolean;
  sides: Side[];
  busy: boolean;
  onPick: (target: AttachTarget) => void;
}) {
  const [side, setSide] = useState<Side>(sides[0]);
  const chosen = sides.includes(side) ? side : sides[0];
  // Kept here so that changing side does not ask for it again.
  const movementSpan = useMovementSpan(chosen === "bank_txn");
  return (
    <div className="space-y-2" data-testid="proof-attach-picker">
      {sides.length > 1 && (
        <div
          className="flex flex-wrap gap-2"
          role="group"
          aria-label="Attach to"
        >
          {sides.map((s) => (
            <Button
              key={s}
              size="sm"
              variant={s === chosen ? "default" : "outline"}
              aria-pressed={s === chosen}
              className="max-sm:min-h-11"
              onClick={() => setSide(s)}
            >
              {s === "invoice"
                ? "Attach to an invoice"
                : "Attach to a bank transfer"}
            </Button>
          ))}
        </div>
      )}
      {sides.length === 1 && (
        <p className="text-sm font-semibold">
          {chosen === "invoice"
            ? "Attach to an invoice"
            : "Attach to a bank transfer"}
        </p>
      )}
      {chosen === "invoice" ? (
        <InvoicePicker onPick={onPick} busy={busy} />
      ) : (
        <CreditPicker
          postedAt={postedAt}
          suggestedAmountIdr={suggestedAmountIdr}
          hasFile={hasFile}
          movementSpan={movementSpan}
          onPick={onPick}
          busy={busy}
        />
      )}
    </div>
  );
}
