/** Each candidate row says its reasons with its own numbers: the call site passes the candidate. Data is invented. */
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { OpenedTransfer } from "../_components/OpenedTransfer";
import { candidate, inboxItem } from "./fixtures";

vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ error: vi.fn(), success: vi.fn() }),
}));

const noop = vi.fn();

it("says each row's reasons with that row's own numbers", () => {
  const item = inboxItem({
    amount_idr: 3_920_000,
    company_key: "contoh",
    open_candidates: 3,
  });
  render(
    <OpenedTransfer
      situation="choose"
      item={item}
      rowsCount={2}
      candidates={{
        txn_id: item.txn_id,
        transfer_amount_idr: item.amount_idr,
        candidates: [
          candidate({
            invoice_id: 41,
            invoice_amount_idr: 4_000_500,
            amount_delta_idr: -80_500,
            reasons: ["matches amount net of PPh23 (withheld ~80000 IDR)"],
          }),
          candidate({
            invoice_id: 42,
            invoice_amount_idr: 4_960_000,
            paid_idr: 1_000_000,
            amount_delta_idr: -40_000,
            reasons: ["FX difference \u221240.000"],
          }),
          candidate({
            invoice_id: 43,
            invoice_amount_idr: 10_000_000,
            paid_idr: 4_000_000,
            amount_delta_idr: -2_080_000,
            reasons: ["possible partial payment (transfer < invoice)"],
          }),
        ],
        recorded_candidates: [],
      }}
      loading={false}
      failed={false}
      pair={false}
      nothing={false}
      pick={null}
      locked={false}
      rowError={null}
      onRetry={noop}
      onChooseAnother={noop}
      onPick={noop}
      onLink={noop}
      onSkip={noop}
      onClassify={noop}
      onConfirmed={noop}
      exclusive={(write) => write()}
    />,
  );
  expect(screen.getByTestId("cc-reasons-41")).toHaveTextContent(
    /^Rp\s?80\.500 less: the tax the client keeps \(PPh\)$/,
  );
  expect(screen.getByTestId("cc-reasons-42")).toHaveTextContent(
    /^Rp 40\.000 less than what is left: a small difference$/,
  );
  expect(screen.getByTestId("cc-reasons-43")).toHaveTextContent(
    /^Less than what is left on the invoice$/,
  );
});
