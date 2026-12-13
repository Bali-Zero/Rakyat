import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: apps/backend-rag/backend/data/bali_zero_official_prices_2026.json,
// the Dependent KITAS rows: 1 Year Offshore 11.000.000, 1 Year (Altus/Onshore)
// 13.500.000, 2 Years Offshore 15.000.000, 2 Years (Altus/Onshore) 18.000.000.
// The E23 guide used to quote one flat "~IDR 15M" per dependent, which is only
// the 2-year offshore row.
const slug = "e23-employee-kitas-guide";
const root = path.join(process.cwd(), "src/content/articles/immigration");
const locales = ["", ".id", ".it", ".fr", ".ru"];
const corrected = ["", ".id", ".it"];
const wrongFlat =
  /~\s*IDR\s*15M\s+(?:per\s+(?:dependent|tanggungan|dipendente)|per\s+familiare)/i;
const grid = /IDR 11M[^\n]*?IDR 13[.,]5M[^\n]*?IDR 15M[^\n]*?IDR 18M/g;
const range =
  /IDR 11M[^\n]*?IDR 18M[^\n]*?(?:dependent|tanggungan|familiare a carico)/g;

describe("E23 guide dependent KITAS price follows the official grid", () => {
  it.each([
    "Cost: ~IDR 15M per dependent",
    "Biaya: ~IDR 15M per tanggungan",
    "Costo: ~IDR 15M per dipendente",
  ])("rejects the flat figure: %s", (sample) =>
    expect(wrongFlat.test(sample)).toBe(true),
  );
  it.each([
    "Cost per dependent: IDR 11M (1 year, offshore), IDR 13.5M (1 year, onshore), IDR 15M (2 years, offshore), IDR 18M (2 years, onshore)",
    "Work permit fee ~IDR 15M per applicant",
    "Visa fee IDR 15M per dependent",
  ])("spares: %s", (sample) => expect(wrongFlat.test(sample)).toBe(false));
  it.each(locales)("%s never quotes the flat 15M", (locale) => {
    const raw = fs.readFileSync(
      path.join(root, `${slug}${locale}.mdx`),
      "utf8",
    );
    expect(raw).not.toMatch(wrongFlat);
  });
  it.each(corrected)("%s carries the full grid and the range", (locale) => {
    const raw = fs.readFileSync(
      path.join(root, `${slug}${locale}.mdx`),
      "utf8",
    );
    expect(raw.match(grid)?.length ?? 0).toBe(1);
    expect(raw.match(range)?.length ?? 0).toBeGreaterThanOrEqual(1);
  });
});
