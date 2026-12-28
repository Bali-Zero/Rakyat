import { useLayoutEffect, useRef, useState } from "react";
import { Money } from "@balizero/core";
import { useToast } from "@/components/ui/toast";
import { logger } from "@/lib/logger";
import {
  accountingApi,
  type ReconciliationInboxItem,
  type MatchCandidate,
} from "@/lib/api/workspace/accounting.api";
import {
  accountingMessage,
  isInvoiceChanged,
  INVOICE_CHANGED_NOTICE,
  CONFIRM_EMAIL_NOTE,
  PART_PAYMENT_EMAIL_NOTE,
  NO_EMAIL_NOTE,
  CASE_STARTS_NOTE,
  CASE_STAYS_NOTE,
  oldPaymentEmailQuestion,
  PAYMENT_EMAIL_QUESTION,
  SEND_OLD_PAYMENT_EMAILS,
  SKIP_OLD_PAYMENT_EMAILS,
  SKIP_PAYMENT_EMAILS,
} from "./accountingMessages";
import { candidateIdentityParts } from "./CandidateIdentity";
import { ccDayDate } from "./ccFormat";
import { fxTolerance } from "./fxDifference";
import { useUndoToast } from "./useUndoToast";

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

export type DifferenceAnswer = { question: string; choice: DifferenceChoice };

export function paymentReview(
  item: ReconciliationInboxItem,
  candidate: MatchCandidate,
  answer: DifferenceAnswer | null,
) {
  const txn = {
    id: item.txn_id,
    amount_idr: item.amount_idr - (item.applied_idr ?? 0),
    description: item.description,
    txn_date: item.txn_date,
  };
  const paid = candidate.paid_idr ?? 0;
  const balance = candidate.balance_idr ?? candidate.invoice_amount_idr - paid;
  // A transfer within the FX band of the balance (exchange rate, bank charges) is applied whole:
  // nothing stays in the inbox.
  const tol = fxTolerance(candidate);
  // Past the tolerance the accountant says what the difference means; the panel never decides.
  const kind = differenceKind(
    txn.amount_idr,
    balance,
    tol,
    candidate.likely_withheld,
  );
  // The answer belongs to the question it was given to: another transfer, invoice, amount or kind
  // of difference starts unanswered, even if the panel is not remounted.
  const question = [
    txn.id,
    candidate.invoice_id,
    txn.amount_idr,
    balance,
    kind,
  ].join(":");
  const decided =
    kind !== null && answer?.question === question ? answer.choice : null;
  const pending = kind !== null && decided === null;
  const keepsExtra = decided === "keep";
  const applied = kind === "over" && !keepsExtra ? balance : txn.amount_idr;
  // Before a choice nothing is left in the inbox and nothing is applied yet: the panel shows only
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
  return {
    txn,
    candidate,
    paid,
    balance,
    kind,
    question,
    decided,
    pending,
    applied,
    excess,
    delta,
    newStatus,
    gap,
  };
}

type Review = ReturnType<typeof paymentReview>;

const DAY_MS = 24 * 60 * 60 * 1000;
const WITA_DAY = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Asia/Makassar",
});

/** More than seven calendar days before today in Bali. */
export function isOldPayment(
  movementDate: string | null | undefined,
  now = new Date(),
) {
  const transferDay = /^(\d{4}-\d{2}-\d{2})/.exec(movementDate ?? "")?.[1];
  if (!transferDay) return false;
  const transfer = Date.parse(`${transferDay}T00:00:00Z`);
  if (
    !Number.isFinite(transfer) ||
    new Date(transfer).toISOString().slice(0, 10) !== transferDay
  )
    return false;
  const today = Date.parse(`${WITA_DAY.format(now)}T00:00:00Z`);
  return today - transfer > 7 * DAY_MS;
}

export function useConfirmPayment(approvedQuestion: string | null) {
  const approval = useRef<string | null>(null);
  useLayoutEffect(() => {
    approval.current = approvedQuestion;
    return () => {
      approval.current = null;
    };
  }, [approvedQuestion]);
  const { success, error } = useToast();
  const undoToast = useUndoToast();
  const inFlight = useRef(false);
  const [failure, setFailure] = useState<{
    question: string;
    message: string;
  } | null>(null);

  async function confirm(
    review: Review,
    historical: boolean,
    exclusive: (write: () => Promise<unknown>) => Promise<unknown>,
    onConfirmed: () => void,
    onUndo?: () => unknown,
    onInvoiceChanged?: (message: string, invoiceId: number) => void,
  ) {
    const { txn, candidate, applied, newStatus, kind, delta, question } =
      review;
    if (inFlight.current || newStatus === null) return;
    inFlight.current = true;
    try {
      await exclusive(async () => {
        if (candidate.other_company && approval.current !== question) return;
        setFailure(null);
        const identity = candidateIdentityParts(candidate);
        try {
          await accountingApi.confirm({
            bank_txn_id: txn.id,
            practice_id: candidate.practice_id,
            invoice_id: candidate.invoice_id,
            seen_balance_idr: review.balance,
            amount_applied_idr: applied,
            new_status: newStatus ?? "paid",
            payment_method: "bank_transfer",
            payment_reference: txn.description ?? undefined,
            movement_date: txn.txn_date,
            pph_withheld_idr:
              candidate.likely_withheld && kind !== "over"
                ? Math.max(0, -delta)
                : 0,
            ...(candidate.other_company ? { other_company: true } : {}),
            ...(historical ? { historical: true } : {}),
          });
          const what = `${identity.number ? `${identity.number} · ` : ""}${candidate.client_name} marked ${newStatus ?? "paid"}`;
          if (onUndo) undoToast("Payment confirmed", "Undo", onUndo, what);
          else success("Payment confirmed", what);
          onConfirmed();
        } catch (err) {
          // The invoice changed since its candidates were read: the page reads them again and
          // keeps the notice on the transfer; a line tied to the old question would vanish.
          // With no page to read them again, the sentence is the one that asks for a reload.
          const refresh = isInvoiceChanged(err) ? onInvoiceChanged : undefined;
          const sentence = refresh
            ? INVOICE_CHANGED_NOTICE
            : accountingMessage(err);
          if (refresh) refresh(sentence, candidate.invoice_id);
          else setFailure({ question, message: sentence });
          error("Confirm failed", sentence);
          logger.error(
            `accounting confirm failed txn=${txn.id} inv=${candidate.invoice_id}`,
            {},
            err as Error,
          );
        }
      });
    } finally {
      inFlight.current = false;
    }
  }
  return { confirm, failure };
}

export function PaymentNote({
  review,
  historical,
  showEmailNote = true,
  caseWaits = true,
}: {
  review: Review | null;
  historical: boolean;
  showEmailNote?: boolean;
  /** The picked invoice's case waits for payment to start; only then does an old payment need the "stays" sentence. */
  caseWaits?: boolean;
}) {
  const part = review?.newStatus === "partial";
  // Before an invoice is picked, or before the difference is answered, nobody can yet be told
  // what confirming will send.
  const undecided = review === null || review.pending;
  return (
    <>
      {review === null
        ? "Pick the invoice this money pays for, or say what this money is."
        : review.pending
          ? "Say above what the difference means, then confirm."
          : part
            ? "A part payment leaves the invoice open for the rest."
            : historical
              ? `Marks the invoice paid.${caseWaits ? ` ${CASE_STAYS_NOTE}` : ""}`
              : `Marks the invoice paid. ${CASE_STARTS_NOTE}`}
      {showEmailNote && (historical || !undecided) && (
        <>
          {" "}
          <span data-testid="confirm-email-note">
            {historical
              ? NO_EMAIL_NOTE
              : part
                ? PART_PAYMENT_EMAIL_NOTE
                : CONFIRM_EMAIL_NOTE}
          </span>
        </>
      )}
      {!undecided && " You can undo it from Done today."}
    </>
  );
}

/** The 'payment received' emails, asked before every confirmation paid in full and before a link
    that would start a case waiting for its payment when nobody was told of the payment yet. */
export function PaymentEmailQuestion({
  movementDate,
  txnId,
  sendEmails,
  locked,
  onChange,
}: {
  /** The day an old payment arrived, named in the question; null for a recent payment. */
  movementDate: string | null;
  txnId: number;
  sendEmails: boolean;
  locked: boolean;
  onChange: (send: boolean) => void;
}) {
  const question =
    movementDate === null
      ? PAYMENT_EMAIL_QUESTION
      : oldPaymentEmailQuestion(ccDayDate(movementDate));
  const name = `payment-emails-${txnId}`;
  return (
    <fieldset
      aria-label={question}
      className="space-y-2 rounded-xl border border-[var(--cc-edge)] bg-[var(--cc-card)] p-3 text-sm"
    >
      <legend className="px-1 font-medium">{question}</legend>
      <div className="flex flex-col gap-2 sm:flex-row sm:gap-5">
        <label className="flex items-center gap-2">
          <input
            type="radio"
            className="h-[18px] w-[18px] accent-[var(--cc-act)]"
            name={name}
            checked={sendEmails}
            disabled={locked}
            onChange={() => onChange(true)}
          />
          {SEND_OLD_PAYMENT_EMAILS}
        </label>
        <label className="flex items-center gap-2">
          <input
            type="radio"
            className="h-[18px] w-[18px] accent-[var(--cc-act)]"
            name={name}
            checked={!sendEmails}
            disabled={locked}
            onChange={() => onChange(false)}
          />
          {movementDate === null
            ? SKIP_PAYMENT_EMAILS
            : SKIP_OLD_PAYMENT_EMAILS}
        </label>
      </div>
      <p data-testid="confirm-email-note" className="text-[var(--cc-tx-2)]">
        {sendEmails ? CONFIRM_EMAIL_NOTE : NO_EMAIL_NOTE}
      </p>
    </fieldset>
  );
}

export function OtherCompanyQuestion({
  issuer,
  receiver,
  approved,
  locked,
  onChange,
}: {
  issuer?: string;
  receiver?: string;
  approved: boolean;
  locked: boolean;
  onChange: (checked: boolean) => void;
}) {
  if (!issuer || !receiver) {
    return (
      <p role="status">
        Company names are unavailable. Reload to review this payment.
      </p>
    );
  }
  return (
    <div
      role="group"
      aria-labelledby="cc-other-company"
      className="min-w-0 space-y-2 rounded-xl bg-[var(--cc-wash)] p-4 text-sm"
    >
      <p id="cc-other-company" className="font-medium">
        This invoice is {issuer}&apos;s. The money arrived on {receiver}&apos;s
        account.
      </p>
      <label className="flex items-start gap-2">
        <input
          type="checkbox"
          className="mt-1"
          disabled={locked}
          checked={approved}
          onChange={(event) => onChange(event.target.checked)}
        />
        <span>
          Record the payment anyway. The money stays on {receiver}&apos;s
          account.
        </span>
      </label>
    </div>
  );
}

/** Whether PaymentDifference has a line to show for this review. */
export const hasDifferenceLines = (review: Review): boolean =>
  review.paid > 0 ||
  !!review.candidate.likely_withheld ||
  review.kind !== null ||
  review.excess > 0;

export function PaymentDifference({
  review,
  locked,
  onAnswer,
}: {
  review: Review;
  locked: boolean;
  onAnswer: (answer: DifferenceAnswer) => void;
}) {
  const {
    kind,
    paid,
    gap,
    question,
    decided,
    candidate,
    excess,
    applied,
    balance,
  } = review;
  return (
    <>
      {paid > 0 && (
        <p className="text-sm text-[var(--cc-tx-2)]">
          Already paid <Money value={paid} /> · Remaining{" "}
          <Money value={balance} />
        </p>
      )}
      {candidate.likely_withheld && (
        <p className="text-sm text-[var(--cc-tx-2)]">
          The client kept the tax (PPh): the difference is recorded as withheld
          tax.
          {review.delta < 0 && (
            <>
              {" "}
              Withheld tax: <Money value={-review.delta} />.
            </>
          )}
        </p>
      )}
      {kind !== null && (
        <div
          role="radiogroup"
          aria-labelledby="cc-difference"
          className="min-w-0 space-y-2 rounded-xl bg-[var(--cc-wash)] p-4 text-sm"
        >
          <p id="cc-difference" className="font-medium">
            This transfer is <Money value={gap} />{" "}
            {kind === "short" ? "less" : "more"} than{" "}
            {paid > 0 ? "what is left on the invoice" : "the invoice"}.
          </p>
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
                    stays in your to-do list to be matched.
                  </>,
                ],
                [
                  "keep",
                  <>
                    Keep the extra with this payment: nothing stays in your
                    to-do list.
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
                onChange={() => onAnswer({ question, choice: value })}
                disabled={locked}
                className="mt-1"
              />
              <span>{label}</span>
            </label>
          ))}
        </div>
      )}
      {excess > 0 && (
        <p
          className="text-sm text-[var(--state-warning)]"
          data-testid="inbox-excess"
        >
          Applied here: <Money value={applied} />. <Money value={excess} />{" "}
          stays in your to-do list to be matched.
        </p>
      )}
    </>
  );
}
