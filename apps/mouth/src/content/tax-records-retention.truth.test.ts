import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: UU 28/2007 (third amendment of the KUP law), Pasal 28
// ayat (11): books, records and the documents behind them must be kept for
// 10 (ten) years in Indonesia. The expat tax planning checklist used to say
// "5-10 years minimum", a range no rule sets.
const slug = "tax-planning-expats";
const root = path.join(process.cwd(), "src/content/articles/tax");
const locales = ["", ".id", ".it"];
const wrongRange =
  /(?<![\d.])5\s*[-\u2013]\s*10\s+(?:years?|tahun|anni|ans|\u043b\u0435\u0442)(?![\p{L}])/iu;
const rightRow =
  /\|\s*(?:Keep records|Simpan catatan|Conservare i registri)\s*\|\s*(?:10 years, in Indonesia|10 tahun, di Indonesia|10 anni, in Indonesia)\s*\|/u;

describe("tax records are kept 10 years in Indonesia", () => {
  it.each([
    "5-10 years minimum",
    "Minimal 5\u201310 tahun",
    "Minimo 5-10 anni",
    "5-10 ans",
    "5-10 \u043b\u0435\u0442",
  ])("rejects the vague range: %s", (sample) =>
    expect(wrongRange.test(sample)).toBe(true),
  );
  it.each([
    "10 years, in Indonesia",
    "10 tahun, di Indonesia",
    "Keep payslips for 10 years",
    "Section 5-10 of the form",
    "15-10 years",
  ])("spares: %s", (sample) => expect(wrongRange.test(sample)).toBe(false));
  it.each(locales)("%s states 10 years in Indonesia, never 5-10", (locale) => {
    const raw = fs.readFileSync(
      path.join(root, `${slug}${locale}.mdx`),
      "utf8",
    );
    expect(raw).not.toMatch(wrongRange);
    expect(raw).toMatch(rightRow);
  });
});
