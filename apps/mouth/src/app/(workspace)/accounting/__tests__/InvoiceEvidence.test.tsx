import { act, fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { PaymentPanelFixture } from "./PaymentPanelFixture";
import { candidate } from "./fixtures";

const { get, confirm } = vi.hoisted(() => ({ get: vi.fn(), confirm: vi.fn() }));
vi.mock("@/lib/api", () => ({
  api: {
    get: (path: string) =>
      path.includes("/payment-proofs/for-transfer/")
        ? Promise.resolve([])
        : get(path),
  },
}));
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: { confirm },
}));
vi.mock("@/components/ui/toast", () => ({ useToast: () => ({}) }));
vi.mock("@/lib/logger");

const evidence = {
  invoice_id: 11,
  practice_id: 21,
  issued: "2026-01-02",
  reminded: "2026-01-06",
  paid_waiting: true,
  withholding: 10000,
  confirmations: 2,
  undone: 1,
  last_undo: "2026-01-07",
  bank: { account: "Issuer", first_day: "2026-01-03", last_day: "2026-01-12" },
  proofs: [{ id: 8, pdf: false, day: "2026-01-10" }],
  related: [
    {
      number: "INV-B",
      issued: "2026-01-02",
      gross: 500000,
      holder: "different",
    },
  ],
  more: false,
};
function panel(invoice = 11) {
  return (
    <PaymentPanelFixture
      txn={{
        id: 1,
        amount_idr: 500000,
        description: "Transfer",
        txn_date: "2026-01-11",
      }}
      candidate={candidate({ invoice_id: invoice })}
    />
  );
}
function open() {
  fireEvent.click(
    screen.getByRole("button", { name: "Check invoice records" }),
  );
}

describe("evidence in the opened transfer", () => {
  it("makes a single optional read, with no payment or proof mutation", async () => {
    get.mockResolvedValueOnce(evidence);
    render(panel());
    expect(get).not.toHaveBeenCalled();
    open();
    expect(
      await screen.findByText(/Different family member/),
    ).toBeInTheDocument();
    expect(get).toHaveBeenCalledWith("/api/crm/accounting/invoice-evidence/11");
    expect(screen.getByText(/First issued/)).toHaveTextContent("2 Jan 2026");
    expect(screen.getByText(/Internal reminder/)).toHaveTextContent(
      "6 Jan 2026",
    );
    expect(screen.getByText(/Expected withholding/)).toHaveTextContent(
      "Rp 10.000",
    );
    expect(screen.getByText(/Marked paid/)).toBeInTheDocument();
    expect(screen.getByText(/2 confirmations/)).toHaveTextContent("1 undone");
    expect(screen.getByText(/Issuer/)).toHaveTextContent("12 Jan 2026");
    expect(
      screen.getByRole("button", { name: /View proof/ }),
    ).toBeInTheDocument();
    expect(confirm).not.toHaveBeenCalled();
  });
  it("closes for another invoice and discards the first answer", async () => {
    let accept!: (data: typeof evidence) => void;
    get.mockReturnValueOnce(
      new Promise((resolve) => {
        accept = resolve;
      }),
    );
    const { rerender } = render(panel());
    open();
    rerender(panel(12));
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    get.mockResolvedValueOnce({
      ...evidence,
      invoice_id: 12,
      issued: "2026-02-14",
      related: [],
    });
    open();
    expect(await screen.findByText(/First issued/)).toHaveTextContent(
      "14 Feb 2026",
    );
    await act(async () => {
      accept(evidence);
    });
    expect(screen.getByText(/First issued/)).toHaveTextContent("14 Feb 2026");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(
      screen.queryByText(/Different family member/),
    ).not.toBeInTheDocument();
  });

  it("rejects records returned for a different selection", async () => {
    get.mockResolvedValueOnce(evidence);
    render(panel(12));
    open();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not load",
    );
    expect(
      screen.queryByText(/Different family member/),
    ).not.toBeInTheDocument();
  });
});
