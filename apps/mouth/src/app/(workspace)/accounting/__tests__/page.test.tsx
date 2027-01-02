/**
 * Accounting page smoke: both tabs render, the cashout import control is intact,
 * and the inbox carries the bank statement card. Data is invented.
 */

import { act, render, screen, fireEvent, within } from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import AccountingPage from "../page";
import { monthEnd } from "../_components/accountingPeriod";
import {
  accountingApi,
  type CashoutRow,
} from "@/lib/api/workspace/accounting.api";
import { importFixture, inboxItem, previewFixture } from "./fixtures";

// Stable identities: the page's load callbacks depend on them.
const toast = vi.hoisted(() => ({ error: vi.fn(), success: vi.fn(), toast: vi.fn(), dismiss: vi.fn(), warning: vi.fn() }));
vi.mock("@/components/ui/toast", () => ({ useToast: () => toast }));
vi.mock("@/lib/logger");
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: {
    getSummary: vi.fn(),
    getCashout: vi.fn(),
    countCashout: vi.fn(),
    getBankTransactions: vi.fn(),
    getReconciliationInbox: vi.fn(),
    getDoneToday: vi.fn(),
    linkRecorded: vi.fn(),
    ignoreTransaction: vi.fn(),
    reopenTransaction: vi.fn(),
    getMatchCandidates: vi.fn(),
    confirm: vi.fn(),
    exportSheet: vi.fn(),
    importCashout: vi.fn(),
    previewBankStatement: vi.fn(),
    importBankStatement: vi.fn(),
    getOutgoings: vi.fn(),
    getCompanies: vi.fn(),
  },
}));

const api = vi.mocked(accountingApi);

const expectDesktopClassTokens = (
  element: HTMLElement,
  expected: string[],
) => {
  const desktop = element.className
    .split(/\s+/)
    .filter(Boolean)
    .filter((token) => !token.startsWith("max-sm:"))
    .sort();
  expect(desktop).toEqual([...expected].sort());
};

const OUTLINE_BUTTON_BASE_CLASSES = [
  "inline-flex",
  "items-center",
  "justify-center",
  "gap-2",
  "whitespace-nowrap",
  "rounded-md",
  "text-sm",
  "font-medium",
  "transition-colors",
  "focus-visible:outline-none",
  "disabled:pointer-events-none",
  "disabled:opacity-50",
  "[&_svg]:pointer-events-none",
  "[&_svg]:size-4",
  "[&_svg]:shrink-0",
  "border",
  "border-[var(--border)]",
  "bg-transparent",
  "shadow-sm",
  "hover:bg-[var(--background-elevated)]",
  "hover:text-[var(--foreground)]",
  "h-9",
  "px-4",
  "py-2",
];

const cashoutRow = (id: number, extra: Partial<CashoutRow>): CashoutRow => ({
  id,
  movement_date: "2026-06-25",
  week_label: "2026-W26",
  direction: "in",
  type: "invoice_payment",
  amount_idr: 1000000,
  pnbp_idr: 0,
  urgent_idr: 0,
  rptka_imta_idr: 0,
  margin_idr: 0,
  final_price_idr: 1000000,
  original_currency: null,
  original_amount: null,
  fx_rate: null,
  fx_date: null,
  pph_withheld_idr: 0,
  bank_fee_idr: 0,
  linked_practice_id: null,
  linked_invoice_id: null,
  category: null,
  description: null,
  counterparty: null,
  payment_method: null,
  recorded_by: null,
  recorded_at: null,
  reversed_by_id: null,
  client_name: `CONTOH KLIEN ${id}`,
  ...extra,
});

beforeEach(() => {
  vi.resetAllMocks();
  api.getSummary.mockResolvedValue({
    income_idr: 0,
    outgoing_idr: 0,
    net_idr: 0,
    margin_total_idr: 0,
    by_type: [],
  } as never);
  api.getCashout.mockResolvedValue([]);
  api.getReconciliationInbox.mockResolvedValue([
    inboxItem({ txn_id: 7, description: "CONTOH TRANSFER" }),
  ]);
  api.getBankTransactions.mockResolvedValue([
    { id: 1, txn_date: "2026-11-16" } as never,
  ]);
  api.getDoneToday.mockResolvedValue({
    day: "2026-11-18",
    timezone: "Asia/Makassar",
    counts: { confirmed: 0, linked: 0, ignored: 0, total: 0 },
    items: [],
    truncated: false,
  });
  api.getCompanies.mockResolvedValue([
    { key: "test", company_name: "Test company", bank_name: null, account_number: null, data_through: null, statements: 0, to_reconcile: 0 },
  ]);
  api.getMatchCandidates.mockImplementation(async (id) => ({
    txn_id: id,
    transfer_amount_idr: 500000,
    candidates: [],
    recorded_candidates: [],
  }));
});

describe("AccountingPage", () => {
  it("gives the Period select a phone-safe field size without changing its desktop classes", async () => {
    render(<AccountingPage />);
    await screen.findByRole("heading", { name: "CONTOH TRANSFER" });

    const select = screen.getByLabelText("Period");
    expect(select).toHaveClass("max-sm:min-h-11", "max-sm:text-base");
    expectDesktopClassTokens(select, [
      "rounded",
      "border",
      "border-[var(--bz-border)]",
      "bg-[var(--bz-card)]",
      "px-2",
      "py-1",
    ]);
  });

  it("gives Back to Accounting a phone tap height without changing its desktop classes", async () => {
    render(<AccountingPage />);
    await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    await screen.findByRole("heading", { name: "Cash book" });

    const back = screen.getByRole("button", { name: "Back to Accounting" });
    expect(back).toHaveClass("max-sm:min-h-11");
    expectDesktopClassTokens(back, [
      "inline-flex",
      "items-center",
      "gap-1.5",
      "text-sm",
      "font-semibold",
      "text-[var(--bz-text-2)]",
      "hover:text-[var(--bz-text-1)]",
    ]);
  });

  it("wraps the cash book header and action group only on phones", async () => {
    render(<AccountingPage />);
    await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    const heading = await screen.findByRole("heading", { name: "Cash book" });

    const titleGroup = heading.parentElement as HTMLElement;
    const header = titleGroup.parentElement as HTMLElement;
    const record = screen.getByRole("button", { name: "Record cash received" });
    const importButton = screen.getByRole("button", { name: "Import Cashout PDF" });
    const exportButton = screen.getByRole("button", {
      name: "Export to Sheets (all dates)",
    });
    const actionGroup = importButton.parentElement as HTMLElement;

    expect(header).toHaveClass("max-sm:flex-wrap", "max-sm:gap-3");
    expectDesktopClassTokens(header, ["flex", "items-center", "justify-between"]);
    expect(actionGroup).toHaveClass(
      "max-sm:w-full",
      "max-sm:flex-wrap",
      "max-sm:gap-2",
    );
    expectDesktopClassTokens(actionGroup, ["flex", "items-center", "gap-2"]);
    expect(Array.from(header.children)).toEqual([
      titleGroup,
      record,
      actionGroup,
    ]);
    expect(Array.from(actionGroup.children)).toEqual([
      expect.any(HTMLInputElement),
      importButton,
      exportButton,
    ]);
  });

  it("gives each cash book action a phone tap height without changing its desktop classes", async () => {
    render(<AccountingPage />);
    await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    await screen.findByRole("heading", { name: "Cash book" });

    for (const name of [
      "Record cash received",
      "Import Cashout PDF",
      "Export to Sheets (all dates)",
    ]) {
      const button = screen.getByRole("button", { name });
      expect(button).toHaveClass("max-sm:min-h-11");
      expectDesktopClassTokens(button, OUTLINE_BUTTON_BASE_CLASSES);
    }
  });

  it("opens on everything since November and keeps the original shortcuts", async () => {
    render(<AccountingPage />);
    await screen.findByRole("heading", {name:"CONTOH TRANSFER"});
    const select = screen.getByLabelText("Period") as HTMLSelectElement;
    expect(Array.from(select.options).filter((o) => !o.value.startsWith("month-")).map((o) => o.textContent)).toEqual([
      "From November 2026",
      "October 2026",
      "All dates (history)",
    ]);
    expect(select.selectedOptions[0].textContent).toBe("From November 2026");
    const since = { since: "2026-11-01" };
    expect(api.getReconciliationInbox).toHaveBeenCalledWith(1000, since);
    expect(api.getDoneToday).toHaveBeenCalledWith(since);
    expect(api.getCompanies).toHaveBeenCalledWith(since);
    expect(api.getCashout).toHaveBeenCalledWith({ limit: 200, period: since });
    expect(api.getSummary).toHaveBeenCalledWith({ periodStart: "2026-11-01" });
  });

  it.each([
    ["2027-02-01", "2027-02-28"],
    ["2028-02-01", "2028-02-29"],
    ["2026-12-01", "2026-12-31"],
  ])("ends the summary on the last day of %s", (start, end) => {
    expect(monthEnd(start)).toBe(end);
  });

  it("offers the Bali month at the year boundary and scopes the whole cash book", async () => {
    vi.setSystemTime(new Date("2026-12-31T16:01:00Z"));
    try {
      render(<AccountingPage />);
      await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
      const select = screen.getByLabelText("Period") as HTMLSelectElement;
      expect(Array.from(select.options).map((o) => o.textContent)).toEqual([
        "From November 2026", "January 2027", "December 2026", "November 2026",
        "October 2026", "All dates (history)",
      ]);
      for (const [month, end] of [["2026-12", "31"], ["2026-11", "30"]]) {
        fireEvent.change(screen.getByLabelText("Period"), {
          target: { value: `month-${month}` },
        });
        await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
        const period = { month: `${month}-01` };
        expect(api.getReconciliationInbox).toHaveBeenLastCalledWith(1000, period);
        expect(api.getCompanies).toHaveBeenLastCalledWith(period);
        expect(api.getDoneToday).toHaveBeenLastCalledWith(period);
        expect(api.getCashout).toHaveBeenLastCalledWith({ limit: 200, period });
        expect(api.countCashout).toHaveBeenLastCalledWith({ period });
        expect(api.getSummary).toHaveBeenLastCalledWith({
          periodStart: `${month}-01`,
          periodEnd: `${month}-${end}`,
        });
      }
    } finally {
      vi.useRealTimers();
    }
  });

  it("October sends that one month and All dates sends no period", async () => {
    render(<AccountingPage />);
    await screen.findByRole("heading", {name:"CONTOH TRANSFER"});
    fireEvent.change(screen.getByLabelText("Period"), {
      target: { value: "october" },
    });
    await screen.findByRole("heading", {name:"CONTOH TRANSFER"});
    const month = { month: "2026-10-01" };
    expect(api.getReconciliationInbox).toHaveBeenLastCalledWith(1000, month);
    expect(api.getCashout).toHaveBeenLastCalledWith({ limit: 200, period: month });
    expect(api.getSummary).toHaveBeenLastCalledWith({
      periodStart: "2026-10-01",
      periodEnd: "2026-10-31",
    });
    fireEvent.change(screen.getByLabelText("Period"), {
      target: { value: "archive" },
    });
    await screen.findByRole("heading", {name:"CONTOH TRANSFER"});
    expect(api.getReconciliationInbox).toHaveBeenLastCalledWith(
      1000,
      undefined,
    );
    expect(api.getSummary).toHaveBeenLastCalledWith(undefined);
  });

  it("86: the control-centre container carries the P2 padding classes", async () => {
    const { container } = render(<AccountingPage />);
    await screen.findByRole("heading", {name:"CONTOH TRANSFER"});
    expect(container.firstElementChild).toHaveClass("px-4", "pb-2", "pt-1.5");
    expect(container.firstElementChild).not.toHaveClass("p-6");
  });

  it("U6: opens on the control centre and can enter and leave cashout", async () => {
    render(<AccountingPage />);
    expect(await screen.findByRole("heading", {name:"CONTOH TRANSFER"})).toBeInTheDocument();
    expect(
      screen.getByLabelText(/upload bank statement \(csv or pdf\)/i),
    ).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Cash book" })).toBeNull();
    expect(screen.queryByText("Paid out")).toBeNull();
    expect(screen.queryByText("Weekly Cashout")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    expect(await screen.findByText("Nothing in the cash book yet.")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /import cashout pdf/i }),
    ).toBeInTheDocument();
    fireEvent.click(
      screen.getByRole("button", { name: "Back to Accounting" }),
    );
    expect(await screen.findByRole("heading", {name:"CONTOH TRANSFER"})).toBeInTheDocument();
    expect(api.importBankStatement).not.toHaveBeenCalled();
  });

  it("Record cash received in the header opens the cash form", async () => {
    render(<AccountingPage />);
    await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
    fireEvent.click(
      within(screen.getByTestId("cc-header")).getByRole("button", {
        name: "Record cash received",
      }),
    );
    expect(
      await screen.findByRole("heading", { name: "Record cash received" }),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("cc-header")).toBeNull();
  });

  it("Cancel in the cash form goes back to the transfers with nothing recorded", async () => {
    render(<AccountingPage />);
    await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
    fireEvent.click(
      within(screen.getByTestId("cc-header")).getByRole("button", {
        name: "Record cash received",
      }),
    );
    await screen.findByRole("heading", { name: "Record cash received" });
    const cashoutLoads = api.getCashout.mock.calls.length;
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(
      await screen.findByRole("heading", { name: "CONTOH TRANSFER" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Record cash received" })).toBeNull();
    // Cancel is not "done": the cash book is not reloaded and not shown
    expect(api.getCashout).toHaveBeenCalledTimes(cashoutLoads);
  });

  it("the cashout Process column names the case's service before the kind in words", async () => {
    const row = cashoutRow;
    api.getCashout.mockResolvedValue([
      row(1, { service_name: "Contoh Layanan" }),
      row(2, { category: "Contoh Kategori", service_name: "Contoh Layanan" }),
      row(3, {}),
    ]);
    render(<AccountingPage />);
    await screen.findByRole("heading", {name:"CONTOH TRANSFER"});
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    const cells = async (name: string) =>
      Array.from(
        (await screen.findByText(name)).closest("tr")?.querySelectorAll("td") ??
          [],
      ).map((td) => td.textContent);
    expect((await cells("CONTOH KLIEN 1"))[2]).toBe("Contoh Layanan");
    expect((await cells("CONTOH KLIEN 2"))[2]).toBe("Contoh Kategori");
    expect((await cells("CONTOH KLIEN 3"))[2]).toBe("Invoice payment");
  });

  it("says in plain words why worksheet drafts are not in the totals", async () => {
    api.getSummary.mockResolvedValue({
      income_idr: 0,
      outgoing_idr: 0,
      net_idr: 0,
      by_type: [{ type: "cashout_worksheet", n: 2, total_idr: 1500000 }],
    } as never);
    render(<AccountingPage />);
    await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    const note = await screen.findByText(/worksheet draft\(s\)/);
    expect(note.textContent).toMatch(/not yet matched to the bank, so\s+not in the totals above\.$/);
    expect(note.textContent).not.toMatch(/pending bank reconciliation|excluded from the totals/);
  });

  it("shows no margin card: a confirmed payment carries no price decomposition", async () => {
    // A margin total the server still sends, and a worksheet row whose own breakdown is recorded.
    api.getSummary.mockResolvedValue({
      income_idr: 0,
      outgoing_idr: 0,
      net_idr: 0,
      margin_total_idr: 987654321,
      by_type: [],
    } as never);
    api.getCashout.mockResolvedValue([
      cashoutRow(1, {}),
      cashoutRow(2, {
        type: "cashout_worksheet",
        pnbp_idr: 500000,
        margin_idr: 1500000,
      }),
    ]);
    render(<AccountingPage />);
    await screen.findByRole("heading", {name:"CONTOH TRANSFER"});
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    expect(await screen.findByText("Received")).toBeInTheDocument();
    expect(screen.getByText("Paid out")).toBeInTheDocument();
    expect(screen.getByText("Net")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "Cash book" })).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/Income \(in\)|Outgoing \(out\)|pending bank reconciliation/);
    expect(
      document.querySelector('[title^="Imported from"]')?.getAttribute("title"),
    ).toMatch(/not yet matched to the bank, so not in the totals above$/);
    expect(screen.queryByText("Bali Zero margin")).toBeNull();
    expect(document.body.textContent).not.toMatch(/987/);
    const breakdown = async (name: string) =>
      Array.from(
        (await screen.findByText(name)).closest("tr")?.querySelectorAll("td") ??
          [],
      )
        .slice(3, 7)
        .map((td) => td.textContent);
    // a confirmed payment has no breakdown: unknown, never a zero margin
    expect(await breakdown("CONTOH KLIEN 1")).toEqual(["—", "—", "—", "—"]);
    // a worksheet row keeps the breakdown recorded in Asya's sheet
    const sheet = await breakdown("CONTOH KLIEN 2");
    expect(sheet[0]).not.toBe("—");
    expect(sheet[3]).not.toBe("—");
  });

  it("the Process cell says a row's kind in words when it has no category or service", async () => {
    api.getCashout.mockResolvedValue([
      cashoutRow(1, { type: "invoice_payment" }),
      cashoutRow(2, { type: "cashout_worksheet" }),
      cashoutRow(3, { type: "manual" }),
      cashoutRow(4, { type: "invoice_payment", category: "Contoh Kategori" }),
    ]);
    render(<AccountingPage />);
    await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    const processCell = async (name: string) =>
      (await screen.findByText(name)).closest("tr")?.querySelectorAll("td")[2] as HTMLElement;
    expect((await processCell("CONTOH KLIEN 1")).textContent).toBe("Invoice payment");
    const sheet = await processCell("CONTOH KLIEN 2");
    expect(sheet.textContent).toBe("Worksheet");
    expect((await processCell("CONTOH KLIEN 3")).textContent).toBe("Manual");
    expect((await processCell("CONTOH KLIEN 4")).textContent).toBe("Contoh Kategori");
    expect(document.body.textContent).not.toMatch(/invoice_payment|cashout_worksheet/);
  });

  it("an outgoing cashout row carries a minus sign; an incoming one does not", async () => {
    api.getCashout.mockResolvedValue([
      cashoutRow(1, {}),
      cashoutRow(2, { direction: "out", type: "manual" }),
    ]);
    render(<AccountingPage />);
    await screen.findByRole("heading", {name:"CONTOH TRANSFER"});
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    const finalPrice = async (name: string) => {
      const cells = (await screen.findByText(name))
        .closest("tr")
        ?.querySelectorAll("td");
      return cells?.[7] as HTMLElement;
    };
    const incoming = await finalPrice("CONTOH KLIEN 1");
    const outgoing = await finalPrice("CONTOH KLIEN 2");
    expect(outgoing.textContent).toMatch(/^Paid out: −/);
    expect(outgoing.className).toContain("--state-danger");
    expect(incoming.textContent).not.toContain("−");
    expect(incoming.textContent).not.toContain("Paid out");
    expect(incoming.className).not.toContain("--state-danger");
  });

  it("keeps a paid-out row's hidden label inside the cash book table's box on a phone", async () => {
    api.getCashout.mockResolvedValue([
      cashoutRow(1, {}),
      cashoutRow(2, { direction: "out", type: "manual" }),
    ]);
    render(<AccountingPage />);
    await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    const table = (await screen.findByText("CONTOH KLIEN 2")).closest(
      "table",
    ) as HTMLElement;
    const box = table.parentElement as HTMLElement;

    // The label is position: absolute (sr-only). Without a positioned box it
    // escapes the table's horizontal scroll and widens the page on a phone.
    expect(box.querySelector(".sr-only")?.textContent).toBe("Paid out: ");
    expect(box).toHaveClass("max-sm:relative");
    expectDesktopClassTokens(box, ["overflow-x-auto", "rounded-lg", "border"]);
  });

  it("the cash book view says cash book, never cash-out, outside the name of Asya's worksheet", async () => {
    api.getCashout.mockResolvedValue([
      cashoutRow(1, {}),
      cashoutRow(2, { direction: "out", type: "manual" }),
    ]);
    render(<AccountingPage />);
    await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    await screen.findByText("CONTOH KLIEN 2");
    // The import button names her own "Weekly Cashout" worksheet PDF; nothing else may.
    const importButton = screen.getByRole("button", { name: /import cashout pdf/i });
    const text = (document.body.textContent ?? "").replace(importButton.textContent ?? "", "");
    expect(text).not.toMatch(/cash-?out/i);
    expect(text).not.toMatch(/money out/i);
  });

  it("leaves out of the Note column the note migration 374 wrote on the rows it added", async () => {
    api.getCashout.mockResolvedValue([
      cashoutRow(1, { description: "older link, added to the cash-out by migration 374" }),
      cashoutRow(2, { description: "CONTOH CATATAN" }),
    ]);
    render(<AccountingPage />);
    await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    const note = async (name: string) =>
      ((await screen.findByText(name)).closest("tr")?.querySelectorAll("td")[8] as HTMLElement)
        .textContent;
    expect(await note("CONTOH KLIEN 1")).toBe("");
    expect(await note("CONTOH KLIEN 2")).toBe("CONTOH CATATAN");
    const importButton = screen.getByRole("button", { name: /import cashout pdf/i });
    const text = (document.body.textContent ?? "").replace(importButton.textContent ?? "", "");
    expect(text).not.toMatch(/cash-?out|migration/i);
  });

  it("says it is loading the cash book while its rows are on their way", async () => {
    api.getCashout.mockReturnValue(new Promise(() => {}));
    render(<AccountingPage />);
    await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    expect(await screen.findByText(/Loading the cash book…/)).toBeInTheDocument();
  });

  it("U6: the cashout import still calls importCashout with the chosen file", async () => {
    api.importCashout.mockResolvedValue({
      source_filename: "contoh.pdf",
      imported: 1,
      weeks: [],
      replaced: 0,
    });
    const { container } = render(<AccountingPage />);
    await screen.findByRole("heading", {name:"CONTOH TRANSFER"});
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    await screen.findByText("Nothing in the cash book yet.");
    const pdf = new File(["x"], "contoh.pdf", { type: "application/pdf" });
    const el = container.querySelector(
      'input[accept="application/pdf,.pdf"]',
    ) as HTMLInputElement;
    fireEvent.change(el, { target: { files: [pdf] } });
    await vi.waitFor(() => expect(api.importCashout).toHaveBeenCalledWith(pdf));
    await vi.waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith("Worksheet imported", "1 row(s)"),
    );
  });

  it("an import from the inbox card reloads the inbox list and the page summary", async () => {
    api.previewBankStatement.mockResolvedValue(previewFixture());
    api.importBankStatement.mockResolvedValue(importFixture());
    render(<AccountingPage />);
    await screen.findByRole("heading", {name:"CONTOH TRANSFER"});
    const inboxCalls = api.getReconciliationInbox.mock.calls.length;
    const summaryCalls = api.getSummary.mock.calls.length;

    fireEvent.change(screen.getByTestId("bank-statement-input"), {
      target: { files: [new File(["x"], "contoh.csv", { type: "text/csv" })] },
    });
    fireEvent.click(
      await screen.findByRole("button", { name: /import 3 transactions/i }),
    );
    await screen.findByText(/transactions added to/);
    await vi.waitFor(() => {
      expect(api.getReconciliationInbox.mock.calls.length).toBe(inboxCalls + 1);
      expect(api.getSummary.mock.calls.length).toBe(summaryCalls + 1);
    });
    // the result line survives the list reload
    expect(screen.getByText(/transactions added to/)).toBeInTheDocument();
  });

  it("enters the outgoings view from Money out and comes back", async () => {
    api.getOutgoings.mockResolvedValue({
      items: [],
      by_kind: [],
      n: 0,
      total_idr: 0,
      n_justified: 0,
      justified_total_idr: 0,
    });
    render(<AccountingPage />);
    await screen.findByRole("heading", {name:"CONTOH TRANSFER"});
    expect(api.getOutgoings).not.toHaveBeenCalled();
    const door = screen.getByTestId("cc-money-out");
    expect(door).toHaveAccessibleName("Money out");
    fireEvent.click(door);
    const heading = await screen.findByRole("heading", { name: "Money out" });
    expect(heading.textContent).toBe(door.textContent?.trim());
    expect(await screen.findByText("Nothing to justify.")).toBeInTheDocument();
    expect(api.getOutgoings).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByTestId("back-to-centre"));
    expect(await screen.findByRole("heading", {name:"CONTOH TRANSFER"})).toBeInTheDocument();
    expect(screen.queryByTestId("outgoings")).toBeNull();
  });
});

describe("Cash book, a table cut at the row limit", () => {
  const openBook = async (count: number) => {
    api.getCashout.mockResolvedValue(
      Array.from({ length: count }, (_, i) => cashoutRow(i + 1, {})),
    );
    render(<AccountingPage />);
    await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    await screen.findByText("CONTOH KLIEN 1");
  };

  it("a full answer says so under the table", async () => {
    await openBook(200);
    expect(screen.getByTestId("cashout-cut")).toHaveTextContent(
      "Showing the newest 200 rows. Older rows may not be listed here, but the totals above count the older confirmed rows. Worksheet drafts are never in the totals. Export to Sheets has every row.",
    );
  });

  it("an answer one row short of full says nothing", async () => {
    await openBook(199);
    expect(screen.queryByTestId("cashout-cut")).toBeNull();
  });

  it("a short answer after a period change clears the notice", async () => {
    await openBook(200);
    expect(screen.getByTestId("cashout-cut")).toBeInTheDocument();
    api.getCashout.mockResolvedValue([
      cashoutRow(900, { client_name: "CONTOH KLIEN BARU" }),
    ]);
    fireEvent.change(screen.getByLabelText("Period"), {
      target: { value: "october" },
    });
    await screen.findByText("CONTOH KLIEN BARU");
    expect(screen.queryByTestId("cashout-cut")).toBeNull();
  });
});

describe("Cash book, Load more past the row limit", () => {
  const rows = (from: number, count: number) =>
    Array.from({ length: count }, (_, i) => cashoutRow(from + i, { client_name: `CONTOH KLIEN ${from + i}` }));
  const openBook = async () => {
    render(<AccountingPage />);
    await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    await screen.findByText("CONTOH KLIEN 1");
  };

  it("fetches the next page by offset, appends it once and says N of TOTAL", async () => {
    api.countCashout.mockResolvedValue(250);
    api.getCashout.mockImplementation(async (opts) =>
      (opts?.offset ? rows(195, 56) : rows(1, 200)) as never,
    );
    await openBook();
    expect(screen.getByTestId("cashout-cut")).toHaveTextContent("Showing 200 of 250 rows.");
    expect(api.countCashout).toHaveBeenCalledWith({ period: { since: "2026-11-01" } });
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await screen.findByText("CONTOH KLIEN 249");
    expect(api.getCashout).toHaveBeenLastCalledWith({
      limit: 200,
      offset: 200,
      period: { since: "2026-11-01" },
    });
    // rows 195..200 came again: they are kept once
    expect(screen.getAllByText("CONTOH KLIEN 200")).toHaveLength(1);
    expect(screen.queryByTestId("cashout-cut")).toBeNull();
  });

  it("keeps the old notice, and the button, when the count cannot be read", async () => {
    api.countCashout.mockRejectedValue(new Error("down"));
    api.getCashout.mockImplementation(async (opts) =>
      (opts?.offset ? rows(900, 2) : rows(1, 200)) as never,
    );
    await openBook();
    expect(screen.getByTestId("cashout-cut")).toHaveTextContent(
      "Showing the newest 200 rows. Older rows may not be listed here",
    );
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await screen.findByText("CONTOH KLIEN 901");
    expect(screen.queryByTestId("cashout-cut")).toBeNull();
  });

  it("a page that answers after the period changed is dropped", async () => {
    api.countCashout.mockResolvedValue(250);
    api.getCashout.mockResolvedValue(rows(1, 200) as never);
    await openBook();
    let late!: (v: never) => void;
    api.getCashout.mockReturnValueOnce(
      new Promise((resolve) => {
        late = resolve as never;
      }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    api.countCashout.mockResolvedValue(1);
    api.getCashout.mockResolvedValue([cashoutRow(900, { client_name: "CONTOH KLIEN BARU" })] as never);
    fireEvent.change(screen.getByLabelText("Period"), { target: { value: "october" } });
    await screen.findByText("CONTOH KLIEN BARU");
    late(rows(300, 2) as never);
    // let the late answer land: a dropped page changes nothing, a kept one would show
    await act(async () => {
      await new Promise((r) => setTimeout(r, 50));
    });
    expect(screen.queryByText("CONTOH KLIEN 300")).toBeNull();
    expect(screen.queryByText("CONTOH KLIEN 1")).toBeNull();
  });

  it("a reload in place hides Load more and drops a page that was already on its way", async () => {
    api.countCashout.mockResolvedValue(250);
    api.getCashout.mockResolvedValue(rows(1, 200) as never);
    const { container } = render(<AccountingPage />);
    await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    await screen.findByText("CONTOH KLIEN 1");
    let late!: (v: never) => void;
    api.getCashout.mockReturnValueOnce(
      new Promise((resolve) => {
        late = resolve as never;
      }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    // an import reloads the book on the same screen; its first page is held back
    api.importCashout.mockResolvedValue({ source_filename: "contoh.pdf", imported: 1, weeks: [], replaced: 0 });
    let reloaded!: (v: never) => void;
    api.getCashout.mockReturnValueOnce(
      new Promise((resolve) => {
        reloaded = resolve as never;
      }),
    );
    const pdf = new File(["x"], "contoh.pdf", { type: "application/pdf" });
    fireEvent.change(container.querySelector('input[accept="application/pdf,.pdf"]') as HTMLInputElement, {
      target: { files: [pdf] },
    });
    await screen.findByText(/Loading the cash book…/);
    expect(screen.queryByRole("button", { name: "Load more" })).toBeNull();
    await act(async () => {
      reloaded(rows(1, 200) as never);
    });
    await screen.findByText("CONTOH KLIEN 1");
    await act(async () => {
      late(rows(300, 2) as never);
    });
    // the page asked before the reload did not land on the reloaded list
    expect(screen.queryByText("CONTOH KLIEN 300")).toBeNull();
    expect(screen.getAllByRole("row")).toHaveLength(201);
  });

  it("focus goes to the first row the last Load more brought, never to the body", async () => {
    api.countCashout.mockResolvedValue(250);
    api.getCashout.mockImplementation(async (opts) =>
      (opts?.offset ? rows(195, 56) : rows(1, 200)) as never,
    );
    await openBook();
    const button = screen.getByRole("button", { name: "Load more" });
    button.focus();
    fireEvent.click(button);
    await screen.findByText("CONTOH KLIEN 249");
    expect(screen.queryByRole("button", { name: "Load more" })).toBeNull();
    // the book is listed as the server sends it: the first new row is the first one after the 200 held
    expect(document.activeElement).toBe(screen.getByText("CONTOH KLIEN 201").closest("tr"));
  });

  it("a final page with no new row leaves focus on the cash book table, not the body", async () => {
    api.countCashout.mockResolvedValue(201);
    api.getCashout.mockImplementation(async (opts) =>
      (opts?.offset ? [] : rows(1, 200)) as never,
    );
    await openBook();
    const button = screen.getByRole("button", { name: "Load more" });
    button.focus();
    fireEvent.click(button);
    await vi.waitFor(() => expect(screen.queryByRole("button", { name: /^(Load more|Loading…)$/ })).toBeNull());
    await vi.waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("table").parentElement),
    );
  });

  it("a page of rows already held leaves focus on the Load more button", async () => {
    api.countCashout.mockResolvedValue(250);
    api.getCashout.mockImplementation(async (opts) =>
      (opts?.offset ? rows(1, 5) : rows(1, 200)) as never,
    );
    await openBook();
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await vi.waitFor(() => expect(api.getCashout.mock.calls.some((c) => c[0]?.offset === 200)).toBe(true));
    await vi.waitFor(() => expect(screen.getByRole("button", { name: "Load more" })).toBeEnabled());
    await vi.waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("button", { name: "Load more" })),
    );
  });

  it("focus the person put elsewhere is not taken by the new rows", async () => {
    api.countCashout.mockResolvedValue(250);
    let release!: (v: never) => void;
    api.getCashout.mockImplementation((opts) =>
      opts?.offset
        ? (new Promise((resolve) => {
            release = resolve as never;
          }) as never)
        : (Promise.resolve(rows(1, 200)) as never),
    );
    await openBook();
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    const elsewhere = screen.getByRole("combobox", { name: "Period" });
    elsewhere.focus();
    await act(async () => {
      release(rows(195, 56) as never);
    });
    await screen.findByText("CONTOH KLIEN 249");
    await act(async () => {});
    expect(document.activeElement).toBe(elsewhere);
  });

  it("a page that fails after a reload in place says nothing on the reloaded list", async () => {
    api.countCashout.mockResolvedValue(250);
    api.getCashout.mockResolvedValue(rows(1, 200) as never);
    const { container } = render(<AccountingPage />);
    await screen.findByRole("heading", { name: "CONTOH TRANSFER" });
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    await screen.findByText("CONTOH KLIEN 1");
    let fail!: (e: Error) => void;
    api.getCashout.mockReturnValueOnce(
      new Promise((_, reject) => {
        fail = reject;
      }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    api.importCashout.mockResolvedValue({ source_filename: "contoh.pdf", imported: 1, weeks: [], replaced: 0 });
    const pdf = new File(["x"], "contoh.pdf", { type: "application/pdf" });
    fireEvent.change(container.querySelector('input[accept="application/pdf,.pdf"]') as HTMLInputElement, {
      target: { files: [pdf] },
    });
    await vi.waitFor(() => expect(api.importCashout).toHaveBeenCalled());
    await screen.findByText("CONTOH KLIEN 1");
    await act(async () => {
      fail(new Error("down"));
    });
    expect(screen.queryByText("Could not load more. Try again.")).toBeNull();
  });
});
