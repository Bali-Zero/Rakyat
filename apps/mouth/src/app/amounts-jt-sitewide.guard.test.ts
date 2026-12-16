import { describe, expect, it } from "vitest";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";

/**
 * Amounts across the whole of mouth read "Rp 1.500.000" and "Rp 45,2 jt" (owner
 * 2026-12-07): never a hand-made K/M/B suffix, because "Rp 24M" is 24 million
 * in English and 24 miliar in Indonesian; the short form is formatIDRCompact.
 * The scan covers the .ts/.tsx sources and the .mdx article content, where the
 * calculators build their notes (they call formatIDRCompact from the MDX scope).
 */

const SRC = join(__dirname, "..");
const HAND_SUFFIX = /toFixed\(\d\)\}\s?[KMBT]\b/;
const CALCULATOR_BLOCK = /<Calculator\b[\s\S]*?\/>/g;
const CALCULATOR_AMOUNT =
  /(?<![A-Za-z0-9_])(?:[<>]=?\s*)?\d+(?:[.,]\d+)?\s*[KMBT](?:\+(?!\w)|\b)/;
const CALCULATOR_LOCALE_RUPIAH =
  /(?:IDR|Rp\.?)\s*\$\{[^}\n]*toLocaleString\([^)]*\)[^}\n]*\}|\$\{[^}\n]*toLocaleString\([^)]*\)[^}\n]*\}\s*IDR/;
const CALCULATOR_TOFIXED_AMOUNT =
  /\$\{[^}\n]*toFixed\(\d\)[^}\n]*\}\s*(?:Mrd|mld|miliar|milyar|jt|juta|milliards?|millions?|млрд|млн|миллиард\S*|миллион\S*)(?![\p{L}])/u;
const BUILT_CALCULATOR_AMOUNT =
  /\$\{[^}\n]+\}\s*[KMBT]\b|\+\s*["'][KMBT]["']/;

function sources(dir: string, ext: RegExp): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) {
      return name === "__tests__" || name === "node_modules"
        ? []
        : sources(path, ext);
    }
    return ext.test(name) && !/\.test\.tsx?$/.test(name) ? [path] : [];
  });
}

const CODE = /\.tsx?$/;
const ARTICLES = /\.mdx$/;

describe("mouth amounts: no hand-made K/M/B short form", () => {
  it("scans real files", () => {
    expect(sources(SRC, CODE).length).toBeGreaterThan(1000);
    expect(sources(SRC, ARTICLES).length).toBeGreaterThan(500);
  });

  it("builds no figure with a K, M, B or T suffix", () => {
    const found = [...sources(SRC, CODE), ...sources(SRC, ARTICLES)]
      .filter((path) => HAND_SUFFIX.test(readFileSync(path, "utf8")))
      .map((path) => relative(SRC, path));
    expect(found).toEqual([]);
  });

  it("calculator blocks write no K/M/B amount", () => {
    const amountShapes = [
      "IDR 2.5B",
      "IDR 2,5M",
      "2,5B IDR",
      ">10B",
      "> IDR 10B",
      "IDR 500M",
      "IDR 4.8B",
      "Rp 50M",
      "5B",
      "(IDR 10B+)",
    ];
    const nonAmounts =
      "KBLI KITAS PMA B1/B2 visa; 5 MB file; Rp 45,2 jt; Rp 10 miliar; 10 Mrd IDR; 5 млрд IDR";

    expect(amountShapes.every((shape) => CALCULATOR_AMOUNT.test(shape))).toBe(
      true,
    );
    expect(CALCULATOR_AMOUNT.test(nonAmounts)).toBe(false);
    expect(BUILT_CALCULATOR_AMOUNT.test("${amount / 1_000_000}M")).toBe(
      true,
    );
    expect(BUILT_CALCULATOR_AMOUNT.test('amount.toLocaleString() + "M"')).toBe(
      true,
    );
    expect(BUILT_CALCULATOR_AMOUNT.test(nonAmounts)).toBe(false);

    const found = sources(SRC, ARTICLES).flatMap((path) => {
      const source = readFileSync(path, "utf8");
      return [...source.matchAll(CALCULATOR_BLOCK)].flatMap((match) => {
        const block = match[0];
        const staticAmount = CALCULATOR_AMOUNT.exec(block)?.[0];
        const builtAmount = BUILT_CALCULATOR_AMOUNT.exec(block)?.[0];
        if (!staticAmount && !builtAmount) return [];
        const line = source.slice(0, match.index ?? 0).split("\n").length;
        return [
          `${relative(SRC, path)}:${line}: ${staticAmount ?? builtAmount}`,
        ];
      });
    });

    expect(found).toEqual([]);
  });
  it("calculator blocks build no rupiah with toLocaleString", () => {
    // A full amount reads "Rp 1.500.000" (formatIDR); toLocaleString() gives
    // the server's "1,500,000" next to a bare "IDR".
    expect(
      CALCULATOR_LOCALE_RUPIAH.test("IDR ${(shortfall + 1).toLocaleString()}"),
    ).toBe(true);
    expect(
      CALCULATOR_LOCALE_RUPIAH.test("${Math.round(x).toLocaleString()} IDR"),
    ).toBe(true);
    expect(
      CALCULATOR_LOCALE_RUPIAH.test(
        "~USD ${Math.round(total / 16000).toLocaleString()}",
      ),
    ).toBe(false);
    expect(CALCULATOR_LOCALE_RUPIAH.test("${formatIDR(x)}")).toBe(false);

    const found = sources(SRC, ARTICLES).flatMap((path) => {
      const source = readFileSync(path, "utf8");
      return [...source.matchAll(CALCULATOR_BLOCK)].flatMap((match) => {
        const hit = CALCULATOR_LOCALE_RUPIAH.exec(match[0])?.[0];
        if (!hit) return [];
        const line = source.slice(0, match.index ?? 0).split("\n").length;
        return [`${relative(SRC, path)}:${line}: ${hit}`];
      });
    });

    expect(found).toEqual([]);
  });
  it("calculator blocks build no short amount with toFixed", () => {
    // A computed amount uses formatIDR or formatIDRCompact; toFixed gives
    // "1.50 Mrd" with a point decimal in French and Russian.
    expect(
      CALCULATOR_TOFIXED_AMOUNT.test("${(x / 1000000000).toFixed(2)} Mrd IDR"),
    ).toBe(true);
    expect(
      CALCULATOR_TOFIXED_AMOUNT.test("${(x / 1000000000).toFixed(2)} млрд IDR"),
    ).toBe(true);
    expect(CALCULATOR_TOFIXED_AMOUNT.test("${(x / 1e6).toFixed(1)} jt")).toBe(
      true,
    );
    expect(CALCULATOR_TOFIXED_AMOUNT.test("${netYield.toFixed(1)}%")).toBe(
      false,
    );
    expect(
      CALCULATOR_TOFIXED_AMOUNT.test("${(rate * 100).toFixed(2)}% per year"),
    ).toBe(false);

    const found = sources(SRC, ARTICLES).flatMap((path) => {
      const source = readFileSync(path, "utf8");
      return [...source.matchAll(CALCULATOR_BLOCK)].flatMap((match) => {
        const hit = CALCULATOR_TOFIXED_AMOUNT.exec(match[0])?.[0];
        if (!hit) return [];
        const line = source.slice(0, match.index ?? 0).split("\n").length;
        return [`${relative(SRC, path)}:${line}: ${hit}`];
      });
    });

    expect(found).toEqual([]);
  });
});
