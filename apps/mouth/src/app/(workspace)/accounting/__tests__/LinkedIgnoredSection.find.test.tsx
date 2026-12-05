import { readFileSync } from "node:fs";
import { join } from "node:path";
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
  // as the page renders it: inside the Done card of the control centre
  render(
    <div className="cc-root">
      <div className="cc-done">
        <LinkedIgnoredSection
          version={0}
          locked={false}
          exclusive={extra.exclusive ?? vi.fn()}
          onReopened={vi.fn()}
        />
      </div>
    </div>,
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
    // 30 Nov twice, then 23 Nov, then 19 Nov
    expect(shownIds()).toEqual([3, 2, 9, 5]);
  });

  it("two rows of one day: the later entry first, whatever order the reads return", async () => {
    // the linked read answers first, so without a rule of its own id 2 would stay before id 3
    serve([
      linked(2, "TRF CONTOH AWAL", "2026-11-30", 100000),
      ignored(3, "TRF CONTOH AKHIR", "2026-11-30", 200000, "Bank fee given back"),
    ]);
    await openFold();
    await screen.findByText("TRF CONTOH AWAL");
    expect(shownIds()).toEqual([3, 2]);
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
    // the year is the list's, not the shown rows': one year left on screen still says it
    type("satu");
    expect(shownIds()).toEqual([3]);
    expect(screen.getByTestId("linked-row-3")).toHaveTextContent("Mon 30 Nov 2026 · Linked");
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

  it("finds an amount as a bank file or another country writes it, and reads Rp and IDR only as money", async () => {
    // a bank reference that holds the digits of SATU's amount, on a row of another amount
    const REF = ignored(11, "TRF REF 9915000007", "2026-11-10", 40000, "Bank fee given back");
    serve([SATU, DUA, BUNGA, REF]);
    await openFold();
    await screen.findByText("TRF CONTOH SATU");
    const cases: [string, number[]][] = [
      ["1500000.00", [3]],
      ["1,500,000", [3]],
      ["1,500,000.00", [3]],
      ["1.500.000,00", [3]],
      ["IDR 1.500.000", [3]],
      ["Rp. 1,500,000.00", [3]],
      // the Indonesian mark for "no cents", and a comma where the dot of "Rp." was meant
      ["Rp 1.500.000,-", [3]],
      ["1.500.000,-", [3]],
      ["Rp1.500.000,-", [3]],
      ["1.500.000.-", [3]],
      ["1.500.000,--", [3]],
      ["Rp, 1.500.000", [3]],
      ["Rp. 1.500.000", [3]],
      ["rp,1.500.000", [3]],
      // a part of an amount is looked for from three digits on
      ["150.00", [3]],
      ["15.00", []],
      // bare digits are looked for everywhere, a bank reference included; an amount written
      // with separators or decimals is looked for in the amount only
      ["idr1500000", [3, 11]],
      ["1500000", [3, 11]],
      ["1500000,-", [3, 11]],
      ["750,000", [5]],
      ["2,500.00", [9]],
      // not an amount of the list
      ["1,500,001", []],
      // two decimals alone are not an amount to look for: "7" is in 750000
      ["7.00", []],
      // "rp" opens a word only before a number: this is not "contoh"
      ["rpcontoh", []],
      ["idrcontoh", []],
    ];
    for (const [typed, ids] of cases) {
      type(typed);
      expect([typed, shownIds()]).toEqual([typed, ids]);
    }
  });

  it("while she types an amount her row stays in the list, whatever way she writes it", async () => {
    serve([SATU, DUA, BUNGA]);
    await openFold();
    await screen.findByText("TRF CONTOH SATU");
    for (const full of [
      "1.500.000",
      "1,500,000",
      "Rp 1.500.000,-",
      "1,500,000.00",
      "1.500.000,00",
      "1500000.00",
    ]) {
      for (let keys = 1; keys <= full.length; keys++) {
        const typed = full.slice(0, keys);
        type(typed);
        expect([typed, shownIds().includes(3)]).toEqual([typed, true]);
      }
      expect([full, shownIds()]).toEqual([full, [3]]);
    }
  });

  it("finds an amount with cents as the bank file writes it: the list keeps whole rupiah", async () => {
    // what the import made of 12345.67, 2469.13, 1000.58 and 30.46
    const BUNGA_SEN = ignored(21, "BUNGA CONTOH", "2026-11-28", 12346, "Bank interest");
    const PAJAK_SEN = ignored(22, "PAJAK CONTOH", "2026-11-27", 2469, "Bank interest");
    const SETOR_SEN = linked(23, "SETORAN CONTOH", "2026-11-26", 1001);
    const KECIL_SEN = ignored(24, "PAJAK KECIL CONTOH", "2026-11-25", 30, "Bank interest");
    // should a row ever arrive with cents, it is read as the row shows it: Rp 988
    const PECAHAN = linked(25, "TRF CONTOH PECAHAN", "2026-11-24", 987.5);
    serve([BUNGA_SEN, PAJAK_SEN, SETOR_SEN, KECIL_SEN, PECAHAN]);
    await openFold();
    await screen.findByText("BUNGA CONTOH");
    const cases: [string, number[]][] = [
      // cents of a half or more: the import rounded up
      ["12345.67", [21]],
      ["12,345.67", [21]],
      ["12.345,67", [21]],
      ["Rp 12.345,67", [21]],
      ["IDR 12,345.67", [21]],
      ["1000.58", [23]],
      ["1,000.58", [23]],
      ["1.000,58", [23]],
      // cents under a half: the whole part
      ["2,469.13", [22]],
      ["2469.13", [22]],
      // as the row shows it
      ["12.346", [21]],
      ["12346.00", [21]],
      // an amount under a hundred is found whole, never as a part of another amount
      ["30.46", [24]],
      // no cents, so nothing was rounded: 12345 is not in this list
      ["12345.00", []],
      ["12345", []],
      // while she types the cents, the row comes in with the first of them
      ["12345.6", [21]],
      ["12.345,6", [21]],
      ["30.4", [24]],
      ["988", [25]],
    ];
    for (const [typed, ids] of cases) {
      type(typed);
      expect([typed, shownIds()]).toEqual([typed, ids]);
    }
  });

  it("finds a date as people write it: the month in full, day/month/year with a slash, a dash or a dot", async () => {
    const OKT = linked(7, "TRF CONTOH OKT", "2026-10-05", 900000);
    const JAN = linked(8, "TRF CONTOH JAN", "2026-01-05", 800000);
    serve([SATU, OKT, JAN]);
    await openFold();
    await screen.findByText("TRF CONTOH SATU");
    const cases: [string, number[]][] = [
      ["November", [3]],
      ["30 November", [3]],
      ["october", [7]],
      ["Oktober", [7]],
      ["5 oktober 2026", [7]],
      ["30/11", [3]],
      ["30/11/2026", [3]],
      ["05/10/2026", [7]],
      ["5/10/2026", [7]],
      ["30-11-2026", [3]],
      ["desember", []],
      // day and month without their zero: no other way of writing the date holds this one
      ["5/1/2026", [8]],
      ["05/01/2026", [8]],
      ["januari", [8]],
      ["30.11.2026", [3]],
      ["30.11", [3]],
      ["5.1.2026", [8]],
      // a dot that closes a word is not part of it
      ["nov.", [3]],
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

describe("LinkedIgnoredSection: the find box is drawn as a field", () => {
  const css = readFileSync(
    join(process.cwd(), "src/app/(workspace)/accounting/control-centre.css"),
    "utf8",
  );
  // the rule that gives every ".border" inside the Done card the page's hairline colour
  const hairline = /([^{}]+)\{\s*border-color:\s*var\(--cc-hair\);?\s*\}/.exec(css)?.[1].trim() ?? "";
  const block = (selector: string) => {
    const at = css.indexOf(`${selector} {`);
    expect(at).toBeGreaterThanOrEqual(0);
    return css.slice(at, css.indexOf("}", at));
  };
  const token = (within: string, name: string) =>
    new RegExp(`${name}:\\s*([^;]+);`).exec(within)![1].trim();
  /** A hex colour, or an rgba() laid over the colour under it. */
  const rgb = (value: string, under: number[] = [255, 255, 255]): number[] => {
    if (value.startsWith("#"))
      return [1, 3, 5].map((i) => parseInt(value.slice(i, i + 2), 16));
    const [r, g, b, a = 1] = value.match(/[\d.]+/g)!.map(Number);
    return [r, g, b].map((c, i) => c * a + under[i] * (1 - a));
  };
  const luminance = (c: number[]) => {
    const [r, g, b] = c.map((v) => {
      const s = v / 255;
      return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const contrast = (a: number[], b: number[]) => {
    const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
    return (hi + 0.05) / (lo + 0.05);
  };

  it("its boundary is the control line, out of reach of the Done card's hairline rule", async () => {
    serve([SATU, BUNGA]);
    await openFold();
    await screen.findByText("TRF CONTOH SATU");
    const box = screen.getByLabelText("Find a transfer");
    expect(hairline).toContain(".cc-done");
    // the rule is live in this render: a row's card is under it
    expect(screen.getByTestId("linked-row-3").matches(hairline)).toBe(true);
    expect(box.matches(hairline)).toBe(false);
    expect(box.classList.contains("border")).toBe(false);
    expect(box.className).toContain("border-[1px]");
    expect(box.className).toContain("border-[var(--cc-line-control)]");
  });

  it("the control line is a boundary against the card in both themes (3:1)", () => {
    for (const selector of [".cc-root", '[data-theme="operative-dark"] .cc-root']) {
      const tokens = block(selector);
      const card = rgb(token(tokens, "--cc-card"));
      const line = rgb(token(tokens, "--cc-line-control"), card);
      const hair = rgb(token(tokens, "--cc-hair"), card);
      expect([selector, contrast(line, card) >= 3]).toEqual([selector, true]);
      // what the box had before: the hairline is not a boundary
      expect([selector, contrast(hair, card) < 1.5]).toEqual([selector, true]);
    }
  });
});
