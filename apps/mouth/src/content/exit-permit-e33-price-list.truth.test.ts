import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: apps/backend-rag/backend/data/bali_zero_official_prices_2026.json
//  - "EPO (Exit Permit Only)": 800.000 IDR since 2027-01-01, no urgent row.
//  - "ERP (Exit Re-entry Permit)" is named "TSP (Termination Stay Permit)":
//    800.000 IDR, the offshore termination of a stay permit. KITAS/KITAP
//    holders are granted a re-entry permit (Law 6/2011 art. 64 as amended by
//    Law 63/2024): no single re-entry permit is sold.
//  - "E33 Second Home (5 Years)" 35.000.000; "E33E ... (5 Years)" 45.000.000;
//    "E33F ... (1 Year)" 14.000.000 offshore / 16.000.000 onshore; extensions 10.000.000.
//  - "Cancel RPTKA": 1.000.000.
const root = path.join(process.cwd(), "src/content/articles/immigration");
const locales = ["", ".id", ".it", ".fr", ".ru"];

const MONEY =
  /(?:IDR|Rp)\s?\d[\d.,   ]*\d(?:\s?(?:K|M|rb|jt|juta|млн)\b)?|\b\d{1,3}(?:[.,   ]\d{3})+\b|\b\d+(?:[.,]\d+)?\s?(?:K|M|rb|jt|juta|млн)\b/gu;

const toIdr = (tok: string): number => {
  const m = tok.match(/(\d[\d.,   ]*\d|\d)\s?(K|rb|M|jt|juta|млн)?/u);
  if (!m) return NaN;
  const suffix = m[2];
  if (suffix) {
    const n = parseFloat(m[1].replace(",", "."));
    return n * (suffix === "K" || suffix === "rb" ? 1e3 : 1e6);
  }
  return Number(m[1].replace(/\D/g, ""));
};
const moneyIn = (s: string): number[] =>
  (s.match(MONEY) ?? []).map(toIdr).filter((n) => Number.isFinite(n));

const windows = (line: string, re: RegExp, before = 40, after = 70) => {
  const out: string[] = [];
  for (const m of line.matchAll(re)) {
    const i = m.index ?? 0;
    // A window never crosses a sentence boundary (". " or "; ").
    const left = line.slice(Math.max(0, i - before), i);
    const lcut = Math.max(left.lastIndexOf(". "), left.lastIndexOf("; "));
    const right = line.slice(i + m[0].length, i + m[0].length + after);
    const rcut = right.search(/[.;]\s/);
    out.push(
      left.slice(lcut + 1) + m[0] + (rcut >= 0 ? right.slice(0, rcut) : right),
    );
  }
  return out;
};

const EPO = /\bEPO\b/g;
const SINGLE_ERP = /\b(?:S?ERP)s?\b/g;
const TSP = /\bTSP\b|terminat|termin|прекращен/iu;
const URGENT_13M =
  /1[.,   ]?300[.,   ]?000|\b1[.,]3\s?(?:M|juta|million|milioni|millions|млн)|1\s?[-–]\s?1[.,]3\s?M/iu;

const isTableRow = (l: string) => l.trimStart().startsWith("|");
const firstCell = (l: string) => l.split("|")[1] ?? "";

// EPO: every money amount next to EPO is exactly 800,000.
const wrongEpo = (line: string) => {
  const ws = /^\|/.test(line.trimStart()) && EPO.test(firstCell(line))
    ? [line]
    : windows(line, EPO);
  EPO.lastIndex = 0;
  return ws.some((w) => moneyIn(w).some((n) => n !== 800000));
};
// The clause that holds an ERP mention: it stops at a comma-space, a semicolon,
// a pipe, a closing parenthesis, a coordinating word or the next EPO.
const clauseOf = (line: string, i: number, len: number) => {
  const left = line.slice(Math.max(0, i - 60), i);
  const lcut = [...left.matchAll(/[,;|(]\s|\.\s|\s(?:or|atau|o|ou|или)\s|\bEPO\b/gu)].pop();
  const right = line.slice(i + len, i + len + 80);
  const rcut = right.search(/,\s|;|\||\s(?:or|atau|o|ou|или)\s|\bEPO\b|\.\s/u);
  return (
    (lcut ? left.slice((lcut.index ?? 0) + lcut[0].length) : left) +
    line.slice(i, i + len) +
    (rcut >= 0 ? right.slice(0, rcut) : right)
  );
};
const erpWindows = (line: string) =>
  isTableRow(line) && /\b(?:S?ERP)s?\b/.test(firstCell(line))
    ? [line]
    : [...line.matchAll(SINGLE_ERP)].map((m) =>
        clauseOf(line, m.index ?? 0, m[0].length),
      );
// Single ERP / SERP: no price at all (800,000 only for the TSP offshore row).
const wrongErp = (line: string) =>
  erpWindows(line).some(
    (w) => moneyIn(w).length > 0 && !(TSP.test(w) && moneyIn(w).every((n) => n === 800000)),
  ) ||
  URGENT_13M.test(line) ||
  (/\bMERP\b/.test(line) && /800\s?K\s?[-–]\s?1\s?M/.test(line));

describe("EPO follows the 2027 price list (800,000, no urgent rate)", () => {
  it.each([
    "- EPO: IDR 1,000,000 (urgent rate)",
    "- EPO: IDR 700,000, all-inclusive (Bali Zero)",
    "| EPO | IDR 700,000 | included | included |",
    "- Pay government fees at the cashier (IDR 700,000 for EPO, IDR 800,000 for ERP)",
    "- Urgent processing: Same day or next day (+IDR 300,000 for EPO, +IDR 500,000 for ERP)",
    "| EPO    | IDR 300-500K   | IDR 300-500K | IDR 600K-1M |",
    "| EPO processing                  | IDR 500,000                                  |",
    "- EPO (Exit Only) : 700 000 IDR standard, 1 000 000 IDR urgent",
    "**Biaya:** EPO IDR 1.000.000 | ERP IDR 1.300.000",
  ])("rejects: %s", (s) => expect(wrongEpo(s) || wrongErp(s)).toBe(true));
  it.each([
    "- EPO: IDR 800,000, all-inclusive (Bali Zero)",
    "| EPO | IDR 800,000 | included | included |",
    "- EPO (Exit Only): IDR 800.000",
    "Overstaying results in fines (IDR 1,000,000 per day) and a blacklist. Get EPO and depart before KITAS expiry date.",
    "- You get MERP valid until December 31, 2026",
  ])("spares: %s", (s) => expect(wrongEpo(s)).toBe(false));
});

describe("no single ERP / SERP price anywhere", () => {
  it.each([
    "Single ERP costs IDR 800,000 per trip.",
    "- ERP (Single Re-entry): IDR 700,000 standard, IDR 1,300,000 urgent",
    "| SERP   | IDR 300-500K   | IDR 300-500K | IDR 600K-1M |",
    "| MERP   | IDR 800K-1M    | On request   | On request  |",
    "- 6x ERP: IDR 4,800,000",
    "Urgent exit permits (EPO, ERP) (IDR 1,000,000 - 1,300,000)",
    "Single ERP (2/year): 2 × IDR 800K = IDR 1,600,000 (USD ~100)",
  ])("rejects: %s", (s) => expect(wrongErp(s) || wrongEpo(s)).toBe(true));
  it.each([
    "KITAS and KITAP holders are granted a re-entry permit valid for as long as their stay permit (Law 63/2024), so there is no separate single re-entry permit to buy.",
    "| MERP | On request | Immigration | Optional |",
    "- TSP (Termination Stay Permit), offshore: IDR 800,000",
  ])("spares: %s", (s) => expect(wrongErp(s)).toBe(false));
});

const EXIT_ARTICLES = [
  "stm-exit-reentry-permit-guide",
  "emergency-visa-procedures-indonesia-guide",
  "exit-reentry-permits",
  "overstay-case-studies-resolution",
];
const lines = (slug: string, l: string) =>
  fs.readFileSync(path.join(root, slug + l + ".mdx"), "utf8").split("\n");

describe("exit-permit articles carry no off-list EPO or single-ERP price", () => {
  for (const slug of EXIT_ARTICLES) {
    it.each(locales)(slug + "%s", (l) => {
      const ls = lines(slug, l);
      expect(ls.filter(wrongEpo)).toEqual([]);
      expect(ls.filter(wrongErp)).toEqual([]);
    });
  }
});

// Second Home (E33) cost: 35,000,000 (5 years, Bali Zero all-inclusive).
const wrongSecondHome = (line: string) =>
  /Cost/.test(line) && /~\s?IDR\s?20[.,]000[.,]000/.test(line);
describe("global citizenship article: Second Home costs 35,000,000", () => {
  it("rejects ~IDR 20,000,000", () =>
    expect(wrongSecondHome('        Cost: "~IDR 20,000,000",')).toBe(true));
  it("spares IDR 35,000,000", () =>
    expect(wrongSecondHome('        Cost: "IDR 35,000,000",')).toBe(false));
  it.each(["", ".id", ".it"])("%s", (l) => {
    const ls = lines("global-citizenship-indonesia", l);
    expect(ls.filter(wrongSecondHome)).toEqual([]);
    expect(ls.filter((x) => /Cost:/.test(x) && /35[.,]000[.,]000/.test(x))).toHaveLength(1);
  });
});

// Family reunification: parent row is E33F 14-16 million or E33E 45 million;
// the renewal row is 10 million.
const wrongParentRow = (line: string) =>
  isTableRow(line) && /E33E\/E33F/.test(line) && /15\s?(?:[-–]|à|to)\s?25/u.test(line);
const wrongRenewalRow = (line: string) =>
  isTableRow(line) && /E33F/.test(firstCell(line)) && /10\s?(?:[-–]|à|to)\s?15/u.test(line);
describe("family reunification: parent and renewal rows follow the list", () => {
  it("rejects the old rows", () => {
    expect(wrongParentRow("| Parent (each)  | E33E/E33F     | IDR 15-25 million |")).toBe(true);
    expect(wrongParentRow("| Parent (chacun)  | E33E/E33F | 15 à 25 millions IDR |")).toBe(true);
    expect(wrongRenewalRow("| E33F renewal (per parent) | IDR 10-15 million | Annual |")).toBe(true);
  });
  it("spares the new rows", () => {
    expect(wrongParentRow("| Parent (each) | E33F / E33E | E33F IDR 14-16 million (1 year) or E33E IDR 45 million (5 years) |")).toBe(false);
    expect(wrongRenewalRow("| E33F renewal (per parent) | IDR 10 million | Annual |")).toBe(false);
  });
  it.each(locales)("%s", (l) => {
    const ls = lines("family-reunification-indonesia", l);
    expect(ls.filter(wrongParentRow)).toEqual([]);
    expect(ls.filter(wrongRenewalRow)).toEqual([]);
  });
});

// RPTKA cancellation: 1,000,000.
const CANCEL = /cancel|pembatalan|annul|cancellazion|отмен/iu;
const wrongRptkaCancel = (line: string) =>
  CANCEL.test(line) && /RPTKA/.test(line) && /(?<![\d.,])500[.,   ]000(?!\d)/u.test(line);
describe("RPTKA guide: the cancellation fee is 1,000,000", () => {
  it("rejects 500,000", () => {
    expect(wrongRptkaCancel("- Cancellation fee: **IDR 500,000** (RPTKA)")).toBe(true);
    expect(wrongRptkaCancel("you must cancel the RPTKA (IDR 500,000 fee)")).toBe(true);
  });
  it("spares 1,000,000 and unrelated 500,000", () => {
    expect(wrongRptkaCancel("you must cancel the RPTKA (IDR 1,000,000 fee)")).toBe(false);
    expect(wrongRptkaCancel("Fee for the visa: IDR 500,000")).toBe(false);
  });
  it.each(locales)("%s", (l) => {
    const ls = lines("rptka-foreign-worker-plan-guide", l);
    expect(ls.filter((x) => /500[.,   ]000/u.test(x) && /cancel|pembatalan|annul|cancellazion|отмен|отмену/iu.test(x))).toEqual([]);
  });
});
