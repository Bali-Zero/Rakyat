import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import { LinkedIgnoredSection } from "../_components/LinkedIgnoredSection";
import { accountingApi } from "@/lib/api/workspace/accounting.api";

const toast = vi.hoisted(() => ({ error: vi.fn(), success: vi.fn(), toast: vi.fn(), dismiss: vi.fn(), warning: vi.fn() }));
vi.mock("@/components/ui/toast", () => ({ useToast: () => toast }));
vi.mock("@/lib/logger");
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: {
    getBankTransactions: vi.fn(),
    reopenTransaction: vi.fn(),
    setAsideTransaction: vi.fn(),
  },
}));

const api = vi.mocked(accountingApi);

type Row = {
  id: number;
  description: string;
  txn_date: string;
  amount_idr: number;
  reconciled_status: "manual" | "ignored";
  ignore_note?: string;
};
const linked = (id: number, description: string, txn_date: string, amount_idr: number): Row => ({
  id,
  description,
  txn_date,
  amount_idr,
  reconciled_status: "manual",
});
const ignored = (
  id: number,
  description: string,
  txn_date: string,
  amount_idr: number,
  ignore_note: string,
): Row => ({ id, description, txn_date, amount_idr, reconciled_status: "ignored", ignore_note });

const SATU = linked(3, "TRF CONTOH SATU", "2026-11-30", 1500000);
const DUA = linked(5, "TRF CONTOH DUA", "2026-11-19", 750000);
const BUNGA = ignored(9, "BUNGA BANK", "2026-11-23", 2500, "Bank interest");
const LAIN = ignored(2, "BIAYA LAIN", "2026-11-30", 40000, "Bank fee given back");

function serve(rows: Row[]) {
  api.getBankTransactions.mockImplementation(
    async (opts) =>
      rows.filter((r) => r.reconciled_status === opts?.reconciledStatus) as never,
  );
}

async function openFold(extra: { exclusive?: (fn: () => Promise<unknown>) => Promise<unknown> } = {}) {
  render(
    <LinkedIgnoredSection
      version={0}
      locked={false}
      exclusive={extra.exclusive ?? vi.fn()}
      onReopened={vi.fn()}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
  await waitFor(() => expect(api.getBankTransactions).toHaveBeenCalledTimes(2));
}

const shownIds = () =>
  screen
    .queryAllByTestId(/^linked-row-\d+$/)
    .map((row) => Number(row.getAttribute("data-testid")!.replace("linked-row-", "")));

const type = (text: string) =>
  fireEvent.change(screen.getByLabelText("Find a transfer"), { target: { value: text } });

beforeEach(() => vi.clearAllMocks());

describe("LinkedIgnoredSection: finding one transfer", () => {
  it("lists newest first by the bank's date, not by the order of entry", async () => {
    serve([SATU, DUA, BUNGA, LAIN]);
    await openFold();
    await screen.findByText("TRF CONTOH SATU");
    // 30 Nov twice (the later entry first), then 23 Nov, then 19 Nov
    expect(shownIds()).toEqual([3, 2, 9, 5]);
  });

  it("says the date in words, and the year only when the list holds two years", async () => {
    serve([SATU, BUNGA]);
    await openFold();
    const row = await screen.findByTestId("linked-row-3");
    expect(row).toHaveTextContent("Mon 30 Nov · Linked");
    expect(row).not.toHaveTextContent("2026");
    expect(screen.getByTestId("linked-row-9")).toHaveTextContent("Mon 23 Nov · Ignored");
  });

  it("says the year on every row when the list holds two years", async () => {
    serve([SATU, linked(1, "TRF CONTOH LAMA", "2025-12-30", 100000)]);
    await openFold();
    expect(await screen.findByTestId("linked-row-3")).toHaveTextContent("Mon 30 Nov 2026 · Linked");
    expect(screen.getByTestId("linked-row-1")).toHaveTextContent("Tue 30 Dec 2025 · Linked");
  });

  it("one box finds a row by a word, a reason, an amount, a date or its status", async () => {
    serve([SATU, DUA, BUNGA]);
    await openFold();
    await screen.findByText("TRF CONTOH SATU");
    expect(screen.queryByTestId("linked-find-count")).toBeNull();
    const cases: [string, number[]][] = [
      ["contoh", [3, 5]],
      ["CONTOH dua", [5]],
      ["dua contoh", [5]],
      ["interest", [9]],
      ["1500000", [3]],
      ["1.500.000", [3]],
      ["Rp 1.500.000", [3]],
      ["Rp1.500.000,", [3]],
      ["30 nov", [3]],
      ["2026-11-23", [9]],
      ["ignored", [9]],
      ["linked", [3, 5]],
      ["contoh interest", []],
      ["   ", [3, 9, 5]],
    ];
    for (const [typed, ids] of cases) {
      type(typed);
      expect([typed, shownIds()]).toEqual([typed, ids]);
    }
  });

  it("says how many it shows, and what to try when nothing matches", async () => {
    serve([SATU, DUA, BUNGA]);
    await openFold();
    await screen.findByText("TRF CONTOH SATU");
    type("contoh");
    expect(screen.getByTestId("linked-find-count")).toHaveTextContent(/^2 of 3 shown$/);
    type("tidak ada");
    expect(shownIds()).toEqual([]);
    expect(screen.getByTestId("linked-find-count")).toHaveTextContent(
      /^Nothing here matches\. Try one word, or the amount\.$/,
    );
    type("");
    expect(shownIds()).toEqual([3, 9, 5]);
    expect(screen.queryByTestId("linked-find-count")).toBeNull();
  });

  it("the header keeps counting the whole list while the box hides rows", async () => {
    serve([SATU, DUA, BUNGA]);
    await openFold();
    await screen.findByText("TRF CONTOH SATU");
    type("bunga");
    expect(shownIds()).toEqual([9]);
    expect(screen.getByTestId("linked-count")).toHaveTextContent(/^2 linked$/);
    expect(screen.getByTestId("ignored-count")).toHaveTextContent(/^1 ignored$/);
  });

  it("a row she found is still the row she undoes", async () => {
    serve([SATU, DUA, BUNGA]);
    api.reopenTransaction.mockResolvedValue({} as never);
    await openFold({ exclusive: (fn) => fn() });
    await screen.findByText("TRF CONTOH SATU");
    type("dua");
    fireEvent.click(
      within(screen.getByTestId("linked-row-5")).getByRole("button", { name: "Undo" }),
    );
    await waitFor(() => expect(api.reopenTransaction).toHaveBeenCalledTimes(1));
    expect(api.reopenTransaction).toHaveBeenCalledWith(5);
  });

  it("shows no box on an empty list", async () => {
    serve([]);
    await openFold();
    expect(await screen.findByText("Nothing linked or ignored yet.")).toBeInTheDocument();
    expect(screen.queryByLabelText("Find a transfer")).toBeNull();
  });
});
