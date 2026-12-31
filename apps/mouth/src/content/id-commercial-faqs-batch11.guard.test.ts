import fs from "node:fs";
import path from "node:path";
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

const ID_FAQ_GUIDES = [
  "immigration/kitas-photo-biometric-requirements.id.mdx",
  "immigration/kitas-side-business-freelance.id.mdx",
  "immigration/spouse-dependent-work-rights.id.mdx",
  "immigration/kitas-renewal-denied-common-reasons.id.mdx",
  "property/property-green-zone-alert.id.mdx",
  "tax/pph-final-umkm-profesi-khusus.id.mdx",
] as const;

const NO_HELLO_GUIDES = [
  ...ID_FAQ_GUIDES,
  "immigration/kitas-address-change-procedure.mdx",
  "immigration/divorce-kitas-implications.mdx",
  "tax/double-tax-agreement-claiming-benefits.id.mdx",
] as const;

describe("Indonesian commercial FAQ parity, hello@ cleanup & OTA footer placement (Unit 39)", () => {
  it.each(ID_FAQ_GUIDES)(
    "%s renders all localized Indonesian frontmatter FAQs verbatim in HTML",
    async (rel) => {
      const raw = fs.readFileSync(path.join(ARTICLES_ROOT, rel), "utf8");
      const { data, content } = matter(raw);
      const faqs = (data.faq ?? []) as Array<{ question: string; answer: string }>;
      expect(faqs.length).toBeGreaterThanOrEqual(3);
      expect(content).toContain("## Pertanyaan yang Sering Diajukan");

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

  it.each(NO_HELLO_GUIDES)(
    "%s has zero stale hello@balizero.com references",
    (rel) => {
      const raw = fs.readFileSync(path.join(ARTICLES_ROOT, rel), "utf8");
      expect(raw).not.toContain("hello@balizero.com");
    },
  );

  it("ota-data-crackdown-bali-2026.mdx places Frequently Asked Questions before **Category:** footer", () => {
    const raw = fs.readFileSync(
      path.join(ARTICLES_ROOT, "business/ota-data-crackdown-bali-2026.mdx"),
      "utf8",
    );
    const faqPos = raw.indexOf("## Frequently Asked Questions");
    const catPos = raw.indexOf("**Category:** business");
    expect(faqPos).toBeGreaterThan(0);
    expect(catPos).toBeGreaterThan(faqPos);
  });
});
