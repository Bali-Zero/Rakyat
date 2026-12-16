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
  // Four more tax guides with no service link (14 Dec 2026): PER-6/2026
  // GloBE reporting, PP 20/2026 MSME final tax, SPP-TDLN digital VAT and
  // e-marketplace sellers. Same rule: a topic word the card itself does not
  // contain. No test names these files. The fifth of the batch, the GloBE
  // registrations guide, opens with a self-closing InfoCard and is guarded in
  // articles-tax-legal-services-tax-cta.self-closing.guard.test.ts.
  [
    "tax-legal/indonesia-issues-per-62026-global-minimum-tax-reporting-rules-formalized.mdx",
    "GIR",
  ],
  [
    "tax-legal/pp-20-2026-indonesia-0-5-percent-msme-final-tax.mdx",
    "PT Perorangan",
  ],
  ["tax-legal/indonesia-spp-tdln-vat-foreign-digital-payments.mdx", "SPP-TDLN"],
  [
    "tax-legal/indonesia-tightens-tax-net-around-e-marketplace-sellers.mdx",
    "e-Faktur",
  ],
  // Five PT PMA treaty, tax-mail, GloBE and AIK guides (8 Dec 2026). Their
  // topic word is one the card itself does not contain. No twin is pinned by
  // a test.
  [
    "tax-legal/cross-border-tax-treaty-documentation-bali-pma-2026.mdx",
    "beneficial ownership",
  ],
  [
    "tax-legal/empty-office-tax-dispute-pma-company-mail-controls.mdx",
    "correspondence",
  ],
  ["tax-legal/gir-tax-data-exchange-2027-bali-pt-pma.mdx", "GloBE"],
  [
    "tax-legal/global-minimum-tax-arrives-in-indonesia-what-investors-need-to-know.mdx",
    "Pillar Two",
  ],
  [
    "tax-legal/coretax-aik-portal-financial-information-expat-checks-2026.mdx",
    "CRS",
  ],
  // Four more tax-legal guides with no service link (9 Dec 2026), same rule: a
  // topic word the card itself does not contain. No twin is pinned by a test.
  // The fifth, the 0.5% FAQ, opens with a self-closing InfoCard and is guarded
  // in articles-tax-legal-services-tax-cta.self-closing.guard.test.ts.
  [
    "tax-legal/indonesia-2027-tax-strategy-wider-base-business-checks.mdx",
    "reconcile",
  ],
  [
    "tax-legal/indonesia-activates-global-15-minimum-tax-can-djp-deliver.mdx",
    "GloBE",
  ],
  [
    "tax-legal/djp-whatsapp-tax-reminders-verify-before-paying-2026.mdx",
    "WhatsApp",
  ],
  [
    "tax-legal/imf-pushes-for-higher-income-taxes-as-indonesia-holds-the-line.mdx",
    "IMF",
  ],
  // Four tax-legal news guides with no service link (10 Dec 2026), same rule:
  // a topic word the card itself does not contain. Their .id/.it twins carry a
  // source_sha256 that no test pins, so only the English files change. The
  // fifth, the Bali tourist levy, opens with a self-closing InfoCard and is
  // guarded in articles-tax-legal-services-tax-cta.self-closing.guard.test.ts.
  [
    "tax-legal/indonesia-marketplace-tax-goes-live-november-1-four-platforms-to-withhold-pph-22.mdx",
    "Tokopedia",
  ],
  [
    "tax-legal/indonesia-tax-authority-settles-cv-debate-22-corporate-rate-is-final.mdx",
    "Wajib Pajak Badan",
  ],
  [
    "tax-legal/indonesias-15-global-minimum-tax-the-end-of-the-tax-holiday-era.mdx",
    "QDMTT",
  ],
  [
    "tax-legal/indonesias-tax-holiday-trap-gmt-threatens-to-hollow-out-pph-incentives.mdx",
    "pioneer",
  ],
  // Five more tax-topic news guides with no service link (11 Dec 2026), same
  // rule. Two longer tax-legal articles about visas were skipped: they belong
  // to the visa page, not this one. No self-closing InfoCard in any of the five.
  ["tax-legal/indonesia-tax-objection-rules-pmk-71-2026.mdx", "PMK 71/2026"],
  [
    "tax-legal/tokopedia-shopee-lazada-blibli-to-withhold-seller-tax-from-november.mdx",
    "Shopee",
  ],
  ["tax-legal/pajak-hiburan-tax-shock.mdx", "Pajak Hiburan"],
  [
    "tax-legal/indonesia-tax-objections-cross-border-data-expat-pt-pma.mdx",
    "PMK 118/2024",
  ],
  [
    "tax-legal/indonesias-vat-reverse-charge-the-hidden-tax-on-cross-border-payments.mdx",
    "reverse-charge",
  ],
  // Five longer tax guides with no service link (14 Dec 2026): residency and
  // records, the 2027 e-commerce withholding, the end of the UMKM flat rate,
  // marketplace collection for PT PMAs and tax-holiday dates. Same rule: a
  // topic word the card itself does not contain. No test names these files.
  [
    "tax-legal/indonesia-tax-expats-investors-residency-rates-records.mdx",
    "PMK 70/2022",
  ],
  [
    "tax-legal/indonesia-locks-in-05-e-commerce-tax-for-2027-online-sellers-on-notice.mdx",
    "SPB",
  ],
  [
    "tax-legal/indonesias-tax-directorate-reveals-5-rules-that-end-the-05-umkm-flat-tax-era.mdx",
    "influencers",
  ],
  [
    "tax-legal/indonesia-marketplace-tax-pt-pma-october-2026-checks.mdx",
    "PMK 37/2025",
  ],
  [
    "tax-legal/indonesia-tax-holiday-application-production-date-review.mdx",
    "CITA",
  ],
  // Five more tax-legal guides with no service link (15 Dec 2026): bank data
  // reporting, the penalty waiver, anti-treaty-shopping, digital VAT
  // collection and the PMK 71 dispute file. Same rule: a topic word the card
  // itself does not contain. No test names these files, and none opens with a
  // self-closing InfoCard.
  [
    "tax-legal/indonesias-2027-tax-reporting-overhaul-richer-data-wider-net-for-expat-accounts.mdx",
    "e-wallet",
  ],
  [
    "tax-legal/indonesia-opens-tax-penalty-waiver-window-up-to-100-relief-on-offer.mdx",
    "SKP",
  ],
  [
    "tax-legal/indonesias-new-anti-treaty-shopping-rules-tighten-the-grip-on-tax-benefits.mdx",
    "PPT",
  ],
  [
    "tax-legal/indonesia-spp-tdln-digital-vat-scope-collectors-payment-flow.mdx",
    "SPP-TDLN",
  ],
  ["tax-legal/pmk-71-tax-dispute-document-checklist-pt-pma.mdx", "Coretax"],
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
