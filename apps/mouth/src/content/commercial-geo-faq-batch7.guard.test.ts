import fs from "fs";
import path from "path";
import matter from "gray-matter";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { renderMDXBody } from "@/components/blog/MDXContentRSC";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

function stripImports(body: string): string {
  return body
    .replace(/^import\s+[\s\S]*?from\s+["'][^"']+["'];?\s*$/gm, "")
    .trim();
}

function htmlToPlainText(html: string): string {
  const doc = new DOMParser().parseFromString(html, "text/html");
  return (doc.body.textContent ?? "").replace(/\s+/g, " ").trim();
}

const FAQ_ARTICLES: ReadonlyArray<{
  rel: string;
  requiredLinks: ReadonlyArray<string>;
}> = [
  {
    rel: "immigration/indonesia-visa-timeline-comparison.mdx",
    requiredLinks: ["/services/visa"],
  },
  {
    rel: "immigration/kitap-permanent-residence-guide.mdx",
    requiredLinks: [],
  },
  {
    rel: "property/property-green-zone-alert.mdx",
    requiredLinks: [
      "/property/property-due-diligence-bali",
      "/property/eligibility",
      "/services/property",
    ],
  },
  {
    rel: "property/property-investment-guide.mdx",
    requiredLinks: [
      "/property/leasehold-vs-freehold",
      "/property/buying-apartment-indonesia",
      "/property/land-ownership-indonesia",
      "/property/rental-income-tax",
      "/kbli/foreign-ownership-index",
      "/property/eligibility",
    ],
  },
  {
    rel: "tax/coretax-efiling-spt-guide.mdx",
    requiredLinks: ["/taxes/corporate-income-tax"],
  },
  {
    rel: "immigration/rptka-imta-explained.mdx",
    requiredLinks: [
      "/visas/work-permit-costs",
      "/business/foreign-company-incorporation-steps",
    ],
  },
];

const LINK_ONLY_ARTICLES: ReadonlyArray<{
  rel: string;
  requiredLinks: ReadonlyArray<string>;
}> = [
  {
    rel: "immigration/work-permit-costs.mdx",
    requiredLinks: ["/visas/rptka-imta-explained", "/visas/work-permit-timeline"],
  },
  {
    rel: "tax/pph-21-expat-guide.id.mdx",
    requiredLinks: [
      "/id/taxes/tax-residency-indonesia",
      "/id/taxes/npwp-foreigners-guide",
      "/id/taxes/annual-tax-return-guide",
      "/id/taxes/tax-deductions-expats-indonesia",
      "/id/taxes/coretax-efiling-spt-guide",
    ],
  },
];

describe("commercial GEO FAQ & canonical link cleanup batch 7", () => {
  it.each(FAQ_ARTICLES)(
    "$rel renders all frontmatter FAQs verbatim in HTML with canonical links",
    async ({ rel, requiredLinks }) => {
      const raw = fs.readFileSync(path.join(ARTICLES_ROOT, rel), "utf8");
      const { data, content } = matter(raw);

      expect(content).not.toMatch(/\]\((?:https:\/\/balizero\.com)?\/(?:insights|tax|immigration)\//);
      expect(String(data.canonicalUrl ?? "")).not.toMatch(/\/(?:immigration|tax)\//);
      expect(raw).not.toContain("hello@balizero.com");

      for (const link of requiredLinks) {
        expect(content, `${rel} missing link ${link}`).toContain(`](${link})`);
      }

      const faqs = (data.faq ?? []) as Array<{ question: string; answer: string }>;
      expect(faqs.length).toBeGreaterThanOrEqual(3);
      const element = await renderMDXBody(stripImports(content));
      const renderedText = htmlToPlainText(renderToStaticMarkup(element));
      for (const item of faqs) {
        const q = item.question.replace(/\s+/g, " ").trim();
        const a = item.answer.replace(/\s+/g, " ").trim();
        expect(renderedText, `${rel} missing Q: ${q}`).toContain(q);
        expect(renderedText, `${rel} missing A: ${a}`).toContain(a);
      }
    },
  );

  it.each(LINK_ONLY_ARTICLES)(
    "$rel eliminates legacy /insights/ and /tax/ redirect links",
    ({ rel, requiredLinks }) => {
      const raw = fs.readFileSync(path.join(ARTICLES_ROOT, rel), "utf8");
      const { data, content } = matter(raw);
      expect(content).not.toMatch(/\]\((?:https:\/\/balizero\.com)?\/(?:insights|tax|immigration)\//);
      expect(String(data.canonicalUrl ?? "")).not.toMatch(/\/immigration\//);
      for (const link of requiredLinks) {
        expect(content, `${rel} missing link ${link}`).toContain(`](${link})`);
      }
    },
  );
});
