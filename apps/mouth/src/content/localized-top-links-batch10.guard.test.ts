import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_DIR = path.join(process.cwd(), "src", "content", "articles");

const LOCALIZED_BATCH10: ReadonlyArray<readonly [string, string]> = [
  [
    "immigration/passport-renewal-active-kitas-guide.fr.mdx",
    "https://balizero.com/fr/visas/passport-renewal-active-kitas-guide",
  ],
  [
    "immigration/passport-renewal-active-kitas-guide.ru.mdx",
    "https://balizero.com/ru/visas/passport-renewal-active-kitas-guide",
  ],
  [
    "property/rental-income-tax.fr.mdx",
    "https://balizero.com/fr/property/rental-income-tax",
  ],
  [
    "property/rental-income-tax.ru.mdx",
    "https://balizero.com/ru/property/rental-income-tax",
  ],
  [
    "immigration/work-permit-costs.it.mdx",
    "https://balizero.com/it/visas/work-permit-costs",
  ],
  [
    "immigration/work-permit-costs.fr.mdx",
    "https://balizero.com/fr/visas/work-permit-costs",
  ],
  [
    "immigration/work-permit-costs.ru.mdx",
    "https://balizero.com/ru/visas/work-permit-costs",
  ],
  [
    "immigration/work-permit-timeline.fr.mdx",
    "https://balizero.com/fr/visas/work-permit-timeline",
  ],
  [
    "immigration/work-permit-timeline.ru.mdx",
    "https://balizero.com/ru/visas/work-permit-timeline",
  ],
  [
    "property/land-ownership-rules.fr.mdx",
    "https://balizero.com/fr/property/land-ownership-rules",
  ],
  [
    "property/land-ownership-rules.ru.mdx",
    "https://balizero.com/ru/property/land-ownership-rules",
  ],
];

describe("Localized commercial top-guide link & canonical hygiene batch 10", () => {
  it.each(LOCALIZED_BATCH10)(
    "%s has zero /insights/, /tax/, or /immigration/ markdown redirects and canonical localized canonicalUrl",
    (rel, expectedCanonical) => {
      const raw = fs.readFileSync(path.join(ARTICLES_DIR, rel), "utf8");
      const { data, content } = matter(raw);
      if (data.canonicalUrl !== undefined) {
        expect(data.canonicalUrl).toBe(expectedCanonical);
      }
      expect(content).not.toMatch(
        /\]\((?:https:\/\/balizero\.com)?\/(?:insights|tax|immigration)\//,
      );
    },
  );
});
