import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * DK-16: two ranking articles about PT PMA did not link to the service page
 * that sells it. Each English article now carries one InfoCard that links to
 * /services/company, with no price and no figure in the card.
 *
 * Declared limits: reads the MDX as text, English files only. Translations
 * follow through the automatic translation flow. Exception:
 * business/capital-requirements-guide has twins pinned to the English body by
 * source_sha256 (tax-accounting-prices.truth.test.ts), so its card was added
 * to the twins in the same change and their hashes were updated.
 */
const ARTICLES: [file: string, topic: string][] = [
  ["immigration/e25b-director-kitas-guide.mdx", "PT PMA"],
  ["property/property-via-pt-pma-indonesia.mdx", "PT PMA"],
  ["business/company-domicile-guide.mdx", "PT PMA"],
  ["business/foreign-company-incorporation-steps.mdx", "PT PMA"],
  [
    "business/indonesia-tightens-pma-rules-what-foreign-investors-must-know.mdx",
    "PT PMA",
  ],
  ["business/bali-property-foreigners-lease-hak-pakai-pt-pma.mdx", "PT PMA"],
  [
    "business/indonesia-virtual-office-rule-plans-bali-pt-pma-checks.mdx",
    "PT PMA",
  ],
  // Five evergreen business setup and KBLI guides (Ahrefs gap, 2 Dec 2026).
  // Their topic word is one the card itself does not contain.
  [
    "business/bali-business-setup-in-2026-what-every-foreign-entrepreneur-must-know.mdx",
    "investment",
  ],
  ["business/capital-requirements-guide.mdx", "Modal Disetor"],
  ["business/beginners-guide-kbli-2025.mdx", "ISIC"],
  ["business/bali-oss-restrictions-pma-kbli-before-lease.mdx", "lease"],
  [
    "business/indonesias-kbli-2026-what-foreign-investors-must-know-now.mdx",
    "DPI",
  ],
  // Five licensing and business-entity guides (3 Dec 2026). Their topic word is
  // one the card itself does not contain. No twin is pinned by a test.
  ["business/audit-requirements-indonesia.mdx", "auditor"],
  [
    "business/bali-business-climate-2026-what-foreigners-actually-face.mdx",
    "OSS",
  ],
  ["business/bali-fashion-craft-business-nib-kbli-siinas-check.mdx", "SIINas"],
  ["business/agricultural-oss-licensing-kbli-nib-kkpr-checks-2026.mdx", "KKPR"],
  [
    "business/bali-construction-company-sbu-certification-scope-checks.mdx",
    "SBU",
  ],
  // Five PT PMA setup, reporting and OSS guides (Ahrefs gap, 4 Dec 2026). Their
  // topic word is one the card itself does not contain. No twin is pinned by a
  // test.
  ["business/pt-pma-2026-foreign-company-setup-rules.mdx", "paid-up"],
  ["business/pt-pma-annual-reporting-ahu-requirements.mdx", "SABH"],
  ["business/oss-revision-plans-bali-pt-pma-licensing-timelines.mdx", "SLA"],
  [
    "business/pt-pma-capital-investment-2-5-billion-sector-exceptions.mdx",
    "Article 27",
  ],
  [
    "business/oss-deemed-approval-bali-pt-pma-deadline-checks.mdx",
    "fiktif positif",
  ],
  // Five OSS, PMA reporting and KBLI migration guides (7 Dec 2026). Their topic
  // word is one the card itself does not contain. No twin is pinned by a test.
  // The KBLI guide is editorial content, not the KBLI data model.
  ["business/576-rdtr-oss-spatial-plans-bali-investor-checks.mdx", "RDTR"],
  ["business/amdalnet-oss-screening-review-bali-pma.mdx", "UKL-UPL"],
  [
    "business/indonesia-corporate-data-integration-bali-pma-record-check.mdx",
    "AHU",
  ],
  [
    "business/indonesias-july-15-lkpm-deadline-four-days-left-for-foreign-investors.mdx",
    "LKPM",
  ],
  ["business/kbli-2020-to-2025-migration-guide.mdx", "ISIC"],
  // Two shared-building and villa building-permit guides (8 Dec 2026). Their
  // topic word is one the card itself does not contain. No twin is pinned by a
  // test.
  ["business/bali-pma-shared-building-oss-permits-2026.mdx", "virtual office"],
  ["business/badung-villa-pbg-slf-building-rental-document-checks.mdx", "SLF"],
  // Five evergreen business setup and sector KBLI guides (9 Dec 2026). Their
  // topic word is one the card itself does not contain. Their twins carry a
  // source_sha256 that no test pins, so only the English files change. The
  // KBLI guides are editorial content, not the KBLI data model.
  [
    "business/starting-a-business-in-indonesia-complete-guide.mdx",
    "Representative Office",
  ],
  ["business/kbli-2025-healthcare-wellness.mdx", "STR"],
  ["business/kbli-2025-manufacturing-production.mdx", "SNI"],
  ["business/kbli-2025-retail-sector-bali-investment-guide.mdx", "NITKU"],
  [
    "business/kbli-2025-hospitality-villa-hotel-bali-investment-guide.mdx",
    "TDUP",
  ],
  // Three KBLI 2025 strategy guides and the next two longest business guides
  // without a link (10 Dec 2026). Their topic word is one the card itself does
  // not contain. Their twins carry a source_sha256 that no test pins, so only
  // the English files change. The KBLI guides are editorial content, not the
  // KBLI data model.
  ["business/kbli-2025-future-proofing-flexibility.mdx", "umbrella code"],
  ["business/kbli-2025-environmental-permits-amdal.mdx", "UKL-UPL"],
  ["business/kbli-2025-great-transition.mdx", "risk-based"],
  [
    "business/kbli-2025-wholesale-consumer-goods-pharma-cosmetics-bali.mdx",
    "BPOM",
  ],
  ["business/kbli-2025-it-tech-software-cloud-bali-2026.mdx", "E33G"],
  // The five longest KBLI 2025 sector guides still without a link (11 Dec
  // 2026). A topic word the card itself does not contain. No twin is pinned by
  // source_sha256 in a test, so only the English files change. Editorial
  // content only, not the KBLI data model.
  ["business/kbli-2025-green-economy-waste.mdx", "recycling"],
  ["business/kbli-2025-import-export-licenses.mdx", "API-U"],
  [
    "business/kbli-2025-real-estate-property-investment-bali-2026.mdx",
    "SIU-P4",
  ],
  ["business/kbli-2025-location-restrictions-bali.mdx", "zoning"],
  [
    "business/kbli-2025-health-wellness-medical-tourism-bali-2026.mdx",
    "medical tourism",
  ],
  // The next five longest KBLI 2025 sector guides still without a link (14
  // Dec 2026): wholesale, education, professional services, tourism and
  // construction. A topic word the card itself does not contain. No test
  // names these files, so only the English files change. Editorial content
  // only, not the KBLI data model.
  ["business/kbli-2025-wholesale-ict-machinery-vehicles-bali.mdx", "Kominfo"],
  ["business/kbli-2025-education-training.mdx", "SPK"],
  [
    "business/kbli-2025-professional-services-consulting-design-bali-2026.mdx",
    "DPO",
  ],
  ["business/kbli-2025-tourism-travel-services.mdx", "Amed"],
  ["business/kbli-2025-construction-building.mdx", "Dinas PUPR"],
  // Five more KBLI 2025 sector guides without a link (15 Dec 2026): IT and
  // software, retail and e-commerce, consulting, creative industry and
  // agribusiness. A topic word the card itself does not contain. No test
  // names these files, so only the English files change. Editorial content
  // only, not the KBLI data model.
  ["business/kbli-2025-it-services-software.mdx", "Category J"],
  ["business/kbli-2025-retail-ecommerce.mdx", "47920"],
  ["business/kbli-2025-consulting-professional-services.mdx", "70201"],
  ["business/kbli-2025-creative-design-industry.mdx", "Game Development"],
  ["business/kbli-2025-agribusiness-aquaculture-bali-2026.mdx", "Beekeeping"],
];
const CARD = /<InfoCard\b[^>]*>[\s\S]*?<\/InfoCard>/g;
const LINK = "](/services/company)";

const cardsWithLink = (src: string) =>
  [...src.matchAll(CARD)].map((m) => m[0]).filter((c) => c.includes(LINK));

describe.each(ARTICLES)("%s links to /services/company", (file, topic) => {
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
    // "E25B" is the visa's name, the only digits a card may carry.
    expect(card?.replace(/\bE25B\b/g, "")).not.toMatch(/\d|IDR|USD|Rp/);
  });
});
