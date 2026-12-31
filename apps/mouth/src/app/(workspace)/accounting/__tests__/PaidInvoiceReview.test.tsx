import { readFileSync } from "node:fs";
import { join } from "node:path";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AccountingPage from "../page";

const get = vi.hoisted(() => vi.fn());
const error = vi.hoisted(() => vi.fn());
vi.mock("@/components/ui/toast", () => ({ useToast: () => ({ error }) }));
vi.mock("@/lib/logger");
vi.mock("@/lib/api", () => ({ api: { get, getProfile: async () => null } }));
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

it("names both review regions and clears the sticky header for each focus target", async () => {
  const style = document.createElement("style");
  style.textContent = readFileSync(
    join(process.cwd(), "src/app/(workspace)/accounting/control-centre.css"),
    "utf8",
  );
  document.head.append(style);
  try {
    get.mockResolvedValue([row]);
    render(<AccountingPage />);
    for (const name of [
      "Paid invoices without a recorded amount",
      "Payment notices for cases in progress",
    ]) {
      const region = screen.getByRole("region", { name });
      const panel = within(region);
      const toggle = panel.getByRole("button");
      fireEvent.click(toggle);
      const link = await panel.findByRole("link");
      const details = panel.getByRole("button", {
        name: "Check invoice records",
      });
      for (const target of [region, toggle, link, details]) {
        expect(getComputedStyle(target).scrollMarginTop).toBe(
          "calc(var(--bz-header-height, 48px) + 0.5rem)",
        );
      }
    }
  } finally {
    style.remove();
  }
});

describe("paid invoice review without a bank transfer", () => {
  it("reads across dates on demand, opens the matching records and has no collection action", async () => {
    get.mockResolvedValueOnce([row]);
    render(<AccountingPage />);
    expect(get).not.toHaveBeenCalled();
    toggle();
    expect(await screen.findByText("EX-11")).toBeInTheDocument();
    expect(get).toHaveBeenCalledWith("/api/crm/accounting/paid-invoice-review");
    expect(
      screen.getByRole("button", {
        name: /paid invoices without a recorded amount/i,
      }),
    ).toHaveTextContent("All dates · All companies");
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

describe("payment notices for cases in progress", () => {
  const button = () =>
    screen.getByRole("button", {
      name: /payment notices for cases in progress/i,
    });
  const notice = {
    ...row,
    invoice_id: 21,
    practice_id: 23,
    number: "EX-21",
    has_proof: false,
  };

  it("keeps the invoice step separate and shows what a sent email can establish", async () => {
    get.mockResolvedValueOnce([notice]).mockResolvedValueOnce([row]);
    render(<AccountingPage />);
    expect(button()).toHaveAttribute("aria-expanded", "false");
    expect(get).not.toHaveBeenCalled();
    fireEvent.click(button());
    expect(await screen.findByText("EX-21")).toBeVisible();
    expect(get).toHaveBeenCalledExactlyOnceWith(
      "/api/crm/accounting/in-process-payment-review",
    );
    toggle();
    expect(await screen.findByText("EX-11")).toBeVisible();
    const panel = within(button().closest("section")!);
    expect(panel.queryByText("EX-11")).toBeNull();
    expect(panel.getByText(/does not prove receipt of funds/)).toBeVisible();
    expect(panel.getByText(/Do not request payment/)).toBeVisible();
    expect(panel.getByText(/Client payment email/)).toHaveTextContent(
      "9 Sep 2026",
    );
    expect(panel.getByRole("link")).toHaveAttribute("href", "/process/23");
    expect(panel.getAllByRole("button")).toHaveLength(2);
    fireEvent.click(
      panel.getByRole("button", { name: "Check invoice records" }),
    );
    expect(get).toHaveBeenLastCalledWith(
      "/api/crm/accounting/invoice-evidence/21",
    );
    fireEvent.click(button());
    expect(screen.queryByText("EX-21")).toBeNull();
    expect(screen.getByText("EX-11")).toBeVisible();
  });

  it("distinguishes a failed notice review from an empty review on retry", async () => {
    get.mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce([]);
    render(<AccountingPage />);
    fireEvent.click(button());
    expect(await screen.findByRole("alert")).toBeVisible();
    fireEvent.click(button());
    fireEvent.click(button());
    expect(await screen.findByText(/No records to check/)).toBeVisible();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
