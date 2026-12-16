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
  GENERIC_ERROR,
} from "./accountingMessages";

// A write whose answer never came may have been recorded. The pending request survives this form
// in the tab, and trying the same payload again sends the same id. Said in the toast and, because
// a toast goes after eight seconds, in a line above the button that stays.
const CASH_UNSURE =
  'We could not confirm that the receipt was recorded. Stay on this form and do not reload the page. Press "Record cash receipt" again, then "Record cash", without changing anything: the same receipt is not recorded twice. If it keeps failing, leave this page open and tell Zero.';
const CASH_RETRY =
  "If you try again from this form, the same receipt is not recorded twice.";
const CASH_RETRY_AFTER_SIGN_IN =
  "Your session expired. Sign in again, then record the same receipt again in this tab, with nothing changed: it is not recorded twice.";
const CASH_PENDING_KEY = "accounting:cash-receipt:pending";
const CASH_PENDING_MAX_AGE_MS = 30 * 60 * 1000;

type PendingCashReceipt = {
  requestId: string;
  fingerprint: string;
  savedAt: number;
};

type CashPayload = {
  company_key: string;
  invoice_id: number;
  amount_idr: number;
  movement_date: string;
  reference?: string;
};

// These are the five values compared by cash_receipts.record_cash on an idempotent replay.
// A fixed object shape makes the serialized fingerprint independent of call-site construction.
const cashFingerprint = (payload: CashPayload) =>
  JSON.stringify({
    company_key: payload.company_key,
    invoice_id: payload.invoice_id,
    amount_idr: payload.amount_idr,
    movement_date: payload.movement_date,
    reference: payload.reference?.trim() || null,
  });

const parsePendingCashReceipt = (raw: string): PendingCashReceipt | null => {
  try {
    const value = JSON.parse(raw) as Partial<PendingCashReceipt> | null;
    if (
      !value ||
      typeof value !== "object" ||
      typeof value.requestId !== "string" ||
      !value.requestId.trim() ||
      typeof value.fingerprint !== "string" ||
      !value.fingerprint.trim() ||
      typeof value.savedAt !== "number" ||
      !Number.isFinite(value.savedAt) ||
      Date.now() - value.savedAt > CASH_PENDING_MAX_AGE_MS
    )
      return null;
    return value as PendingCashReceipt;
  } catch {
    return null;
  }
};

const readPendingCashReceipt = ():
  | { ok: true; value: PendingCashReceipt | null }
  | { ok: false } => {
  let raw: string | null;
  try {
    if (typeof window === "undefined") return { ok: false };
    raw = window.sessionStorage.getItem(CASH_PENDING_KEY);
  } catch {
    return { ok: false };
  }
  return { ok: true, value: raw ? parsePendingCashReceipt(raw) : null };
};

const writePendingCashReceipt = (
  value: Omit<PendingCashReceipt, "savedAt">,
) => {
  try {
    if (typeof window === "undefined") return false;
    window.sessionStorage.setItem(
      CASH_PENDING_KEY,
      JSON.stringify({ ...value, savedAt: Date.now() }),
    );
    return true;
  } catch {
    return false;
  }
};

const clearPendingCashReceipt = (requestId: string) => {
  let raw: string | null;
  try {
    if (typeof window === "undefined") return false;
    raw = window.sessionStorage.getItem(CASH_PENDING_KEY);
  } catch {
    return false;
  }
  if (!raw) return true;
  const value = parsePendingCashReceipt(raw);
  if (value?.requestId === requestId) {
    try {
      window.sessionStorage.removeItem(CASH_PENDING_KEY);
    } catch {
      return false;
    }
  }
  return true;
};

// A 408 is not a refusal: a platform layer may answer after forwarding the write.
const refused = (cause: unknown) => {
  const status = (cause as { statusCode?: unknown } | null)?.statusCode;
  return (
    typeof status === "number" &&
    status >= 400 &&
    status < 500 &&
    status !== 408
  );
};

const witaToday = () =>
  new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Makassar" }).format(
    new Date(),
  );

export function CashReceiptForm({
  onDone,
  onCancel,
}: {
  /** Called after a receipt is saved, with the day it was dated (YYYY-MM-DD). */
  onDone: (movementDate: string) => void;
  /** Leaves the form with nothing sent. Without it the form shows no Cancel. */
  onCancel?: () => void;
}) {
  const companies = useCompanies();
  const companyQuestionId = useId();
  const amountHelpId = useId();
  const dateHelpId = useId();
  const unsureId = useId();
  const confirmTitleId = useId();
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
  const unconfirmedRequestId = useRef<string | null>(null);
  const sessionStorageWorks = useRef(true);
  const search = useRef(0);
  const pending = useRef(false);
  const [saving, setSaving] = useState(false);
  // The last write got no answer. Over when she sends again or changes anything: it is about
  // that one request.
  const [unsure, setUnsure] = useState(false);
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
  const digits = /^\d+$/.test(amount);
  const wholeAmount =
    digits && Number.isSafeInteger(Number(amount)) && Number(amount) > 0;
  const amountNote = !invoice
    ? ""
    : !digits
      ? "Write the amount in digits only, without dots or commas. For example 1500000."
      : Number(amount) === 0
        ? "The amount must be more than zero."
        : Number(amount) > invoice.outstanding_idr
          ? `This is more than what is left to pay on this invoice (${formatIDR(invoice.outstanding_idr)}).`
          : "";
  // The two cases the date field lets through and canRecord refuses: no day, a day after today.
  const dateNote = !invoice
    ? ""
    : !date
      ? "Choose the day the cash was received."
      : date > witaToday()
        ? "The day cannot be after today."
        : "";
  const newRequest = () => {
    requestId.current = crypto.randomUUID();
    setUnsure(false);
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
      search.current = token + 1;
    };
  }, [company, q]);
  const submit = async () => {
    if (!company || !invoice || !canRecord || pending.current) return;
    pending.current = true;
    // Before its buttons are switched off: a browser drops the focus of a switched-off button.
    dialogRef.current?.focus();
    setUnsure(false);
    setSaving(true);
    const normalizedReference = reference.trim();
    const payload: CashPayload = {
      company_key: company,
      invoice_id: invoice.invoice_id,
      amount_idr: Number(amount),
      movement_date: date,
      ...(normalizedReference ? { reference: normalizedReference } : {}),
    };
    const fingerprint = cashFingerprint(payload);
    let sendRequestId = requestId.current;
    let retryingUnconfirmed =
      unconfirmedRequestId.current === sendRequestId;

    if (sessionStorageWorks.current) {
      const stored = readPendingCashReceipt();
      if (!stored.ok) {
        sessionStorageWorks.current = false;
      } else {
        if (stored.value?.fingerprint === fingerprint) {
          sendRequestId = stored.value.requestId;
          retryingUnconfirmed = true;
        } else {
          sendRequestId = crypto.randomUUID();
          retryingUnconfirmed = false;
        }
        requestId.current = sendRequestId;
        if (
          !writePendingCashReceipt({
            requestId: sendRequestId,
            fingerprint,
          })
        )
          sessionStorageWorks.current = false;
      }
    }
    try {
      const r = await accountingApi.createCashReceipt({
        ...payload,
        request_id: sendRequestId,
      });
      success(
        `Cash receipt #${r.cashout_id} recorded`,
        `Outstanding balance ${formatIDR(r.outstanding_idr)}`,
      );
      if (
        sessionStorageWorks.current &&
        !clearPendingCashReceipt(sendRequestId)
      )
        sessionStorageWorks.current = false;
      unconfirmedRequestId.current = null;
      requestId.current = crypto.randomUUID();
      setConfirming(false);
      onDone(payload.movement_date);
    } catch (cause) {
      setConfirming(false);
      // The status decides, never the words. A 422 says no even on a retry: the backend replays a
      // matching receipt before validation can refuse it. Other retry refusals may precede the route.
      const noAnswer = !refused(cause);
      const known = noAnswer ? "" : accountingMessage(cause, "");
      const status = (cause as { statusCode?: unknown } | null)?.statusCode;
      const retryRefusal =
        !noAnswer && retryingUnconfirmed && status !== 422;
      const stillUnsure = noAnswer || retryRefusal;
      if (stillUnsure) {
        unconfirmedRequestId.current = sendRequestId;
      } else {
        if (
          sessionStorageWorks.current &&
          !clearPendingCashReceipt(sendRequestId)
        )
          sessionStorageWorks.current = false;
        unconfirmedRequestId.current = null;
      }
      setUnsure(stillUnsure);
      error(
        "Check cash receipt",
        noAnswer
          ? CASH_UNSURE
          : retryRefusal
            ? status === 401
              ? CASH_RETRY_AFTER_SIGN_IN
              : known
              ? `${known} ${CASH_UNSURE}`
              : CASH_UNSURE
          : known
            ? `${known} ${CASH_RETRY}`
            : GENERIC_ERROR,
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
          // The same company again changes nothing, so the request id and the line stay.
          if (key === company) return;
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
                  aria-describedby={dateHelpId}
                  value={date}
                  onChange={(e) => {
                    newRequest();
                    setDate(e.target.value);
                  }}
                />
              </label>
              <div id={dateHelpId} aria-live="polite" className="text-sm">
                {dateNote && <p data-testid="cc-cash-date-note">{dateNote}</p>}
              </div>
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
              {unsure && (
                <p
                  id={unsureId}
                  data-testid="cc-cash-unsure"
                  className="rounded border border-[var(--state-warning)] p-2 text-sm"
                >
                  {CASH_UNSURE}
                </p>
              )}
              <button
                className="rounded bg-[var(--bz-accent)] px-4 py-2 text-white disabled:opacity-50"
                aria-describedby={unsure ? unsureId : undefined}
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
            aria-labelledby={confirmTitleId}
            aria-describedby={`${confirmTextId} ${confirmTextId}-email`}
            ref={dialogRef}
            tabIndex={-1}
            onKeyDown={(e) => {
              if (e.key === "Escape" && !saving) setConfirming(false);
            }}
            className="w-full max-w-md rounded-xl border border-[var(--bz-border)] bg-[var(--bz-card)] p-6 shadow-xl"
          >
            <h3 id={confirmTitleId} className="text-lg font-semibold">
              Record this cash?
            </h3>
            <p id={confirmTextId} className="mt-4 text-sm">
              {formatIDR(Number(amount))} received in cash from{" "}
              {invoice.client_name} for invoice {invoice.invoice_number}, dated{" "}
              {ccFull(date)}.
            </p>
            <p id={`${confirmTextId}-email`} className="mt-3 text-sm font-medium">
              {CASH_EMAIL_NOTE}
            </p>
            <div className="mt-6 flex items-center justify-end gap-2">
              {/* Both buttons are off while it is sent: this line says why. */}
              <p role="status" data-testid="cc-cash-recording" className="mr-auto text-sm">
                {saving ? "Recording…" : ""}
              </p>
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
