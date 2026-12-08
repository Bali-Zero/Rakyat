import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * Ahrefs gap (2 Dec 2026): no English article under
 * articles/business_regulations/ linked to a service page. Five company,
 * NIB/OSS and KBLI guides there now carry one InfoCard that links to
 * /services/company, with no price and no figure in the card. Same pattern as
 * articles-services-company-cta, kept in its own file so that guard stays
 * untouched.
 *
 * Declared limits: reads the MDX as text, English files only. Translations
 * follow through the automatic translation flow. No twin of these five is
 * pinned by source_sha256.
 */
const ARTICLES: [file: string, topic: string][] = [
  // Three nominee, pondok wisata and Sumba PMA guides (8 Dec 2026). Their
  // topic word is one the card itself does not contain. No twin is pinned by a
  // test. Editorial content only, not the KBLI data model.
  [
    "business_regulations/pt-pma-vs-nominee-the-math-of-the-bet.mdx",
    "Hak Sewa",
  ],
  ["business_regulations/pondok-wisata-vs-villa.mdx", "pondok wisata"],
  [
    "business_regulations/how-to-open-a-pma-company-in-sumba-indoned-consultancy.mdx",
    "Penanaman Modal Asing",
  ],
  [
    "business_regulations/2026-guide-to-company-registration-in-indonesia-for-foreign.mdx",
    "OSS",
  ],
  [
    "business_regulations/how-to-set-up-a-company-in-indonesia-2026-complete-guide.mdx",
    "foreign",
  ],
  [
    "business_regulations/indonesias-nib-the-one-business-id-every-investor-must-have.mdx",
    "NIB",
  ],
  ["business_regulations/how-to-read-a-kbli-like-a-pro.mdx", "uraian"],
  [
    "business_regulations/indonesias-2026-oss-portal-makes-nib-registration-fully-digital.mdx",
    "OSS",
  ],
  // Five PT PMA guides (Ahrefs gap, 4 Dec 2026). Their topic word is one the
  // card itself does not contain. No twin is pinned by a test.
  [
    "business_regulations/pt-pma-in-bali-what-foreign-investors-must-know-in-2026.mdx",
    "nominee",
  ],
  [
    "business_regulations/pt-pma-compliance-in-indonesia-what-foreign-investors-must-track.mdx",
    "LKPM",
  ],
  [
    "business_regulations/pt-pma-in-bali-the-legal-vehicle-hospitality-investors-must-understand.mdx",
    "hospitality",
  ],
  [
    "business_regulations/bali-market-entry-2026-the-regulatory-maze-foreign-investors-must-navigate.mdx",
    "zoning",
  ],
  [
    "business_regulations/virtual-offices-for-pt-pma-what-indonesias-address-rules-actually-require.mdx",
    "virtual office",
  ],
  // Five LKPM, KBLI 2025, GR 28/2025 and investment-list guides (8 Dec 2026).
  // Their topic word is one the card itself does not contain. No twin is
  // pinned by a test. Editorial content only, not the KBLI data model.
  [
    "business_regulations/indonesia-extends-lkpm-quarterly-deadline-to-day-15-under-new-bkpm-rules.mdx",
    "BKPM",
  ],
  [
    "business_regulations/lkpm-q3-2026-foreign-investors-have-until-october-15-to-file.mdx",
    "LKPM",
  ],
  [
    "business_regulations/indonesias-kbli-2025-overhaul-what-the-june-2026-deadline-means-for-foreign-businesses.mdx",
    "KBLI",
  ],
  [
    "business_regulations/gr-282025-rewrites-indonesias-business-licensing-what-foreign-investors-must-know.mdx",
    "risk-based",
  ],
  [
    "business_regulations/positive-investment-list-in-indonesia-pt-pma-guide-bali-visa.mdx",
    "Positive Investment List",
  ],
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
    expect(card).not.toMatch(/\d|IDR|USD|Rp/);
  });
});
