import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Sources of record: PMK 131/2024 (in force 1 January 2025) sets the
// statutory PPN rate at 12%. Ordinary non-luxury goods and services use the
// 11/12 DPP Nilai Lain base, producing an effective 11% charge; PPnBM luxury
// goods use the full price. PMK 81/2024 governs appointed PMSE collectors and
// repealed PMK 60/2022.
const articlesDir =
  process.env.PPN_ARTICLES_DIR ??
  path.join(process.cwd(), "src/content/articles");
const locales = ["", ".id", ".it", ".fr", ".ru"];
const families = [
  "business/consulting-business-guide",
  "business/ecommerce-business-guide",
  "business/ecommerce-indonesia",
  "business/export-import-business-guide",
  "business/kbli-2025-advertising-creative-arts-bali-2026",
  "business/kbli-2025-finance-capital-markets-bali-2026",
  "business/kbli-2025-hospitality-villa-hotel-bali-investment-guide",
  "business/kbli-2025-it-tech-software-cloud-bali-2026",
  "business/kbli-2025-wholesale-ict-machinery-vehicles-bali",
  "business/monthly-bookkeeping-indonesia",
  "business_regulations/indonesia-eyes-wider-budget-deficit-as-oil-shock-meets-geopolitical-fire",
  "property/selling-property-indonesia",
  "tax/e-faktur-vat-invoice-guide",
  "tax/ppn-12-percent-increase-2026",
  "tax/quarterly-tax-reporting-indonesia",
  "tax/rental-income-tax-indonesia",
  "tax/tax-compliance-checklist-pt-pma",
  "tax-legal/indonesia-2025-tax-rules-for-investors-what-actually-changed",
  "tax-legal/indonesia-formalizes-marketplace-tax-collection-via-pmk-372025",
  "tax-legal/indonesias-financial-center-bill-proposes-vat-and-luxury-tax-breaks",
  "tax-legal/indonesias-vat-relief-scheme-what-the-12-increase-actually-costs-you",
];

const taxName =
  /(?<![\p{L}\p{N}_])(?:VAT|PPN|TVA|IVA|НДС)(?![\p{L}\p{N}_])/iu;
const eleven = /(?<![\d.,])11\s*(?:%|percent(?:o)?|persen)/iu;
const twelve = /(?<![\d.,])12\s*(?:%|percent(?:o)?|persen|per cento)/iu;
const elevenTwelfths = /11\s*\/\s*12/u;
const correctContext =
  /11\s*\/\s*12|effective(?:ly)?\s+11|11\s*%\s+effective|effettiv\p{L}*\s+(?:dell[’']?)?11|efektif\p{L}*\s+11|secara\s+efektif[^\n]{0,80}11|effectif\p{L}*\s+(?:de\s+)?11|фактическ\p{L}*\s+(?:ставк\p{L}*\s+)?11/iu;
const historicalEleven =
  /0[.,]11|specified|contract|kontrak|contrat|contratto|контракт|previous|before|from\s+11|da\s+11|dall[’']11|de\s+11|с\s+11|11\s*%\s*(?:→|->)\s*12|naik\s+dari\s+11|pass\p{L}*\s+de\s+11|увелич\p{L}*\s+с\s+11|credit|cost increase|hausse de co[uû]t|aumento dei costi|увелич\p{L}* расходы/iu;
const wrongDate =
  /(?:1(?:st|°|er)?\s+(?:January|Januari|gennaio|janvier|января)\s+2026|(?:January|Januari|gennaio|janvier)\s+1,?\s*2026|2026[^\n]{0,60}(?:12\s*%[^\n]{0,30}(?:increase|kenaikan|aumento)|(?:increase|kenaikan|aumento)[^\n]{0,30}12\s*%)|(?:2024\s+(?:VAT|PPN|IVA)\s+(?:increase|kenaikan|aumento)[^\n]{0,40}12\s*%|(?:VAT|PPN|IVA)[^\n]{0,80}12\s*%[^\n]{0,40}(?:in|pada|nel)\s+2024))/iu;
// A rate increase dated 2026, with or without "12%" on the same line, and the
// two claims the sources do not carry: a DJP e-Faktur update and a 1%
// difference to absorb on ordinary sales. These can wrap across lines.
const datedIncrease =
  /(?:2026\s+(?:VAT\s+|PPN\s+)?rate\s+increase|kenaikan\s+tarif\s+(?:tahun\s+)?2026|aumento\s+dell[’']aliquota\s+(?:IVA\s+)?del\s+2026|augmentation\s+du\s+taux\s+(?:de\s+TVA\s+)?(?:de|en)\s+2026|повышени\p{L}*\s+ставки\s+(?:НДС\s+)?(?:в|на)\s+2026)/iu;
const unsourcedEfaktur =
  /DJP\s+(?:updated|telah\s+memperbarui)\s+e-Faktur|(?:La\s+)?DJP\s+ha\s+aggiornato\s+e-Faktur|DJP\s+a\s+mis\s+à\s+jour\s+e-Faktur|DJP\s+обновил\p{L}*\s+e-Faktur/iu;
const absorbOnePoint =
  /(?:renegotiate\s+or\s+absorb|bernegosasi\s+ulang\s+atau\s+menanggung|rinegoziare\s+o\s+assorbire)\s+(?:the\s+|selisih\s+|la\s+differenza\s+d(?:ell[’']|i\s+))?1\s*%/iu;
const inverted =
  /12\s*%[^\n]{0,100}(?:luxury|mewah|lusso)[^\n]{0,120}11\s*%[^\n]{0,100}(?:most|sebagian besar|maggior parte)[^\n]{0,100}effective(?:ly)?\s+12|11\s*%[^\n]{0,100}(?:standard rate|tarif standar|aliquota standard)[^\n]{0,120}effective(?:ly)?\s+12/iu;
const fullPriceOrdinary =
  /12\s*%\s+(?:of sales|of purchases|penjualan|pembelian|delle vendite|degli acquisti)/iu;
const currentVerb =
  /\b(?:is|are)\b|rais\p{L}*|rose|jump\p{L}*|appl\p{L}*|subject|charg\p{L}*|collect\p{L}*|remit\p{L}*|include\p{L}*|dikenakan|berlaku|memungut|menyetor|soggett\p{L}*|addebit\p{L}*|riscuot\p{L}*|versare|soumis\p{L}*|assujett\p{L}*|factur\p{L}*|примен\p{L}*|облага\p{L}*|взим\p{L}*|перечисл\p{L}*/iu;
const ordinarySubject =
  /sales?|purchases?|services?|goods?|fees?|rent|transactions?|vendit\p{L}*|acquist\p{L}*|serviz\p{L}*|ben[ei]|commission\p{L}*|locazion\p{L}*|penjualan|pembelian|layanan|barang|biaya|sewa|transaksi|ventes?|achats?|services?|biens?|frais|loyer|товар\p{L}*|услуг\p{L}*|комисс\p{L}*|аренд\p{L}*|транзакц\p{L}*/iu;
const luxury = /luxury|PPnBM|mewah|lusso|luxe|роскош/iu;
const heading = /^#{1,6}\s/u;

const wrongLine = (line: string, context = line) => {
  if (/\?|question:|placeholder=/iu.test(line)) return false;
  if (wrongDate.test(line)) return true;
  if (inverted.test(line) || fullPriceOrdinary.test(line)) return true;
  if (
    heading.test(line) &&
    taxName.test(line) &&
    twelve.test(line) &&
    ordinarySubject.test(line) &&
    !elevenTwelfths.test(context) &&
    !luxury.test(context)
  ) {
    return true;
  }
  if (
    taxName.test(line) &&
    eleven.test(line) &&
    !twelve.test(line) &&
    !correctContext.test(context) &&
    !historicalEleven.test(context)
  ) {
    return true;
  }
  return (
    taxName.test(line) &&
    twelve.test(line) &&
    currentVerb.test(line) &&
    ordinarySubject.test(line) &&
    !elevenTwelfths.test(context) &&
    !luxury.test(context)
  );
};

const sameAndNextSentence = (lines: string[], index: number) => {
  if (elevenTwelfths.test(lines[index])) return lines[index];

  const tail = lines.slice(index, index + 8).join(" ");
  const sentenceEnd = /[.!?](?:["'’”\])}]*)?(?=\s|$)/gu;
  let match: RegExpExecArray | null;
  let count = 0;
  let lastSentenceEnd = 0;

  while ((match = sentenceEnd.exec(tail)) !== null) {
    count += 1;
    lastSentenceEnd = sentenceEnd.lastIndex;
    if (count === 2) return tail.slice(0, sentenceEnd.lastIndex);
  }

  return count === 1 ? tail.slice(0, lastSentenceEnd) : lines[index];
};

const wrapped = (raw: string) => {
  const hits: string[] = [];
  for (const re of [datedIncrease, unsourcedEfaktur, absorbOnePoint]) {
    const match = re.exec(raw);
    if (match) {
      const line = raw.slice(0, match.index).split("\n").length;
      hits.push(`${line}: ${match[0].replace(/\s+/g, " ")}`);
    }
  }
  return hits;
};

const wrongClaims = (raw: string) => {
  const lines = raw.split("\n");
  const perLine = lines.flatMap((line, index) => {
    const context = sameAndNextSentence(lines, index);
    return wrongLine(line, context) ? [`${index + 1}: ${line}`] : [];
  });
  return [...perLine, ...wrapped(raw)];
};

const targets = families.flatMap((family) =>
  locales
    .map((locale) => `${family}${locale}.mdx`)
    .filter((file) => fs.existsSync(path.join(articlesDir, file))),
);

describe("PPN is 12% by law on an 11/12 base for ordinary sales", () => {
  it.each([
    "Consulting services are subject to 11% VAT (PPN).",
    "PPN collected from customers (12% of sales)",
    "Indonesia's PPN rate jumped to 12% on 1 January 2026.",
    "Current PPN rate: 12% for luxury goods; 11% standard for most services with effectively 12% applied.",
    "Foreign digital platforms collect 11% VAT on Indonesian sales.",
    "From 1 January 2025, 12% VAT applies to fintech service fees.",
    "VAT is 12% by law for ordinary services.",
    "Услуги облагаются 11% НДС.",
    "title: Indonesia PPN Rate 2026: The 12% Increase Explained",
  ])("rejects the wrong claim: %s", (sample) =>
    expect(wrongLine(sample)).toBe(true),
  );

  it.each([
    "VAT is 12% by law since 1 January 2025; ordinary services use an 11/12 base, so the effective rate is 11%.",
    "VAT is 12% by law. Ordinary services use an 11/12 tax base.",
    "Luxury goods subject to PPnBM pay the full 12% on the sale price.",
    "The previous VAT rate was 11% before 1 January 2025.",
    "A contract specified an 11% VAT rate and may need a tax-escalation clause.",
    "Registered crypto trades previously carried a special 0.11% PPN charge.",
  ])("spares: %s", (sample) => expect(wrongLine(sample)).toBe(false));

  it.each([
    "These exemptions are unchanged by the 2026\nrate increase.",
    "Pengecualian ini tidak berubah oleh kenaikan tarif tahun 2026.",
    "Queste esenzioni rimangono invariate nonostante l'aumento dell'aliquota del 2026.",
    "Check your version. DJP updated e-Faktur to support the 12% rate ahead of\nthe January 2025 effective date.",
    "DJP telah memperbarui e-Faktur untuk mendukung tarif 12%.",
    "La DJP ha aggiornato e-Faktur per supportare l'aliquota del 12%.",
    "You may need to renegotiate or absorb the 1% difference.",
    "Anda mungkin perlu bernegosasi ulang atau menanggung selisih 1% tersebut.",
    "potresti dover rinegoziare o assorbire la differenza dell'1%.",
    "Indonesia's standard 12 percent VAT applies broadly to services.",
  ])("rejects the dated or unsourced claim: %s", (sample) =>
    expect(wrongClaims(sample).length).toBeGreaterThan(0),
  );

  it.each([
    "These exemptions are unchanged by the rate increase.",
    "If yours does not, get legal advice before unilaterally adjusting invoice amounts.",
    "Verify that your e-Faktur system reflects the current rate.",
    "Indonesia's standard 12 percent VAT (an effective 11 percent on the 11/12 tax base) applies broadly to services.",
  ])("spares the sourced sentence: %s", (sample) =>
    expect(wrongClaims(sample)).toEqual([]),
  );

  it.each(targets)("%s contains no stale or inverted PPN claim", (file) => {
    const raw = fs.readFileSync(path.join(articlesDir, file), "utf8");
    expect(wrongClaims(raw)).toEqual([]);
  });
});
