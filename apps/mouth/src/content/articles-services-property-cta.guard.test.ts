import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * Internal links: no property article linked to the service page that sells
 * the work (0 of 32 English articles). Each English guide here carries one
 * InfoCard that links to /services/property, with no price and no figure in
 * the card. Same pattern as articles-services-tax-cta.
 *
 * Declared limits: reads the MDX as text, English files only. Translations
 * follow through the automatic translation flow.
 */
const ARTICLES: [file: string, topic: string][] = [
  ["property/property-due-diligence-bali.mdx", "Subak"],
  ["property/buying-property-bali-foreigners-guide.mdx", "Hak Sewa"],
  ["property/leasehold-vs-freehold.mdx", "Hak Milik"],
  ["property/land-certificates-indonesia-guide.mdx", "BPN"],
  ["property/villa-purchase-bali.mdx", "PPAT"],
  // Five evergreen ownership and title guides (3 Dec 2026). Their topic word is
  // one the card itself does not contain. No twin is pinned by a test.
  ["property/land-ownership-indonesia.mdx", "Hak Pakai"],
  ["property/buying-apartment-indonesia.mdx", "SHMSRS"],
  ["property/property-notary-ppat-indonesia.mdx", "AJB"],
  ["property/strata-title-explained.mdx", "PPJB"],
  ["property/property-investment-guide.mdx", "Leasehold"],
  // Five villa, lease and property-tax guides (7 Dec 2026). Their topic word is
  // one the card itself does not contain. No twin is pinned by a test.
  ["property/property-tax-guide.mdx", "BPHTB"],
  ["property/bali-villa-listings-changing-investment-cycle.mdx", "BVRMA"],
  ["business/bali-villa-lease-without-pt-pma-legal-checks.mdx", "KBLI"],
  [
    "business/bali-villa-leasehold-12-document-checks-foreign-buyers.mdx",
    "Hak Milik",
  ],
  ["business/bali-developer-contractor-villa-buyer-checks.mdx", "contractor"],
  // Five ownership-rule, dispute, financing, sale and rental guides (8 Dec
  // 2026). Their topic word is one the card itself does not contain. No twin
  // is pinned by a test.
  ["property/land-ownership-rules.mdx", "Hak Guna Bangunan"],
  ["property/property-disputes-indonesia.mdx", "mediation"],
  ["property/property-financing-foreigners-indonesia.mdx", "mortgage"],
  ["property/selling-property-indonesia.mdx", "capital gains"],
  ["property/rental-property-investment.mdx", "occupancy"],
  // Five villa permit, listing and land-conversion guides filed under business/
  // (9 Dec 2026). Their topic word is one the card itself does not contain. No
  // twin is pinned by a test.
  ["business/bali-villa-licensing-kbli-2025.mdx", "KBLI"],
  ["business/bali-villa-ota-listings-permit-checks-koster.mdx", "OTA"],
  [
    "business/bali-villa-permit-hearing-owner-checks-december-2026.mdx",
    "hearing",
  ],
  [
    "business/bali-villa-investment-why-location-is-only-the-starting-point.mdx",
    "zoning",
  ],
  [
    "business/bali-criminalizes-rice-paddy-to-villa-conversions-under-new-perda.mdx",
    "Perda",
  ],
  // Five construction, management, title, market and PT PMA guides (10 Dec
  // 2026). Their topic word is one the card itself does not contain. No twin is
  // pinned by a test. property-via-pt-pma-indonesia also carries the company
  // card (articles-services-company-cta); the two cards link to different pages.
  ["property/construction-costs-bali-2026.mdx", "PBG"],
  ["property/property-management-bali.mdx", "caretaker"],
  ["property/title-insurance-indonesia.mdx", "escrow"],
  ["property/bali-property-market-trends-2026.mdx", "Pondok Wisata"],
  ["property/property-via-pt-pma-indonesia.mdx", "HGB"],
];
const CARD = /<InfoCard\b[^>]*>[\s\S]*?<\/InfoCard>/g;
const LINK = "](/services/property)";

const cardsWithLink = (src: string) =>
  [...src.matchAll(CARD)].map((m) => m[0]).filter((c) => c.includes(LINK));

describe.each(ARTICLES)("%s links to /services/property", (file, topic) => {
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
