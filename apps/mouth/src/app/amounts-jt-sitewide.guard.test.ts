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
});
