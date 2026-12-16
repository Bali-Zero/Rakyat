import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ccFull } from "./ccFormat";
import { rp } from "./fxDifference";
import { ProofViewer } from "./ProofViewer";

type Proof = { id: number; day: string; pdf: boolean };
type Evidence = {
  invoice_id: number;
  practice_id: number;
  issued: string | null;
  reminded: string | null;
  paid_waiting: boolean;
  owner_conflict: boolean;
  withholding: number | null;
  confirmations: number;
  undone: number;
  last_undo: string | null;
  bank: {
    account: string;
    first_day: string | null;
    last_day: string | null;
  } | null;
  proofs: Proof[];
  related: {
    number: string | null;
    issued: string | null;
    gross: number;
    holder: "same" | "different" | null;
  }[];
  more: boolean;
};

type Selection = { invoiceId: number; practiceId: number; live: () => boolean };
const LINK = "min-h-11 text-sm font-medium underline underline-offset-4";

export function InvoiceEvidence(selection: Selection) {
  const [open, setOpen] = useState(false);
  return (
    <div className="min-w-0 text-sm [overflow-wrap:anywhere]">
      <button
        type="button"
        aria-expanded={open}
        className={LINK}
        onClick={() => {
          if (selection.live()) setOpen(!open);
        }}
      >
        {open ? "Hide invoice records" : "Check invoice records"}
      </button>
      {open && <Records {...selection} />}
    </div>
  );
}

function Records({ invoiceId, practiceId, live }: Selection) {
  const [records, setRecords] = useState<Evidence | "failed" | null>(null);
  const [proof, setProof] = useState<Proof | null>(null);
  useEffect(() => {
    let current = true;
    async function read() {
      try {
        const result = await api.get<Evidence>(
          `/api/crm/accounting/invoice-evidence/${invoiceId}`,
        );
        if (!current) return;
        setRecords(
          result?.invoice_id === invoiceId &&
            result.practice_id === practiceId &&
            Array.isArray(result.related) &&
            Array.isArray(result.proofs)
            ? result
            : "failed",
        );
      } catch {
        if (current) setRecords("failed");
      }
    }
    void read();
    return () => {
      current = false;
    };
  }, [invoiceId, practiceId]);

  if (!records) return <p role="status">Loading invoice records…</p>;
  if (records === "failed")
    return (
      <p role="alert">
        Could not load invoice records. Close and reopen to retry.
      </p>
    );
  const { bank, confirmations, undone } = records;
  return (
    <div className="space-y-2 rounded-lg border border-[var(--cc-hair)] p-3">
      {records.owner_conflict && (
        <p className="font-semibold">
          Could not verify the same client on the invoice and the case. Check
          the client before continuing.
        </p>
      )}
      {records.paid_waiting && (
        <p className="font-semibold">
          Marked paid. The case still waits at the invoice step.
        </p>
      )}
      <p>
        First issued{" "}
        {records.issued ? ccFull(records.issued) : "on an unknown date"}
      </p>
      <p>
        {records.reminded
          ? `Internal reminder sent ${ccFull(records.reminded)}`
          : "No internal reminder recorded"}
      </p>
      {records.withholding != null && records.withholding > 0 && (
        <p>Expected withholding {rp(records.withholding)}</p>
      )}
      <p>
        {confirmations} {confirmations === 1 ? "confirmation" : "confirmations"}{" "}
        on this case · {undone} undone
        {records.last_undo && ` (latest undo ${ccFull(records.last_undo)})`}
      </p>
      <p>
        {bank?.last_day
          ? `${bank.account} · Last bank movement in Kita ${ccFull(bank.last_day)}`
          : "No last bank movement available for the issuing company"}
      </p>
      {records.proofs.map((item) => (
        <button
          key={item.id}
          type="button"
          className={`block ${LINK}`}
          onClick={() => {
            if (live()) setProof(item);
          }}
        >
          View proof from {ccFull(item.day)}
        </button>
      ))}
      {proof && (
        <ProofViewer
          id={proof.id}
          isPdf={proof.pdf}
          who={ccFull(proof.day)}
          onClose={() => {
            if (live()) setProof(null);
          }}
        />
      )}
      {records.related.length > 0 && (
        <div className="space-y-1 border-t border-[var(--cc-hair)] pt-2">
          <p className="font-semibold">
            Other invoices marked unpaid or partly paid for this client
          </p>
          <p>Full amounts across companies. Check each separately.</p>
          {records.related.map((item, index) => (
            <p key={index}>
              {item.number || "No invoice number"} · {rp(item.gross)}
              {item.issued && ` · ${ccFull(item.issued)}`}
              {item.holder === "different" && (
                <strong> · Different family member</strong>
              )}
              {item.holder === "same" && " · Same family member"}
            </p>
          ))}
          {records.more && (
            <p>Showing five invoices, matching amounts first.</p>
          )}
        </div>
      )}
    </div>
  );
}
