import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: apps/backend-rag/backend/data/bali_zero_official_prices_2026.json,
// row "E33F Second Home Senior (Extend)": price 10.000.000 IDR, all-inclusive.
// First year offshore is 14.000.000 IDR, so the 5-year total is 14M + 4 x 10M = 54M.
// The annual renewal was once printed as 11M and the total as 58M.
const slug = "retirement-visa-indonesia";
const root = path.join(process.cwd(), "src/content/articles/immigration");
const locales = ["", ".id", ".it", ".fr", ".ru"];
const labels: Record<string, { renewal: string; total: string }> = {
  "": { renewal: "Annual Renewal", total: "5-Year Total" },
  ".id": { renewal: "Perpanjangan Tahunan", total: "Total 5 Tahun" },
  ".it": { renewal: "Rinnovo annuale", total: "Totale 5 anni" },
  ".fr": { renewal: "Renouvellement annuel", total: "Total sur 5 ans" },
  ".ru": { renewal: "Ежегодное продление", total: "Итого за 5 лет" },
};

// Collapse thousands separators (comma, dot, space) so 11,000,000 and
// 11 000 000 and 11.000.000 all become 11000000.
const digits = (s: string) =>
  s.replace(/(?<=\d)[ ,.\u00a0\u202f](?=\d{3}(?!\d))/g, "");
const row = (raw: string, label: string) =>
  raw.split("\n").find((l) => l.startsWith(`| **${label}**`)) ?? "";
const hasNumber = (s: string, n: number) =>
  new RegExp(`(?<![\\d])${n}(?![\\d])`).test(digits(s));

describe("E33F annual renewal is 10M and the 5-year total 54M", () => {
  it.each([
    ["| **Annual Renewal** | IDR 11,000,000 (~USD 700) |", 11000000],
    ["| **Renouvellement annuel** | 11 000 000 IDR (~700 USD) |", 11000000],
    ["| **Total 5 Tahun** | ~IDR 58,000,000 (~USD 3,700) |", 58000000],
  ])("detects the wrong figure: %s", (sample, n) =>
    expect(hasNumber(sample, n)).toBe(true),
  );
  it.each([
    ["| **Annual Renewal** | IDR 10,000,000 (~USD 640) |", 11000000],
    ["| **5-Year Total** | ~IDR 54,000,000 (~USD 3,500) |", 58000000],
    ["| **First Year** | IDR 14,000,000 (~USD 900) |", 11000000],
    ["IDR 111,000,000", 11000000],
  ])("spares: %s", (sample, n) => expect(hasNumber(sample, n)).toBe(false));

  it.each(locales)("%s renewal row says 10M, total row says 54M", (locale) => {
    const raw = fs.readFileSync(
      path.join(root, `${slug}${locale}.mdx`),
      "utf8",
    );
    const renewal = row(raw, labels[locale].renewal);
    const total = row(raw, labels[locale].total);
    expect(renewal).not.toBe("");
    expect(total).not.toBe("");
    expect(hasNumber(renewal, 11000000)).toBe(false);
    expect(hasNumber(renewal, 10000000)).toBe(true);
    expect(hasNumber(total, 58000000)).toBe(false);
    expect(hasNumber(total, 54000000)).toBe(true);
  });
});
