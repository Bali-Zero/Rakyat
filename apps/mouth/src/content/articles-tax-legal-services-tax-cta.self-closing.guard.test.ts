import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * Same rule as articles-tax-legal-services-tax-cta.guard.test.ts, for a
 * tax-legal guide whose TL;DR is a self-closing `<InfoCard ... />` summary with
 * figures in it. That file's card pattern would start at the summary and run
 * to the next closing tag, so here a card is an InfoCard that is opened and
 * closed, never a self-closing one.
 *
 * Declared limits: reads the MDX as text, English files only. No twin is
 * pinned by a test.
 */
const ARTICLES: [file: string, topic: string][] = [
  [
    "tax-legal/indonesia-0-5-percent-tax-december-31-djp-faq.mdx",
    "PT Perorangan",
  ],
  // Bali tourist levy guide (10 Dec 2026): same self-closing Quick Summary.
  // Its .id/.it twins carry a source_sha256 that no test pins.
  [
    "tax-legal/balis-rp150000-tourist-levy-conservation-fee-or-revenue-play.mdx",
    "levy",
  ],
  // GloBE registrations guide (14 Dec 2026): same self-closing Quick Summary.
  // No test names this file.
  ["tax-legal/indonesia-globe-tax-1460-registered-entities.mdx", "DDTCNews"],
];
const CARD = /<InfoCard\b(?:[^>/]|\/(?!>))*>[\s\S]*?<\/InfoCard>/g;
const LINK = "](/services/tax)";

const cardsWithLink = (src: string) =>
  [...src.matchAll(CARD)].map((m) => m[0]).filter((c) => c.includes(LINK));

describe.each(ARTICLES)("%s links to /services/tax", (file, topic) => {
  const src = readFileSync(join(__dirname, "articles", file), "utf8");

  it(`positive control: the article is read and talks about ${topic}`, () => {
    expect(src).toContain(topic);
  });

  it("the self-closing summary is not read as a card", () => {
    expect(src).toMatch(/<InfoCard\b[^>]*\/>/);
    for (const card of src.matchAll(CARD)) {
      expect(card[0]).not.toContain('title="Quick Summary"');
    }
  });

  it("has exactly one link, inside one InfoCard", () => {
    expect(src.split(LINK).length - 1).toBe(1);
    expect(cardsWithLink(src)).toHaveLength(1);
  });

  it("the card carries no price or figure", () => {
    const [card] = cardsWithLink(src);
    expect(card).toBeDefined();
    expect(card).not.toMatch(/\d|IDR|USD|Rp/);
  });
});
