import { readFileSync } from "node:fs";
import { join } from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";
import {
  filterVisibleFaqItems,
  normalizeVisibleFaqText,
  type ArticleFaqItem,
} from "./visible-faq";

describe("filterVisibleFaqItems (BZ-013 visible-only FAQPage guardrail)", () => {
  it("drops FAQ items that do not appear visibly in the article body", () => {
    const body = "## Overview\n\nIndonesia offers multiple stay permit options.";
    const faq: ArticleFaqItem[] = [
      {
        question: "How long does a KITAS take?",
        answer: "Typically 7 to 14 working days after documents are complete.",
      },
    ];
    expect(filterVisibleFaqItems(body, faq)).toEqual([]);
  });

  it("ignores JSX component props such as AskZantara suggestedQuestions", () => {
    const body = `## Pertanyaan?

<AskZantara
  context="GCI"
  suggestedQuestions={[
    "Apakah GCI sama dengan kewarganegaraan ganda?",
    "Tidak. GCI menyediakan izin tinggal permanen."
  ]}
/>`;
    const faq: ArticleFaqItem[] = [
      {
        question: "Apakah GCI sama dengan kewarganegaraan ganda?",
        answer: "Tidak. GCI menyediakan izin tinggal permanen.",
      },
    ];
    expect(filterVisibleFaqItems(body, faq)).toEqual([]);
  });

  it("retains FAQ items visible in Markdown with bold, links, curly quotes, and dashes", () => {
    const body = `## Frequently Asked Questions

### Can I extend my **E33G** Remote Worker KITAS?

Yes — you can apply via [Bali Zero’s visa service](/services/visa) before expiry for an **onshore extension**.`;

    const faq: ArticleFaqItem[] = [
      {
        question: "Can I extend my E33G Remote Worker KITAS?",
        answer:
          "Yes - you can apply via Bali Zero's visa service before expiry for an onshore extension.",
      },
      {
        question: "Hidden question not in body?",
        answer: "Hidden answer not in body.",
      },
    ];

    expect(filterVisibleFaqItems(body, faq)).toEqual([faq[0]]);
  });

  it("preserves visible inner text inside paired MDX callout components", () => {
    const body = `<Callout title="FAQ">
### Do I need an NIB?
Yes, every PT PMA must hold an active NIB issued via OSS.
</Callout>`;
    const faq: ArticleFaqItem[] = [
      {
        question: "Do I need an NIB?",
        answer: "Yes, every PT PMA must hold an active NIB issued via OSS.",
      },
    ];
    expect(filterVisibleFaqItems(body, faq)).toEqual(faq);
  });

  it("drops untranslated English frontmatter FAQs on non-English articles", () => {
    const body = "## Вопросы\n\nВиза оформляется онлайн через официальный портал.";
    const faq: ArticleFaqItem[] = [
      {
        question: "What is the difference between E23 and E25B KITAS?",
        answer: "E23 covers salaried employees while E25B covers directors.",
      },
    ];
    expect(filterVisibleFaqItems(body, faq)).toEqual([]);
  });

  it("runs in linear time on hostile 200k-char unclosed-tag input (no ReDoS or quadratic blowup)", () => {
    const hostile =
      "<AskZantara prop=" +
      '"a'.repeat(50_000) +
      "<a ".repeat(25_000) +
      "[x](y".repeat(20_000);
    const start = performance.now();
    const out = normalizeVisibleFaqText(hostile);
    expect(out.length).toBeGreaterThan(0);
    expect(performance.now() - start).toBeLessThan(250);
  });

  it("preserves visible FAQs on curated kitas-extension-renewal-guide while dropping hidden FAQs on global-citizenship-indonesia.id", () => {
    const load = (rel: string) => {
      const raw = readFileSync(
        join(process.cwd(), "src/content/articles", rel),
        "utf8",
      );
      return matter(raw);
    };

    const curated = load("immigration/kitas-extension-renewal-guide.mdx");
    const curatedFaqs = (curated.data.faq ?? []) as ArticleFaqItem[];
    expect(curatedFaqs.length).toBeGreaterThan(0);
    expect(filterVisibleFaqItems(curated.content, curatedFaqs)).toHaveLength(
      curatedFaqs.length,
    );

    const hidden = load("immigration/global-citizenship-indonesia.id.mdx");
    const hiddenFaqs = (hidden.data.faq ?? []) as ArticleFaqItem[];
    expect(hiddenFaqs.length).toBeGreaterThan(0);
    expect(filterVisibleFaqItems(hidden.content, hiddenFaqs)).toEqual([]);
  });
});
