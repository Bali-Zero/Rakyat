import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const ARTICLES_DIR = path.join(process.cwd(), "src/content/articles");

const EMAIL_MIGRATED_FILES = [
  "lifestyle/atm-cash-limits-indonesia.mdx",
  "lifestyle/atm-cash-limits-indonesia.id.mdx",
  "lifestyle/atm-cash-limits-indonesia.it.mdx",
  "lifestyle/atm-cash-limits-indonesia.fr.mdx",
  "lifestyle/atm-cash-limits-indonesia.ru.mdx",
  "lifestyle/buying-vehicle-indonesia-foreigner.mdx",
  "lifestyle/buying-vehicle-indonesia-foreigner.id.mdx",
  "lifestyle/buying-vehicle-indonesia-foreigner.it.mdx",
  "lifestyle/buying-vehicle-indonesia-foreigner.fr.mdx",
  "lifestyle/buying-vehicle-indonesia-foreigner.ru.mdx",
  "tech/starlink-indonesia-guide.mdx",
  "tech/starlink-indonesia-guide.id.mdx",
  "tech/starlink-indonesia-guide.it.mdx",
  "tech/starlink-indonesia-guide.fr.mdx",
  "tech/starlink-indonesia-guide.ru.mdx",
  "immigration/kitas-address-change-procedure.id.mdx",
  "immigration/kitas-address-change-procedure.it.mdx",
  "immigration/kitas-address-change-procedure.fr.mdx",
  "immigration/kitas-address-change-procedure.ru.mdx",
] as const;

const REDIRECT_CURED_FILES: ReadonlyArray<{
  file: string;
  requiredLinks: readonly string[];
}> = [
  {
    file: "property/rental-income-tax.id.mdx",
    requiredLinks: [
      "](/id/property/property-investment-guide)",
      "](/id/property/villa-investment-guide)",
      "](/id/taxes/indonesia-tax-guide-for-foreigners)",
    ],
  },
  {
    file: "property/rental-income-tax.it.mdx",
    requiredLinks: [
      "](/it/property/property-investment-guide)",
      "](/it/property/villa-investment-guide)",
      "](/it/taxes/indonesia-tax-guide-for-foreigners)",
    ],
  },
  {
    file: "immigration/passport-renewal-active-kitas-guide.id.mdx",
    requiredLinks: [
      "](/id/visas/kitas-extension-renewal-guide)",
      "](/id/visas/kitas-renewal-denied-common-reasons)",
      "](/id/visas/stm-exit-reentry-permit-guide)",
    ],
  },
  {
    file: "immigration/passport-renewal-active-kitas-guide.it.mdx",
    requiredLinks: [
      "](/it/visas/kitas-extension-renewal-guide)",
      "](/it/visas/kitas-renewal-denied-common-reasons)",
      "](/it/visas/stm-exit-reentry-permit-guide)",
    ],
  },
];

describe("High-impression guides: canonical info@balizero.com and zero /insights/ redirect chains", () => {
  it.each(EMAIL_MIGRATED_FILES)(
    "%s uses canonical info@balizero.com with zero hello@balizero.com",
    (relPath) => {
      const content = fs.readFileSync(path.join(ARTICLES_DIR, relPath), "utf8");
      expect(content).not.toContain("hello@balizero.com");
      expect(content).toContain("info@balizero.com");
    },
  );

  it.each(REDIRECT_CURED_FILES)(
    "$file has zero /insights/ redirect links and points directly to localized 200 targets",
    ({ file, requiredLinks }) => {
      const content = fs.readFileSync(path.join(ARTICLES_DIR, file), "utf8");
      expect(content).not.toMatch(/\]\(\/insights\//);
      for (const link of requiredLinks) {
        expect(content).toContain(link);
      }
    },
  );
});
