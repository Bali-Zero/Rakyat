"use client";

/**
 * Choosing what a payment proof is attached to, by what she types: an invoice by its number or the
 * client's name, or money received by an amount and a window of days. Nothing is proposed and
 * nothing is read from the proof: she reads it with her own eyes. Attaching is evidence only.
 */

import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { Money } from "@balizero/core";
import { logger } from "@/lib/logger";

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

const BASE = "/api/crm/accounting/payment-proofs";
const DAY = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Makassar" });
const FIRST_SPAN = 3;
const MORE_DAYS = 7;
const MAX_SPAN = 30;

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
  const run = useCallback(async (path: string) => {
    setFound({ status: "loading" });
    try {
      const rows = await api.get<T[]>(path);
      setFound(
        Array.isArray(rows) ? { status: "ok", rows } : { status: "failed" },
      );
    } catch (err) {
      logger.error("accounting proof picker search failed", {}, err as Error);
      setFound({ status: "failed" });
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
  onPick,
  busy,
}: {
  postedAt: string;
  onPick: (t: AttachTarget) => void;
  busy: boolean;
}) {
  const [amount, setAmount] = useState("");
  const [span, setSpan] = useState(FIRST_SPAN);
  const { found, run } = useSearch<CreditHit>();
  const search = useCallback(
    (days: number, typed: string) => {
      const [from, to] = around(postedAt, days);
      const digits = typed.replace(/\D/g, "");
      const money =
        digits && Number(digits) > 0 ? `&amount_idr=${Number(digits)}` : "";
      void run(`${BASE}/credits?day_from=${from}&day_to=${to}${money}`);
    },
    [postedAt, run],
  );
  useEffect(() => {
    search(FIRST_SPAN, "");
  }, [search]);
  const [from, to] = around(postedAt, span);
  return (
    <div className="space-y-2">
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
          aria-label="Amount received (optional)"
          placeholder="Amount received (optional)"
          value={amount}
          onChange={(e) => setAmount(e.target.value)}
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
      <Results found={found} empty="No money received in these days.">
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
      {span < MAX_SPAN && (
        <Button
          variant="outline"
          size="sm"
          className="max-sm:min-h-11"
          onClick={() => {
            const next = Math.min(MAX_SPAN, span + MORE_DAYS);
            setSpan(next);
            search(next, amount);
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
  sides,
  busy,
  onPick,
}: {
  postedAt: string;
  sides: Side[];
  busy: boolean;
  onPick: (target: AttachTarget) => void;
}) {
  const [side, setSide] = useState<Side>(sides[0]);
  const chosen = sides.includes(side) ? side : sides[0];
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
        <CreditPicker postedAt={postedAt} onPick={onPick} busy={busy} />
      )}
    </div>
  );
}
