"use client";

/** Proofs attached to an opened transfer: who sent each and when, read-only. Silent when there are none or the read fails. */

import { useEffect, useState } from "react";
import { api } from "@/lib/api";

interface Sent {
  id: number;
  sender: string | null;
  posted_at: string;
}
const DAY = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Makassar",
  day: "numeric",
  month: "short",
  year: "numeric",
});

export function TransferProofs({ txnId }: { txnId: number }) {
  const [sent, setSent] = useState<Sent[]>([]);
  useEffect(() => {
    let alive = true;
    setSent([]);
    Promise.resolve(
      api.get<Sent[]>(
        `/api/crm/accounting/payment-proofs/for-transfer/${txnId}`,
      ),
    )
      .then((rows) => {
        if (alive && Array.isArray(rows)) setSent(rows);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [txnId]);
  if (sent.length === 0) return null;
  return (
    <div
      data-testid="transfer-proofs"
      className="text-sm text-[var(--cc-tx-2)]"
    >
      {sent.map((p) => (
        <p key={p.id}>
          Proof sent by {p.sender ?? "someone"} on{" "}
          {DAY.format(new Date(p.posted_at))}
        </p>
      ))}
    </div>
  );
}
