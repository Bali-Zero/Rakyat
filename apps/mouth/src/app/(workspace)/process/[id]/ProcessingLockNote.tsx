import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";
import { getCapabilities } from "@/lib/api/hr/hr";
import {
  acceptResponse,
  isSameIdentity,
  readSessionIdentity,
  type SessionIdentity,
} from "@/lib/auth/session-identity";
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

type StartProps = {
  practiceId: number;
  clientId: number;
  identity: SessionIdentity;
  onStarted: () => void;
};
type Review = {
  practice_id: number;
  client_id: number;
  invoice_number: string;
  review_key: string;
};

function PaidStart({ practiceId, clientId, identity, onStarted }: StartProps) {
  const url = `/api/crm/accounting/practices/${practiceId}/start`;
  const [review, setReview] = useState<Review | null>(null);
  const [message, setMessage] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const sent = useRef(false);

  useEffect(() => {
    let active = true;
    async function load() {
      const access = await getCapabilities();
      if (
        !active ||
        !access.accounting_admin ||
        !isSameIdentity(readSessionIdentity(), identity)
      )
        return;
      try {
        const response = await api.requestWithCredential<Review | null>(
          url + "-review",
        );
        if (!active || !acceptResponse(response, identity)) return;
        const data = response.data;
        if (!data) {
          setMessage(
            "Accounting perlu memeriksa pelunasan dan kecocokan faktur sebelum memulai kasus ini.",
          );
        } else if (
          data.practice_id === practiceId &&
          data.client_id === clientId &&
          data.invoice_number &&
          /^[a-f0-9]{64}$/.test(data.review_key)
        ) {
          setReview(data);
        } else {
          setMessage("Data faktur berubah. Muat ulang halaman.");
        }
      } catch {
        if (active)
          setMessage("Pemeriksaan pembayaran gagal. Muat ulang halaman.");
      }
    }
    void load().catch(() => {
      /* Access unknown: keep the owner guidance. */
    });
    return () => {
      active = false;
    };
  }, [url, practiceId, clientId, identity]);

  async function start() {
    if (sent.current || !review || !confirming) return;
    if (!isSameIdentity(readSessionIdentity(), identity)) {
      setMessage("Sesi berubah. Muat ulang halaman.");
      return;
    }
    sent.current = true;
    setBusy(true);
    try {
      const result = await api.requestWithCredential<{
        practice_id: number;
        status: string;
      }>(url, {
        method: "POST",
        body: JSON.stringify({ review_key: review.review_key }),
      });
      if (
        !acceptResponse(result, identity) ||
        result.data.practice_id !== practiceId ||
        result.data.status !== "on_process"
      )
        throw new Error("Unconfirmed start");
      onStarted();
    } catch (error) {
      setMessage(
        error instanceof ApiError && error.status === 409
          ? "Kasus atau pembayarannya berubah. Muat ulang halaman untuk memeriksa status terbaru."
          : "Status belum dapat dipastikan. Muat ulang halaman sebelum mencoba lagi.",
      );
    } finally {
      setBusy(false);
    }
  }

  if (message)
    return (
      <p role="alert" className="mb-4 text-sm">
        {message}
      </p>
    );
  if (!review) return <PaidNote />;
  return (
    <section
      aria-label="Accounting"
      className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--bz-border)] bg-[var(--bz-card)] p-4"
    >
      <div className="min-w-0 flex-1 basis-64 text-sm">
        <p className="break-words font-semibold">
          Faktur {review.invoice_number} sudah lunas.
        </p>
        <p className="mt-1 text-[var(--bz-text-2)]">
          {confirming ? `Mulai Processing untuk kasus #${practiceId}? ` : ""}
          Pembayaran tetap tercatat. Tidak ada email yang dikirim.
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        {confirming && (
          <Button
            type="button"
            variant="outline"
            disabled={busy}
            onClick={() => setConfirming(false)}
          >
            Batal
          </Button>
        )}
        <Button
          type="button"
          disabled={busy}
          onClick={confirming ? start : () => setConfirming(true)}
        >
          {busy ? "Memulai…" : confirming ? "Ya, mulai" : "Mulai Processing"}
        </Button>
      </div>
    </section>
  );
}

function PaidNote() {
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

export interface ProcessingLockNoteProps {
  start?: StartProps;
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
  start,
}: ProcessingLockNoteProps) {
  if (currentStepIndex(status) !== INVOICE_STEP) return null;
  const payment = paymentStatus?.trim() || "unpaid";
  const paid = payment === "paid";
  if (paid) {
    return start && status === "sending_invoice" ? (
      <PaidStart
        key={JSON.stringify([
          start.practiceId,
          start.clientId,
          start.identity.sub,
          start.identity.epoch,
        ])}
        {...start}
      />
    ) : (
      <PaidNote />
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
