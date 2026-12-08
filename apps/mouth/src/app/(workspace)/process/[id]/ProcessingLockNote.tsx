import { PRACTICE_STEPS, currentStepIndex } from "./practice-steps";

const INVOICE_STEP = PRACTICE_STEPS.findIndex(
  (step) => step.key === "sending_invoice",
);

const PAYMENT_TEXT_ID: Record<string, string> = {
  unpaid: "belum dibayar",
  partial: "dibayar sebagian",
  paid: "tercatat lunas",
};

// Paid and in the Invoice step by any path (a confirmation answered No, a payment recorded by
// hand, a started case moved back by its owner): the case is not in Processing, and its owner
// cannot move it there by hand (require_editable_status refuses status on_process), so the note
// sends them to Accounting. The payment status is already in the first clause, so it is not repeated.
const PAID_STILL_WAITING =
  "Pembayaran sudah tercatat lunas, tetapi kasus ini belum berada di tahap Processing. Pemilik kasus tidak bisa memindahkannya ke Processing sendiri: hubungi Accounting.";

export interface ProcessingLockNoteProps {
  status: string | null | undefined;
  paymentStatus: string | null | undefined;
}

/**
 * Why the Processing step cannot be clicked, in words on the page: a tooltip on
 * a disabled button is not read by staff. Drawn only while a practice waits in
 * the Invoice stage, under whichever stepper the page draws.
 */
export function ProcessingLockNote({
  status,
  paymentStatus,
}: ProcessingLockNoteProps) {
  if (currentStepIndex(status) !== INVOICE_STEP) return null;
  const payment = paymentStatus?.trim() || "unpaid";
  const paid = payment === "paid";
  if (paid) {
    return (
      <p
        role="note"
        data-testid="processing-lock-note"
        className="-mt-3 mb-6 text-xs text-[var(--bz-text-2)]"
      >
        {PAID_STILL_WAITING}
      </p>
    );
  }
  return (
    <p
      role="note"
      data-testid="processing-lock-note"
      className="-mt-3 mb-6 text-xs text-[var(--bz-text-2)]"
    >
      Processing dimulai otomatis setelah Accounting mengonfirmasi pembayaran
      lunas. Status pembayaran saat ini:{" "}
      <strong className="text-[var(--bz-text-1)]">
        {PAYMENT_TEXT_ID[payment] ?? payment}
      </strong>
      .
    </p>
  );
}
