"use client";

import { useRef, useState } from "react";
import { Loader2, CheckCircle2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { logger } from "@/lib/logger";
import { Money } from "@balizero/core";
import { candidateIdentityParts, NO_INVOICE_NUMBER } from "./CandidateIdentity";
import { EXACT_TOLERANCE_IDR, fxTolerance, signedRp } from "./fxDifference";
import {
  accountingMessage,
  CONFIRM_EMAIL_NOTE,
  PART_PAYMENT_EMAIL_NOTE,
  NO_EMAIL_NOTE,
} from "./accountingMessages";
import { useUndoToast } from "./useUndoToast";
import {
  accountingApi,
  type BankTransaction,
  type MatchCandidate,
} from "@/lib/api/workspace/accounting.api";

// ── Confirm modal ────────────────────────────────────────────────────────────

/** What the inbox row shows for a transfer without a memo; the dialog says the same. */
const NO_MEMO = "(no memo)";

type DifferenceChoice = "partial" | "accepted" | "another" | "keep";

/** A difference past the tolerance that the accountant decides: short (not net of PPh23) or over. */
function differenceKind(
  transfer: number,
  balance: number,
  tol: number,
  withheld: boolean | undefined,
): "short" | "over" | null {
  if (!withheld && balance - transfer > tol) return "short";
  if (transfer - balance > tol) return "over";
  return null;
}

export function ConfirmModal({
  txn,
  candidate,
  onClose,
  onConfirmed,
  exclusive,
  historical = false,
  onUndo,
}: {
  txn: Pick<BankTransaction, "id" | "amount_idr" | "description" | "txn_date">;
  candidate: MatchCandidate;
  onClose: () => void;
  onConfirmed: () => void;
  /** Shared one-write-at-a-time runner of the tab; absent: the dialog guards itself only. */
  exclusive?: (fn: () => Promise<unknown>) => Promise<unknown>;
  /** Historical mode: the payment is recorded and nobody is emailed about it. */
  historical?: boolean;
  /** Takes the payment back; the toast after the click offers it as "Undo". */
  onUndo?: () => unknown;
}) {
  const { success, error } = useToast();
  const undoToast = useUndoToast();
  const [failure, setFailure] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // A second click in the same tick lands before React re-renders.
  const inFlight = useRef(false);
  const identity = candidateIdentityParts(candidate);
  const paid = candidate.paid_idr ?? 0;
  const balance = candidate.balance_idr ?? candidate.invoice_amount_idr - paid;
  // A transfer within the FX band of the balance (exchange rate, bank charges) is applied whole:
  // nothing stays in the inbox.
  const tol = fxTolerance(candidate);
  // Past the tolerance the accountant says what the difference means; the dialog never decides.
  const kind = differenceKind(
    txn.amount_idr,
    balance,
    tol,
    candidate.likely_withheld,
  );
  // The answer belongs to the question it was given to: another transfer, invoice, amount or kind
  // of difference starts unanswered, even if the dialog is not remounted.
  const question = [
    txn.id,
    candidate.invoice_id,
    txn.amount_idr,
    balance,
    kind,
  ].join(":");
  const [answer, setAnswer] = useState<{
    question: string;
    choice: DifferenceChoice;
  } | null>(null);
  const decided =
    kind !== null && answer?.question === question ? answer.choice : null;
  const pending = kind !== null && decided === null;
  const keepsExtra = decided === "keep";
  const applied = kind === "over" && !keepsExtra ? balance : txn.amount_idr;
  // Before a choice nothing is left in the inbox and nothing is applied yet: the dialog shows only
  // the difference.
  const shown = pending ? txn.amount_idr : applied;
  const excess = pending ? 0 : txn.amount_idr - applied;
  const delta = shown - balance;
  // A transfer net of PPh23 withholding (delta < 0 but flagged likely_withheld)
  // still SETTLES the invoice — the withheld tax is recorded separately, not a
  // shortfall. A genuine underpayment (short, NOT withholding) is the accountant's choice.
  const newStatus: "paid" | "partial" | null = pending
    ? null
    : kind === "short"
      ? decided === "partial"
        ? "partial"
        : "paid"
      : "paid";
  const gap = Math.abs(txn.amount_idr - balance);
  // An exchange-rate / bank-charge difference: past the rounding zone, inside the band. It is
  // shown, never stored: the invoice counts as paid and nothing is sent for it.
  const fxDelta =
    !candidate.likely_withheld &&
    Math.abs(delta) > EXACT_TOLERANCE_IDR &&
    Math.abs(delta) <= tol
      ? delta
      : null;

  const handleConfirm = async () => {
    if (inFlight.current || newStatus === null) return;
    inFlight.current = true;
    setBusy(true);
    setFailure(null);
    try {
      if (exclusive) await exclusive(submit);
      else await submit();
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  };

  const submit = async () => {
    try {
      await accountingApi.confirm({
        bank_txn_id: txn.id,
        practice_id: candidate.practice_id,
        invoice_id: candidate.invoice_id,
        amount_applied_idr: applied,
        new_status: newStatus ?? "paid",
        payment_method: "bank_transfer",
        payment_reference: txn.description ?? undefined,
        movement_date: txn.txn_date,
        pph_withheld_idr:
          candidate.likely_withheld && kind !== "over" ? -delta : 0,
        ...(historical ? { historical: true } : {}),
      });
      const what = `${identity.number ? `${identity.number} · ` : ""}${candidate.client_name} marked ${newStatus ?? "paid"}`;
      if (onUndo) undoToast("Payment confirmed", "Undo", onUndo, what);
      else success("Payment confirmed", what);
      onConfirmed();
    } catch (err) {
      const sentence = accountingMessage(err);
      setFailure(sentence);
      error("Confirm failed", sentence);
      logger.error(
        `accounting confirm failed txn=${txn.id} inv=${candidate.invoice_id}`,
        {},
        err as Error,
      );
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
      <div className="w-full max-w-md rounded-xl border border-[var(--bz-border)] bg-[var(--bz-card)] p-6 shadow-xl">
        <div className="flex items-start justify-between">
          <h3 className="text-lg font-semibold">Confirm payment match</h3>
          <button
            onClick={onClose}
            disabled={busy}
            className="text-[var(--bz-text-2)] hover:text-[var(--bz-text-1)] disabled:opacity-50"
            aria-label="Close"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <dl className="mt-4 space-y-2 text-sm">
          <div className="flex justify-between">
            <dt className="text-[var(--bz-text-2)]">Transfer</dt>
            <dd className="font-medium tabular-nums">
              <Money value={txn.amount_idr} />
            </dd>
          </div>
          {/* Two transfers of the same amount look alike: the date and the memo say which one
              this dialog will record. Written as the inbox row writes them. */}
          <div className="flex justify-between gap-3">
            <dt className="whitespace-nowrap text-[var(--bz-text-2)]">
              Transfer date
            </dt>
            <dd className="font-medium tabular-nums">{txn.txn_date}</dd>
          </div>
          <div className="flex justify-between gap-3">
            <dt className="whitespace-nowrap text-[var(--bz-text-2)]">Memo</dt>
            <dd className="min-w-0 break-words text-right font-medium [overflow-wrap:anywhere]">
              {txn.description || NO_MEMO}
            </dd>
          </div>
          <div className="flex justify-between">
            <dt className="text-[var(--bz-text-2)]">Client</dt>
            <dd className="font-medium">{candidate.client_name}</dd>
          </div>
          {[
            ["Invoice no.", identity.number ?? NO_INVOICE_NUMBER],
            ["Issued", identity.date],
            ["Service", identity.service],
          ].map(
            ([label, value]) =>
              value !== null && (
                <div key={label} className="flex justify-between gap-3">
                  <dt className="whitespace-nowrap text-[var(--bz-text-2)]">
                    {label}
                  </dt>
                  <dd className="min-w-0 break-words text-right font-medium [overflow-wrap:anywhere]">
                    {value}
                  </dd>
                </div>
              ),
          )}
          <div className="flex justify-between">
            <dt className="text-[var(--bz-text-2)]">Invoice</dt>
            <dd className="tabular-nums">
              <Money value={candidate.invoice_amount_idr} />
            </dd>
          </div>
          {paid > 0 && (
            <>
              <div className="flex justify-between">
                <dt className="text-[var(--bz-text-2)]">Already paid</dt>
                <dd className="tabular-nums">
                  <Money value={paid} />
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-[var(--bz-text-2)]">Remaining</dt>
                <dd className="tabular-nums">
                  <Money value={balance} />
                </dd>
              </div>
            </>
          )}
          <div className="flex justify-between">
            <dt className="text-[var(--bz-text-2)]">Delta</dt>
            <dd
              className={`tabular-nums ${delta < 0 || excess > 0 || kind !== null ? "text-[var(--state-warning)]" : "text-[var(--state-success)]"}`}
            >
              {delta >= 0 ? "+" : ""}
              <Money value={delta} />
            </dd>
          </div>
          {fxDelta !== null && (
            <div className="flex justify-between">
              <dt className="text-[var(--bz-text-2)]">FX difference</dt>
              <dd className="tabular-nums">{signedRp(fxDelta)}</dd>
            </div>
          )}
          {excess > 0 && (
            <div className="flex justify-between gap-3">
              <dt className="text-[var(--bz-text-2)]">Applied here</dt>
              <dd className="tabular-nums">
                <Money value={applied} />
              </dd>
            </div>
          )}
          <div className="flex justify-between">
            <dt className="text-[var(--bz-text-2)]">New status</dt>
            <dd className="font-semibold uppercase">{newStatus ?? "—"}</dd>
          </div>
          {excess > 0 && (
            <p
              data-testid="inbox-excess"
              className="rounded-md bg-[color-mix(in_srgb,var(--state-warning)_10%,transparent)] p-2 text-xs text-[var(--state-warning)]"
            >
              <Money value={excess} /> stays in the inbox to be matched.
            </p>
          )}
          {candidate.likely_withheld && (
            <p className="rounded-md bg-[color-mix(in_srgb,var(--state-warning)_10%,transparent)] p-2 text-xs text-[var(--state-warning)]">
              Looks net of PPh23 withholding — the delta is recorded as withheld
              tax.
            </p>
          )}
        </dl>

        <ul className="mt-3 space-y-1 text-xs text-[var(--bz-text-2)]">
          {candidate.reasons.map((reason, i) => (
            <li key={i}>• {reason}</li>
          ))}
        </ul>

        <p className="mt-4 text-xs text-[var(--state-warning)]">
          Confirming records this payment on the practice, the invoice and the
          cashout. You can undo it today from Done today.
          {historical
            ? ""
            : " Paid in full, a case waiting for payment moves to On Process."}
        </p>
        {kind !== null && (
          <fieldset className="mt-4 space-y-2 text-sm">
            <legend className="font-medium">
              This transfer is <Money value={gap} />{" "}
              {kind === "short" ? "less" : "more"} than{" "}
              {paid > 0 ? "what is left on the invoice" : "the invoice"}.
            </legend>
            {(kind === "short"
              ? ([
                  [
                    "partial",
                    <>
                      Part payment: <Money value={gap} /> is still owed.
                    </>,
                  ],
                  [
                    "accepted",
                    <>
                      Paid in full: accept <Money value={gap} /> less.
                    </>,
                  ],
                ] as const)
              : ([
                  [
                    "another",
                    <>
                      The extra is for another invoice: <Money value={gap} />{" "}
                      stays in the inbox to be matched.
                    </>,
                  ],
                  [
                    "keep",
                    <>
                      Keep the extra with this payment: nothing stays in the
                      inbox.
                    </>,
                  ],
                ] as const)
            ).map(([value, label]) => (
              <label key={value} className="flex items-start gap-2">
                <input
                  type="radio"
                  name="difference-choice"
                  value={value}
                  checked={decided === value}
                  onChange={() => setAnswer({ question, choice: value })}
                  disabled={busy}
                  className="mt-1"
                />
                <span>{label}</span>
              </label>
            ))}
          </fieldset>
        )}
        {/* Who is emailed depends on the choice: before it, only a historical payment can say. */}
        {(historical || !pending) && (
          <p
            data-testid="confirm-email-note"
            className="mt-2 text-sm font-medium"
          >
            {historical
              ? NO_EMAIL_NOTE
              : newStatus === "partial"
                ? PART_PAYMENT_EMAIL_NOTE
                : CONFIRM_EMAIL_NOTE}
          </p>
        )}
        {failure && (
          <p role="alert" className="mt-3 text-sm text-[var(--state-danger)]">
            {failure}
          </p>
        )}

        <div className="mt-6 flex justify-end gap-2">
          <Button variant="outline" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button onClick={handleConfirm} disabled={busy || pending}>
            {busy ? (
              <Loader2 className="mr-2 h-4 w-4 animate-spin" />
            ) : (
              <CheckCircle2 className="mr-2 h-4 w-4" />
            )}
            {pending ? "Choose one above" : `Confirm ${newStatus}`}
          </Button>
        </div>
      </div>
    </div>
  );
}
