"use client";
import { useEffect, useId, useRef, useState } from "react";
import {
  accountingApi,
  type CashInvoice,
} from "@/lib/api/workspace/accounting.api";
import { CompanyStrip, useCompanies } from "./CompanyStrip";
import { useToast } from "@/components/ui/toast";
import { formatIDR } from "@balizero/core/utils";
import { Button } from "@/components/ui/button";
import { dismissUndoToasts } from "./useUndoToast";
import { ccFull } from "./ccFormat";
import { useDialogFocus } from "./useDialogFocus";
import {
  accountingMessage,
  CASH_EMAIL_NOTE,
} from "./accountingMessages";

const witaToday = () =>
  new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Makassar" }).format(
    new Date(),
  );

export function CashReceiptForm({
  onDone,
  onCancel,
}: {
  onDone: () => void;
  /** Leaves the form with nothing sent. Without it the form shows no Cancel. */
  onCancel?: () => void;
}) {
  const companies = useCompanies();
  const companyQuestionId = useId();
  const amountHelpId = useId();
  const chosenTextId = useId();
  const confirmTextId = useId();
  const { success, error } = useToast();
  const [company, setCompany] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [items, setItems] = useState<CashInvoice[]>([]);
  const [invoice, setInvoice] = useState<CashInvoice | null>(null);
  const [amount, setAmount] = useState("");
  const [date, setDate] = useState(witaToday);
  const [reference, setReference] = useState("");
  const requestId = useRef(crypto.randomUUID());
  const search = useRef(0);
  const pending = useRef(false);
  const [saving, setSaving] = useState(false);
  // The step between "Record cash receipt" and the write: nothing is sent before "Record cash".
  const [confirming, setConfirming] = useState(false);
  const [searchStatus, setSearchStatus] = useState("");
  // The control she presses to choose, or to change her choice, leaves the page as she presses
  // it. The focus goes on to what took its place, so a keyboard and a screen reader stay with her.
  const chosenRef = useRef<HTMLDivElement>(null);
  const firstResultRef = useRef<HTMLButtonElement>(null);
  const amountHelpRef = useRef<HTMLDivElement>(null);
  const follow = useRef<"chosen" | "results" | null>(null);
  useEffect(() => {
    const to = follow.current;
    follow.current = null;
    if (to === "chosen") {
      chosenRef.current?.focus();
      // on a phone the amount can sit at the very edge of the screen
      amountHelpRef.current?.scrollIntoView?.({ block: "nearest" });
    }
    if (to === "results") firstResultRef.current?.focus();
  }, [invoice]);
  const dialogRef = useDialogFocus(confirming && !!invoice);
  const canRecord =
    !!invoice &&
    /^\d+$/.test(amount) &&
    Number.isSafeInteger(Number(amount)) &&
    Number(amount) > 0 &&
    Number(amount) <= invoice.outstanding_idr &&
    !!date &&
    date <= witaToday();
  // What she reads under the amount. It only explains: the rule stays canRecord's, above.
  const wholeAmount =
    /^\d+$/.test(amount) &&
    Number.isSafeInteger(Number(amount)) &&
    Number(amount) > 0;
  const amountNote = !invoice
    ? ""
    : !wholeAmount
      ? "Write the amount in digits only, without dots or commas. For example 1500000."
      : Number(amount) > invoice.outstanding_idr
        ? `This is more than what is left to pay on this invoice (${formatIDR(invoice.outstanding_idr)}).`
        : "";
  const newRequest = () => {
    requestId.current = crypto.randomUUID();
  };
  useEffect(() => {
    const token = ++search.current;
    setInvoice(null);
    setConfirming(false);
    setItems([]);
    setSearchStatus("");
    if (!company || !q.trim()) return;
    setSearchStatus("Searching invoices…");
    void accountingApi
      .getCashInvoices(company, q)
      .then((r) => {
        if (search.current !== token) return;
        setItems(r.items);
        setSearchStatus(
          r.items.length ? "" : "No outstanding invoices match this search.",
        );
      })
      .catch(() => {
        if (search.current === token)
          setSearchStatus("Invoice search failed. Try the search again.");
      });
    return () => {
      search.current++;
    };
  }, [company, q]);
  const submit = async () => {
    if (!company || !invoice || !canRecord || pending.current) return;
    pending.current = true;
    // Before its buttons are switched off: a browser drops the focus of a switched-off button.
    dialogRef.current?.focus();
    setSaving(true);
    try {
      const r = await accountingApi.createCashReceipt({
        company_key: company,
        invoice_id: invoice.invoice_id,
        amount_idr: Number(amount),
        movement_date: date,
        ...(reference.trim() ? { reference: reference.trim() } : {}),
        request_id: requestId.current,
      });
      success(
        `Cash receipt #${r.cashout_id} recorded`,
        `Outstanding balance ${formatIDR(r.outstanding_idr)}`,
      );
      requestId.current = crypto.randomUUID();
      setConfirming(false);
      onDone();
    } catch (cause) {
      setConfirming(false);
      error(
        "Check cash receipt",
        `${accountingMessage(cause)} If you try again, the same receipt is not recorded twice.`,
      );
    } finally {
      pending.current = false;
      setSaving(false);
    }
  };
  return (
    <section className="space-y-4">
      <h1 className="text-2xl font-semibold">Record cash received</h1>
      <p id={companyQuestionId} className="text-sm font-medium">Which company received the cash?</p>
      <CompanyStrip
        companies={{
          ...companies,
          rows: companies.rows.filter(
            (row) => row.key !== "other" && !row.key.startsWith("account:"),
          ),
        }}
        selected={company}
        allowAll={false}
        namesOnly
        labelledBy={companyQuestionId}
        locked={saving}
        onSelect={(key) => {
          newRequest();
          setCompany(key);
        }}
      />
      {company && (
        <fieldset className="space-y-4" disabled={saving}>
          <label className="block text-sm">
            Find invoice
            <input
              className="mt-1 w-full rounded border p-2"
              placeholder="Type the client's name or the invoice number"
              value={q}
              maxLength={120}
              onChange={(e) => {
                newRequest();
                setQ(e.target.value);
              }}
            />
          </label>
          {searchStatus && <p role="status">{searchStatus}</p>}
          {/* Once she has chosen, the results give way: what she fills in next is right here,
              not under thirty rows. "Change invoice" brings them back. */}
          {!invoice &&
            items.map((i, index) => (
              <button
                className="block w-full rounded border p-2 text-left"
                key={i.invoice_id}
                ref={index === 0 ? firstResultRef : undefined}
                onClick={() => {
                  newRequest();
                  follow.current = "chosen";
                  setInvoice(i);
                  setAmount(String(Number(i.outstanding_idr)));
                }}
              >
                {i.invoice_number} · {i.client_name} · {i.service_name} ·{" "}
                {formatIDR(i.outstanding_idr)}
              </button>
            ))}
          {invoice && (
            <>
              <div
                data-testid="cc-cash-chosen"
                ref={chosenRef}
                tabIndex={-1}
                role="group"
                aria-labelledby={chosenTextId}
                className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 rounded border-2 border-[var(--bz-accent)] p-2"
              >
                <p id={chosenTextId} className="min-w-0 [overflow-wrap:anywhere]">
                  <span className="font-semibold">{invoice.invoice_number}</span>
                  {" · "}
                  {invoice.client_name} · {invoice.service_name} · Outstanding{" "}
                  {formatIDR(invoice.outstanding_idr)}
                </p>
                <button
                  type="button"
                  data-testid="cc-cash-change-invoice"
                  className="py-1 text-sm underline underline-offset-4"
                  onClick={() => {
                    follow.current = "results";
                    // a confirmation is asked for one choice, never left waiting for the next
                    setConfirming(false);
                    setInvoice(null);
                  }}
                >
                  Change invoice
                </button>
              </div>
              <label className="block text-sm">
                Amount IDR
                <input
                  className="mt-1 w-full rounded border p-2"
                  inputMode="numeric"
                  aria-describedby={amountHelpId}
                  value={amount}
                  onChange={(e) => {
                    newRequest();
                    setAmount(e.target.value);
                  }}
                />
              </label>
              <div
                id={amountHelpId}
                ref={amountHelpRef}
                aria-live="polite"
                className="text-sm"
              >
                {wholeAmount && (
                  <p data-testid="cc-cash-amount-read" className="font-semibold">
                    {formatIDR(Number(amount))}
                  </p>
                )}
                {amountNote && (
                  <p data-testid="cc-cash-amount-note">{amountNote}</p>
                )}
              </div>
              <label className="block text-sm">
                Date received
                <input
                  className="mt-1 w-full rounded border p-2"
                  type="date"
                  max={witaToday()}
                  value={date}
                  onChange={(e) => {
                    newRequest();
                    setDate(e.target.value);
                  }}
                />
              </label>
              <label className="block text-sm">
                Receipt number or note (optional)
                <input
                  className="mt-1 w-full rounded border p-2"
                  value={reference}
                  maxLength={120}
                  onChange={(e) => {
                    newRequest();
                    setReference(e.target.value);
                  }}
                />
              </label>
              <button
                className="rounded bg-[var(--bz-accent)] px-4 py-2 text-white disabled:opacity-50"
                disabled={saving || !canRecord}
                onClick={() => {
                  dismissUndoToasts();
                  setConfirming(true);
                }}
              >
                {saving ? "Recording…" : "Record cash receipt"}
              </button>
            </>
          )}
        </fieldset>
      )}
      {onCancel && (
        <button
          type="button"
          data-testid="cc-cash-cancel"
          className="block rounded border px-4 py-2 text-sm disabled:opacity-50"
          disabled={saving}
          onClick={onCancel}
        >
          Cancel
        </button>
      )}
      {confirming && invoice && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Confirm cash receipt"
            aria-describedby={`${confirmTextId} ${confirmTextId}-email`}
            ref={dialogRef}
            tabIndex={-1}
            onKeyDown={(e) => {
              if (e.key === "Escape" && !saving) setConfirming(false);
            }}
            className="w-full max-w-md rounded-xl border border-[var(--bz-border)] bg-[var(--bz-card)] p-6 shadow-xl"
          >
            <h3 className="text-lg font-semibold">Record this cash?</h3>
            <p id={confirmTextId} className="mt-4 text-sm">
              {formatIDR(Number(amount))} received in cash from{" "}
              {invoice.client_name} for invoice {invoice.invoice_number}, dated{" "}
              {ccFull(date)}.
            </p>
            <p id={`${confirmTextId}-email`} className="mt-3 text-sm font-medium">
              {CASH_EMAIL_NOTE}
            </p>
            <div className="mt-6 flex justify-end gap-2">
              <Button
                variant="outline"
                disabled={saving}
                onClick={() => setConfirming(false)}
              >
                Back
              </Button>
              <Button disabled={saving} onClick={() => void submit()}>
                Record cash
              </Button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
