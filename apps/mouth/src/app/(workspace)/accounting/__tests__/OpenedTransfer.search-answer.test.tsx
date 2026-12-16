/** A pick among the search results keeps its question and Confirm under the results, outside their scroll box (#1545 gate, P1). */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { accountingApi } from "@/lib/api/workspace/accounting.api";
import { OpenedTransfer } from "../_components/OpenedTransfer";
import { candidate, inboxItem } from "./fixtures";

vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ error: vi.fn(), success: vi.fn() }),
}));
vi.mock("@/lib/logger");
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: { confirm: vi.fn(), searchInvoices: vi.fn() },
}));

const noop = vi.fn();
const item = inboxItem({
  amount_idr: 3_300_000,
  description: "TRANSFER CONTOH",
  company_key: "contoh",
  open_candidates: 1,
});
const shorter = candidate({
  invoice_id: 31,
  invoice_number: "INV-031",
  invoice_amount_idr: 3_700_000,
  amount_delta_idr: -400_000,
  reasons: ["Less than the invoice"],
});

describe("a pick among the search results", () => {
  it("keeps its question and Confirm under the results, outside their scroll box", async () => {
    vi.mocked(accountingApi.searchInvoices).mockResolvedValue({
      results: [shorter],
      more: 0,
    });
    render(
      <OpenedTransfer
        situation="choose"
        item={item}
        rowsCount={2}
        candidates={{
          txn_id: item.txn_id,
          transfer_amount_idr: item.amount_idr,
          candidates: [shorter],
          recorded_candidates: [],
        }}
        loading={false}
        failed={false}
        pair={false}
        nothing={false}
        pick={{ txnId: item.txn_id, candidate: shorter, group: "open" }}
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
    expect(screen.getByTestId("cc-cand-31").nextElementSibling).toBe(
      screen.getByTestId("cc-answer"),
    );

    fireEvent.change(screen.getByRole("searchbox"), {
      target: { value: "INV-031" },
    });
    await waitFor(() =>
      expect(
        screen.getByTestId("cc-cand-31").closest(".overflow-y-auto"),
      ).not.toBeNull(),
    );
    const answer = screen.getByTestId("cc-answer");
    expect(answer).toHaveTextContent(/400\.000 less than the invoice/);
    expect(answer.closest(".overflow-y-auto")).toBeNull();
    expect(screen.getAllByTestId("cc-foot")).toHaveLength(1);
    expect(
      screen.getByTestId("cc-foot").closest(".overflow-y-auto"),
    ).toBeNull();
  });
});
