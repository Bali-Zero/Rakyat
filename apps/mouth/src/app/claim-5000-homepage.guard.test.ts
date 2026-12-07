import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * DK-21 — the homepage carries no unsourced client count.
 *
 * WHY. The root layout and the homepage told search engines and social cards
 * "Trusted by 5000+ clients". lib/trust-figures.ts records that no system we
 * run can produce that figure (the CRM starts on 2025-12-22), so it was a
 * claim with no source on the most-indexed page we have.
 *
 * WHAT THIS PROVES. Neither file's source text holds the figure in any of the
 * spellings it has had ("5000+", "5,000+", "5.000+"), and the replacement
 * ending is the founded year, which founded-year guards already hold.
 *
 * WHAT IT DOES NOT PROVE. It does not police other pages; the sitewide
 * surfaces are a separate change.
 */

const FILES = ["layout.tsx", "(marketing)/page.tsx"] as const;
const read = (file: string) => readFileSync(join(__dirname, file), "utf8");

// Built at run time so this file never contains the string it forbids.
const FIGURE = new RegExp(["5", "[,.]?", "000", "\\+"].join(""));

describe("DK-21: no unsourced client count on the homepage", () => {
  it("POSITIVE CONTROL: the pattern catches every spelling it has had", () => {
    for (const spelling of ["5000", "5,000", "5.000"]) {
      expect(`Trusted by ${spelling}+ clients`).toMatch(FIGURE);
    }
    expect("Serving clients since 2020.").not.toMatch(FIGURE);
  });

  it.each(FILES)("POSITIVE CONTROL: %s is the metadata source", (file) => {
    expect(read(file)).toMatch(/export const metadata: Metadata = \{/);
  });

  it.each(FILES)("%s carries no client count", (file) => {
    expect(read(file)).not.toMatch(FIGURE);
  });

  it.each(FILES)("%s ends its descriptions on the founded year", (file) => {
    expect(read(file)).toContain("Serving clients since 2020.");
  });
});
