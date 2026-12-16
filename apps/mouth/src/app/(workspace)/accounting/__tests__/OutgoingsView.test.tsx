/**
 * Outgoings (owner 2026-11-21/22): list, state switch, and the Justify / Undo actions.
 * Names, codes and amounts are invented.
 */

import {
  act,
  render,
  screen,
  fireEvent,
  within,
  waitFor,
} from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import { OutgoingsView } from "../_components/OutgoingsView";
import { api as appApi } from "@/lib/api";
import type { Practice } from "@/lib/api/crm/crm.types";
import {
  accountingApi,
  type OutgoingsResponse,
} from "@/lib/api/workspace/accounting.api";

const toast = vi.hoisted(() => ({ error: vi.fn(), success: vi.fn(), toast: vi.fn(), dismiss: vi.fn(), warning: vi.fn() }));
vi.mock("@/components/ui/toast", () => ({ useToast: () => toast }));
vi.mock("@/lib/logger");
// 2 instead of the server's 500, so one test can show the batch keeps the newest only.
vi.mock("../_components/pnbpBatch", () => ({ PNBP_BATCH_LIMIT: 2 }));
vi.mock("@/lib/api", () => ({ api: { crm: { getPractices: vi.fn() } } }));
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: {
    getOutgoings: vi.fn(),
    getCompanies: vi.fn(),
    justifyOutgoing: vi.fn(),
    undoOutgoingJustification: vi.fn(),
    justifyPnbpBatch: vi.fn(),
    undoOutgoingBatch: vi.fn(),
  },
}));

const api = vi.mocked(accountingApi);
const practices = vi.mocked(appApi.crm.getPractices);
const PHONE_TAP_CLASSES = [
  "max-sm:inline-flex",
  "max-sm:min-h-11",
  "max-sm:min-w-11",
  "max-sm:items-center",
  "max-sm:justify-center",
];
const PHONE_TEXT_ACTION_CLASSES = [
  ...PHONE_TAP_CLASSES,
  "max-sm:rounded",
  "max-sm:border",
  "max-sm:border-[var(--bz-border)]",
  "max-sm:px-3",
  "max-sm:text-sm",
  "max-sm:no-underline",
];
const expectPhoneTapTarget = (button: HTMLElement) => {
  expect(button).toHaveClass(...PHONE_TAP_CLASSES);
};
const expectPhoneTextAction = (button: HTMLElement) => {
  expectPhoneTapTarget(button);
  expect(button).toHaveClass(
    ...PHONE_TEXT_ACTION_CLASSES,
    "underline",
    "underline-offset-4",
  );
};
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

/** A case as the CRM search returns it (only the fields the picker reads). */
const practice = (id: number, client: string, service?: string, more = {}) =>
  ({
    id,
    client_id: id * 10,
    client_name: client,
    practice_type_id: 1,
    practice_type_name: service,
    status: "in_progress",
    priority: "normal",
    payment_status: "unpaid",
    created_at: "2026-10-05T02:00:00Z",
    ...more,
  }) as Practice;

/** Type in a case box and click the case whose client is `client`. */
const pickCase = async (box: string, typed: string, client: RegExp) => {
  type(box, typed);
  const list = await within(dialog()).findByRole("list", {
    name: `${box}: cases found`,
  });
  fireEvent.click(within(list).getByRole("button", { name: client }));
};

const DATA: OutgoingsResponse = {
  items: [
    {
      id: 3,
      txn_date: "2026-11-21",
      posted_at: "2026-11-21T13:19:40",
      amount_idr: 2500,
      kind: "transfer_fee",
      description: "OCTO Biz TO CONTOH PENERIMA",
      company_key: "bayu",
      reading: {
        label: "Transfer fee",
        payee: "CONTOH PENERIMA",
        detail: "fee of the transfer to CONTOH PENERIMA",
      },
      fee_of_txn_id: 2,
      state: "to_justify",
      justification: null,
    },
    {
      id: 2,
      txn_date: "2026-11-21",
      posted_at: "2026-11-21T13:19:40",
      amount_idr: 12000000,
      kind: "transfer_out",
      description: "OCTO Biz TO CONTOH PENERIMA",
      company_key: "bayu",
      reading: {
        label: "Transfer",
        payee: "CONTOH PENERIMA",
        purpose: "Reimburse PNBP",
        detail: "Reimburse PNBP",
      },
      fee_of_txn_id: null,
      state: "to_justify",
      justification: null,
    },
    {
      id: 1,
      txn_date: "2026-11-20",
      posted_at: "2026-11-20T21:04:35",
      amount_idr: 5000000,
      kind: "government_fee",
      description: "EMPN BILLING  820261120000001",
      company_key: "bayu",
      reading: {
        label: "PNBP",
        billing_code: "820261120000001",
        detail: "e-billing 820261120000001",
      },
      fee_of_txn_id: null,
      state: "to_justify",
      justification: null,
    },
  ],
  by_kind: [
    { kind: "transfer_out", label: "Transfer", n: 1, total_idr: 12000000 },
    { kind: "government_fee", label: "PNBP", n: 1, total_idr: 5000000 },
    { kind: "transfer_fee", label: "Transfer fee", n: 1, total_idr: 2500 },
  ],
  n: 3,
  total_idr: 17002500,
  n_justified: 2,
  justified_total_idr: 1300000,
};

const todayIso = () => new Date().toISOString();
const JUSTIFIED: OutgoingsResponse = {
  items: [
    {
      id: 6,
      txn_date: "2026-11-19",
      posted_at: "2026-11-19T10:00:00",
      amount_idr: 1000000,
      kind: "transfer_out",
      description: "OCTO Biz TO CONTOH LAIN",
      company_key: "bayu",
      reading: { label: "Transfer", payee: "CONTOH LAIN", detail: "notary" },
      fee_of_txn_id: null,
      state: "justified",
      justification: {
        category: "vendor_case",
        practice_id: 321,
        case: { client: "Contoh Klien", service: "Contoh Layanan" },
        recipient: null,
        note: "Deed for a test company",
        lines: [],
        by: "staff@example.test",
        at: todayIso(),
      },
    },
    {
      id: 7,
      txn_date: "2026-11-19",
      posted_at: "2026-11-19T10:00:00",
      amount_idr: 2500,
      kind: "transfer_fee",
      description: "OCTO Biz TO CONTOH LAIN",
      company_key: "bayu",
      reading: { label: "Transfer fee", payee: "CONTOH LAIN", detail: "fee" },
      fee_of_txn_id: 6,
      state: "justified",
      justification: {
        category: "vendor_case",
        practice_id: 321,
        recipient: null,
        note: null,
        lines: [],
        by: "staff@example.test",
        at: todayIso(),
        follows_txn_id: 6,
      },
    },
    {
      id: 5,
      txn_date: "2026-11-01",
      posted_at: "2026-11-01T10:00:00",
      amount_idr: 300000,
      kind: "bank_fee",
      description: "ADMIN FEE",
      company_key: "bayu",
      reading: { label: "Bank charge", detail: "admin fee" },
      fee_of_txn_id: null,
      state: "justified",
      justification: {
        category: "bank_charges",
        practice_id: null,
        recipient: null,
        note: null,
        lines: [],
        by: "staff@example.test",
        at: "2026-11-02T03:00:00+00:00",
      },
    },
  ],
  by_kind: [],
  n: 3,
  total_idr: 17002500,
  n_justified: 3,
  justified_total_idr: 1302500,
};
const CASH: OutgoingsResponse = {
  items: [
    {
      id: 9,
      txn_date: "2026-11-21",
      posted_at: "2026-11-21T09:00:00",
      amount_idr: 1000000,
      kind: "cash_withdrawal",
      description: "BDS CLEARING",
      company_key: "bayu",
      reading: { label: "Cash withdrawal", detail: "cheque 0001" },
      fee_of_txn_id: null,
      state: "to_justify",
      justification: null,
    },
  ],
  by_kind: [
    {
      kind: "cash_withdrawal",
      label: "Cash withdrawal",
      n: 1,
      total_idr: 1000000,
    },
  ],
  n: 1,
  total_idr: 1000000,
  n_justified: 0,
  justified_total_idr: 0,
};

const dialog = () =>
  screen.getByRole("dialog", { name: "Justify this payment" });
const field = (name: string) => within(dialog()).getByLabelText(name);
const save = () => within(dialog()).getByRole("button", { name: "Save" });
const type = (name: string, value: string) =>
  fireEvent.change(field(name), { target: { value } });
const addLine = () =>
  fireEvent.click(within(dialog()).getByRole("button", { name: /Add a line/ }));
const choose = (category: string) =>
  fireEvent.change(field("Category"), { target: { value: category } });
const SUGGESTED = "Suggested from the bank text. Change it if it is wrong.";

const row = (id: number) => screen.getByTestId(`outgoing-${id}`);
const cells = (id: number) =>
  within(row(id))
    .getAllByRole("cell")
    .map((c) => c.textContent?.replace(/\s+/g, " ").trim());

/**
 * The texts of the view that hold a shortened amount ("Rp 24M", "Rp 1,3 jt"). Text node by text
 * node: a formatter's output is one node, and the joined text of the view has no word boundary
 * between an amount and what follows it ("Rp 17MTransfer").
 */
const shortenedAmounts = () => {
  const found: string[] = [];
  const walker = document.createTreeWalker(
    screen.getByTestId("outgoings"),
    NodeFilter.SHOW_TEXT,
  );
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const said = (node.textContent ?? "").replace(/\s+/g, " ").trim();
    if (/Rp ?[\d.,]+ ?(K|M|B|T|jt|rb|juta|ribu|miliar)\b/i.test(said)) found.push(said);
  }
  return found;
};

beforeEach(() => {
  vi.resetAllMocks();
  api.getCompanies.mockResolvedValue([
    { key: "test", company_name: "Test company", bank_name: null, account_number: null, data_through: null, statements: 0, to_reconcile: 0 },
  ]);
});

describe("OutgoingsView", () => {
  it("shows no count on the company card", async () => {
    api.getCompanies.mockResolvedValue([
      { key: "test", company_name: "Test company", bank_name: null, account_number: null, data_through: "2026-12-03", statements: 1, to_reconcile: 5 },
    ]);
    api.getOutgoings.mockResolvedValue(DATA);
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-1");
    expect(screen.getByTestId("cc-company-test")).toHaveTextContent("Test company");
    expect(screen.queryByTestId("cc-company-count-test")).toBeNull();
    expect(screen.getByTestId("cc-companies")).toHaveClass("cc-root");
  });

  it("keeps the company picked when its card is clicked again", async () => {
    window.sessionStorage.clear();
    api.getCompanies.mockResolvedValue([
      { key: "test", company_name: "Test company", bank_name: null, account_number: null, data_through: null, statements: 0, to_reconcile: 0 },
      { key: "dua", company_name: "Second company", bank_name: null, account_number: null, data_through: null, statements: 0, to_reconcile: 0 },
    ]);
    api.getOutgoings.mockResolvedValue(DATA);
    render(<OutgoingsView />);
    fireEvent.click(await screen.findByTestId("cc-company-test"));
    await screen.findByTestId("outgoing-1");
    fireEvent.click(screen.getByTestId("cc-company-test"));
    expect(screen.getByTestId("cc-company-test")).toHaveAttribute("aria-checked", "true");
    expect(screen.getByTestId("cc-company-dua")).toHaveAttribute("aria-checked", "false");
    expect(screen.queryByText("Choose a company to see its payments out.")).toBeNull();
    expect(screen.getByTestId("outgoing-1")).toBeInTheDocument();
    window.sessionStorage.clear();
  });

  it("lists every outgoing newest first with what the bank wrote", async () => {
    api.getOutgoings.mockResolvedValue(DATA);
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-1");
    expect(
      screen.getAllByTestId(/^outgoing-\d+$/).map((r) => r.dataset.testid),
    ).toEqual(["outgoing-3", "outgoing-2", "outgoing-1"]);
    expect(cells(2).slice(0, 4)).toEqual([
      "21 Nov 13:19",
      "Transfer",
      "CONTOH PENERIMA",
      "Reimburse PNBP",
    ]);
    expect(cells(3).slice(1, 4)).toEqual([
      "Transfer fee",
      "CONTOH PENERIMA",
      "fee of the transfer to CONTOH PENERIMA",
    ]);
    expect(cells(1).slice(0, 4)).toEqual([
      "20 Nov 21:04",
      "PNBP",
      "—",
      "e-billing 820261120000001",
    ]);
    expect(cells(2)[4]).toMatch(/12\.000\.000/);
    expect(api.getOutgoings).toHaveBeenCalledWith({ companyKey: "test", period: undefined, state: "to_justify" });
    expect(screen.queryByText(/Showing the newest/)).toBeNull();
  });

  it("stacks each payment below 640 px and leaves the table as it was from there", async () => {
    api.getOutgoings.mockResolvedValue(DATA);
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-1");
    const table = screen.getByRole("table");
    const classes = (el: Element) => el.className.split(/\s+/).filter(Boolean);
    // From 640 px: the classes the table had, to the letter. All that was added starts with max-sm:.
    const wide = (el: Element) =>
      classes(el).filter((c) => !c.startsWith("max-sm:")).join(" ");
    const phone = (el: Element) =>
      classes(el).filter((c) => c.startsWith("max-sm:")).map((c) => c.slice("max-sm:".length));
    const all = within(row(2)).getAllByRole("cell");
    const [date, what, paidTo, detail, amount, action] = all;
    expect(wide(table)).toBe("w-full text-sm");
    expect(wide(table.querySelector("thead")!)).toBe(
      "bg-[var(--bz-surface-2)] text-left text-xs uppercase text-[var(--bz-text-2)]",
    );
    expect(wide(table.querySelector("tbody")!)).toBe("");
    expect(wide(row(2))).toBe("border-t border-[var(--bz-border)]");
    expect(all.map(wide)).toEqual([
      "whitespace-nowrap px-3 py-2 tabular-nums text-[var(--bz-text-2)]",
      "whitespace-nowrap px-3 py-2 font-medium",
      "px-3 py-2",
      "px-3 py-2 text-[var(--bz-text-2)]",
      "whitespace-nowrap px-3 py-2 text-right tabular-nums",
      "whitespace-nowrap px-3 py-2",
    ]);
    expect(wide(screen.getByTestId("justify-2"))).toBe(
      "text-xs font-semibold underline underline-offset-4",
    );
    // Below it: the table, its body and every cell are blocks, the header is read but not seen,
    // and a row is two columns: what it is, and how much.
    expect(phone(table)).toEqual(["block"]);
    expect(phone(table.querySelector("tbody")!)).toEqual(["block"]);
    expect(phone(table.querySelector("thead")!)).toEqual(["sr-only"]);
    expect(phone(row(2))).toEqual(
      expect.arrayContaining(["grid", "grid-cols-[minmax(0,1fr)_auto]"]),
    );
    for (const cell of all) {
      expect(phone(cell)).toEqual(expect.arrayContaining(["block", "p-0"]));
    }
    // What and how much first, then when, to whom, the bank's words and the action, each on a
    // line of its own.
    const place = (cell: Element) => phone(cell).find((c) => c.startsWith("order-"));
    expect([what, amount, date, paidTo, detail, action].map(place)).toEqual([
      "order-1",
      "order-2",
      "order-3",
      "order-4",
      "order-5",
      "order-6",
    ]);
    for (const cell of [date, paidTo, detail, action]) {
      expect(phone(cell)).toContain("col-span-2");
    }
    for (const cell of [what, amount]) {
      expect(phone(cell)).not.toContain("col-span-2");
    }
    // A long bank text or payee breaks inside the screen, and the name of a kind may wrap.
    expect(phone(detail)).toContain("break-words");
    expect(phone(paidTo)).toContain("break-words");
    expect(phone(what)).toEqual(expect.arrayContaining(["min-w-0", "whitespace-normal"]));
    // The header is not seen there, so the payee says what it is; a payment with no payee
    // shows no dash, and a screen reader still gets the cell.
    expect(phone(paidTo)).toContain("before:content-['Paid_to_']");
    const noPayee = within(row(1)).getAllByRole("cell")[2];
    expect(noPayee).toHaveTextContent("—");
    expect(phone(noPayee)).toEqual(["sr-only"]);
    // The hidden label of the last column stays inside the list's box.
    expect(table.parentElement).toHaveClass("relative", "overflow-x-auto");
    expect(within(table).getAllByRole("columnheader")).toHaveLength(6);
    expect(within(table).getAllByRole("row")).toHaveLength(4);
    // A table whose rows are no longer table rows on the screen is still read as a table: the
    // roles are written out.
    expect(table).toHaveAttribute("role", "table");
    expect(table.querySelectorAll('thead[role="rowgroup"], tbody[role="rowgroup"]')).toHaveLength(2);
    expect(table.querySelectorAll('th[role="columnheader"]')).toHaveLength(6);
    expect(table.querySelectorAll('tr[role="row"]')).toHaveLength(4);
    expect(table.querySelectorAll('td[role="cell"]')).toHaveLength(18);
    // The text action is a real 44 x 44 px button on a phone and keeps its desktop underline.
    expectPhoneTextAction(screen.getByTestId("justify-2"));
  });

  it("wraps a long unbroken payee inside its phone block", async () => {
    const longPayee = "CONTOHPENERIMAYANGSANGATPANJANGSEKALITANPASPASIAPAPUNXXXXX";
    api.getOutgoings.mockResolvedValue({
      ...DATA,
      items: DATA.items.map((item) =>
        item.id === 2
          ? { ...item, reading: { ...item.reading, payee: longPayee } }
          : item,
      ),
    });
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-2");
    const payee = within(row(2)).getAllByRole("cell")[2];
    expect(payee).toHaveTextContent(longPayee);
    expect(payee).toHaveClass("max-sm:break-words");
  });

  it("filters by kind with the totals of every kind and back to all", async () => {
    api.getOutgoings.mockResolvedValue(DATA);
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-1");
    const group = screen.getByRole("group", { name: "Filter by kind" });
    const buttons = within(group).getAllByRole("button");
    expect(buttons.map((b) => b.textContent?.split(" · ").slice(0, 2))).toEqual(
      [
        ["All", "3"],
        ["Transfer", "1"],
        ["PNBP", "1"],
        ["Transfer fee", "1"],
      ],
    );
    expect(buttons[0]).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(buttons[2]);
    expect(buttons[2]).toHaveAttribute("aria-pressed", "true");
    expect(screen.getAllByTestId(/^outgoing-\d+$/)).toEqual([row(1)]);
    fireEvent.click(buttons[0]);
    expect(screen.getAllByTestId(/^outgoing-\d+$/)).toHaveLength(3);
  });

  it("falls back to All when a reload empties the kind that was selected", async () => {
    const withoutPnbp: OutgoingsResponse = {
      ...DATA,
      items: DATA.items.filter((i) => i.kind !== "government_fee"),
      by_kind: DATA.by_kind.filter((k) => k.kind !== "government_fee"),
      n: 2,
    };
    api.getOutgoings
      .mockResolvedValueOnce(DATA)
      .mockResolvedValue(withoutPnbp);
    api.justifyOutgoing.mockResolvedValue({
      txn_id: 1,
      justification_id: 1,
      state: "justified",
    });
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-1");
    const filter = () => screen.getByRole("group", { name: "Filter by kind" });
    fireEvent.click(within(filter()).getByRole("button", { name: /^PNBP/ }));
    expect(
      screen.getAllByTestId(/^outgoing-\d+$/).map((r) => r.dataset.testid),
    ).toEqual(["outgoing-1"]);
    // justify the last PNBP: the reload answers without that kind
    fireEvent.click(screen.getByTestId("justify-1"));
    fireEvent.click(save());
    await waitFor(() =>
      expect(api.justifyOutgoing).toHaveBeenCalledWith(1, {
        category: "pnbp_case",
      }),
    );
    await screen.findByTestId("outgoing-2");
    // the other kinds are on screen again and the All button is the active one
    expect(
      screen.getAllByTestId(/^outgoing-\d+$/).map((r) => r.dataset.testid),
    ).toEqual(["outgoing-3", "outgoing-2"]);
    expect(
      within(filter()).getByRole("button", { name: /^All/ }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(
      within(filter())
        .getAllByRole("button")
        .filter((b) => b.getAttribute("aria-pressed") === "true"),
    ).toHaveLength(1);
  });

  it("makes the state buttons and every kind chip a 44 px phone tap target", async () => {
    api.getOutgoings.mockResolvedValue(DATA);
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-1");
    const stateButtons = within(
      screen.getByRole("group", { name: "Which payments to show" }),
    ).getAllByRole("button");
    const kindButtons = within(
      screen.getByRole("group", { name: "Filter by kind" }),
    ).getAllByRole("button");
    for (const button of [...stateButtons, ...kindButtons]) {
      expectPhoneTapTarget(button);
    }
    // A flex chip would split its text from the amount and drop the space before "Rp":
    // the whole label stays one element inside the chip.
    for (const chip of kindButtons) {
      expect(chip.children).toHaveLength(1);
      expect(chip.firstElementChild?.textContent).toBe(chip.textContent);
    }
  });

  it("says when the list shows only the newest of more", async () => {
    api.getOutgoings.mockResolvedValue({ ...DATA, n: 400 });
    render(<OutgoingsView />);
    expect(
      await screen.findByText("Showing the newest 3 of 400."),
    ).toBeInTheDocument();
  });

  it("says when there is nothing to justify", async () => {
    api.getOutgoings.mockResolvedValue({
      items: [],
      by_kind: [],
      n: 0,
      total_idr: 0,
      n_justified: 0,
      justified_total_idr: 0,
    });
    render(<OutgoingsView />);
    expect(await screen.findByText("Nothing to justify.")).toBeInTheDocument();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("says it is loading the payments while the list is on its way", async () => {
    api.getOutgoings.mockReturnValue(new Promise(() => {}) as never);
    render(<OutgoingsView />);
    expect(await screen.findByText("Loading payments…")).toBeInTheDocument();
    expect(screen.getByTestId("outgoings")).not.toHaveTextContent(/outgoing/i);
  });

  it("offers to try again after a failed load", async () => {
    api.getOutgoings.mockRejectedValueOnce(new Error("down"));
    api.getOutgoings.mockResolvedValueOnce(DATA);
    render(<OutgoingsView />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not load the payments.",
    );
    expect(screen.getByTestId("outgoings")).not.toHaveTextContent(/outgoing/i);
    const tryAgain = screen.getByRole("button", { name: "Try again" });
    expectPhoneTextAction(tryAgain);
    fireEvent.click(tryAgain);
    expect(await screen.findByTestId("outgoing-1")).toBeInTheDocument();
    expect(api.getOutgoings).toHaveBeenCalledTimes(2);
  });

  it("switches between to justify and justified with both counts", async () => {
    api.getOutgoings.mockImplementation(async (opts) =>
      opts?.state === "justified" ? JUSTIFIED : DATA,
    );
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-1");
    const group = screen.getByRole("group", { name: "Which payments to show" });
    expect(
      within(group).getByRole("button", { name: "To justify (3)" }),
    ).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(within(group).getByRole("button", { name: /^Justified/ }));
    await screen.findByTestId("outgoing-6");
    expect(api.getOutgoings).toHaveBeenLastCalledWith({ companyKey: "test", period: undefined, state: "justified" });
    expect(screen.queryByTestId("outgoing-1")).toBeNull();
    expect(
      within(group).getByRole("button", { name: "Justified (3)" }),
    ).toHaveAttribute("aria-pressed", "true");
    const block = screen.getByTestId("justification-6");
    expect(block).toHaveTextContent("Notary / agent / freelancer for a case");
    expect(block).toHaveTextContent("Contoh Klien — Contoh Layanan");
    expect(block).not.toHaveTextContent("321");
    expect(block).toHaveTextContent("Deed for a test company");
    expect(block).toHaveTextContent("staff@example.test");
    // 03:00 UTC on 2 Nov is 11:00 in Bali: the time is shown in WITA, not as stored
    expect(screen.getByTestId("justification-5")).toHaveTextContent("11:00");
    expect(screen.getByTestId("justification-5")).not.toHaveTextContent(
      "03:00",
    );
  });

  it("offers Justify on a row and none on a fee that follows its transfer", async () => {
    api.getOutgoings.mockResolvedValue(DATA);
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-1");
    expect(screen.getByTestId("justify-1")).toBeInTheDocument();
    expect(screen.getByTestId("justify-2")).toBeInTheDocument();
    expect(screen.queryByTestId("justify-3")).toBeNull();
    expect(
      within(row(3)).getByText("Follows its transfer"),
    ).toBeInTheDocument();
  });

  it("tells in the Justify dialog that it can be undone, with no day in it", async () => {
    api.getOutgoings.mockResolvedValue(DATA);
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-1");
    fireEvent.click(screen.getByTestId("justify-1"));
    const note = await screen.findByText(/It does not touch the cash book\./);
    expect(note.textContent).toMatch(/cash book\. You can undo it\.$/);
    expect(note.textContent).not.toMatch(/today/i);
  });

  it("says in its header that nothing here goes into the cash book", async () => {
    api.getOutgoings.mockResolvedValue(DATA);
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-1");
    const view = screen.getByTestId("outgoings");
    expect(view).toHaveTextContent("Justify each one; nothing here goes into the cash book.");
    expect(view.textContent).not.toMatch(/cash-?out/i);
  });

  it.each([
    ["Close", false],
    ["Add a line", false],
    ["Cancel", false],
    ["Save", false],
    ["Remove line 1", true],
  ] as const)(
    "makes the Justify %s button a 44 px phone tap target",
    async (name, needsLine) => {
      api.getOutgoings.mockResolvedValue(CASH);
      render(<OutgoingsView />);
      await screen.findByTestId("outgoing-9");
      fireEvent.click(screen.getByTestId("justify-9"));
      if (needsLine) addLine();

      expectPhoneTapTarget(
        within(dialog()).getByRole("button", { name }),
      );
    },
  );

  it("keeps neighboring Justify controls at least 8 px apart on a phone", async () => {
    api.getOutgoings.mockResolvedValue(CASH);
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-9");
    fireEvent.click(screen.getByTestId("justify-9"));
    addLine();

    const close = within(dialog()).getByRole("button", { name: "Close" });
    const remove = within(dialog()).getByRole("button", {
      name: "Remove line 1",
    });
    const cancel = within(dialog()).getByRole("button", { name: "Cancel" });
    expect(close.parentElement).toHaveClass("max-sm:gap-2");
    expect(remove.parentElement).toHaveClass("gap-2");
    expect(cancel.parentElement).toHaveClass("gap-2");
  });

  it("keeps every Justify field phone-sized without changing its desktop classes", async () => {
    api.getOutgoings.mockResolvedValue(CASH);
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-9");
    fireEvent.click(screen.getByTestId("justify-9"));
    addLine();

    for (const name of [
      "Category",
      "Recipient",
      "Note",
      "Line 1 amount",
      "Line 1 category",
      "Line 1 note",
    ]) {
      const input = field(name);
      expect(input).toHaveClass("max-sm:min-h-11", "max-sm:text-base");
      expectDesktopClassTokens(input, [
        "w-full",
        "rounded-md",
        "border",
        "border-[var(--bz-border)]",
        "bg-transparent",
        "px-2",
        "py-1.5",
        "text-sm",
      ]);
    }
    for (const name of ["Case", "Line 1 case"]) {
      const input = field(name);
      expect(input).toHaveClass("max-sm:min-h-11", "max-sm:text-base");
      expectDesktopClassTokens(input, [
        "w-full",
        "rounded-md",
        "border",
        "border-[var(--bz-border)]",
        "bg-transparent",
        "py-1.5",
        "pl-7",
        "pr-7",
        "text-sm",
      ]);
    }
    expect(field("Note")).toHaveAttribute("rows", "2");
  });

  it("adds only phone classes to every Justify button", async () => {
    api.getOutgoings.mockResolvedValue(CASH);
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-9");
    fireEvent.click(screen.getByTestId("justify-9"));
    addLine();

    const close = within(dialog()).getByRole("button", { name: "Close" });
    const remove = within(dialog()).getByRole("button", {
      name: "Remove line 1",
    });
    const add = within(dialog()).getByRole("button", { name: "Add a line" });
    const cancel = within(dialog()).getByRole("button", { name: "Cancel" });
    const saveButton = save();

    expect(close).toHaveClass("max-sm:-mr-3", "max-sm:-mt-3");
    expectDesktopClassTokens(close, [
      "text-[var(--bz-text-2)]",
      "hover:text-[var(--bz-text-1)]",
      "disabled:opacity-50",
    ]);
    expectDesktopClassTokens(remove, [
      "text-[var(--bz-text-2)]",
      "hover:text-[var(--bz-text-1)]",
    ]);
    expect(add).toHaveClass("max-sm:shrink-0");
    expectDesktopClassTokens(add, [
      "inline-flex",
      "items-center",
      "justify-center",
      "gap-2",
      "whitespace-nowrap",
      "rounded-md",
      "text-xs",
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
      "h-8",
      "px-3",
    ]);
    expectDesktopClassTokens(cancel, [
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
    ]);
    expectDesktopClassTokens(saveButton, [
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
      "bg-[var(--accent)]",
      "text-[var(--accent-foreground)]",
      "shadow",
      "hover:bg-[var(--accent-hover)]",
      "h-9",
      "px-4",
      "py-2",
    ]);
  });

  it("disables every dialog exit while saving and enables it after failure", async () => {
    api.getOutgoings.mockResolvedValue(DATA);
    let refuse!: (reason?: unknown) => void;
    api.justifyOutgoing.mockImplementation(
      () =>
        new Promise((_, reject) => {
          refuse = reject;
        }) as never,
    );
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-1");
    fireEvent.click(screen.getByTestId("justify-1"));
    const close = within(dialog()).getByRole("button", { name: "Close" });
    const cancel = within(dialog()).getByRole("button", { name: "Cancel" });
    const saveButton = save();

    fireEvent.click(saveButton);
    await waitFor(() => expect(api.justifyOutgoing).toHaveBeenCalledTimes(1));
    expect(close).toBeDisabled();
    expect(cancel).toBeDisabled();
    expect(saveButton).toBeDisabled();

    await act(async () => refuse(new Error("CONTOH failure")));
    expect(await within(dialog()).findByRole("alert")).toBeInTheDocument();
    expect(close).toBeEnabled();
    expect(cancel).toBeEnabled();
    expect(saveButton).toBeEnabled();
  });

  it.each([
    ["2026-11-30", "Mon 30 Nov 2026"],
    ["not-a-date", "not-a-date"],
  ])("shows the bank date %s as %s in the Justify dialog", async (txnDate, expected) => {
    api.getOutgoings.mockResolvedValue({
      ...DATA,
      items: DATA.items.map((item) =>
        item.id === 1 ? { ...item, txn_date: txnDate } : item,
      ),
    });
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-1");
    fireEvent.click(screen.getByTestId("justify-1"));
    expect(within(dialog()).getByText("Date").nextElementSibling?.textContent).toBe(
      expected,
    );
  });

  it("has no visible text or accessible name that calls a payment an outgoing", async () => {
    api.getOutgoings.mockResolvedValue(DATA);
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-1");
    fireEvent.click(screen.getByTestId("justify-1"));
    const view = screen.getByTestId("outgoings");

    expect(within(view).queryAllByText(/outgoing/i)).toEqual([]);
    for (const element of [view, ...view.querySelectorAll("*")]) {
      expect(element).not.toHaveAccessibleName(/outgoing/i);
    }
  });

  it("preselects the category from the reading and sends exactly the body", async () => {
    api.getOutgoings.mockResolvedValue(DATA);
    api.justifyOutgoing.mockResolvedValue({
      txn_id: 1,
      justification_id: 1,
      state: "justified",
    });
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-1");
    fireEvent.click(screen.getByTestId("justify-1"));
    expect(field("Category")).toHaveValue("pnbp_case");
    // offered because the reading points to it, and said to be a suggestion
    expect(field("Category")).toHaveAccessibleDescription(SUGGESTED);
    expect(save()).toBeEnabled();
    practices.mockResolvedValue([
      practice(44, "Klien Lain", "Contoh Layanan"),
      practice(45, "Contoh Klien", "KITAS Investor"),
    ]);
    type("Case", "Contoh");
    expect(save()).toBeDisabled(); // typed, nothing picked yet: never saved without its case
    await pickCase("Case", "Contoh", /Contoh Klien/);
    expect(practices).toHaveBeenLastCalledWith({ search: "Contoh", limit: 8 });
    expect(dialog()).toHaveTextContent("Contoh Klien — KITAS Investor");
    expect(save()).toBeEnabled();
    fireEvent.click(save());
    await waitFor(() =>
      expect(api.justifyOutgoing).toHaveBeenCalledWith(1, {
        category: "pnbp_case",
        practice_id: 45,
      }),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(toast.toast).toHaveBeenCalledWith(
      expect.objectContaining({
        title: "Justified",
        variant: "slip",
        duration: 10_000,
        action: expect.objectContaining({ label: "Undo" }),
      }),
    );
    await waitFor(() => expect(api.getOutgoings).toHaveBeenCalledTimes(2));
    // the toast's button calls the existing undo endpoint for that debit
    let finish!: (v: unknown) => void;
    api.undoOutgoingJustification.mockImplementation(
      () => new Promise((r) => (finish = r)) as never,
    );
    const slip = toast.toast.mock.calls[0][0];
    // two presses with the request still pending: exactly one request
    await act(async () => slip.action.onClick());
    await act(async () => slip.action.onClick());
    expect(api.undoOutgoingJustification).toHaveBeenCalledTimes(1);
    expect(api.undoOutgoingJustification).toHaveBeenCalledWith(1);
    await act(async () =>
      finish({ txn_id: 1, justification_id: 1, state: "to_justify" }),
    );
    expect(api.undoOutgoingJustification).toHaveBeenCalledTimes(1);
  });

  it("asks for the category where the reading names none, and Other needs its note", async () => {
    api.getOutgoings.mockResolvedValue(DATA);
    api.justifyOutgoing.mockResolvedValue({
      txn_id: 2,
      justification_id: 1,
      state: "justified",
    });
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-2");
    fireEvent.click(screen.getByTestId("justify-2"));
    // nothing is chosen for her, and nothing says "suggested"
    expect(field("Category")).toHaveValue("");
    expect(field("Category")).toHaveDisplayValue("Choose…");
    expect(field("Category")).not.toHaveAccessibleDescription();
    expect(within(dialog()).queryByText(SUGGESTED)).toBeNull();
    // the placeholder is not a choice: it cannot be picked back
    const placeholder = (field("Category") as HTMLSelectElement).options[0];
    expect(placeholder).toHaveTextContent("Choose…");
    expect(placeholder).toBeDisabled();
    expect(save()).toBeDisabled();
    expect(dialog()).toHaveTextContent("Choose a category.");
    // a note alone does not open Save: no category is chosen yet
    type("Note", "  Office water  ");
    expect(save()).toBeDisabled();
    expect(dialog()).not.toHaveTextContent("Other needs a note.");
    choose("other");
    expect(dialog()).not.toHaveTextContent("Choose a category.");
    expect(save()).toBeEnabled();
    type("Note", " ");
    expect(save()).toBeDisabled();
    expect(dialog()).toHaveTextContent("Other needs a note.");
    type("Note", "  Office water  ");
    expect(save()).toBeEnabled();
    fireEvent.click(save());
    await waitFor(() =>
      expect(api.justifyOutgoing).toHaveBeenCalledWith(2, {
        category: "other",
        note: "Office water",
      }),
    );
  });

  it("says the category is a suggestion only while it is the one the reading points to", async () => {
    api.getOutgoings.mockResolvedValue(DATA);
    api.justifyOutgoing.mockResolvedValue({
      txn_id: 1,
      justification_id: 1,
      state: "justified",
    });
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-1");
    fireEvent.click(screen.getByTestId("justify-1"));
    expect(within(dialog()).getByText(SUGGESTED)).toBeInTheDocument();
    choose("tax");
    expect(within(dialog()).queryByText(SUGGESTED)).toBeNull();
    expect(field("Category")).not.toHaveAccessibleDescription();
    choose("pnbp_case");
    expect(field("Category")).toHaveAccessibleDescription(SUGGESTED);
    choose("tax");
    fireEvent.click(save());
    await waitFor(() =>
      expect(api.justifyOutgoing).toHaveBeenCalledWith(1, { category: "tax" }),
    );
  });

  it("holds a cash withdrawal until recipient, note and lines add up exactly", async () => {
    api.getOutgoings.mockResolvedValue(CASH);
    api.justifyOutgoing.mockResolvedValue({
      txn_id: 9,
      justification_id: 1,
      state: "justified",
    });
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-9");
    fireEvent.click(screen.getByTestId("justify-9"));
    expect(field("Category")).toHaveValue("cash_withdrawal");
    expect(save()).toBeDisabled();
    type("Recipient", "Contoh Penerima");
    type("Note", "Weekly cash");
    expect(save()).toBeDisabled(); // no line yet
    addLine();
    type("Line 1 amount", "600000");
    type("Line 1 note", "Courier");
    expect(screen.getByTestId("justify-remaining").textContent).toMatch(
      /400\.000/,
    );
    expect(save()).toBeDisabled(); // remaining is not 0
    addLine();
    type("Line 2 amount", "500000");
    type("Line 2 note", "Stamps");
    expect(save()).toBeDisabled(); // 100000 too much
    type("Line 2 amount", "400000");
    practices.mockResolvedValue([
      practice(77, "Contoh Klien", "Contoh Layanan"),
    ]);
    await pickCase("Line 2 case", "Contoh", /Contoh Klien/);
    expect(save()).toBeEnabled();
    type("Recipient", "  ");
    expect(save()).toBeDisabled();
    type("Recipient", "Contoh Penerima");
    fireEvent.click(save());
    await waitFor(() =>
      expect(api.justifyOutgoing).toHaveBeenCalledWith(9, {
        category: "cash_withdrawal",
        recipient: "Contoh Penerima",
        note: "Weekly cash",
        lines: [
          { amount_idr: 600000, category: "other", note: "Courier" },
          {
            amount_idr: 400000,
            category: "other",
            note: "Stamps",
            practice_id: 77,
          },
        ],
      }),
    );
  });

  it("never turns a signed, decimal or foreign amount into another number", async () => {
    api.getOutgoings.mockResolvedValue(CASH);
    api.justifyOutgoing.mockResolvedValue({
      txn_id: 9,
      justification_id: 1,
      state: "justified",
    });
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-9");
    fireEvent.click(screen.getByTestId("justify-9"));
    type("Recipient", "Contoh Penerima");
    type("Note", "Weekly cash");
    addLine();
    type("Line 1 note", "Courier");
    for (const bad of [
      "-1000000",
      "1000000.5",
      "1000000,5",
      "1e6",
      "Rp 1000000",
    ]) {
      type("Line 1 amount", bad);
      expect(save()).toBeDisabled();
    }
    type("Line 1 amount", "1.000.000");
    expect(save()).toBeEnabled();
    practices.mockResolvedValue([
      practice(77, "Contoh Klien", "Contoh Layanan"),
    ]);
    type("Line 1 case", "Contoh");
    expect(save()).toBeDisabled(); // a line's case typed and not picked holds Save too
    await pickCase("Line 1 case", "Contoh", /Contoh Klien/);
    expect(save()).toBeEnabled();
    fireEvent.click(save());
    await waitFor(() =>
      expect(api.justifyOutgoing).toHaveBeenCalledWith(9, {
        category: "cash_withdrawal",
        recipient: "Contoh Penerima",
        note: "Weekly cash",
        lines: [
          {
            amount_idr: 1000000,
            category: "other",
            note: "Courier",
            practice_id: 77,
          },
        ],
      }),
    );
  });

  it("removing a line moves the remaining amount", async () => {
    api.getOutgoings.mockResolvedValue(CASH);
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-9");
    fireEvent.click(screen.getByTestId("justify-9"));
    addLine();
    type("Line 1 amount", "1000000");
    expect(screen.getByTestId("justify-remaining").textContent).not.toMatch(
      /[1-9]/,
    );
    fireEvent.click(
      within(dialog()).getByRole("button", { name: "Remove line 1" }),
    );
    expect(screen.getByTestId("justify-remaining").textContent).toMatch(
      /1\.000\.000/,
    );
  });

  it("shows a plain sentence when justify is refused, and keeps the dialog", async () => {
    api.getOutgoings.mockResolvedValue(DATA);
    api.justifyOutgoing.mockRejectedValue(
      new Error("this debit is already justified: undo it first"),
    );
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-1");
    fireEvent.click(screen.getByTestId("justify-1"));
    fireEvent.click(save());
    expect(await within(dialog()).findByRole("alert")).toHaveTextContent(
      "This debit is already justified. Reload the page; to change it, undo it first.",
    );
    expect(save()).toBeEnabled();
    expect(api.getOutgoings).toHaveBeenCalledTimes(1);
  });

  it("offers Undo for a justification of any day, not on a followed fee", async () => {
    api.getOutgoings.mockResolvedValue(JUSTIFIED);
    api.undoOutgoingJustification.mockResolvedValue({
      txn_id: 6,
      justification_id: 1,
      state: "to_justify",
    });
    render(<OutgoingsView />);
    fireEvent.click(await screen.findByRole("button", { name: /^Justified/ }));
    await screen.findByTestId("outgoing-6");
    expect(screen.getByTestId("undo-6")).toBeInTheDocument();
    expectPhoneTextAction(screen.getByTestId("undo-6"));
    expect(screen.queryByTestId("undo-7")).toBeNull(); // fee follows its transfer
    expect(screen.getByTestId("undo-5")).toBeInTheDocument(); // justified on an earlier day
    fireEvent.click(screen.getByTestId("undo-5"));
    fireEvent.click(
      within(screen.getByTestId("undo-ask-5")).getByRole("button", { name: "Yes, undo" }),
    );
    await waitFor(() =>
      expect(api.undoOutgoingJustification).toHaveBeenCalledWith(5),
    );
    expect(api.undoOutgoingJustification).toHaveBeenCalledTimes(1);
    expect(toast.success).toHaveBeenCalled();
  });

  it("shows a plain sentence when undo is refused", async () => {
    api.getOutgoings.mockResolvedValue(JUSTIFIED);
    api.undoOutgoingJustification.mockRejectedValue(
      new Error("this debit has no justification to undo"),
    );
    render(<OutgoingsView />);
    fireEvent.click(await screen.findByRole("button", { name: /^Justified/ }));
    await screen.findByTestId("undo-6");
    fireEvent.click(screen.getByTestId("undo-6"));
    fireEvent.click(
      within(screen.getByTestId("undo-ask-6")).getByRole("button", { name: "Yes, undo" }),
    );
    expect(await within(row(6)).findByRole("alert")).toHaveTextContent(
      "There is nothing to undo here. Reload the page to see where it stands.",
    );
    expect(toast.error).toHaveBeenCalled();
  });

  describe("Undo asks first", () => {
    const SENTENCE =
      "Undo this justification? The payment goes back to To justify, and what was written for it is cleared.";
    const openJustified = async () => {
      api.getOutgoings.mockResolvedValue(JUSTIFIED);
      api.undoOutgoingJustification.mockResolvedValue({
        txn_id: 6,
        justification_id: 1,
        state: "to_justify",
      });
      render(<OutgoingsView />);
      fireEvent.click(await screen.findByRole("button", { name: /^Justified/ }));
      await screen.findByTestId("undo-6");
    };

    it("sends nothing on the first press, keeps or sends on the answer", async () => {
      await openJustified();
      fireEvent.click(screen.getByTestId("undo-6"));
      expect(api.undoOutgoingJustification).not.toHaveBeenCalled();
      const ask = screen.getByTestId("undo-ask-6");
      expect(ask).toHaveAttribute("role", "group");
      expect(screen.getByRole("group", { name: SENTENCE })).toBe(ask);
      expect(
        within(ask).getAllByRole("button").map((b) => b.textContent),
      ).toEqual(["Yes, undo", "Keep it"]);
      expect(ask).toHaveClass("gap-y-1", "max-sm:gap-y-2");
      for (const button of within(ask).getAllByRole("button")) {
        expectPhoneTextAction(button);
      }
      expect(screen.queryByTestId("undo-6")).toBeNull();
      expect(within(ask).getByRole("button", { name: "Keep it" })).toHaveFocus();

      fireEvent.click(within(ask).getByRole("button", { name: "Keep it" }));
      expect(screen.queryByTestId("undo-ask-6")).toBeNull();
      expect(screen.getByTestId("undo-6")).toHaveFocus();
      expect(api.undoOutgoingJustification).not.toHaveBeenCalled();

      fireEvent.click(screen.getByTestId("undo-6"));
      fireEvent.keyDown(
        within(screen.getByTestId("undo-ask-6")).getByRole("button", { name: "Keep it" }),
        { key: "Escape" },
      );
      expect(screen.queryByTestId("undo-ask-6")).toBeNull();
      expect(screen.getByTestId("undo-6")).toHaveFocus();
      expect(api.undoOutgoingJustification).not.toHaveBeenCalled();

      fireEvent.click(screen.getByTestId("undo-6"));
      fireEvent.click(
        within(screen.getByTestId("undo-ask-6")).getByRole("button", { name: "Yes, undo" }),
      );
      await waitFor(() =>
        expect(api.undoOutgoingJustification).toHaveBeenCalledWith(6),
      );
      expect(api.undoOutgoingJustification).toHaveBeenCalledTimes(1);
      await waitFor(() => expect(screen.queryByTestId("undo-ask-6")).toBeNull());
    });

    it("says it is undoing and takes no second answer while the undo is sent", async () => {
      await openJustified();
      let answer!: (v: { txn_id: number; justification_id: number; state: "to_justify" }) => void;
      api.undoOutgoingJustification.mockImplementationOnce(
        () => new Promise((r) => (answer = r)) as never,
      );
      fireEvent.click(screen.getByTestId("undo-6"));
      const ask = screen.getByTestId("undo-ask-6");
      fireEvent.click(within(ask).getByRole("button", { name: "Yes, undo" }));
      const busy = within(ask).getByRole("button", { name: "Undoing…" });
      expect(busy).toBeDisabled();
      expect(within(ask).getByRole("button", { name: "Keep it" })).toBeDisabled();
      fireEvent.click(busy);
      fireEvent.keyDown(busy, { key: "Escape" });
      expect(screen.getByTestId("undo-ask-6")).toBeInTheDocument();
      expect(api.undoOutgoingJustification).toHaveBeenCalledTimes(1);
      answer({ txn_id: 6, justification_id: 1, state: "to_justify" });
      await waitFor(() => expect(screen.queryByTestId("undo-ask-6")).toBeNull());
      expect(api.undoOutgoingJustification).toHaveBeenCalledTimes(1);
    });

    it("keeps one question open on the page", async () => {
      await openJustified();
      fireEvent.click(screen.getByTestId("undo-6"));
      expect(screen.getAllByRole("group", { name: SENTENCE })).toHaveLength(1);
      fireEvent.click(screen.getByTestId("undo-5"));
      expect(screen.getAllByRole("group", { name: SENTENCE })).toHaveLength(1);
      expect(screen.queryByTestId("undo-ask-6")).toBeNull();
      expect(screen.getByTestId("undo-ask-5")).toBeInTheDocument();
      expect(screen.getByTestId("undo-6")).toBeInTheDocument();
    });

    it("closes the question, sending nothing, when she switches tab", async () => {
      api.getOutgoings.mockImplementation(async (opts) =>
        opts?.state === "justified" ? JUSTIFIED : DATA,
      );
      render(<OutgoingsView />);
      fireEvent.click(await screen.findByRole("button", { name: /^Justified/ }));
      fireEvent.click(await screen.findByTestId("undo-6"));
      expect(screen.getByTestId("undo-ask-6")).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: /^To justify/ }));
      await screen.findByTestId("outgoing-1");
      fireEvent.click(screen.getByRole("button", { name: /^Justified/ }));
      expect(await screen.findByTestId("undo-6")).toBeInTheDocument();
      expect(screen.queryByRole("group", { name: SENTENCE })).toBeNull();
      expect(api.undoOutgoingJustification).not.toHaveBeenCalled();
    });
  });

  describe("Case picker", () => {
    const open = async () => {
      api.getOutgoings.mockResolvedValue(DATA);
      render(<OutgoingsView />);
      await screen.findByTestId("outgoing-1");
      fireEvent.click(screen.getByTestId("justify-1"));
    };

    it("makes every case search result a 44 px phone tap target", async () => {
      await open();
      const search = field("Case");
      expect(search).toHaveClass("max-sm:min-h-11", "max-sm:text-base");
      expectDesktopClassTokens(search, [
        "w-full",
        "rounded-md",
        "border",
        "border-[var(--bz-border)]",
        "bg-transparent",
        "py-1.5",
        "pl-7",
        "pr-7",
        "text-sm",
      ]);
      let finish!: (rows: Practice[]) => void;
      practices.mockImplementation(
        () => new Promise((resolve) => (finish = resolve)),
      );
      type("Case", "Contoh");
      await waitFor(() => expect(practices).toHaveBeenCalledTimes(1));
      const icons = search.parentElement?.querySelectorAll("svg") ?? [];
      expect(icons).toHaveLength(2);
      for (const icon of icons) {
        expect(icon).toHaveClass("top-1/2", "-translate-y-1/2");
      }
      await act(async () =>
        finish([practice(45, "Contoh Klien", "Contoh Layanan")]),
      );
      const list = await within(dialog()).findByRole("list", {
        name: "Case: cases found",
      });
      const result = within(list).getByRole("button", {
        name: /Contoh Klien/,
      });

      expect(result).toHaveClass("max-sm:min-h-11", "max-sm:min-w-11");
      expect(list).toHaveClass("max-sm:space-y-2", "max-sm:divide-y-0");
      expectDesktopClassTokens(result, [
        "w-full",
        "px-2",
        "py-1.5",
        "text-left",
        "hover:bg-[var(--bz-surface-2)]",
      ]);
    });

    it("makes Change a bordered phone tap target without changing its desktop underline", async () => {
      await open();
      practices.mockResolvedValue([
        practice(45, "Contoh Klien", "Contoh Layanan"),
      ]);
      await pickCase("Case", "Contoh", /Contoh Klien/);
      const change = within(dialog()).getByRole("button", {
        name: "Change Case",
      });

      expectPhoneTapTarget(change);
      expect(change).toHaveClass(
        "underline",
        "max-sm:rounded",
        "max-sm:border",
        "max-sm:border-[var(--bz-border)]",
        "max-sm:px-3",
        "max-sm:text-sm",
        "max-sm:no-underline",
      );
      expectDesktopClassTokens(change, [
        "shrink-0",
        "text-xs",
        "font-medium",
        "underline",
      ]);
    });

    it("searches from two letters and says when nothing is found or the search fails", async () => {
      await open();
      type("Case", "C");
      await new Promise((r) => setTimeout(r, 400));
      expect(practices).not.toHaveBeenCalled();
      practices.mockResolvedValue([]);
      type("Case", "Zz");
      expect(
        await within(dialog()).findByText(/No case found/),
      ).toBeInTheDocument();
      practices.mockRejectedValue(new Error("down"));
      type("Case", "Zzz");
      expect(
        await within(dialog()).findByText(/Could not search the cases/),
      ).toBeInTheDocument();
      type("Case", "");
      expect(save()).toBeEnabled(); // an emptied box holds nothing back
    });

    it("shows the service, the family member and the month the case opened", async () => {
      await open();
      practices.mockResolvedValue([
        practice(45, "Contoh Klien", "KITAS Investor", {
          family_member_name: "Anak Contoh",
          start_date: "2026-09-14",
        }),
      ]);
      type("Case", "Contoh");
      const list = await within(dialog()).findByRole("list", {
        name: "Case: cases found",
      });
      expect(list).toHaveTextContent(
        "Contoh KlienKITAS Investor · for Anak Contoh · opened Sep 2026",
      );
    });

    it("drops an answer that arrives after the text changed", async () => {
      await open();
      let first!: (v: Practice[]) => void;
      practices
        .mockImplementationOnce(() => new Promise((r) => (first = r)))
        .mockResolvedValueOnce([practice(46, "Klien Baru", "Contoh Layanan")]);
      type("Case", "Kl");
      await waitFor(() => expect(practices).toHaveBeenCalledTimes(1));
      type("Case", "Klien");
      await within(dialog()).findByRole("button", { name: /Klien Baru/ });
      await act(async () => first([practice(45, "Klien Lama", "Lama")]));
      expect(within(dialog()).queryByText("Klien Lama")).toBeNull();
    });

    it("Change takes the case back off before saving", async () => {
      await open();
      api.justifyOutgoing.mockResolvedValue({
        txn_id: 1,
        justification_id: 1,
        state: "justified",
      });
      practices.mockResolvedValue([practice(45, "Contoh Klien", "Contoh")]);
      await pickCase("Case", "Contoh", /Contoh Klien/);
      fireEvent.click(
        within(dialog()).getByRole("button", { name: "Change Case" }),
      );
      expect(field("Case")).toHaveValue("");
      fireEvent.click(save());
      await waitFor(() =>
        expect(api.justifyOutgoing).toHaveBeenCalledWith(1, {
          category: "pnbp_case",
        }),
      );
    });

    it("shows the number of a case only when the case no longer exists", async () => {
      const gone = structuredClone(JUSTIFIED);
      gone.items[0].justification!.case = null;
      api.getOutgoings.mockResolvedValue(gone);
      render(<OutgoingsView />);
      fireEvent.click(
        await screen.findByRole("button", { name: /^Justified/ }),
      );
      expect(await screen.findByTestId("justification-6")).toHaveTextContent(
        "case 321",
      );
    });
  });

  describe("Justify all PNBP", () => {
    const pnbp = (id: number, day: number, code: string, n: number) => ({
      id,
      txn_date: `2026-11-${day}`,
      posted_at: `2026-11-${day}T10:00:00`,
      amount_idr: 1000000 * id,
      kind: "government_fee",
      description: `EMPN BILLING  ${code}`,
      company_key: "bayu",
      reading: {
        label: "PNBP",
        billing_code: code,
        detail: `e-billing ${code}`,
        code_debits: n,
      },
      fee_of_txn_id: null,
      state: "to_justify" as const,
      justification: null,
    });
    const LIST: OutgoingsResponse = {
      items: [
        pnbp(14, 21, "820261121000004", 1),
        pnbp(13, 20, "820261019000001", 2),
        pnbp(12, 19, "820261119000002", 1),
        pnbp(11, 18, "820261118000001", 1),
        DATA.items[1],
      ],
      by_kind: [],
      n: 5,
      total_idr: 0,
      n_justified: 0,
      justified_total_idr: 0,
    };
    const bar = () => screen.getByTestId("pnbp-batch");

    it("flags a code debited twice and leaves it out of the batch", async () => {
      api.getOutgoings.mockResolvedValue(LIST);
      render(<OutgoingsView />);
      await screen.findByTestId("outgoing-13");
      expect(screen.getByTestId("code-twice-13").textContent).toBe(
        "Paid twice?",
      );
      expect(screen.queryByTestId("code-twice-14")).toBeNull();
      expect(
        within(bar()).getByText(
          "1 PNBP looks paid twice: check it and justify it by hand.",
        ),
      ).toBeTruthy();
      // the newest single-code ones, up to the limit: 14 and 12, never 13
      expect(
        within(bar()).getByRole("button", { name: "Justify all PNBP (2)" }),
      ).toBeTruthy();
    });

    it("makes every PNBP batch action finger-sized on a phone", async () => {
      api.getOutgoings.mockResolvedValue(LIST);
      render(<OutgoingsView />);
      await screen.findByTestId("outgoing-14");
      const justifyAll = within(bar()).getByRole("button", {
        name: "Justify all PNBP (2)",
      });
      expectPhoneTapTarget(justifyAll);
      fireEvent.click(justifyAll);
      const yes = within(bar()).getByRole("button", { name: "Yes, justify all" });
      const cancel = within(bar()).getByRole("button", { name: "Cancel" });
      expectPhoneTapTarget(yes);
      expectPhoneTextAction(cancel);
      expect(yes.parentElement).toHaveClass("flex", "flex-wrap", "gap-3");
    });

    it("asks first, sends the ids, then offers Undo of that batch", async () => {
      api.getOutgoings.mockResolvedValue(LIST);
      api.justifyPnbpBatch.mockResolvedValue({
        batch_id: "b-1",
        n: 2,
        total_idr: 26000000,
        state: "justified",
      });
      api.undoOutgoingBatch.mockResolvedValue({
        batch_id: "b-1",
        n: 2,
        state: "to_justify",
      });
      render(<OutgoingsView />);
      await screen.findByTestId("outgoing-14");
      fireEvent.click(
        within(bar()).getByRole("button", { name: /Justify all PNBP/ }),
      );
      expect(
        within(bar()).getByText(/Mark the 2 PNBP payments as justified\?/),
      ).toBeTruthy();
      expect(api.justifyPnbpBatch).not.toHaveBeenCalled();
      fireEvent.click(
        within(bar()).getByRole("button", { name: "Yes, justify all" }),
      );
      await waitFor(() =>
        expect(api.justifyPnbpBatch).toHaveBeenCalledWith([14, 12]),
      );
      await waitFor(() =>
        expect(toast.success).toHaveBeenCalledWith("2 PNBP justified"),
      );
      const status = await within(bar()).findByRole("status");
      expect(status.textContent).toBe("2 PNBP justified. Undo");
      const statusUndo = within(status).getByRole("button", { name: "Undo" });
      expectPhoneTextAction(statusUndo);
      fireEvent.click(statusUndo);
      expect(api.undoOutgoingBatch).not.toHaveBeenCalled();
      fireEvent.click(
        within(status).getByRole("button", { name: "Yes, undo all 2" }),
      );
      await waitFor(() =>
        expect(api.undoOutgoingBatch).toHaveBeenCalledWith("b-1"),
      );
      await waitFor(() => expect(screen.queryByRole("status")).toBeNull());
    });

    it("offers the button only where the PNBP are on screen", async () => {
      // Gate r1 on #616: with the Transfer filter the button sent PNBP the accountant could not see.
      api.getOutgoings.mockResolvedValue({
        ...LIST,
        by_kind: [
          { kind: "government_fee", label: "PNBP", n: 4, total_idr: 50000000 },
          {
            kind: "transfer_out",
            label: "Transfer",
            n: 1,
            total_idr: 12000000,
          },
        ],
      });
      render(<OutgoingsView />);
      await screen.findByTestId("outgoing-14");
      const filter = screen.getByRole("group", { name: "Filter by kind" });
      fireEvent.click(
        within(filter).getByRole("button", { name: /^Transfer/ }),
      );
      expect(screen.queryByTestId("pnbp-batch")).toBeNull();
      fireEvent.click(within(filter).getByRole("button", { name: /^PNBP/ }));
      expect(
        within(bar()).getByRole("button", { name: "Justify all PNBP (2)" }),
      ).toBeTruthy();
    });

    it("keeps the Undo of a set after the Bali day is over", async () => {
      vi.useFakeTimers({ toFake: ["Date"] });
      try {
        vi.setSystemTime(new Date("2026-11-22T15:59:00Z")); // 23:59 WITA
        api.getOutgoings.mockResolvedValue(LIST);
        api.justifyPnbpBatch.mockResolvedValue({
          batch_id: "b-1",
          n: 2,
          total_idr: 26000000,
          state: "justified",
        });
        api.undoOutgoingBatch.mockResolvedValue({
          batch_id: "b-1",
          n: 2,
          state: "to_justify",
        });
        render(<OutgoingsView />);
        await screen.findByTestId("outgoing-14");
        fireEvent.click(
          within(bar()).getByRole("button", { name: /Justify all PNBP/ }),
        );
        fireEvent.click(
          within(bar()).getByRole("button", { name: "Yes, justify all" }),
        );
        await within(bar()).findByRole("status");
        vi.setSystemTime(new Date("2026-11-22T16:01:00Z")); // 00:01 WITA, next day
        fireEvent.click(screen.getByRole("button", { name: /^Justified/ }));
        fireEvent.click(screen.getByRole("button", { name: /^To justify/ }));
        await screen.findByTestId("outgoing-14");
        const status = screen.getByRole("status");
        fireEvent.click(within(status).getByRole("button", { name: "Undo" }));
        fireEvent.click(
          within(status).getByRole("button", { name: "Yes, undo all 2" }),
        );
        await waitFor(() =>
          expect(api.undoOutgoingBatch).toHaveBeenCalledWith("b-1"),
        );
      } finally {
        vi.useRealTimers();
      }
    });

    it("says the batch can be undone, without the word today", async () => {
      api.getOutgoings.mockResolvedValue(LIST);
      render(<OutgoingsView />);
      await screen.findByTestId("outgoing-14");
      fireEvent.click(
        within(bar()).getByRole("button", { name: /Justify all PNBP/ }),
      );
      const ask = within(bar()).getByText(/Mark the 2 PNBP payments/);
      expect(ask.textContent).toMatch(/ · You can undo it\.$/);
      expect(ask.textContent).not.toMatch(/today/i);
    });

    it("Cancel sends nothing", async () => {
      api.getOutgoings.mockResolvedValue(LIST);
      render(<OutgoingsView />);
      await screen.findByTestId("outgoing-14");
      fireEvent.click(
        within(bar()).getByRole("button", { name: /Justify all PNBP/ }),
      );
      fireEvent.click(within(bar()).getByRole("button", { name: "Cancel" }));
      expect(
        within(bar()).getByRole("button", { name: /Justify all PNBP/ }),
      ).toBeTruthy();
      expect(api.justifyPnbpBatch).not.toHaveBeenCalled();
    });

    it("shows a plain sentence for the refusal and keeps the question open", async () => {
      api.getOutgoings.mockResolvedValue(LIST);
      api.justifyPnbpBatch.mockRejectedValue(
        new Error("a debit is already justified: reload the list"),
      );
      render(<OutgoingsView />);
      await screen.findByTestId("outgoing-14");
      fireEvent.click(
        within(bar()).getByRole("button", { name: /Justify all PNBP/ }),
      );
      fireEvent.click(
        within(bar()).getByRole("button", { name: "Yes, justify all" }),
      );
      expect((await within(bar()).findByRole("alert")).textContent).toBe(
        "This debit is already justified. Reload the page; to change it, undo it first.",
      );
      expect(
        within(bar()).getByRole("button", { name: "Yes, justify all" }),
      ).toBeTruthy();
    });

    it("offers no batch when no PNBP has a single code", async () => {
      api.getOutgoings.mockResolvedValue(DATA); // a reading without code_debits
      render(<OutgoingsView />);
      await screen.findByTestId("outgoing-1");
      expect(screen.queryByTestId("pnbp-batch")).toBeNull();
    });

    it("offers Undo on Justified for every batch, whatever its day", async () => {
      const done = (id: number, batch: string, at: string, size = 2) => ({
        ...pnbp(id, 19, `82026111900000${id}`, 1),
        state: "justified" as const,
        justification: {
          category: "pnbp_case" as const,
          practice_id: null,
          recipient: null,
          note: null,
          lines: [],
          by: "staff@example.test",
          at,
          batch_id: batch,
          batch_active_count: size,
        },
      });
      api.getOutgoings.mockImplementation(async (opts) =>
        opts?.state === "justified"
          ? {
              ...JUSTIFIED,
              items: [
                done(1, "b-today", todayIso()),
                done(2, "b-today", todayIso()),
                done(4, "b-partial", todayIso(), 3),
                done(3, "b-old", "2026-11-02T03:00:00+00:00", 1),
              ],
            }
          : DATA,
      );
      api.undoOutgoingBatch.mockResolvedValue({
        batch_id: "b-today",
        n: 2,
        state: "to_justify",
      });
      render(<OutgoingsView />);
      await screen.findByTestId("outgoing-1");
      fireEvent.click(screen.getByRole("button", { name: /^Justified/ }));
      const today = await screen.findByTestId("batch-b-today");
      expect(today.textContent).toMatch(/^2 PNBP justified together ·/);
      // the two debits of the set, Rp 1.000.000 and Rp 2.000.000, in whole rupiah
      expect(today.textContent?.replace(/\s+/g, " ")).toMatch(
        /^2 PNBP justified together · Rp 3\.000\.000(?!\d)/,
      );
      expect(shortenedAmounts()).toEqual([]);
      expect(today.textContent).not.toMatch(/today/i);
      const old = screen.getByTestId("batch-b-old");
      const oldUndoButton = within(old).getByRole("button", { name: "Undo" });
      expectPhoneTextAction(oldUndoButton);
      expect(oldUndoButton.parentElement).toHaveClass("flex", "flex-wrap", "gap-3");
      const partial = screen.getByTestId("batch-b-partial");
      expect(
        within(partial).queryByRole("button", { name: "Undo" }),
      ).toBeNull();
      expect(screen.getByTestId("undo-4")).toBeInTheDocument();
      expect(screen.getByTestId("justification-1").textContent).toMatch(
        /Justified together/,
      );
      fireEvent.click(within(today).getByRole("button", { name: "Undo" }));
      fireEvent.click(
        within(today).getByRole("button", { name: "Yes, undo all 2" }),
      );
      await waitFor(() =>
        expect(api.undoOutgoingBatch).toHaveBeenCalledWith("b-today"),
      );
      const oldUndo = within(old).getByRole("button", { name: "Undo" });
      await waitFor(() => expect(oldUndo).toBeEnabled());
      fireEvent.click(oldUndo);
      fireEvent.click(
        within(old).getByRole("button", { name: "Yes, undo" }),
      );
      await waitFor(() =>
        expect(api.undoOutgoingBatch).toHaveBeenCalledWith("b-old"),
      );
    });

    describe("Undo of a set asks first", () => {
      const SET2 =
        "Undo all 2? They go back to To justify, and each one has to be justified again.";
      const SET1 =
        "Undo this one? It goes back to To justify, and has to be justified again.";
      const done = (id: number, batch: string, size: number) => ({
        ...pnbp(id, 19, `82026111900000${id}`, 1),
        state: "justified" as const,
        justification: {
          category: "pnbp_case" as const,
          practice_id: null,
          recipient: null,
          note: null,
          lines: [],
          by: "staff@example.test",
          at: todayIso(),
          batch_id: batch,
          batch_active_count: size,
        },
      });

      it("on the Justified tab: a set of 2 asks, Keep sends nothing, Yes sends once", async () => {
        api.getOutgoings.mockImplementation(async (opts) =>
          opts?.state === "justified"
            ? { ...JUSTIFIED, items: [done(1, "b-two", 2), done(2, "b-two", 2)] }
            : DATA,
        );
        api.undoOutgoingBatch.mockResolvedValue({
          batch_id: "b-two",
          n: 2,
          state: "to_justify",
        });
        render(<OutgoingsView />);
        await screen.findByTestId("outgoing-1");
        fireEvent.click(screen.getByRole("button", { name: /^Justified/ }));
        const line = await screen.findByTestId("batch-b-two");
        fireEvent.click(within(line).getByRole("button", { name: "Undo" }));
        expect(api.undoOutgoingBatch).not.toHaveBeenCalled();
        const ask = screen.getByTestId("batch-ask-b-two");
        expect(screen.getByRole("group", { name: SET2 })).toBe(ask);
        expect(
          within(ask).getAllByRole("button").map((b) => b.textContent),
        ).toEqual(["Yes, undo all 2", "Keep them"]);
        expect(within(ask).getByRole("button", { name: "Keep them" })).toHaveFocus();
        fireEvent.keyDown(within(ask).getByRole("button", { name: "Keep them" }), {
          key: "Escape",
        });
        expect(screen.queryByTestId("batch-ask-b-two")).toBeNull();
        expect(within(line).getByRole("button", { name: "Undo" })).toHaveFocus();
        fireEvent.click(within(line).getByRole("button", { name: "Undo" }));
        fireEvent.click(
          within(screen.getByTestId("batch-ask-b-two")).getByRole("button", {
            name: "Keep them",
          }),
        );
        expect(api.undoOutgoingBatch).not.toHaveBeenCalled();
        fireEvent.click(within(line).getByRole("button", { name: "Undo" }));
        fireEvent.click(
          within(screen.getByTestId("batch-ask-b-two")).getByRole("button", {
            name: "Yes, undo all 2",
          }),
        );
        await waitFor(() =>
          expect(api.undoOutgoingBatch).toHaveBeenCalledWith("b-two"),
        );
        expect(api.undoOutgoingBatch).toHaveBeenCalledTimes(1);
      });

      it("on the status line after Yes, justify all: Undo asks first", async () => {
        api.getOutgoings.mockResolvedValue(LIST);
        api.justifyPnbpBatch.mockResolvedValue({
          batch_id: "b-1",
          n: 2,
          total_idr: 26000000,
          state: "justified",
        });
        render(<OutgoingsView />);
        await screen.findByTestId("outgoing-14");
        fireEvent.click(
          within(bar()).getByRole("button", { name: /Justify all PNBP/ }),
        );
        fireEvent.click(
          within(bar()).getByRole("button", { name: "Yes, justify all" }),
        );
        const status = await within(bar()).findByRole("status");
        expect(status).toHaveTextContent(/^2 PNBP justified\./);
        fireEvent.click(within(status).getByRole("button", { name: "Undo" }));
        expect(api.undoOutgoingBatch).not.toHaveBeenCalled();
        expect(screen.getByRole("group", { name: SET2 })).toBe(
          screen.getByTestId("batch-ask-b-1"),
        );
        expect(
          within(status).getByRole("button", { name: "Keep them" }),
        ).toHaveFocus();
        fireEvent.click(within(status).getByRole("button", { name: "Keep them" }));
        expect(within(status).getByRole("button", { name: "Undo" })).toHaveFocus();
        expect(api.undoOutgoingBatch).not.toHaveBeenCalled();
      });

      it("a set of 1 reads in the singular", async () => {
        api.getOutgoings.mockImplementation(async (opts) =>
          opts?.state === "justified"
            ? { ...JUSTIFIED, items: [done(3, "b-one", 1)] }
            : DATA,
        );
        render(<OutgoingsView />);
        await screen.findByTestId("outgoing-1");
        fireEvent.click(screen.getByRole("button", { name: /^Justified/ }));
        const line = await screen.findByTestId("batch-b-one");
        fireEvent.click(within(line).getByRole("button", { name: "Undo" }));
        const ask = screen.getByRole("group", { name: SET1 });
        expect(within(ask).getByRole("button", { name: "Yes, undo" })).toBeTruthy();
      });
    });
  });
});

describe("the guard of shortened amounts", () => {
  it("sees one beside other text, in each spelling, and no whole amount, date or count", () => {
    render(
      <section data-testid="outgoings">
        <button>
          All · 3 · <span>Rp 17M</span>
        </button>
        <button>
          Transfer · 1 · <span>Rp 1,3 jt</span>
        </button>
        <p>
          3 justified · <span>Rp 2.5k</span>
        </p>
        <span>Rp 17.002.500</span>
        <span>19 Nov</span>
        <span>2 PNBP justified together · </span>
        <span>Rp 5.000.000</span>
        <span>Transfer fee</span>
      </section>,
    );
    expect(shortenedAmounts()).toEqual(["Rp 17M", "Rp 1,3 jt", "Rp 2.5k"]);
  });
});

describe("OutgoingsView: totals are written in whole rupiah", () => {
  // "Rp 24M" is 24 million in English and 24 miliar in Indonesian: she reads the second.
  const text = (el: Element) => (el.textContent ?? "").replace(/\s+/g, " ").trim();

  it("each kind chip says its count and its total in full", async () => {
    api.getOutgoings.mockResolvedValue(DATA);
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-1");
    const group = screen.getByRole("group", { name: "Filter by kind" });
    expect(within(group).getAllByRole("button").map(text)).toEqual([
      "All · 3 · Rp 17.002.500",
      "Transfer · 1 · Rp 12.000.000",
      "PNBP · 1 · Rp 5.000.000",
      "Transfer fee · 1 · Rp 2.500",
    ]);
    expect(shortenedAmounts()).toEqual([]);
  });

  it("the Justified tab says its total in full", async () => {
    api.getOutgoings.mockImplementation(async (opts) =>
      opts?.state === "justified" ? JUSTIFIED : DATA,
    );
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-1");
    fireEvent.click(screen.getByRole("button", { name: /^Justified/ }));
    expect(await screen.findByText(/^3 justified ·/)).toHaveTextContent(
      /^3 justified · Rp 1\.302\.500$/,
    );
    expect(shortenedAmounts()).toEqual([]);
  });

  it("a total of billions is written in full too", async () => {
    // On purpose not a state the server sends (the kinds do not add up to the total): the view
    // writes each number as it is given, and a chip that added them up itself would show here.
    api.getOutgoings.mockResolvedValue({
      ...DATA,
      total_idr: 24000000000,
      by_kind: [{ kind: "government_fee", label: "PNBP", n: 1, total_idr: 24000000 }],
    });
    render(<OutgoingsView />);
    await screen.findByTestId("outgoing-1");
    const group = screen.getByRole("group", { name: "Filter by kind" });
    expect(within(group).getAllByRole("button").map(text)).toEqual([
      "All · 3 · Rp 24.000.000.000",
      "PNBP · 1 · Rp 24.000.000",
    ]);
  });
});
