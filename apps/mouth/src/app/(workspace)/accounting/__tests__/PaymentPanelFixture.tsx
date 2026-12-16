import { vi } from "vitest";
import type { MatchCandidate } from "@/lib/api/workspace/accounting.api";
import { OpenedTransfer } from "../_components/OpenedTransfer";
import { inboxItem } from "./fixtures";

/** Exercise the real inline review with an already ranked synthetic invoice. */
export function PaymentPanelFixture({
  txn,
  candidate,
  suggestion = candidate,
  group = "open",
  exclusive = (write) => write(),
  onInvoiceChanged,
  onLink,
  epoch = 0,
}: {
  txn: {
    id: number;
    amount_idr: number;
    description: string;
    txn_date: string;
  };
  candidate: MatchCandidate;
  suggestion?: MatchCandidate | null;
  group?: "open" | "recorded";
  exclusive?: (write: () => Promise<unknown>) => Promise<unknown>;
  onInvoiceChanged?: (message: string, invoiceId: number) => void;
  onLink?: (sendEmails?: boolean) => void;
  epoch?: number;
}) {
  const noop = vi.fn();
  return (
    <OpenedTransfer
      item={inboxItem({
        ...txn,
        txn_id: txn.id,
        company_key: "example",
        suggestion,
      })}
      company={{
        key: "example",
        company_name: "PT Example Receiver",
        bank_name: null,
        account_number: null,
        data_through: null,
        statements: 1,
        to_reconcile: 1,
      }}
      situation="confirm"
      rowsCount={1}
      candidates={{
        txn_id: txn.id,
        transfer_amount_idr: txn.amount_idr,
        candidates: group === "open" ? [candidate] : [],
        recorded_candidates: group === "recorded" ? [candidate] : [],
      }}
      pair
      nothing={false}
      loading={false}
      failed={false}
      locked={false}
      pick={{ txnId: txn.id, candidate, group }}
      rowError={null}
      onRetry={noop}
      onChooseAnother={noop}
      onPick={noop}
      onSkip={noop}
      onLink={onLink ?? noop}
      onClassify={noop}
      onConfirmed={noop}
      exclusive={exclusive}
      onInvoiceChanged={onInvoiceChanged}
      epoch={epoch}
    />
  );
}
