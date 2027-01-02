/**
 * The cash book says what its export, its import and a back-dated receipt actually did.
 * Data is invented; the receipt form is replaced by a button that saves "a receipt of a day".
 */

import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import AccountingPage from "../page";
import { periodChoiceFor } from "../_components/receiptPeriod";
import {
  accountingApi,
  type CashoutRow,
} from "@/lib/api/workspace/accounting.api";
import { inboxItem } from "./fixtures";

const toast = vi.hoisted(() => ({
  error: vi.fn(),
  success: vi.fn(),
  toast: vi.fn(),
  dismiss: vi.fn(),
  warning: vi.fn(),
}));
vi.mock("@/components/ui/toast", () => ({ useToast: () => toast }));
vi.mock("@/lib/logger");
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: {
    getSummary: vi.fn(),
    getCashout: vi.fn(),
    getBankTransactions: vi.fn(),
    getReconciliationInbox: vi.fn(),
    getDoneToday: vi.fn(),
    getMatchCandidates: vi.fn(),
    exportSheet: vi.fn(),
    importCashout: vi.fn(),
    getOutgoings: vi.fn(),
    getCompanies: vi.fn(),
  },
}));
// The form is not under test here: each button saves a receipt dated as its name says.
vi.mock("../_components/CashReceiptForm", () => ({
  CashReceiptForm: ({ onDone }: { onDone: (day: string) => void }) => (
    <div>
      <button onClick={() => onDone("2026-10-25")}>save october day</button>
      <button onClick={() => onDone("2026-11-20")}>save november day</button>
      <button onClick={() => onDone("2026-09-10")}>save september day</button>
    </div>
  ),
}));

const api = vi.mocked(accountingApi);

const row = (id: number): CashoutRow =>
  ({
    id,
    movement_date: "2026-11-20",
    week_label: "2026-W47",
    direction: "in",
    type: "invoice_payment",
    amount_idr: 1000000,
    final_price_idr: 1000000,
    client_name: `CONTOH KLIEN ${id}`,
  }) as CashoutRow;

beforeEach(() => {
  vi.resetAllMocks();
  api.getSummary.mockResolvedValue({
    income_idr: 0,
    outgoing_idr: 0,
    net_idr: 0,
    margin_total_idr: 0,
    by_type: [],
  } as never);
  api.getCashout.mockResolvedValue([row(1)]);
  api.getReconciliationInbox.mockResolvedValue([
    inboxItem({ txn_id: 7, description: "CONTOH TRANSFER" }),
  ]);
  api.getBankTransactions.mockResolvedValue([]);
  api.getDoneToday.mockResolvedValue({
    day: "2026-11-18",
    timezone: "Asia/Makassar",
    counts: { confirmed: 0, linked: 0, ignored: 0, total: 0 },
    items: [],
    truncated: false,
  });
  api.getCompanies.mockResolvedValue([]);
  api.getMatchCandidates.mockResolvedValue({
    txn_id: 7,
    transfer_amount_idr: 1,
    candidates: [],
    recorded_candidates: [],
  } as never);
});

const openBook = async () => {
  render(<AccountingPage />);
  await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
  fireEvent.click(screen.getByRole("button", { name: "Open" }));
  await screen.findByText("CONTOH KLIEN 1");
};

describe("Export to Sheets", () => {
  it("says how many rows were written and that they cover every date", async () => {
    api.exportSheet.mockResolvedValue({
      spreadsheet_id: "S",
      rows_exported: 1234,
      updated_cells: 1,
      range: "A1",
    } as never);
    await openBook();
    fireEvent.click(screen.getByRole("button", { name: /Export to Sheets/ }));
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith(
        "Exported to Google Sheets",
        "1234 row(s) written: the whole cash book, every date.",
      ),
    );
  });

  it("a refusal for too many rows says nothing was written and sends the reader to Zero", async () => {
    // The backend's exact 422 detail (routers/accounting.py, EXPORT_MAX_ROWS = 50_000).
    api.exportSheet.mockRejectedValue(
      Object.assign(
        new Error(
          "Too many rows to export at once (more than 50000). Nothing was written; export one week at a time.",
        ),
        { statusCode: 422 },
      ),
    );
    await openBook();
    fireEvent.click(screen.getByRole("button", { name: /Export to Sheets/ }));
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Export failed",
        "There are too many rows to export at once, so nothing was written. Tell Zero.",
      ),
    );
  });

  it("a failed export shows its sentence, keeps the table and switches the button back on", async () => {
    api.exportSheet.mockRejectedValue(
      Object.assign(
        new Error("ACCOUNTING_EXPORT_SHEET_ID is not configured."),
        { statusCode: 503 },
      ),
    );
    await openBook();
    const button = screen.getByRole("button", { name: /Export to Sheets/ });
    fireEvent.click(button);
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Export failed",
        "Export to Google Sheets is not ready. Ask Zero.",
      ),
    );
    expect(toast.success).not.toHaveBeenCalled();
    expect(screen.getByText("CONTOH KLIEN 1")).toBeInTheDocument();
    await waitFor(() => expect(button).toBeEnabled());
  });

  it("a failure the screen has no sentence for never shows the server's own words", async () => {
    api.exportSheet.mockRejectedValue(new Error("psycopg trace: relation x"));
    await openBook();
    fireEvent.click(screen.getByRole("button", { name: /Export to Sheets/ }));
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Export failed",
        "Export failed. The Google Sheet may not be ready yet; ask Zero.",
      ),
    );
  });

  it("is switched off while the export runs, so a double click sends one", async () => {
    let finish: (v: unknown) => void = () => {};
    api.exportSheet.mockReturnValue(new Promise((r) => (finish = r)) as never);
    await openBook();
    const button = screen.getByRole("button", { name: /Export to Sheets/ });
    fireEvent.click(button);
    await waitFor(() => expect(button).toBeDisabled());
    fireEvent.click(button);
    expect(api.exportSheet).toHaveBeenCalledTimes(1);
    finish({ rows_exported: 1 });
    await waitFor(() => expect(button).toBeEnabled());
  });
});

describe("Import cashout PDF and the load", () => {
  it("a refused import shows its sentence and the cash book stays", async () => {
    api.importCashout.mockRejectedValue(
      Object.assign(new Error("internal parse trace"), { statusCode: 422 }),
    );
    const { container } = render(<AccountingPage />);
    await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    await screen.findByText("CONTOH KLIEN 1");
    const input = container.querySelector(
      'input[accept="application/pdf,.pdf"]',
    ) as HTMLInputElement;
    fireEvent.change(input, {
      target: {
        files: [new File(["x"], "contoh.pdf", { type: "application/pdf" })],
      },
    });
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Import failed",
        "Import failed. Is this a GABUNGAN cashout PDF? Check the file and try again.",
      ),
    );
    expect(toast.success).not.toHaveBeenCalled();
    expect(screen.getByText("CONTOH KLIEN 1")).toBeInTheDocument();
  });

  it("a cash book that cannot be loaded says so and stops loading", async () => {
    api.getSummary.mockRejectedValue(new Error("boom"));
    render(<AccountingPage />);
    await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Failed to load accounting",
        "Please try again",
      ),
    );
    await waitFor(() =>
      expect(screen.queryByText(/Loading the cash book/)).toBeNull(),
    );
  });
});

describe("A cash receipt dated outside the period shown", () => {
  const record = async (name: string) => {
    render(<AccountingPage />);
    await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
    fireEvent.click(
      screen.getByRole("button", { name: "Record cash received" }),
    );
    fireEvent.click(await screen.findByRole("button", { name }));
    await screen.findByRole("heading", { name: "Cash book" });
  };

  it("says it was recorded on that day and is outside the period, with a button to that period", async () => {
    await record("save october day");
    expect(screen.getByTestId("receipt-outside-period")).toHaveTextContent(
      "Saved. The receipt is recorded on 2026-10-25, which is outside the period shown, so it is not in the list below.",
    );
    expect(
      screen.getByRole("button", { name: "Show October 2026" }),
    ).toBeInTheDocument();
  });

  it("the button switches to that period and the line goes", async () => {
    await record("save october day");
    fireEvent.click(screen.getByRole("button", { name: "Show October 2026" }));
    await waitFor(() =>
      expect(screen.getByLabelText("Period")).toHaveValue("october"),
    );
    await screen.findByRole("heading", { name: "Cash book" });
    expect(screen.queryByTestId("receipt-outside-period")).toBeNull();
  });

  it("a day before October offers all dates", async () => {
    await record("save september day");
    expect(
      screen.getByRole("button", { name: "Show All dates (history)" }),
    ).toBeInTheDocument();
  });

  it("a day inside the period says nothing", async () => {
    await record("save november day");
    expect(screen.queryByTestId("receipt-outside-period")).toBeNull();
  });

  it.each(["2026-11", "2026-12"])("checks a saved receipt against the selected month %s", async (month) => {
    vi.setSystemTime(new Date("2027-01-02T00:00:00Z"));
    try {
      render(<AccountingPage />);
      await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
      fireEvent.change(screen.getByLabelText("Period"), { target: { value: `month-${month}` } });
      await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
      fireEvent.click(screen.getByRole("button", { name: "Record cash received" }));
      fireEvent.click(await screen.findByRole("button", { name: "save november day" }));
      await screen.findByRole("heading", { name: "Cash book" });
      if (month === "2026-11") {
        expect(screen.queryByTestId("receipt-outside-period")).toBeNull();
      } else {
        expect(screen.getByTestId("receipt-outside-period")).toHaveTextContent("2026-11-20");
      }
    } finally {
      vi.useRealTimers();
    }
  });

  it("under All dates nothing is outside", async () => {
    render(<AccountingPage />);
    await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
    fireEvent.change(screen.getByLabelText("Period"), {
      target: { value: "archive" },
    });
    await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
    fireEvent.click(
      screen.getByRole("button", { name: "Record cash received" }),
    );
    fireEvent.click(
      await screen.findByRole("button", { name: "save october day" }),
    );
    await screen.findByRole("heading", { name: "Cash book" });
    expect(screen.queryByTestId("receipt-outside-period")).toBeNull();
  });

  it("the line is gone when the cash book is opened again after Record cash received", async () => {
    await record("save october day");
    expect(screen.getByTestId("receipt-outside-period")).toBeInTheDocument();
    fireEvent.click(
      screen.getByRole("button", { name: "Record cash received" }),
    );
    fireEvent.click(await screen.findByTestId("back-to-centre"));
    fireEvent.click(await screen.findByRole("button", { name: "Open" }));
    await screen.findByText("CONTOH KLIEN 1");
    expect(screen.queryByTestId("receipt-outside-period")).toBeNull();
  });
});

describe("periodChoiceFor", () => {
  it.each([
    ["2026-11-01", "since-november"],
    ["2026-10-31", "october"],
    ["2026-10-01", "october"],
    ["2026-09-30", "archive"],
  ])("%s belongs to %s", (day, choice) => {
    expect(periodChoiceFor(day)).toBe(choice);
  });
});
