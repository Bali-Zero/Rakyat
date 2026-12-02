import { vi } from "vitest";
import type { MatchCandidate } from "@/lib/api/workspace/accounting.api";
import { OpenedTransfer } from "../_components/OpenedTransfer";
import { inboxItem } from "./fixtures";

/** Exercise the real inline review with an already ranked synthetic invoice. */
export function PaymentPanelFixture({
  txn,
  candidate,
  historical = false,
}: {
  txn: {
    id: number;
    amount_idr: number;
    description: string;
    txn_date: string;
  };
  candidate: MatchCandidate;
  historical?: boolean;
}) {
  const noop = vi.fn();
  return (
    <OpenedTransfer
      item={inboxItem({ ...txn, txn_id: txn.id, suggestion: candidate })}
      situation="confirm"
      rowsCount={1}
      candidates={{
        txn_id: txn.id,
        transfer_amount_idr: txn.amount_idr,
        candidates: [candidate],
        recorded_candidates: [],
      }}
      pair
      nothing={false}
      loading={false}
      failed={false}
      locked={false}
      pick={{ txnId: txn.id, candidate, group: "open" }}
      rowError={null}
      onRetry={noop}
      onChooseAnother={noop}
      onPick={noop}
      onSkip={noop}
      onLink={noop}
      onClassify={noop}
      onConfirmed={noop}
      exclusive={(write) => write()}
      historical={historical}
    />
  );
}
