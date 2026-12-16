import { readFileSync } from "node:fs";
import { join } from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

import nextConfig from "../../next.config";

/**
 * Four imported articles stopped mid-sentence (182-245 words, the TL;DR cut
 * inside a word). Each now sends its public URL, and the legacy folder URL in
 * front of it, permanently to the complete guide on the same topic, and is
 * kept out of listings and the sitemap with `noIndex` (its translations
 * inherit that, see articles.translation-noindex.corpus.test.ts). The files
 * stay on disk, so the service-CTA guards that read them keep passing.
 */
type Redirect = { source: string; destination: string; permanent?: boolean };

const ARTICLES = join(process.cwd(), "src/content/articles");

const STUBS: {
  file: string;
  sources: string[];
  target: string;
  targetFile: string;
}[] = [
  {
    file: "tax-legal/global-minimum-tax-arrives-in-indonesia-what-investors-need-to-know.mdx",
    sources: [
      "/taxes/global-minimum-tax-arrives-in-indonesia-what-investors-need-to-know",
      "/tax-legal/global-minimum-tax-arrives-in-indonesia-what-investors-need-to-know",
    ],
    target: "/taxes/indonesia-activates-global-15-minimum-tax-can-djp-deliver",
    targetFile:
      "tax-legal/indonesia-activates-global-15-minimum-tax-can-djp-deliver.mdx",
  },
  {
    file: "immigration/bridging-visa-indonesia.mdx",
    sources: [
      "/visas/bridging-visa-indonesia",
      "/immigration/bridging-visa-indonesia",
    ],
    target: "/visas/kitas-upgrade-downgrade-conversion",
    targetFile: "immigration/kitas-upgrade-downgrade-conversion.mdx",
  },
  {
    file: "immigration/bali-residency-in-2025-2026-which-visa-actually-works-for-you.mdx",
    sources: [
      "/visas/bali-residency-in-2025-2026-which-visa-actually-works-for-you",
      "/immigration/bali-residency-in-2025-2026-which-visa-actually-works-for-you",
    ],
    target:
      "/visas/kitas-decoded-which-indonesian-residence-permit-actually-fits-your-life",
    targetFile:
      "immigration/kitas-decoded-which-indonesian-residence-permit-actually-fits-your-life.mdx",
  },
  {
    file: "business_regulations/how-to-open-a-pma-company-in-sumba-indoned-consultancy.mdx",
    sources: [
      "/business/how-to-open-a-pma-company-in-sumba-indoned-consultancy",
    ],
    target: "/business/pt-pma-2026-foreign-company-setup-rules",
    targetFile: "business/pt-pma-2026-foreign-company-setup-rules.mdx",
  },
];

async function table(): Promise<Redirect[]> {
  return (await nextConfig.redirects!()) as Redirect[];
}

/** The first entry whose source would catch this concrete path. */
function firstMatch(redirects: Redirect[], path: string): Redirect | undefined {
  return redirects.find((r) => {
    const body = r.source
      .split(/(:\w+\*|:\w+)/)
      .map((part) =>
        !part.startsWith(":")
          ? part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
          : part.endsWith("*")
            ? ".*"
            : "[^/]+",
      )
      .join("");
    return new RegExp(`^${body}$`).test(path);
  });
}

function frontmatter(file: string): Record<string, unknown> {
  return matter(readFileSync(join(ARTICLES, file), "utf8")).data;
}

describe("truncated stubs send readers to the complete guide", () => {
  for (const stub of STUBS) {
    it(`${stub.file} redirects permanently to ${stub.target}`, async () => {
      const redirects = await table();
      for (const source of stub.sources) {
        // The first matching entry is the one Next applies, so a catch-all
        // listed earlier would win; this asserts the specific entry does.
        expect(firstMatch(redirects, source), source).toEqual({
          source,
          destination: stub.target,
          permanent: true,
        });
      }
      // The target is a real page, not another redirect.
      expect(firstMatch(redirects, stub.target)).toBeUndefined();
    });

    it(`${stub.file} is kept out of search, its target is not`, () => {
      expect(frontmatter(stub.file).noIndex).toBe(true);
      expect(frontmatter(stub.targetFile).noIndex).toBeFalsy();
    });
  }
});
