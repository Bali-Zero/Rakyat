import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

const TWO_HOP_LANG_FILES: ReadonlyArray<{
  rel: string;
  locale: "fr" | "ru";
  requiredDirectHref: string;
}> = [
  { rel: "business/labor-law-guide.fr.mdx", locale: "fr", requiredDirectHref: "/visas/working-kitas-e23-indonesias-revised-legal-framework-explained" },
  { rel: "business/labor-law-guide.ru.mdx", locale: "ru", requiredDirectHref: "/visas/working-kitas-e23-indonesias-revised-legal-framework-explained" },
  { rel: "business/restaurant-business-guide.fr.mdx", locale: "fr", requiredDirectHref: "/visas/working-kitas-e23-indonesias-revised-legal-framework-explained" },
  { rel: "business/restaurant-business-guide.ru.mdx", locale: "ru", requiredDirectHref: "/visas/working-kitas-e23-indonesias-revised-legal-framework-explained" },
  { rel: "business/starting-a-business-in-indonesia-complete-guide.fr.mdx", locale: "fr", requiredDirectHref: "/taxes/corporate-income-tax" },
  { rel: "business/starting-a-business-in-indonesia-complete-guide.ru.mdx", locale: "ru", requiredDirectHref: "/taxes/corporate-income-tax" },
  { rel: "digital-nomad/freelancing-legally-indonesia.fr.mdx", locale: "fr", requiredDirectHref: "/taxes/pph-21-expat-guide" },
  { rel: "digital-nomad/freelancing-legally-indonesia.ru.mdx", locale: "ru", requiredDirectHref: "/taxes/pph-21-expat-guide" },
  { rel: "digital-nomad/remote-work-tax.fr.mdx", locale: "fr", requiredDirectHref: "/taxes/pph-21-expat-guide" },
  { rel: "digital-nomad/remote-work-tax.ru.mdx", locale: "ru", requiredDirectHref: "/taxes/pph-21-expat-guide" },
  { rel: "immigration/director-vs-employee-kitas.fr.mdx", locale: "fr", requiredDirectHref: "/visas/working-kitas-e23-indonesias-revised-legal-framework-explained" },
  { rel: "immigration/director-vs-employee-kitas.ru.mdx", locale: "ru", requiredDirectHref: "/visas/working-kitas-e23-indonesias-revised-legal-framework-explained" },
  { rel: "immigration/exit-reentry-permits.fr.mdx", locale: "fr", requiredDirectHref: "/visas/working-kitas-e23-indonesias-revised-legal-framework-explained" },
  { rel: "immigration/exit-reentry-permits.ru.mdx", locale: "ru", requiredDirectHref: "/visas/working-kitas-e23-indonesias-revised-legal-framework-explained" },
  { rel: "immigration/rptka-imta-explained.fr.mdx", locale: "fr", requiredDirectHref: "/visas/working-kitas-e23-indonesias-revised-legal-framework-explained" },
  { rel: "immigration/rptka-imta-explained.ru.mdx", locale: "ru", requiredDirectHref: "/visas/working-kitas-e23-indonesias-revised-legal-framework-explained" },
  { rel: "lifestyle/bali-rules-respect.fr.mdx", locale: "fr", requiredDirectHref: "/visas/indonesias-work-permit-maze-what-expats-must-know-before-taking-the-job" },
  { rel: "lifestyle/bali-rules-respect.ru.mdx", locale: "ru", requiredDirectHref: "/visas/indonesias-work-permit-maze-what-expats-must-know-before-taking-the-job" },
  { rel: "lifestyle/driving-license-foreigners.fr.mdx", locale: "fr", requiredDirectHref: "/visas/working-kitas-e23-indonesias-revised-legal-framework-explained" },
  { rel: "lifestyle/driving-license-foreigners.ru.mdx", locale: "ru", requiredDirectHref: "/visas/working-kitas-e23-indonesias-revised-legal-framework-explained" },
  { rel: "lifestyle/health-insurance-foreigners.fr.mdx", locale: "fr", requiredDirectHref: "/visas/working-kitas-e23-indonesias-revised-legal-framework-explained" },
  { rel: "lifestyle/health-insurance-foreigners.ru.mdx", locale: "ru", requiredDirectHref: "/visas/working-kitas-e23-indonesias-revised-legal-framework-explained" },
  { rel: "property/property-tax-guide.fr.mdx", locale: "fr", requiredDirectHref: "/taxes/pph-21-expat-guide" },
  { rel: "property/property-tax-guide.ru.mdx", locale: "ru", requiredDirectHref: "/taxes/pph-21-expat-guide" },
];

const TAX_LEGAL_REDIRECT_FILES: ReadonlyArray<{
  rel: string;
  requiredDirectHrefs: ReadonlyArray<string>;
}> = [
  { rel: "business/ecommerce-indonesia.mdx", requiredDirectHrefs: ["/taxes/vat-ppn-guide"] },
  { rel: "business/ecommerce-indonesia.fr.mdx", requiredDirectHrefs: ["/taxes/vat-ppn-guide"] },
  { rel: "business/ecommerce-indonesia.ru.mdx", requiredDirectHrefs: ["/taxes/vat-ppn-guide"] },
  { rel: "lifestyle/banking-for-foreigners.mdx", requiredDirectHrefs: ["/taxes/npwp-foreigners-guide"] },
  { rel: "lifestyle/banking-for-foreigners.fr.mdx", requiredDirectHrefs: ["/taxes/npwp-foreigners-guide"] },
  { rel: "lifestyle/banking-for-foreigners.ru.mdx", requiredDirectHrefs: ["/taxes/npwp-foreigners-guide"] },
  { rel: "lifestyle/money-transfer-indonesia.mdx", requiredDirectHrefs: ["/taxes/freelancer-tax-guide"] },
  { rel: "lifestyle/money-transfer-indonesia.fr.mdx", requiredDirectHrefs: ["/taxes/freelancer-tax-guide"] },
  { rel: "lifestyle/money-transfer-indonesia.ru.mdx", requiredDirectHrefs: ["/taxes/freelancer-tax-guide"] },
  { rel: "tax/annual-tax-return-guide.mdx", requiredDirectHrefs: ["/taxes/indonesia-tax-guide-for-foreigners", "/taxes/npwp-foreigners-guide", "/taxes/tax-treaties-explained"] },
  { rel: "tax/indonesia-tax-guide-for-foreigners.mdx", requiredDirectHrefs: ["/taxes/annual-tax-return-guide", "/taxes/tax-treaties-explained"] },
  { rel: "tax/tax-audit-indonesia.mdx", requiredDirectHrefs: ["/taxes/corporate-income-tax", "/taxes/vat-ppn-guide", "/taxes/tax-calendar-indonesia"] },
  { rel: "tax/tax-treaties-explained.mdx", requiredDirectHrefs: ["/taxes/indonesia-tax-guide-for-foreigners", "/taxes/tax-residency-indonesia", "/taxes/annual-tax-return-guide"] },
];

const CAT_TO_DIRS: Record<string, string[]> = {
  visas: ["immigration"],
  taxes: ["tax", "tax-legal"],
};

function assertTargetExists(href: string) {
  const [, cat, slug] = href.split("/");
  const dirs = CAT_TO_DIRS[cat] ?? [cat];
  const exists = dirs.some((d) => {
    const fp = path.join(ARTICLES_ROOT, d, `${slug}.mdx`);
    if (!fs.existsSync(fp)) return false;
    const { data } = matter(fs.readFileSync(fp, "utf8"));
    return data.noIndex !== true;
  });
  expect(exists, `Target ${href} must exist as an indexable EN article`).toBe(true);
}

describe("Sitewide 2-hop ?lang= and /insights/tax-legal/ redirect chain cleanup (Unit 38)", () => {
  it.each(TWO_HOP_LANG_FILES)(
    "$rel replaces 2-hop ?lang=$locale link with direct canonical $requiredDirectHref",
    ({ rel, locale, requiredDirectHref }) => {
      const { content } = matter(fs.readFileSync(path.join(ARTICLES_ROOT, rel), "utf8"));
      expect(content).not.toContain(`](${requiredDirectHref}?lang=${locale})`);
      expect(content).toContain(`](${requiredDirectHref})`);
      assertTargetExists(requiredDirectHref);
    },
  );

  it.each(TAX_LEGAL_REDIRECT_FILES)(
    "$rel replaces live /insights/tax-legal/ 308 links with direct /taxes/ targets",
    ({ rel, requiredDirectHrefs }) => {
      const { content } = matter(fs.readFileSync(path.join(ARTICLES_ROOT, rel), "utf8"));
      expect(content).not.toMatch(/\]\((?:https:\/\/balizero\.com)?\/insights\/tax-legal\//);
      for (const href of requiredDirectHrefs) {
        expect(content).toContain(`](${href})`);
        assertTargetExists(href);
      }
    },
  );
});
