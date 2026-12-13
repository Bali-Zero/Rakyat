"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ChevronDown } from "lucide-react";
import { api } from "@/lib/api";
import { ccFull } from "./ccFormat";
import { rp } from "./fxDifference";
import { InvoiceEvidence } from "./InvoiceEvidence";
import { useVisit } from "./useVisit";

type Review = {
  invoice_id: number;
  practice_id: number;
  number: string | null;
  issued: string | null;
  gross: number;
  client_notice: string | null;
  team_notice: string | null;
  has_proof: boolean;
  has_credit: boolean;
  has_cashbook: boolean;
};

function sent(day: string | null) {
  return day ? `Sent date recorded · ${ccFull(day)}` : "No sent date recorded";
}

function Records() {
  const [rows, setRows] = useState<Review[] | "failed" | null>(null);
  const live = useVisit("paid-review");
  useEffect(() => {
    let current = true;
    async function load() {
      try {
        const result = await api.get<Review[]>(
          "/api/crm/accounting/paid-invoice-review",
        );
        if (current) setRows(Array.isArray(result) ? result : "failed");
      } catch {
        if (current) setRows("failed");
      }
    }
    void load();
    return () => {
      current = false;
    };
  }, []);
  if (!rows) return <p role="status">Loading invoice records…</p>;
  if (rows === "failed")
    return (
      <p role="alert">Could not load the review. Close and reopen to retry.</p>
    );
  if (!rows.length) return <p>No records to check.</p>;
  return (
    <ul className="grid gap-3 pb-3 lg:grid-cols-2">
      {rows.map((row) => (
        <li
          key={row.invoice_id}
          className="min-w-0 rounded-xl border border-[var(--cc-edge)] bg-[var(--cc-card)] px-4 py-3 [overflow-wrap:anywhere]"
        >
          <div className="flex flex-wrap items-baseline justify-between gap-x-3">
            <strong>{row.number || "No invoice number"}</strong>
            <span className="tabular-nums">Invoice value {rp(row.gross)}</span>
          </div>
          {row.issued && (
            <p className="text-[var(--cc-tx-2)]">Issued {ccFull(row.issued)}</p>
          )}
          <div className="my-2 space-y-1 border-y border-[var(--cc-hair)] py-2">
            <p>Client payment email · {sent(row.client_notice)}</p>
            <p>Team payment email · {sent(row.team_notice)}</p>
          </div>
          <p>
            {row.has_proof ? "Proof attached" : "No proof attached"} ·{" "}
            {row.has_credit ? "Bank credit linked" : "No bank credit linked"} ·{" "}
            {row.has_cashbook
              ? "Cashbook entry linked"
              : "No incoming cashbook entry linked"}
          </p>
          <Link
            prefetch={false}
            href={`/process/${row.practice_id}`}
            className="inline-flex min-h-11 items-center font-medium underline underline-offset-4"
          >
            Open case
            <span className="sr-only"> for {row.number || "this invoice"}</span>
          </Link>
          <InvoiceEvidence
            invoiceId={row.invoice_id}
            practiceId={row.practice_id}
            live={live}
          />
        </li>
      ))}
    </ul>
  );
}

/** Bank movement filters cannot scope a review that includes invoices with no linked movement. */
export function PaidInvoiceReview() {
  const [open, setOpen] = useState(false);
  return (
    <section className="cc-root mb-3 rounded-xl border border-[var(--cc-edge)] bg-[var(--cc-wash)] px-4 text-sm text-[var(--cc-tx)]">
      <button
        type="button"
        className="flex min-h-11 w-full items-center justify-between gap-2 py-2 text-left"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <span className="font-semibold">
          Paid invoices without a recorded amount
        </span>
        <span className="ml-auto text-xs text-[var(--cc-tx-2)]">
          All dates · All companies
        </span>
        <ChevronDown
          aria-hidden="true"
          className={open ? "size-4 shrink-0 rotate-180" : "size-4 shrink-0"}
        />
      </button>
      {open && (
        <div className="space-y-3 pb-3">
          <p>
            These cases are marked paid and still at the invoice step, with no
            payment date and no amount recorded on either the invoice or case.
            Check the original receipt.{" "}
            <strong>Do not request payment from this list.</strong>
          </p>
          <Records />
        </div>
      )}
    </section>
  );
}
