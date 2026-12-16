import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  accountingApi,
  type AccountingCompany,
} from "@/lib/api/workspace/accounting.api";
import { companyCount, companyCoverage } from "../_components/CompanyStrip";
import { ReconciliationInbox } from "../_components/ReconciliationInbox";
import { candidate, inboxItem, previewFixture, importFixture, classifyButton, confirmButton } from "./fixtures";

const toast = vi.hoisted(() => ({ error: vi.fn(), success: vi.fn(), toast: vi.fn(), dismiss: vi.fn(), warning: vi.fn() }));
vi.mock("@/components/ui/toast", () => ({ useToast: () => toast }));
vi.mock("@/lib/logger");
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: {
    getReconciliationInbox: vi.fn(),
    getCompanies: vi.fn(),
    getMatchCandidates: vi.fn(),
    getBankTransactions: vi.fn(),
    getDoneToday: vi.fn(),
    linkRecorded: vi.fn(),
    ignoreTransaction: vi.fn(),
    reopenTransaction: vi.fn(),
    confirm: vi.fn(),
    previewBankStatement: vi.fn(),
    importBankStatement: vi.fn(),
  },
}));

const api = vi.mocked(accountingApi);
const company = (over: Partial<AccountingCompany>): AccountingCompany => ({
  key: "co_satu",
  company_name: "PT CONTOH SATU",
  bank_name: "BANK SATU",
  account_number: "000111",
  data_through: null,
  statements: 0,
  to_reconcile: 0,
  ...over,
});
const COMPANIES = [
  company({
    key: "co_satu",
    data_through: "2026-01-17",
    statements: 2,
    to_reconcile: 2,
  }),
  company({
    key: "co_dua",
    company_name: "PT CONTOH DUA",
    bank_name: "BANK DUA",
    account_number: "000-222",
    data_through: "2026-01-12",
    statements: 1,
    to_reconcile: 1,
  }),
  company({
    key: "co_tiga",
    company_name: "CV CONTOH TIGA",
    bank_name: "BANK TIGA",
    account_number: "000333",
  }),
];
const ITEMS = [
  inboxItem({
    txn_id: 1,
    light: "yellow",
    description: "SATU A",
    company_key: "co_satu",
  }),
  inboxItem({
    txn_id: 2,
    light: "red",
    description: "SATU B",
    company_key: "co_satu",
  }),
  inboxItem({
    txn_id: 3,
    light: "yellow",
    description: "DUA A",
    company_key: "co_dua",
  }),
];

beforeEach(() => {
  vi.resetAllMocks();
  api.getReconciliationInbox.mockResolvedValue(ITEMS);
  api.getCompanies.mockResolvedValue(COMPANIES);
  api.getMatchCandidates.mockImplementation(async (id) => ({
    txn_id: id,
    transfer_amount_idr: 500000,
    candidates: [candidate({ invoice_id: 11, practice_id: 21 })],
    recorded_candidates: [],
  }));
  api.getBankTransactions.mockResolvedValue([]);
  api.getDoneToday.mockResolvedValue({
    day: "2026-01-17",
    timezone: "Asia/Makassar",
    counts: { confirmed: 0, linked: 0, ignored: 0, total: 0 },
    items: [],
    truncated: false,
  });
  api.ignoreTransaction.mockResolvedValue({
    bank_txn_id: 3,
    reconciled_status: "ignored",
    reconciliation_log_id: 1,
  });
});

const renderInbox = () =>
  render(
    <ReconciliationInbox
      onConfirmed={vi.fn()}
      doneVersion={0}
      onOpenCashout={vi.fn()}
      onOpenOutgoings={vi.fn()}
    />,
  );
const card = (key: string) => screen.getByTestId(`cc-company-${key}`);
const choose = () =>
  fireEvent.change(screen.getByTestId("bank-statement-input"), {
    target: { files: [new File(["sample"], "sample.csv")] },
  });

describe("the companies strip", () => {
  it("lands on the owner of an already stored file, then on All after importing an unlisted account", async () => {
    const owner = { key: "co_satu", name: "PT CONTOH SATU" };
    api.previewBankStatement
      .mockResolvedValueOnce(
        previewFixture({
          company: owner,
          stored: { rows: 3, uploaded_at: null, uploaded_by: null },
        }),
      )
      .mockResolvedValueOnce(previewFixture());
    api.importBankStatement.mockResolvedValue(importFixture());
    renderInbox();
    await screen.findAllByText("SATU A");
    fireEvent.click(card("co_dua"));
    api.getReconciliationInbox.mockClear();
    api.getBankTransactions.mockClear();
    api.getCompanies.mockClear();
    choose();
    await screen.findByText(
      "Statement of PT CONTOH SATU. You had PT CONTOH DUA selected: this file belongs to PT CONTOH SATU.",
    );
    expect(card("co_satu")).toHaveAttribute("aria-checked", "true");
    expect(api.getReconciliationInbox).not.toHaveBeenCalled();
    expect(api.getBankTransactions).not.toHaveBeenCalled();
    expect(api.getCompanies).not.toHaveBeenCalled();
    choose();
    fireEvent.click(
      await screen.findByRole("button", { name: "Import 3 transactions" }),
    );
    await screen.findByText("3 transactions added to Other.");
    expect(card("all")).toHaveAttribute("aria-checked", "true");
  });

  it("keeps the selected company and refreshes after an import with no company field", async () => {
    api.previewBankStatement.mockResolvedValue(previewFixture());
    const response = importFixture();
    delete response.import.company;
    api.importBankStatement.mockResolvedValue(response);
    renderInbox();
    await screen.findAllByText("SATU A");
    fireEvent.click(card("co_dua"));
    api.getReconciliationInbox.mockClear();
    api.getBankTransactions.mockClear();
    choose();
    fireEvent.click(await screen.findByRole("button", { name: "Import 3 transactions" }));
    await screen.findByText("3 transactions added.");
    expect(card("co_dua")).toHaveAttribute("aria-checked", "true");
    expect(api.getReconciliationInbox).toHaveBeenCalledTimes(1);
    expect(api.getBankTransactions).toHaveBeenCalledTimes(1);
  });

  it("keeps partial coverage visible when a company is reopened", async () => {
    const partial = { ...COMPANIES[1], has_partial_export: true };
    api.getCompanies.mockResolvedValue([COMPANIES[0], partial]);
    api.getBankTransactions.mockResolvedValue([{ txn_date: "2026-01-17" } as never]);
    renderInbox();
    await screen.findAllByText("SATU A");
    expect(companyCoverage(partial, undefined)).toMatch(/^Partial export/);
    expect(screen.getByTestId("cc-bank-date")).toHaveTextContent("Includes partial exports");
    fireEvent.click(card("co_dua"));
    expect(screen.getByTestId("cc-bank-date")).toHaveTextContent("partial export · latest");
  });

  it("asks for the whole waiting list, not the newest page", async () => {
    renderInbox();
    await screen.findByTestId("cc-companies");
    expect(api.getReconciliationInbox).toHaveBeenCalledWith(1000, undefined);
  });

  it("lists every company with bank, account and how far its data reaches", async () => {
    renderInbox();
    await screen.findByTestId("cc-companies");
    expect(card("all")).toHaveTextContent("All companies");
    expect(card("all")).toHaveTextContent("3 to do");
    expect(card("co_satu")).toHaveTextContent("PT CONTOH SATU");
    expect(card("co_satu")).toHaveTextContent("BANK SATU · 000111");
    expect(card("co_satu")).toHaveTextContent("2 to do");
    expect(card("co_dua")).toHaveTextContent("BANK DUA · 000-222");
    expect(card("co_tiga")).toHaveTextContent("No statement yet");
    expect(card("co_tiga")).not.toHaveTextContent("to do");
    expect(card("all")).toHaveAttribute("aria-checked", "true");
  });

  it("shows only the chosen company's transfers, and all again on a second click", async () => {
    api.getReconciliationInbox.mockResolvedValue([
      { ...ITEMS[0], light: "green" },
      ITEMS[1], ITEMS[2],
    ]);
    renderInbox();
    await screen.findAllByText("SATU A");
    expect(screen.getByTestId("cc-count-todo")).toHaveTextContent(/^3$/);
    expect(screen.getByTestId("cc-todo-summary")).toHaveTextContent(/^Ready \(1\) · Pick the invoice \(1\) · Look for the invoice \(1\)$/);
    fireEvent.click(card("co_dua"));
    expect(card("co_dua")).toHaveAttribute("aria-checked", "true");
    expect(screen.getByTestId("cc-count-todo")).toHaveTextContent(/^1$/);
    expect(screen.getAllByText("DUA A").length).toBeGreaterThan(0);
    expect(screen.queryAllByText("SATU A")).toHaveLength(0);
    expect(screen.getByTestId("cc-todo-summary")).toHaveTextContent(/^Pick the invoice \(1\)$/);
    expect(screen.queryByTestId("inbox-row-2")).toBeNull();
    expect(screen.getByTestId("cc-bank-date")).toHaveTextContent(
      "PT CONTOH DUA: bank data through",
    );
    fireEvent.click(card("co_dua"));
    expect(card("all")).toHaveAttribute("aria-checked", "true");
    expect(screen.getByTestId("cc-count-todo")).toHaveTextContent(/^3$/);
    expect(screen.getByTestId("cc-todo-summary")).toHaveTextContent(/^Ready \(1\) · Pick the invoice \(1\) · Look for the invoice \(1\)$/);
  });

  it("a company with no statement shows nothing to work on and says so", async () => {
    api.getDoneToday.mockResolvedValue({
      day: "2026-01-17",
      timezone: "Asia/Makassar",
      counts: { confirmed: 4, linked: 3, ignored: 2, total: 9 },
      items: [],
      truncated: false,
    });
    renderInbox();
    await screen.findAllByText("SATU A");
    fireEvent.click(card("co_tiga"));
    // 3 transfers wait in the other companies: the page says so, and never "all done"
    const empty = await screen.findByTestId("cc-company-empty");
    expect(empty).toHaveTextContent("Nothing waiting for CV CONTOH TIGA");
    expect(empty).toHaveTextContent("3 transfers wait in other companies.");
    expect(empty).not.toHaveTextContent("All done for today");
    // the day's handled count (9 here) is not this company's: it is not shown
    expect(empty).not.toHaveTextContent("handled");
    expect(empty).not.toHaveTextContent("9");
    expect(screen.queryByTestId("cc-calm")).not.toBeInTheDocument();
    expect(screen.queryByTestId("cc-work")).not.toBeInTheDocument();
    expect(screen.getByTestId("cc-bank-date")).toHaveTextContent(
      "CV CONTOH TIGA: no statement yet",
    );
  });

  it("says all done for today only when nothing waits for any company", async () => {
    api.getReconciliationInbox.mockResolvedValue([]);
    api.getBankTransactions.mockResolvedValue([
      { txn_date: "2026-01-17" } as never,
    ]);
    renderInbox();
    expect(await screen.findByTestId("cc-calm")).toHaveTextContent(
      "All done for today",
    );
    expect(screen.queryByTestId("cc-company-empty")).toBeNull();
    fireEvent.click(card("co_tiga"));
    expect(screen.getByTestId("cc-calm")).toHaveTextContent(
      "All done for today",
    );
    expect(screen.queryByTestId("cc-company-empty")).toBeNull();
  });

  it("reloads the companies after an action, so their counts follow", async () => {
    renderInbox();
    await screen.findAllByText("SATU A");
    fireEvent.click(card("co_dua"));
    const before = api.getCompanies.mock.calls.length;
    fireEvent.click(await classifyButton());
    fireEvent.click(screen.getByRole("radio", { name: "Bank interest or other" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(api.ignoreTransaction).toHaveBeenCalledWith({
        bank_txn_id: 3,
        reason: "Bank interest or other",
      }),
    );
    await waitFor(() =>
      expect(api.getCompanies.mock.calls.length).toBeGreaterThan(before),
    );
  });

  it("says so when the companies cannot be loaded, and the transfers still show", async () => {
    api.getCompanies.mockRejectedValue(new Error("down"));
    renderInbox();
    expect(
      await screen.findByTestId("cc-companies-failed"),
    ).toBeInTheDocument();
    expect((await screen.findAllByText("SATU A")).length).toBeGreaterThan(0);
  });
});

describe("the companies strip, corrections of the gate rounds", () => {
  it("choosing the other accounts shows their transfers", async () => {
    api.getCompanies.mockResolvedValue([
      ...COMPANIES,
      company({
        key: "other",
        company_name: "Other accounts",
        bank_name: null,
        account_number: null,
        data_through: "2026-01-10",
        statements: 1,
        to_reconcile: 1,
      }),
    ]);
    api.getReconciliationInbox.mockResolvedValue([
      ...ITEMS,
      inboxItem({
        txn_id: 9,
        light: "yellow",
        description: "LAIN A",
        company_key: "other",
      }),
    ]);
    renderInbox();
    await screen.findAllByText("SATU A");
    fireEvent.click(card("other"));
    expect(card("other")).toHaveAttribute("aria-checked", "true");
    expect((await screen.findAllByText("LAIN A")).length).toBeGreaterThan(0);
    expect(screen.getByTestId("cc-work")).toBeInTheDocument();
    expect(screen.queryByText("SATU A")).not.toBeInTheDocument();
  });

  it("a stored preview resolving behind the confirm dialog keeps the company and transfer", async () => {
    const pick = candidate({ invoice_id: 11, practice_id: 21 });
    api.getReconciliationInbox.mockResolvedValue([
      inboxItem({
        txn_id: 1,
        light: "green",
        description: "SATU HIJAU",
        company_key: "co_satu",
        open_candidates: 1,
        suggestion: pick,
      }),
      ...ITEMS.slice(2),
    ]);
    let finishPreview!: (report: ReturnType<typeof previewFixture>) => void;
    api.previewBankStatement.mockReturnValueOnce(new Promise((resolve) => { finishPreview = resolve; }));
    api.confirm.mockReturnValueOnce(new Promise(() => {}) as never);
    renderInbox();
    await screen.findByTestId("inbox-row-1");
    fireEvent.click(card("co_satu"));
    choose();
    fireEvent.click(await confirmButton());
    await waitFor(() => expect(api.confirm).toHaveBeenCalledTimes(1));
    for (const key of ["all", "co_satu", "co_dua", "co_tiga"])
      expect(card(key)).toBeDisabled();
    fireEvent.click(card("co_dua"));
    api.getReconciliationInbox.mockClear();
    api.getBankTransactions.mockClear();
    api.getCompanies.mockClear();
    await act(async () => finishPreview(previewFixture({
      company: { key: "co_dua", name: "PT CONTOH DUA" },
      stored: { rows: 3, uploaded_at: null, uploaded_by: null },
    })));
    expect(screen.getByText(/^Already in Kita/)).toBeVisible();
    expect(card("co_satu")).toHaveAttribute("aria-checked", "true");
    expect(screen.getByTestId("inbox-row-1")).toHaveAttribute("aria-current", "true");
    expect(api.confirm).toHaveBeenCalledTimes(1);
    expect(api.getReconciliationInbox).not.toHaveBeenCalled();
    expect(api.getBankTransactions).not.toHaveBeenCalled();
    expect(api.getCompanies).not.toHaveBeenCalled();
  });

  it("another transfer cannot be opened while confirmation is pending", async () => {
    const pick = candidate({ invoice_id: 11, practice_id: 21 });
    api.getReconciliationInbox.mockResolvedValue(
      [1, 2].map((txn_id) =>
        inboxItem({
          txn_id,
          light: "green",
          description: `HIJAU ${txn_id}`,
          company_key: "co_satu",
          open_candidates: 1,
          suggestion: pick,
        }),
      ),
    );
    api.confirm.mockReturnValueOnce(new Promise(() => {}) as never);
    renderInbox();
    await screen.findByRole("button", {name:"Choose a different invoice"});
    fireEvent.click(await confirmButton());
    await waitFor(() => expect(api.confirm).toHaveBeenCalledTimes(1));
    expect(screen.getByTestId("inbox-row-1")).toHaveAttribute(
      "aria-current",
      "true",
    );
    fireEvent.click(screen.getByTestId("inbox-row-2"));
    expect(screen.getByTestId("inbox-row-1")).toHaveAttribute(
      "aria-current",
      "true",
    );
    expect(screen.getByTestId("inbox-row-2")).not.toHaveAttribute(
      "aria-current",
    );
    await waitFor(() => expect(api.confirm).toHaveBeenCalledTimes(1));
    expect(api.confirm.mock.calls[0][0].bank_txn_id).toBe(1);
  });
});

describe("the companies strip, corrections of the gate on the spec", () => {
  it("shows every company before the first statement is imported", async () => {
    api.getReconciliationInbox.mockResolvedValue([]);
    api.getCompanies.mockResolvedValue(
      COMPANIES.map((c) => ({
        ...c,
        data_through: null,
        statements: 0,
        to_reconcile: 0,
      })),
    );
    renderInbox();
    await screen.findByTestId("cc-dayone");
    for (const key of ["all", "co_satu", "co_dua", "co_tiga"])
      expect(card(key)).toBeInTheDocument();
    expect(card("co_satu")).toHaveTextContent("No statement yet");
  });

  it("while a write is pending the company and the opened transfer cannot change", async () => {
    let release!: (value: unknown) => void;
    api.ignoreTransaction.mockReturnValueOnce(
      new Promise((resolve) => {
        release = resolve;
      }) as never,
    );
    renderInbox();
    await screen.findAllByText("SATU A");
    fireEvent.click(await classifyButton());
    fireEvent.click(screen.getByRole("radio", { name: "Bank interest or other" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.ignoreTransaction).toHaveBeenCalledTimes(1));
    const opened = api.ignoreTransaction.mock.calls[0][0].bank_txn_id;
    for (const key of ["all", "co_satu", "co_dua", "co_tiga"])
      expect(card(key)).toBeDisabled();
    fireEvent.click(card("co_dua"));
    expect(card("all")).toHaveAttribute("aria-checked", "true");
    const other = opened === 1 ? 3 : 1;
    fireEvent.click(screen.getByTestId(`inbox-row-${other}`));
    expect(screen.getByTestId(`inbox-row-${opened}`)).toHaveAttribute(
      "aria-current",
      "true",
    );
    await act(async () => {
      release({
        bank_txn_id: opened,
        reconciled_status: "ignored",
        reconciliation_log_id: 1,
      });
    });
  });
});

describe("companyCount and companyCoverage", () => {
  it("name what waits and the date, or that nothing is imported", () => {
    expect(companyCount(COMPANIES[0])).toBe("2 to do");
    expect(companyCoverage(COMPANIES[0], undefined)).toMatch(/^Data through .+$/);
    expect(companyCount({ ...COMPANIES[0], to_reconcile: 0 })).toBe("All done");
    expect(companyCount(COMPANIES[2])).toBeNull();
    expect(companyCoverage(COMPANIES[2], undefined)).toBe("No statement yet");
  });
});
