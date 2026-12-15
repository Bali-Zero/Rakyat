import { readFileSync } from "node:fs";
import { join } from "node:path";
import matter from "gray-matter";
import { describe, expect, it, vi } from "vitest";
import { getNoIndexSlugs } from "./articles";

// Hermetic: strip the ISR cache wrapper (Next server-only), same convention
// as noindex-filter.test.ts.
vi.mock("next/cache", () => ({
  unstable_cache: (fn: unknown) => fn,
}));

/**
 * Two imported articles stop mid-word: the TL;DR and the only body
 * paragraph are cut off, and no source on disk holds the rest. Until an
 * editor rewrites them from a real source they stay readable at their URL
 * but leave search, listings and the sitemap (`getNoIndexSlugs` is the set
 * sitemap.ts filters on; translations inherit the flag).
 */
const ARTICLES = join(process.cwd(), "src/content/articles");
const TRUNCATED = [
  "business_regulations/positive-investment-list-in-indonesia-pt-pma-guide-bali-visa",
  "immigration/changing-address-or-sponsor-on-kitas-timelines-offices",
];
// A complete article on a neighbouring topic must stay indexable.
const CONTROL = "vat-ppn-guide";

describe("truncated imported articles are kept out of search", () => {
  it.each(TRUNCATED)("%s carries noIndex in its frontmatter", (file) => {
    const fm = matter(readFileSync(join(ARTICLES, `${file}.mdx`), "utf8"));
    expect(fm.data.noIndex).toBe(true);
  });

  it("the sitemap's noIndex set holds both, and not the control", async () => {
    const slugs = await getNoIndexSlugs();
    for (const file of TRUNCATED) {
      expect(slugs.has(file.split("/")[1]), file).toBe(true);
    }
    expect(slugs.has(CONTROL)).toBe(false);
  });
});
