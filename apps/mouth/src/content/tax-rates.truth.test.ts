import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const articlesDir =
  process.env.ARTICLES_TEST_DIR ??
  path.join(process.cwd(), "src/content/articles");
const locales = ["", ".id", ".it"];

const latePaymentSlugs = [
  "annual-tax-return-guide",
  "indonesia-tax-guide-for-foreigners",
  "pph-23-withholding-tax-guide",
  "pph-26-foreign-withholding-tax",
  "pph-final-umkm-profesi-khusus",
  "quarterly-tax-reporting-indonesia",
  "tax-audit-indonesia",
  "tax-compliance-checklist-pt-pma",
  "tax-for-freelancers-indonesia-2026",
  "withholding-tax-guide",
];
const residentDividendSlugs = [
  "capital-gains-tax-indonesia",
  "coretax-efiling-spt-guide",
  "pph-23-withholding-tax-guide",
  "quarterly-tax-reporting-indonesia",
  "tax-compliance-checklist-pt-pma",
  "tax-planning-expats",
  "withholding-tax-guide",
];
const singaporeRoyaltySlugs = [
  "double-tax-agreement-claiming-benefits",
  "double-taxation-treaties",
  "indonesia-tax-guide-for-foreigners",
  "pph-26-foreign-withholding-tax",
  "tax-treaties-explained",
  "withholding-tax-guide",
];
const constructionSlugs = [
  "pph-23-withholding-tax-guide",
  "quarterly-tax-reporting-indonesia",
  "tax-compliance-checklist-pt-pma",
  "withholding-tax-guide",
];

const filesFor = (slugs: string[]) =>
  slugs.flatMap((slug) =>
    locales.map((locale) =>
      path.join(articlesDir, "tax", `${slug}${locale}.mdx`),
    ),
  );
const read = (file: string) => fs.readFileSync(file, "utf8");
const numberedMatches = (raw: string, predicate: (line: string) => boolean) =>
  raw
    .split("\n")
    .flatMap((line, index) =>
      predicate(line) ? [`${index + 1}: ${line}`] : [],
    );

const fixedLateInterest = (line: string) =>
  /(?<![\d.,])2\s?%\s?(?:per month|monthly|per bulan|al mese|mensile|a month|par mois|в месяц)|\b2\s?%\/(?:month|bln|bulan|mese)|(?:interest|interesse|interessi|bunga|intérêts)[^\n|]{0,25}(?<![\d.,])2\s?%(?! (?:or|atau|o|ou) )|(?<![\d.,])2\s?% (?:interest|di interess|bunga)/i.test(
    line,
  );

const staleResidentDividend = (line: string) => {
  if (/^\s*(?:- )?(?:Applies to|Berlaku untuk|Si applica a):/i.test(line)) {
    return false;
  }
  return [
    /dividen[^\n|]{0,80}(?:15 ?%|(?<!not )subject to PPh 23|(?<!tidak )dikenai PPh 23|(?<!non sono )soggetti a PPh 23)/i,
    /15 ?% (?:for |untuk |per |su )?dividen/i,
    /^\|\s*\**(?:Dividends?|Dividen|Dividendi)\b[^|\n]*\|(?:[^|\n]*\|)?\s*(?:15%|10% \(PPh 23\)|10% PPh 23)/i,
    /^(?!.*PPh 26).*(?:services|jasa|servizi)[^\n]{0,3}, dividen\w*, (?:interest|bunga|interessi)/i,
    /(?:Choose income category|Pilih kategori penghasilan|Scegliete la categoria di reddito)[^\n]*dividen/i,
    /dividendes?[^\n|]{0,80}15 ?%/i,
    /дивиденд[^\n|]{0,80}15 ?%/iu,
    /shareholder[^.\n]{0,80}himself/i,
  ].some((pattern) => pattern.test(line));
};

const staleRoyaltyLine = (line: string) =>
  [
    /\|\s*Singapor[ae]?\s*\|\s*15%\s*\|\s*(?:Reduced from|Dikurangi dari|Ridotta dal|Réduit de) 20%/,
    /15% \(10% (?:for|untuk|per) (?:equipment|peralatan|attrezzature)\)/,
    /\|\s*Singapore\s*\|\s*15%\s*\|\s*10\/15%\s*\|\s*10%\s*\|\s*15%/,
    /\|\s*Singapur?a?e?\s*\|\s*10%\/15%\s*\|\s*10%\s*\|\s*15%\s*\|\s*20%/,
    /\|\s*Singapour\s*\|\s*15\s*%\s*\|\s*Réduit de 20%/,
    /(?:Роялти[^\n|]{0,80}Сингапур|Сингапур[^\n|]{0,80}Роялти)[^\n|]{0,80}15 ?%/iu,
  ].some((pattern) => pattern.test(line));
const staleSingaporeBlock = /name: "Singapore"[\s\S]{0,140}?Royalties: "10%",/;
const staleSingaporeTreatyYear =
  /name: "Singapore"[\s\S]{0,180}?"Treaty Year": "1990"/;

const staleConstructionRate = (line: string) =>
  [
    /(?:construction|konstruksi|costruzion\w*|строительн\w*)[^\n]{0,60}\b2-[46] ?%/i,
    /PPh 4\(2\)[^\n]{0,30}\b2-[46] ?%/i,
    /Varies \(2-10%\)|Bervariasi \(2-10%\)|Variabile \(2-10%\)/,
    /\|\s*(?:Construction services|Jasa konstruksi|Servizi di costruzione)\s*\|\s*2%/,
  ].some((pattern) => pattern.test(line));

describe("tax-rate claims match the confirmed primary sources", () => {
  it.each([
    ["en", "Late payment: **2% per month** on unpaid tax"],
    ["en", "Incurs 2% monthly interest penalties"],
    ["id", "Bunga 2% per bulan atas jumlah yang belum dibayar"],
    ["id", "Dikenakan denda bunga 2% per bulan"],
    ["it", "**2% al mese** sulle imposte non versate"],
    ["it", "Comporta interessi di mora del 2% mensile"],
    ["fr", "intérêts de retard de 2 % par mois"],
    ["ru", "пени 2% в месяц"],
  ])("late-payment culprit %s: %s", (_language, sample) => {
    expect(fixedLateInterest(sample)).toBe(true);
  });

  it.each([
    ["en", "PPh 23 at 2% on services"],
    ["en", "monthly interest at a variable rate set by KMK (max 24 months)"],
    [
      "id",
      "Bunga bulanan dengan tarif variabel yang ditetapkan KMK (maks. 24 bulan)",
    ],
    ["it", "Interessi mensili a tasso variabile fissato con KMK (max 24 mesi)"],
    ["fr", "intérêts mensuels à taux variable fixé par KMK"],
    ["ru", "ежемесячные проценты по переменной ставке KMK"],
  ])("late-payment innocent %s: %s", (_language, sample) => {
    expect(fixedLateInterest(sample)).toBe(false);
  });

  it.each(filesFor(latePaymentSlugs))(
    "%s has no fixed 2%% monthly tax interest",
    (file) =>
      expect(numberedMatches(read(file), fixedLateInterest)).toEqual([]),
  );

  it.each([
    ["en", "| Dividends | 15% of gross | Dividend payments to individuals |"],
    ["en", "Dividends to individual shareholders: always subject to PPh 23"],
    ["id", "Dividen kepada individu dikenai PPh 23 sebesar 15%"],
    ["id", "tarif dividen dan bunga 15%"],
    ["it", "I dividendi a persone fisiche sono soggetti a PPh 23 al 15%"],
    ["it", "15% su dividendi e interessi"],
    ["fr", "Les dividendes versés aux particuliers sont soumis à 15 %"],
    ["ru", "Дивиденды физлицам облагаются по ставке 15%"],
  ])("resident-dividend culprit %s: %s", (_language, sample) => {
    expect(staleResidentDividend(sample)).toBe(true);
  });

  it.each([
    ["en", "Dividends to resident individuals are not subject to PPh 23"],
    ["id", "Dividen kepada individu residen tidak dikenai PPh 23"],
    [
      "it",
      "I dividendi a persone fisiche residenti non sono soggetti a PPh 23",
    ],
    ["en", "Applies to: services, dividends, interest, royalties"],
    ["en", "| Dividends | up to 10% | Final, paid by the shareholder |"],
    ["fr", "Les dividendes réinvestis ne subissent aucune retenue de PPh 23"],
    ["ru", "С дивидендов резидентов налог PPh 23 не удерживается"],
  ])("resident-dividend innocent %s: %s", (_language, sample) => {
    expect(staleResidentDividend(sample)).toBe(false);
  });

  it.each(filesFor(residentDividendSlugs))(
    "%s has no resident-dividend PPh 23 claim",
    (file) =>
      expect(numberedMatches(read(file), staleResidentDividend)).toEqual([]),
  );

  it.each([
    ["en", "| Singapore | 15% | Reduced from 20% |"],
    ["en", "15% (10% for equipment)"],
    ["id", "| Singapore | 15% | Dikurangi dari 20% |"],
    ["id", "15% (10% untuk peralatan)"],
    ["it", "| Singapore | 15% | Ridotta dal 20% |"],
    ["it", "15% (10% per attrezzature)"],
    ["fr", "| Singapour | 15 % | Réduit de 20% |"],
    ["ru", "Роялти по соглашению с Сингапуром: 15%"],
  ])("Singapore-royalty culprit %s: %s", (_language, sample) => {
    expect(staleRoyaltyLine(sample)).toBe(true);
  });

  it.each([
    [
      "en",
      "| Singapore | 10% / 8% | 10% generally; 8% for equipment and know-how |",
    ],
    ["id", "10% (8% untuk peralatan dan know-how)"],
    ["it", "10% (8% per attrezzature e know-how)"],
    ["fr", "| Singapour | 10 % / 8 % | équipements et savoir-faire |"],
    ["ru", "Роялти по соглашению с Сингапуром: 10% / 8%"],
  ])("Singapore-royalty innocent %s: %s", (_language, sample) => {
    expect(staleRoyaltyLine(sample)).toBe(false);
  });

  it.each(filesFor(singaporeRoyaltySlugs))(
    "%s has the 2020 treaty's royalty rates",
    (file) => {
      const raw = read(file);
      expect(numberedMatches(raw, staleRoyaltyLine)).toEqual([]);
      expect(raw).not.toMatch(staleSingaporeBlock);
      expect(raw).not.toMatch(staleSingaporeTreatyYear);
    },
  );

  it.each([
    ["en", "construction services (2-6% depending on qualification)"],
    ["en", "| Construction services | 2% of gross |"],
    ["id", "Jasa konstruksi | 2-6% (PPh 4(2))"],
    ["it", "Servizi di costruzione | 2-4%"],
    ["fr", "services de construction (2-4 %)"],
    ["ru", "строительные услуги (2-4%)"],
  ])("construction-rate culprit %s: %s", (_language, sample) => {
    expect(staleConstructionRate(sample)).toBe(true);
  });

  it.each([
    ["en", "PPh 4(2) at 1.75%-6% according to PP 9/2022"],
    ["id", "PPh 4(2) sebesar 1,75%-6% menurut PP 9/2022"],
    ["it", "PPh 4(2) all'1,75%-6% secondo il PP 9/2022"],
    ["fr", "PPh 4(2) à 1,75 %-6 % selon le PP 9/2022"],
    ["ru", "PPh 4(2) 1,75%-6% согласно PP 9/2022"],
  ])("construction-rate innocent %s: %s", (_language, sample) => {
    expect(staleConstructionRate(sample)).toBe(false);
  });

  it.each(filesFor(constructionSlugs))(
    "%s uses the PP 9/2022 construction range",
    (file) =>
      expect(numberedMatches(read(file), staleConstructionRate)).toEqual([]),
  );

  it.each(locales)(
    "tax-penalties-interest-indonesia%s uses only the verified formula rows",
    (locale) => {
      const raw = read(
        path.join(
          articlesDir,
          "tax",
          `tax-penalties-interest-indonesia${locale}.mdx`,
        ),
      );
      expect(raw).not.toMatch(
        /Typical Rate \(2026\)|Tarif Umum \(2026\)|Tasso Tipico \(2026\)/,
      );
      expect(raw).not.toMatch(/0[.,]5\s*[-–]\s*2(?:[.,]2)?\s*%/i);
      expect(raw).not.toMatch(/0\s*[-–]\s*15\s*%/);
      expect(raw).not.toMatch(
        /(?:Pasal|Article|Articolo) (?:13\(5\)|14\(3\))[^\n]*\+\s*\d+\s*%/i,
      );
      expect(raw).toMatch(/9\(2a\)[^\n]*\+\s*5%\s*\/\s*12/);
      expect(raw).toMatch(/8\(2\)[^\n]*\+\s*5%\s*\/\s*12/);
      expect(raw).toMatch(/13\(2\)[^\n]*\+\s*15%\s*\/\s*12/);
      expect(raw).toMatch(/8\(5\)[^\n]*\+\s*10%\s*\/\s*12/);
    },
  );

  it.each(locales)(
    "transfer-pricing-indonesia-guide%s has no fixed 2%% interest example",
    (locale) => {
      const raw = read(
        path.join(
          articlesDir,
          "tax",
          `transfer-pricing-indonesia-guide${locale}.mdx`,
        ),
      );
      expect(raw).not.toMatch(/Illustrat\w*[^\n]*~?2%\/(?:mo|bln|mese)/i);
      expect(raw).not.toMatch(/(?:211[,.]200[,.]000|651[,.]200[,.]000)/);
    },
  );
});
