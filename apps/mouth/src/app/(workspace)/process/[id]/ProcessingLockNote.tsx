import { PRACTICE_STEPS, currentStepIndex } from "./practice-steps";

const INVOICE_STEP = PRACTICE_STEPS.findIndex(
  (step) => step.key === "sending_invoice",
);

const PAYMENT_TEXT_ID: Record<string, string> = {
  unpaid: "belum dibayar",
  partial: "dibayar sebagian",
  paid: "tercatat lunas",
};

// Paid but still in the Invoice step: whatever the cause, the start did not happen, and the case
// owner cannot start on_process by hand (the CRM refuses it), so the note sends them to Accounting.
const PAID_STILL_WAITING =
  "Pembayaran sudah tercatat lunas, tetapi kasus ini belum dimulai. Pemilik kasus tidak bisa memulai Processing sendiri: hubungi Accounting. Status pembayaran saat ini: ";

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
  return (
    <p
      role="note"
      data-testid="processing-lock-note"
      className="-mt-3 mb-6 text-xs text-[var(--bz-text-2)]"
    >
      {paid
        ? PAID_STILL_WAITING
        : "Processing dimulai otomatis setelah Accounting mengonfirmasi pembayaran lunas. Status pembayaran saat ini: "}
      <strong className="text-[var(--bz-text-1)]">
        {PAYMENT_TEXT_ID[payment] ?? payment}
      </strong>
      .
    </p>
  );
}
