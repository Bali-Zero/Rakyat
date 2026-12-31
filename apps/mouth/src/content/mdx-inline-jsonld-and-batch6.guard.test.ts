import crypto from "crypto";
import fs from "fs";
import path from "path";
import matter from "gray-matter";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { renderMDXBody } from "@/components/blog/MDXContentRSC";

const ARTICLES_ROOT = path.resolve(__dirname, "articles");

function walkMdx(dir: string): string[] {
  const out: string[] = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...walkMdx(full));
    else if (entry.name.endsWith(".mdx")) out.push(full);
  }
  return out;
}

function bodyOf(raw: string): string {
  return raw.replace(/^---\s*\n([\s\S]*?)\n---\s*\n/, "");
}

function stripImports(body: string): string {
  return body
    .replace(/^import\s+[\s\S]*?from\s+["'][^"']+["'];?\s*$/gm, "")
    .trim();
}

function htmlToPlainText(html: string): string {
  const doc = new DOMParser().parseFromString(html, "text/html");
  return (doc.body.textContent ?? "").replace(/\s+/g, " ").trim();
}

const BATCH6_FILES: ReadonlyArray<{
  rel: string;
  requiredLinks: ReadonlyArray<string>;
  enBase?: string;
}> = [
  {
    rel: "tax/ppn-12-percent-increase-2026.mdx",
    requiredLinks: [
      "/taxes/vat-ppn-guide",
      "/taxes/tax-incentives-indonesia",
      "/taxes/e-faktur-vat-invoice-guide",
      "/taxes/tax-calendar-indonesia",
      "/services/tax",
    ],
  },
  {
    rel: "tax/ppn-12-percent-increase-2026.id.mdx",
    requiredLinks: [
      "/id/taxes/vat-ppn-guide",
      "/id/taxes/e-faktur-vat-invoice-guide",
      "/id/taxes/tax-calendar-indonesia",
      "/services/tax",
    ],
    enBase: "tax/ppn-12-percent-increase-2026.mdx",
  },
  {
    rel: "tax/ppn-12-percent-increase-2026.it.mdx",
    requiredLinks: [
      "/it/taxes/vat-ppn-guide",
      "/it/taxes/tax-incentives-indonesia",
      "/it/taxes/e-faktur-vat-invoice-guide",
      "/it/taxes/tax-calendar-indonesia",
      "/services/tax",
    ],
    enBase: "tax/ppn-12-percent-increase-2026.mdx",
  },
  {
    rel: "tax/tax-allowance-30-investment-deduction-guide.mdx",
    requiredLinks: [
      "/taxes/tax-incentives-indonesia",
      "/taxes/tax-holiday-pioneer-industries-list-2026",
      "/taxes/tax-residency-indonesia",
      "/taxes/tax-calendar-indonesia",
      "/services/tax",
    ],
  },
  {
    rel: "tax/tax-allowance-30-investment-deduction-guide.id.mdx",
    requiredLinks: [
      "/id/taxes/tax-incentives-indonesia",
      "/id/taxes/tax-holiday-pioneer-industries-list-2026",
      "/id/taxes/tax-residency-indonesia",
      "/id/taxes/tax-calendar-indonesia",
      "/services/tax",
    ],
    enBase: "tax/tax-allowance-30-investment-deduction-guide.mdx",
  },
  {
    rel: "tax/tax-allowance-30-investment-deduction-guide.it.mdx",
    requiredLinks: [
      "/it/taxes/tax-incentives-indonesia",
      "/it/taxes/tax-holiday-pioneer-industries-list-2026",
      "/it/taxes/tax-residency-indonesia",
      "/it/taxes/tax-calendar-indonesia",
      "/services/tax",
    ],
    enBase: "tax/tax-allowance-30-investment-deduction-guide.mdx",
  },
  {
    rel: "business/nib-explained.mdx",
    requiredLinks: [
      "/business/oss-registration-guide",
      "/business/foreign-company-incorporation-steps",
      "/business/starting-a-business-in-indonesia-complete-guide",
      "/kbli/foreign-ownership-index",
      "/services/company",
    ],
  },
  {
    rel: "property/land-ownership-indonesia.mdx",
    requiredLinks: [
      "/property/property-investment-guide",
      "/property/leasehold-vs-freehold",
      "/property/buying-apartment-indonesia",
      "/property/eligibility",
      "/services/property",
    ],
  },
];

describe("sitewide MDX inline JSON-LD ban & commercial GEO batch 6 guard", () => {
  it("forbids inline <script type='application/ld+json'> across all MDX articles sitewide", () => {
    const offenders: string[] = [];
    for (const file of walkMdx(ARTICLES_ROOT)) {
      const raw = fs.readFileSync(file, "utf8");
      if (/application\/ld\+json/i.test(raw)) {
        offenders.push(path.relative(ARTICLES_ROOT, file));
      }
    }
    expect(offenders).toEqual([]);
  });

  it.each(BATCH6_FILES)(
    "$rel renders verbatim frontmatter FAQs in HTML, removes legacy /tax/ & /insights/ links, and syncs source_sha256",
    async ({ rel, requiredLinks, enBase }) => {
      const fullPath = path.join(ARTICLES_ROOT, rel);
      const raw = fs.readFileSync(fullPath, "utf8");
      const { data, content } = matter(raw);

      expect(raw).not.toContain("application/ld+json");
      expect(content).not.toMatch(/\]\((?:https:\/\/balizero\.com)?\/(?:tax|insights|immigration)\//);
      expect(String(data.canonicalUrl ?? "")).not.toContain("/tax/");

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
        expect(renderedText, `${rel} rendered HTML missing Q: ${q}`).toContain(q);
        expect(renderedText, `${rel} rendered HTML missing A: ${a}`).toContain(a);
      }

      if (enBase) {
        const enRaw = fs.readFileSync(path.join(ARTICLES_ROOT, enBase), "utf8");
        const expectedSha = crypto
          .createHash("sha256")
          .update(bodyOf(enRaw))
          .digest("hex");
        expect(data.source_sha256).toBe(expectedSha);
      }
    },
  );
});
