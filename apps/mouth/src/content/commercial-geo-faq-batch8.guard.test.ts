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
  "immigration/passport-renewal-active-kitas-guide.mdx",
  "immigration/indonesia-immigration-blacklist-guide.mdx",
  "immigration/spouse-dependent-work-rights.mdx",
  "immigration/overstay-case-studies-resolution.mdx",
  "immigration/lost-passport-active-kitas.mdx",
  "business/ota-data-crackdown-bali-2026.mdx",
] as const;

const NO_HELLO_EMAIL_ARTICLES = [
  "immigration/spouse-dependent-work-rights.mdx",
  "immigration/overstay-case-studies-resolution.mdx",
  "immigration/lost-passport-active-kitas.mdx",
  "immigration/kitas-side-business-freelance.mdx",
  "immigration/kitas-photo-biometric-requirements.mdx",
  "immigration/multiple-kitas-indonesia.mdx",
] as const;

const REQUIRED_LINKS: ReadonlyArray<readonly [string, readonly string[]]> = [
  [
    "immigration/spouse-dependent-work-rights.mdx",
    ["](/services/visa)", "](/services/company)"],
  ],
  [
    "business/ota-data-crackdown-bali-2026.mdx",
    [
      "](/kbli/55203)",
      "](/kbli/foreign-ownership-index)",
      "](/services/company)",
      "](/services/tax)",
    ],
  ],
  [
    "property/bali-property-market-trends-2026.mdx",
    ["](/property/property-green-zone-alert)", "](/property/eligibility)"],
  ],
];

describe("Commercial GEO FAQ & SSOT email batch 8", () => {
  it.each(FAQ_VERBATIM_ARTICLES)(
    "%s renders every frontmatter FAQ verbatim in HTML",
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

  it.each(REQUIRED_LINKS)(
    "%s contains canonical internal links and zero /insights/ markdown links",
    (rel, required) => {
      const raw = fs.readFileSync(path.join(ARTICLES_DIR, rel), "utf8");
      const { content } = matter(raw);
      expect(content).not.toMatch(/\]\(\/insights\//);
      for (const token of required) {
        expect(content).toContain(token);
      }
    },
  );
});
