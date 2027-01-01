import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { renderMDXBody } from "@/components/blog/MDXContentRSC";

const ARTICLES_DIR = path.join(process.cwd(), "src", "content", "articles");

function stripImports(body: string): string {
  return body
    .replace(/^import\s+[\s\S]*?from\s+["'][^"']+["'];?\s*$/gm, "")
    .trim();
}

function normalizeRenderedText(html: string): string {
  return html
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;|&#39;|&apos;/g, "'")
    .replace(/&quot;/g, '"')
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/\s+/g, " ")
    .trim();
}

const FAQ_VERBATIM_ARTICLES = [
  "tax/pph-26-foreign-withholding-tax.id.mdx",
  "business/kbli-2025-green-economy-waste.id.mdx",
  "immigration/overstay-case-studies-resolution.id.mdx",
  "business/indonesias-183-day-tax-residency-rule-what-expats-get-wrong-in-2026.id.mdx",
  "business/indonesias-183-day-tax-residency-rule-what-expats-get-wrong-in-2026.it.mdx",
  "business/indonesias-183-day-tax-residency-rule-what-expats-get-wrong-in-2026.fr.mdx",
  "business/indonesias-183-day-tax-residency-rule-what-expats-get-wrong-in-2026.ru.mdx",
] as const;

const NO_HELLO_EMAIL_ARTICLES = [
  "tax/pph-26-foreign-withholding-tax.id.mdx",
  "immigration/overstay-case-studies-resolution.id.mdx",
] as const;

const LOCALIZED_LINKS_AND_HEADINGS: ReadonlyArray<
  readonly [string, readonly string[], readonly string[]]
> = [
  [
    "business/kbli-2025-green-economy-waste.id.mdx",
    ['title="Memulai bisnis pengelolaan sampah atau lingkungan?"'],
    ['title="Starting a waste or environmental business?"'],
  ],
  [
    "immigration/overstay-case-studies-resolution.id.mdx",
    ['title="Sudah melewati batas izin tinggal Anda?"'],
    ['title="Already past your permitted stay?"'],
  ],
  [
    "business/indonesias-183-day-tax-residency-rule-what-expats-get-wrong-in-2026.fr.mdx",
    ["](/fr/business/setting-up-a-pt-pma-in-2026-costs-capital-and-ongoing)"],
    ["](/business/setting-up-a-pt-pma-in-2026-costs-capital-and-ongoing)"],
  ],
  [
    "business/indonesias-183-day-tax-residency-rule-what-expats-get-wrong-in-2026.ru.mdx",
    ["](/ru/business/setting-up-a-pt-pma-in-2026-costs-capital-and-ongoing)"],
    ["](/business/setting-up-a-pt-pma-in-2026-costs-capital-and-ongoing)"],
  ],
];

describe("Commercial & AI-pillar multilingual FAQ visibility batch 12 (BZ-013)", () => {
  it.each(FAQ_VERBATIM_ARTICLES)(
    "%s renders every frontmatter FAQ question and answer verbatim in HTML",
    async (rel) => {
      const raw = fs.readFileSync(path.join(ARTICLES_DIR, rel), "utf8");
      const { data, content } = matter(raw);
      const faqs = (data.faq ?? []) as Array<{
        question: string;
        answer: string;
      }>;
      expect(faqs.length).toBeGreaterThanOrEqual(3);

      const rendered = renderToStaticMarkup(
        await renderMDXBody(stripImports(content)),
      );
      const visible = normalizeRenderedText(rendered);

      for (const item of faqs) {
        expect(visible).toContain(item.question.replace(/\s+/g, " ").trim());
        expect(visible).toContain(item.answer.replace(/\s+/g, " ").trim());
      }
    },
  );

  it.each(NO_HELLO_EMAIL_ARTICLES)(
    "%s uses canonical info@balizero.com (no stale hello@balizero.com)",
    (rel) => {
      const raw = fs.readFileSync(path.join(ARTICLES_DIR, rel), "utf8");
      expect(raw).not.toContain("hello@balizero.com");
      expect(raw).toContain("info@balizero.com");
    },
  );

  it.each(LOCALIZED_LINKS_AND_HEADINGS)(
    "%s uses localized internal links and InfoCard titles",
    (rel, required, forbidden) => {
      const raw = fs.readFileSync(path.join(ARTICLES_DIR, rel), "utf8");
      for (const token of required) {
        expect(raw).toContain(token);
      }
      for (const token of forbidden) {
        expect(raw).not.toContain(token);
      }
    },
  );
});
