import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: the 1,559 five-digit codes of BPS Regulation 7/2025, read
// from apps/mouth/data/KBLI_2025_FINAL_CLEAN.json (kode_kbli_2025).
// Five guides told the reader to register codes that KBLI 2025 no longer has
// (62010, 47911, 63120, 38220, 55230, 55193 ...). This guard checks that every
// five-digit code they cite exists. It does NOT check that the activity beside
// the code is the right one: that needs the text of the annex. It does not read
// a code written right after a slash, a dot, a comma, a hash or a hyphen, except
// the end of a range. A page that is missing makes its own test fail.
const root =
  process.env.ARTICLES_TEST_DIR ??
  path.join(process.cwd(), "src/content/articles");
const guides = [
  "kbli-2025-import-export-licenses",
  "kbli-2025-location-restrictions-bali",
  "kbli-2025-brand-positioning-strategy",
  "kbli-2025-future-proofing-flexibility",
  "ota-data-crackdown-bali-2026",
];
const locales = ["", ".id", ".it", ".fr", ".ru"];

const dataset = JSON.parse(
  fs.readFileSync(
    path.join(process.cwd(), "data/KBLI_2025_FINAL_CLEAN.json"),
    "utf8",
  ),
) as { data: { kode_kbli_2025: string }[] };
const codes = new Set(dataset.data.map((row) => row.kode_kbli_2025));

// Five digits that stand alone: not a part of a longer number, a price, a hash
// or a link.
const CODE = /(?<![\p{L}\d.,/#-])\d{5}(?![\p{L}\d]|[.,]\d)/gu;
const RANGE_END = /(?<=(?<![\d.,])\d{5}-)\d{5}(?![\d]|[.,]\d)/gu;
const unknownCodes = (text: string) =>
  text
    .split("\n")
    .filter((line) => !/^source_sha256:/.test(line))
    .flatMap((line) => [
      ...(line.match(CODE) ?? []),
      ...(line.match(RANGE_END) ?? []),
    ])
    .filter((code) => !codes.has(code));

describe("the KBLI codes of the guides exist in KBLI 2025", () => {
  it("reads the whole list", () => expect(codes.size).toBe(1559));

  it.each([
    ["| **62010** | Aktivitas Pemrograman Komputer |", "62010"],
    ["- **46111-46199** Wholesale", "46199"],
    ["(KBLI 47911, Online retail)", "47911"],
    ["KBLI: 55193 для вилл", "55193"],
  ])("rejects: %s", (sample, code) =>
    expect(unknownCodes(sample)).toContain(code),
  );
  it.each([
    "| **62199** | Custom software |",
    "- **46201-46209** Wholesale of agricultural products",
    "IDR 75,000 and Rp 50000000",
    "source_sha256: 62010abc",
    "divisions 10 to 33 (10xxx-33xxx)",
  ])("spares: %s", (sample) => expect(unknownCodes(sample)).toEqual([]));

  for (const guide of guides)
    for (const locale of locales) {
      const file = path.join(root, "business", `${guide}${locale}.mdx`);
      it(`${guide}${locale}`, () =>
        expect(unknownCodes(fs.readFileSync(file, "utf8"))).toEqual([]));
    }
});
