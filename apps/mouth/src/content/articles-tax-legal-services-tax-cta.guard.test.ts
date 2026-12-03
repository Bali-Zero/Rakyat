import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * Ahrefs gap (2 Dec 2026): no English article under articles/tax-legal/
 * linked to a service page. Five tax guides there now carry one InfoCard that
 * links to /services/tax, with no price and no figure in the card. Same
 * pattern as articles-services-tax-cta, kept in its own file so that guard
 * stays untouched.
 *
 * Declared limits: reads the MDX as text, English files only. Translations
 * follow through the automatic translation flow. No twin of these five is
 * pinned by source_sha256.
 */
const ARTICLES: [file: string, topic: string][] = [
  [
    "tax-legal/indonesia-2026-tax-rules-what-every-expat-and-investor-must-know-now.mdx",
    "PPh Badan",
  ],
  ["tax-legal/bali-expat-tax-residency-per-23-djp-november-2026.mdx", "PER-23"],
  [
    "tax-legal/coretax-replace-tax-return-amendments-october-2026.mdx",
    "Coretax",
  ],
  [
    "tax-legal/djp-withholding-slip-email-expat-tax-return-record-checks.mdx",
    "withholding",
  ],
  [
    "tax-legal/digital-vat-platforms-bali-business-invoice-compliance-checks.mdx",
    "PMSE",
  ],
  // Five more tax-legal guides (3 Dec 2026). No twin of these is pinned by
  // source_sha256 either.
  [
    "tax-legal/bali-long-term-rentals-the-tax-traps-landlords-and-tenants-ignore.mdx",
    "landlord",
  ],
  ["tax-legal/bali-pt-pma-tax-consultant-licence-scope-2026.mdx", "consultant"],
  [
    "tax-legal/coretax-phantom-underpayment-tax-return-reconciliation.mdx",
    "Coretax",
  ],
  [
    "tax-legal/bali-creators-platform-withholding-annual-tax-records.mdx",
    "creator",
  ],
  [
    "tax-legal/djp-five-year-end-tax-priorities-bali-businesses-2026.mdx",
    "DJP",
  ],
];
const CARD = /<InfoCard\b[^>]*>[\s\S]*?<\/InfoCard>/g;
const LINK = "](/services/tax)";

const cardsWithLink = (src: string) =>
  [...src.matchAll(CARD)].map((m) => m[0]).filter((c) => c.includes(LINK));

describe.each(ARTICLES)("%s links to /services/tax", (file, topic) => {
  const src = readFileSync(join(__dirname, "articles", file), "utf8");

  it(`positive control: the article is read and talks about ${topic}`, () => {
    expect(src).toContain(topic);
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
