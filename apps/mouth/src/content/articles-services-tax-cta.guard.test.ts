import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * DK-16: ranking tax articles did not link to the service page that sells the
 * work. Each English article here carries one InfoCard that links to
 * /services/tax, with no price and no figure in the card. Same pattern as
 * articles-services-visa-cta and articles-services-company-cta.
 *
 * Declared limits: reads the MDX as text, English files only. Translations
 * follow through the automatic translation flow. Exception: tax/vat-ppn-guide
 * has .id/.it twins pinned to the English body by source_sha256
 * (tax-accounting-prices.truth.test.ts), so its card was added to the twins in
 * the same change and their hashes were updated. Same for
 * tax/corporate-income-tax, pinned by the same test.
 */
const ARTICLES: [file: string, topic: string][] = [
  ["tax/double-tax-agreement-claiming-benefits.mdx", "SKD"],
  ["property/rental-income-tax.mdx", "PPh Final"],
  ["tax/vat-ppn-guide.mdx", "Faktur Pajak"],
  ["tax/npwp-foreigners-guide.mdx", "EFIN"],
  ["tax/indonesia-tax-guide-for-foreigners.mdx", "treaty"],
  ["tax/tax-compliance-checklist-pt-pma.mdx", "e-Faktur"],
  ["tax/pph-21-expat-guide.mdx", "PTKP"],
  ["tax/annual-tax-return-guide.mdx", "SPT"],
  // Five PP 20/2026, foreign-income and CoreTax guides (8 Dec 2026). Their
  // topic word is one the card itself does not contain.
  // pp-20-2026-perubahan-investor-asing-indonesia is written in Indonesian, so
  // its card is too. coretax-vs-djp-online-what-changed has .id/.it twins
  // pinned by source_sha256 (tax-accounting-prices.truth.test.ts), so its card
  // was added to the twins in the same change and their hashes were updated.
  ["tax/pp-20-2026-who-keeps-the-05-tax-and-who-loses-it.mdx", "freelancer"],
  ["tax/pp-20-2026-perubahan-investor-asing-indonesia.mdx", "Daftar Nominatif"],
  ["tax/indonesia-umkm-tax-reforms-pp-20-2026.mdx", "nominee"],
  ["tax/indonesia-zero-tax-foreign-income-2026.mdx", "territorial"],
  ["tax/coretax-vs-djp-online-what-changed.mdx", "DJP Online"],
  // Five core tax guides (3 Dec 2026). Their topic word is one the card itself
  // does not contain.
  ["tax/pph-23-withholding-tax-guide.mdx", "Bukti Potong"],
  ["tax/tax-residency-indonesia.mdx", "tax resident"],
  ["tax/corporate-income-tax.mdx", "PPh Badan"],
  ["tax/tax-planning-expats.mdx", "residency"],
  ["tax/rental-income-tax-indonesia.mdx", "PPh Final"],
  // Five CoreTax, freelancer and gains guides (7 Dec 2026). Their topic word is
  // one the card itself does not contain. No twin is pinned by a test.
  ["tax/coretax-efiling-spt-guide.mdx", "Buat Konsep SPT"],
  ["tax/coretax-npwp-problems-2026.mdx", "KPP Pratama"],
  ["tax/freelancer-tax-guide.mdx", "PPh 23"],
  ["tax/capital-gains-tax-indonesia.mdx", "PPh Final"],
  ["tax/crypto-tax-indonesia-2026.mdx", "DeFi"],
  // Five PPh, treaty and NPWP guides (8 Dec 2026). Their topic word is one the
  // card itself does not contain. pph-25, pph-29 and coretax-npwp16 have .id/.it
  // twins pinned by source_sha256 (tax-accounting-prices.truth.test.ts), so
  // their card was added to the twins in the same change and their hashes were
  // updated.
  ["tax/pph-25-monthly-installments-guide.mdx", "Article 31E"],
  ["tax/pph-26-foreign-withholding-tax.mdx", "e-Bupot"],
  ["tax/pph-29-annual-settlement-guide.mdx", "restitusi"],
  ["tax/double-taxation-treaties.mdx", "Form DGT"],
  ["tax/coretax-npwp16-vs-npwp15-foreigners.mdx", "NIK"],
  // Five deduction, reporting, audit, withholding and allowance guides (10 Dec
  // 2026). Their topic word is one the card itself does not contain. No twin
  // is pinned by a test, so only the English files change.
  ["tax/tax-deductions-expats-indonesia.mdx", "PTKP"],
  ["tax/quarterly-tax-reporting-indonesia.mdx", "SPT Masa"],
  ["tax/tax-audit-indonesia.mdx", "SPHP"],
  ["tax/withholding-tax-guide.mdx", "PPh 26"],
  ["tax/tax-allowance-30-investment-deduction-guide.mdx", "BKPM"],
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
