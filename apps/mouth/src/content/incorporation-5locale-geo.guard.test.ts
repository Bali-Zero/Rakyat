import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { renderMDXBody } from "@/components/blog/MDXContentRSC";

const ARTICLES_DIR = path.join(
  process.cwd(),
  "src",
  "content",
  "articles",
  "business",
);

function bodyOf(raw: string): string {
  return raw.replace(/^---\s*\n([\s\S]*?)\n---\s*\n/, "");
}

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

const LOCALES: ReadonlyArray<{
  file: string;
  prefix: string;
  canonical: string;
  isLocalized: boolean;
}> = [
  {
    file: "foreign-company-incorporation-steps.mdx",
    prefix: "",
    canonical: "https://balizero.com/business/foreign-company-incorporation-steps",
    isLocalized: false,
  },
  {
    file: "foreign-company-incorporation-steps.id.mdx",
    prefix: "/id",
    canonical: "https://balizero.com/id/business/foreign-company-incorporation-steps",
    isLocalized: true,
  },
  {
    file: "foreign-company-incorporation-steps.it.mdx",
    prefix: "/it",
    canonical: "https://balizero.com/it/business/foreign-company-incorporation-steps",
    isLocalized: true,
  },
  {
    file: "foreign-company-incorporation-steps.fr.mdx",
    prefix: "/fr",
    canonical: "https://balizero.com/fr/business/foreign-company-incorporation-steps",
    isLocalized: true,
  },
  {
    file: "foreign-company-incorporation-steps.ru.mdx",
    prefix: "/ru",
    canonical: "https://balizero.com/ru/business/foreign-company-incorporation-steps",
    isLocalized: true,
  },
];

describe("5-locale foreign-company-incorporation-steps SEO & GEO guard", () => {
  const enRaw = fs.readFileSync(
    path.join(ARTICLES_DIR, "foreign-company-incorporation-steps.mdx"),
    "utf8",
  );
  const expectedSha = crypto
    .createHash("sha256")
    .update(bodyOf(enRaw))
    .digest("hex");

  it.each(LOCALES)(
    "$file renders 3 verbatim FAQs in HTML, fixes /insights/ links, and syncs canonical & source_sha256",
    async ({ file, prefix, canonical, isLocalized }) => {
      const raw = fs.readFileSync(path.join(ARTICLES_DIR, file), "utf8");
      const { data, content } = matter(raw);

      expect(data.canonicalUrl).toBe(canonical);
      expect(String(data.seoTitle ?? "").length).toBeLessThanOrEqual(60);
      expect(String(data.seoDescription ?? "").length).toBeLessThanOrEqual(160);
      expect(content).not.toMatch(/\]\(\/insights\//);
      expect(content).toContain("](/kbli/foreign-ownership-index)");
      expect(content).toContain(`](${prefix}/business/pt-pma-capital-requirements)`);
      expect(content).toContain(`](${prefix}/business/nib-explained)`);
      expect(content).toContain(`](${prefix}/business/oss-registration-guide)`);
      expect(content).toContain(
        `](${prefix}/business/starting-a-business-in-indonesia-complete-guide)`,
      );

      if (isLocalized) {
        expect(data.source_sha256).toBe(expectedSha);
        expect(String(data.seoTitle ?? "")).not.toBe(
          "PT PMA Registration Indonesia 2026 | Step by Step",
        );
      }

      const faqs = (data.faq ?? []) as Array<{
        question: string;
        answer: string;
      }>;
      expect(faqs.length).toBe(3);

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
});
