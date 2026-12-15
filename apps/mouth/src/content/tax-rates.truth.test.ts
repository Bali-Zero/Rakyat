import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const articlesDir =
  process.env.ARTICLES_TEST_DIR ??
  path.join(process.cwd(), "src/content/articles");
const locales = ["", ".id", ".it"];
const allLocales = ["", ".id", ".it", ".fr", ".ru"];

type ArticleFamily = {
  section: string;
  slug: string;
  locales?: string[];
};

const latePaymentFamilies: ArticleFamily[] = [
  ...[
    "annual-tax-return-guide",
    "indonesia-tax-guide-for-foreigners",
    "pph-23-withholding-tax-guide",
    "pph-26-foreign-withholding-tax",
    "pph-final-umkm-profesi-khusus",
    "quarterly-tax-reporting-indonesia",
    "tax-audit-indonesia",
    "tax-compliance-checklist-pt-pma",
    "tax-for-freelancers-indonesia-2026",
    "tax-payment-methods-indonesia",
    "withholding-tax-guide",
  ].map((slug) => ({ section: "tax", slug })),
  {
    section: "immigration",
    slug: "indonesia-tax-for-expats-who-owes-what-in-2026",
  },
  {
    section: "business",
    slug: "ota-data-crackdown-bali-2026",
    locales: allLocales,
  },
];
const residentDividendFamilies: ArticleFamily[] = [
  ...[
    "capital-gains-tax-indonesia",
    "coretax-efiling-spt-guide",
    "pph-23-withholding-tax-guide",
    "quarterly-tax-reporting-indonesia",
    "tax-compliance-checklist-pt-pma",
    "tax-planning-expats",
    "withholding-tax-guide",
  ].map((slug) => ({ section: "tax", slug })),
  {
    section: "immigration",
    slug: "kitas-upgrade-downgrade-conversion",
    locales: allLocales,
  },
  {
    section: "immigration",
    slug: "golden-visa-investment-vehicles",
    locales: allLocales,
  },
  {
    section: "property",
    slug: "rental-property-investment",
    locales: allLocales,
  },
  {
    section: "tax-legal",
    slug: "indonesia-tax-authority-settles-cv-debate-22-corporate-rate-is-final",
  },
  {
    section: "immigration",
    slug: "indonesia-plans-zero-tax-financial-zone-with-golden-visa-non-resident-status",
  },
];
const singaporeRoyaltyFamilies: ArticleFamily[] = [
  "double-tax-agreement-claiming-benefits",
  "double-taxation-treaties",
  "indonesia-tax-guide-for-foreigners",
  "pph-26-foreign-withholding-tax",
  "tax-treaties-explained",
  "withholding-tax-guide",
].map((slug) => ({ section: "tax", slug }));
const constructionFamilies: ArticleFamily[] = [
  "pph-23-withholding-tax-guide",
  "quarterly-tax-reporting-indonesia",
  "tax-compliance-checklist-pt-pma",
  "withholding-tax-guide",
].map((slug) => ({ section: "tax", slug }));

const filesFor = (families: ArticleFamily[]) =>
  families.flatMap(({ section, slug, locales: familyLocales = locales }) =>
    familyLocales.map((locale) =>
      path.join(articlesDir, section, `${slug}${locale}.mdx`),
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
  /(?<![\d.,])2\s?%\s?(?:per month|monthly|per bulan|al mese|mensile|a month|par mois|в месяц)|\b2\s?%\/(?:month|bln|bulan|mese)|(?:interest|interesse|interessi|bunga|intérêts)[^\n|%]{0,25}(?<![\d.,])2\s?%(?! (?:or|atau|o|ou) )|(?<![\d.,])2\s?% (?:interest|di interess|bunga)|\b48 ?%|(?<![\d.,])4 ?% ?(?:per month|per bulan|al mese)|\b0[.,]04\b|compounds? monthly|cumula mensilmente|Bertambah setiap bulan/i.test(
    line,
  );

const staleResidentDividend = (line: string) => {
  if (/^\s*(?:- )?(?:Applies to|Berlaku untuk|Si applica a):/i.test(line)) {
    return false;
  }
  return [
    /dividen[^\n|;,.]{0,80}(?:15 ?%|(?<!not )(?<!no longer )(?<!never )subject to PPh 23|(?<!tidak )(?<!tidak lagi )dikenai PPh 23|(?<!non sono )(?<!non sono più )soggetti a PPh 23)/i,
    /15 ?% (?:for |untuk |per |su )?dividen/i,
    /^\|\s*\**(?:Dividends?|Dividen|Dividendi)\b[^|\n]*\|(?:[^|\n]*\|)?\s*(?:15%|10% \(PPh 23\)|10% PPh 23)/i,
    /^(?!.*PPh 26).*(?:services|jasa|servizi)[^\n]{0,3}, dividen\w*(?:,| e| and| dan) (?:interest|bunga|interessi)/i,
    /(?:Choose income category|Pilih kategori penghasilan|Scegliete la categoria di reddito)[^\n]*dividen/i,
    /dividen\w*[^\n|;,.]{0,30}(?:taxed at|tassati al|dikenakan pajak sebesar) 10 ?%/i,
    /dividen[^\n]*(?:within 3 months|entro 3 mesi|dalam 3 bulan)/i,
    /^(?=.*(?:dividen|дивиденд)).*(?:10 ?% (?:final )?(?:dividend )?withholding(?: tax)?|10 ?% WHT|PPh Pasal 26 10 ?%|pemotongan(?: pajak final sebesar)? 10 ?%|ritenuta (?:finale )?(?:del )?10 ?%|10 ?% (?:de )?retenue|10 ?% налог у источника)/iu,
    /dividendes?[^\n|]{0,80}15 ?%/i,
    /дивиденд[^\n|]{0,80}15 ?%/iu,
    /(?:Dividend tax|Pajak dividen|Imposta sui dividendi|Impôt sur les dividendes|Налог на дивиденды) \(10 ?%\)/iu,
    /^(?=.*(?:dividende|дивиденд)).*(?:Retenue à la source de 10 ?%|Удержание 10 ?%)/iu,
    /shareholder[^.\n]{0,80}himself/i,
    /dividen[^\n]*(?:levied at 10 ?% for residents|sebesar 10 ?% bagi penduduk|al 10 ?% per i residenti)/i,
  ].some((pattern) => pattern.test(line));
};

const staleRoyaltyLine = (line: string) =>
  [
    /\|\s*Singapor[ae]?\s*\|\s*15%\s*\|\s*(?:Reduced from|Dikurangi dari|Ridotta dal|Réduit de) 20%/,
    /15% \(10% (?:for|untuk|per) (?:equipment|peralatan|attrezzature)\)/,
    /\|\s*Singapore\s*\|\s*15%\s*\|\s*10\/15%\s*\|\s*10%\s*\|\s*15%/,
    /\|\s*Singap(?:ore|ura)\s*\|\s*10%\/15%\s*\|\s*10%\s*\|\s*15%\s*\|\s*20%/,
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
    /\|[^|\n]*(?:certification|Sertifikasi|Certificazione)[^|\n]*\|\s*[234]%/i,
    /Construction planning|Perencanaan dan pengawasan konstruksi|Pianificazione e supervisione edilizia/i,
  ].some((pattern) => pattern.test(line));

const stalePenaltyClaim = (line: string) =>
  /\+ ?0% ?\)? ?\/ ?12|48 (?:months|bulan|mesi)|6-8%|6% e l'8%|\b1%\/(?:month|bulan|mese)|IDR 52[,.]000[,.]000|(?:Interest|Bunga|Interessi) \((?:reference rate|tarif acuan|tasso di riferimento) \+ 10%|IDR 360[,.]000[,.]000-380[,.]000[,.]000|\b73%/i.test(
    line,
  );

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
    ["en", "Plus 48% annual interest (4% per month) from the due date"],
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
    ["en", "Construction work without certification is taxed at 4%"],
  ])("late-payment innocent %s: %s", (_language, sample) => {
    expect(fixedLateInterest(sample)).toBe(false);
  });

  it.each(filesFor(latePaymentFamilies))(
    "%s has no fixed two percent monthly tax interest",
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
    ["fr", "| Dividendes d’actions | Retenue à la source de 10 % |"],
    ["fr", "Impôt sur les dividendes (10 %) et plus-values"],
    ["ru", "| Дивиденды по акциям | Удержание 10% |"],
    ["ru", "Налог на дивиденды (10%) и прирост капитала"],
    ["ru", "Дивиденды физлицам облагаются по ставке 15%"],
    ["en", "Dividends taxed at 10% if they are not reinvested"],
    ["en", "Dividends must be reinvested within 3 months"],
    [
      "en",
      "Withholding tax on dividends — currently levied at 10% for residents",
    ],
    [
      "id",
      "Pajak pemotongan atas dividen — saat ini sebesar 10% bagi penduduk",
    ],
    [
      "it",
      "L'imposta di ritenuta sui dividendi — applicata al 10% per i residenti",
    ],
    ["en", "Dividends attract a 10% final withholding tax"],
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
    ["en", "Interest is withheld at 15%, while services are withheld at 2%"],
    [
      "en",
      "Dividends carry no PPh 23, while interest and royalties are withheld at 15%",
    ],
    ["en", "Dividends are no longer subject to PPh 23"],
    ["en", "Dividends are never subject to PPh 23"],
    ["id", "Dividen tidak lagi dikenai PPh 23"],
    ["it", "I dividendi non sono più soggetti a PPh 23"],
    ["en", "| Dividends | up to 10% | Final, paid by the shareholder |"],
    ["fr", "Les dividendes réinvestis ne subissent aucune retenue de PPh 23"],
    ["ru", "С дивидендов резидентов налог PPh 23 не удерживается"],
    ["fr", "| Intérêts | Retenue à la source de 10 % |"],
    ["en", "Resident individuals pay a final tax of up to 10% on dividends"],
    ["ru", "| Проценты | Удержание 10% |"],
  ])("resident-dividend innocent %s: %s", (_language, sample) => {
    expect(staleResidentDividend(sample)).toBe(false);
  });

  it.each(filesFor(residentDividendFamilies))(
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

  it.each(filesFor(singaporeRoyaltyFamilies))(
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
    ["en", "| Large certification | 2% |"],
    ["en", "Construction planning and supervision"],
  ])("construction-rate culprit %s: %s", (_language, sample) => {
    expect(staleConstructionRate(sample)).toBe(true);
  });

  it.each([
    ["en", "PPh 4(2) at 1.75%-6% according to PP 9/2022"],
    ["id", "PPh 4(2) sebesar 1,75%-6% menurut PP 9/2022"],
    ["it", "PPh 4(2) all'1,75%-6% secondo il PP 9/2022"],
    ["fr", "PPh 4(2) à 1,75 %-6 % selon le PP 9/2022"],
    ["ru", "PPh 4(2) 1,75%-6% согласно PP 9/2022"],
    ["en", "| Construction work, no certificate | 4% |"],
  ])("construction-rate innocent %s: %s", (_language, sample) => {
    expect(staleConstructionRate(sample)).toBe(false);
  });

  it.each(filesFor(constructionFamilies))(
    "%s uses the PP 9/2022 construction range",
    (file) =>
      expect(numberedMatches(read(file), staleConstructionRate)).toEqual([]),
  );

  it.each([
    ["en", "Interest compounds monthly for up to 48 months"],
    ["id", "Tarif acuan + 0% / 12 per bulan"],
    ["it", "Il tasso è compreso tra il 6% e l'8% annuo"],
  ])("tax-penalty culprit %s: %s", (_language, sample) => {
    expect(stalePenaltyClaim(sample)).toBe(true);
  });

  it.each([
    ["en", "(Reference rate + 5%) / 12, for a maximum of 24 months"],
    ["id", "(Tarif acuan + 15%) / 12, maksimum 24 bulan"],
    ["it", "(Tasso di riferimento + 10%) / 12, massimo 24 mesi"],
  ])("tax-penalty innocent %s: %s", (_language, sample) => {
    expect(stalePenaltyClaim(sample)).toBe(false);
  });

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
      expect(numberedMatches(raw, stalePenaltyClaim)).toEqual([]);
      expect(raw).not.toMatch(
        /(?:Pasal|Article|Articolo) 13\(5\)[^\n]*\+\s*\d+\s*%/i,
      );
      expect(raw).toMatch(/9\(2a\)[^\n]*\+\s*5%\)\s*\/\s*12/);
      expect(raw).toMatch(/8\(2\)[^\n]*\+\s*5%\)\s*\/\s*12/);
      expect(raw).toMatch(/14\(3\)[^\n]*\+\s*5%\)\s*\/\s*12/);
      expect(raw).toMatch(/13\(2\)[^\n]*\+\s*15%\)\s*\/\s*12/);
      expect(raw).toMatch(/8\(5\)[^\n]*\+\s*10%\)\s*\/\s*12/);
    },
  );

  it.each(locales)(
    "transfer-pricing-indonesia-guide%s has no fixed two percent interest example",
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
