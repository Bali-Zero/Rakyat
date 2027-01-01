import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const ARTICLES_DIR = path.join(process.cwd(), "src/content/articles");

const PILLAR_HUB_CONTRACTS: ReadonlyArray<{
  rel: string;
  requiredLinks: readonly string[];
}> = [
  {
    rel: "tax/tax-residency-indonesia.mdx",
    requiredLinks: ["/taxes/183-day-calculator"],
  },
  {
    rel: "tax/npwp-foreigners-guide.mdx",
    requiredLinks: ["/taxes/183-day-calculator"],
  },
  {
    rel: "business/kbli-2025-bali-transformation.mdx",
    requiredLinks: [
      "/kbli/2020-to-2025",
      "/kbli/foreign-ownership-index",
      "/services/company",
    ],
  },
  {
    rel: "business/kbli-2025-hospitality-villa-hotel-bali-investment-guide.mdx",
    requiredLinks: ["/kbli/2020-to-2025", "/kbli/foreign-ownership-index"],
  },
  {
    rel: "business/foreign-company-incorporation-steps.it.mdx",
    requiredLinks: ["/it/kbli", "/kbli/2020-to-2025", "/it/services/company"],
  },
  {
    rel: "business/foreign-company-incorporation-steps.id.mdx",
    requiredLinks: ["/id/kbli", "/kbli/2020-to-2025", "/id/services/company"],
  },
  {
    rel: "business/bali-oss-restrictions-pma-kbli-before-lease.it.mdx",
    requiredLinks: ["/it/kbli", "/kbli/2020-to-2025", "/it/services/company"],
  },
  {
    rel: "business/bali-oss-restrictions-pma-kbli-before-lease.id.mdx",
    requiredLinks: ["/id/kbli", "/kbli/2020-to-2025", "/id/services/company"],
  },
];

describe("Flagship EN/IT/ID pillar guides link directly to newly live calculators & localized hubs", () => {
  it.each(PILLAR_HUB_CONTRACTS)("$rel links to $requiredLinks", ({ rel, requiredLinks }) => {
    const content = fs.readFileSync(path.join(ARTICLES_DIR, rel), "utf8");
    for (const href of requiredLinks) {
      expect(content).toContain(`](${href})`);
    }
  });
});
