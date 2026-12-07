import { getStatusColumn } from "@/components/process/kanban-colors";

const PAYMENT_TEXT_ID: Record<string, string> = {
  unpaid: "belum dibayar",
  partial: "sebagian",
};

export interface DoneLockNoteProps {
  status: string | null | undefined;
  paymentStatus: string | null | undefined;
}

/**
 * Why a practice in process cannot be marked Done, in words on the page: the
 * Final delivery card (the only way to Done) appears only once Accounting has
 * recorded the practice as paid. Drawn exactly when the page hides that card
 * for payment — a process status (on_process, in_progress, submitted_to_gov,
 * approved, and the legacy `active`) with a payment that is not `paid`. A
 * note, not a button: the payment rule itself is Accounting's.
 */
export function DoneLockNote({ status, paymentStatus }: DoneLockNoteProps) {
  if (!status || getStatusColumn(status) !== "on_process") return null;
  if (paymentStatus === "paid") return null;
  const payment = paymentStatus?.trim() || "unpaid";
  return (
    <p
      role="note"
      data-testid="done-lock-note"
      className="mb-6 text-xs text-[var(--bz-text-2)]"
    >
      Done terbuka setelah Accounting mencatat lunas. Status pembayaran saat
      ini:{" "}
      <strong className="text-[var(--bz-text-1)]">
        {PAYMENT_TEXT_ID[payment] ?? payment}
      </strong>
      .
    </p>
  );
}
