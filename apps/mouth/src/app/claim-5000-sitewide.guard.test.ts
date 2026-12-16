import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * DK-21 (sitewide) — no unsourced client count on the public pages.
 *
 * WHY. "5,000+ clients" / "5,000+ cases" sat in metadata, trust strips and
 * the footer of every marketing page. lib/trust-figures.ts records that no
 * system we run can source the figure (the CRM starts on 2025-12-22).
 *
 * WHAT THIS PROVES. None of the files below holds the figure in any spelling
 * it has had ("5000+", "5,000+", "5.000+").
 *
 * WHAT IT DOES NOT PROVE. The homepage and root layout have their own guard.
 * The /book OG image and book-data.ts are left out on purpose (a separate
 * decision about the book's own story).
 */

const FILES = [
  "app/(blog)/about/page.tsx",
  "app/(blog)/property/page.tsx",
  "app/(blog)/services/page.tsx",
  "app/(blog)/team/layout.tsx",
  "app/(blog)/team/page.tsx",
  "app/(book)/layout.tsx",
  "components/site/Footer.tsx",
] as const;

const read = (file: string) =>
  readFileSync(join(__dirname, "..", file), "utf8");

// Built at run time so this file never contains the string it forbids.
const FIGURE = new RegExp(["5", "[,.]?", "000", "\\+"].join(""));

describe("DK-21: no unsourced client count on the public pages", () => {
  it("POSITIVE CONTROL: the pattern catches every spelling it has had", () => {
    for (const spelling of ["5000", "5,000", "5.000"]) {
      expect(`Trusted by ${spelling}+ clients`).toMatch(FIGURE);
    }
    expect("Serving clients since 2020.").not.toMatch(FIGURE);
  });

  it.each(FILES)("POSITIVE CONTROL: %s is read", (file) => {
    expect(read(file).length).toBeGreaterThan(200);
    expect(read(file)).toMatch(/^export /m);
  });

  it.each(FILES)("%s carries no client count", (file) => {
    expect(read(file)).not.toMatch(FIGURE);
  });
});
