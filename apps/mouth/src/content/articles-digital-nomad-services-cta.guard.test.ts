import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * Ahrefs gap (2 Dec 2026): no English article under articles/digital-nomad/
 * linked to a service page. The three visa and freelancing guides now carry
 * one InfoCard that links to /services/visa, and the remote work tax guide
 * one that links to /services/tax, with no price and no figure in the card.
 * Same pattern as articles-services-visa-cta and articles-services-tax-cta;
 * kept in its own file so those two guards stay untouched.
 *
 * Declared limits: reads the MDX as text, English files only. Translations
 * follow through the automatic translation flow. coworking-spaces-bali is not
 * a service topic and is left out on purpose.
 */
const ARTICLES: [file: string, link: string, topic: string][] = [
  [
    "digital-nomad/bali-digital-nomad-complete-guide.mdx",
    "/services/visa",
    "E33G",
  ],
  ["digital-nomad/bali-digital-nomad-guide.mdx", "/services/visa", "visa runs"],
  [
    "digital-nomad/freelancing-legally-indonesia.mdx",
    "/services/visa",
    "freelanc",
  ],
  ["digital-nomad/remote-work-tax.mdx", "/services/tax", "183"],
];
const CARD = /<InfoCard\b[^>]*>[\s\S]*?<\/InfoCard>/g;

describe.each(ARTICLES)("%s links to %s", (file, href, topic) => {
  const src = readFileSync(join(__dirname, "articles", file), "utf8");
  const link = `](${href})`;
  const cardsWithLink = [...src.matchAll(CARD)]
    .map((m) => m[0])
    .filter((c) => c.includes(link));

  it(`positive control: the article is read and talks about ${topic}`, () => {
    expect(src).toContain(topic);
  });

  it("has exactly one link, inside one InfoCard", () => {
    expect(src.split(link).length - 1).toBe(1);
    expect(cardsWithLink).toHaveLength(1);
  });

  it("links to no other service page", () => {
    const others = src.match(/\]\(\/services\/[a-z-]+\)/g) ?? [];
    expect(others).toEqual([link]);
  });

  it("the card carries no price or figure", () => {
    const [card] = cardsWithLink;
    expect(card).toBeDefined();
    expect(card).not.toMatch(/\d|IDR|USD|Rp/);
  });
});
