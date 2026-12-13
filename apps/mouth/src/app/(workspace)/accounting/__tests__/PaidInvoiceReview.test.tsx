import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AccountingPage from "../page";

const get = vi.hoisted(() => vi.fn());
const error = vi.hoisted(() => vi.fn());
vi.mock("@/components/ui/toast", () => ({ useToast: () => ({ error }) }));
vi.mock("@/lib/logger");
vi.mock("@/lib/api", () => ({ api: { get } }));
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: {
    getSummary: async () => null,
    getCashout: async () => [],
  },
}));
vi.mock("../_components/ReconciliationInbox", () => ({
  ReconciliationInbox: () => null,
}));
vi.mock("../_components/PaymentProofs", () => ({ PaymentProofs: () => null }));

const row = {
  invoice_id: 11,
  practice_id: 12,
  number: "EX-11",
  gross: 210000,
  issued: "2026-09-07",
  client_notice: "2026-09-09",
  team_notice: null,
  has_credit: false,
  has_cashbook: false,
  has_proof: true,
};

function toggle() {
  fireEvent.click(
    screen.getByRole("button", {
      name: /paid invoices without a recorded amount/i,
    }),
  );
}
beforeEach(() => {
  get.mockReset();
});

describe("paid invoice review without a bank transfer", () => {
  it("reads across dates on demand, opens the matching records and has no collection action", async () => {
    get.mockResolvedValueOnce([row]);
    render(<AccountingPage />);
    expect(get).not.toHaveBeenCalled();
    toggle();
    expect(await screen.findByText("EX-11")).toBeInTheDocument();
    expect(get).toHaveBeenCalledWith("/api/crm/accounting/paid-invoice-review");
    expect(screen.getByText(/All dates · All companies/)).toHaveTextContent(
      "All companies",
    );
    expect(screen.getByText(/Do not request payment/)).toBeInTheDocument();
    expect(screen.getByText(/Client payment email/)).toHaveTextContent(
      "9 Sep 2026",
    );
    expect(screen.getByText(/Team payment email/)).toHaveTextContent(
      "No sent date",
    );
    expect(screen.getByText(/Proof attached/)).toBeInTheDocument();
    expect(screen.getByText(/Rp 210.000/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Open case/ })).toHaveAttribute(
      "href",
      "/process/12",
    );
    expect(
      screen.queryByRole("button", {
        name: /confirm|remind|send|record payment/i,
      }),
    ).toBeNull();
    get.mockResolvedValueOnce({
      invoice_id: 11,
      practice_id: 12,
      issued: row.issued,
      confirmations: 0,
      undone: 0,
      proofs: [],
      related: [],
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Check invoice records" }),
    );
    expect(await screen.findByText(/First issued/)).toHaveTextContent(
      "7 Sep 2026",
    );
    expect(get).toHaveBeenLastCalledWith(
      "/api/crm/accounting/invoice-evidence/11",
    );
  });
  it("keeps a newer empty result when an old read finishes late", async () => {
    let finish!: (rows: (typeof row)[]) => void;
    get
      .mockReturnValueOnce(
        new Promise((resolve) => {
          finish = resolve;
        }),
      )
      .mockResolvedValueOnce([]);
    render(<AccountingPage />);
    toggle();
    toggle();
    toggle();
    expect(await screen.findByText(/No records to check/)).toBeInTheDocument();
    await act(async () => {
      finish([row]);
    });
    expect(screen.queryByText("EX-11")).toBeNull();
    expect(screen.getByText(/No records to check/)).toBeInTheDocument();
  });
  it("an unavailable read never presents a clean list", async () => {
    get.mockRejectedValueOnce(new Error("unavailable"));
    render(<AccountingPage />);
    toggle();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not load",
    );
    expect(screen.queryByText(/No records to check/)).toBeNull();
  });
});
