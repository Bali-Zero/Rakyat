import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const articlesRoot = path.resolve(
  process.env.ARTICLES_DIR ?? path.join(process.cwd(), "src/content/articles"),
);

const wrongMin500 = /(?:Minimum investment is IDR 500 billion in pioneer industries|pioneer industries investing IDR 500B\+|investasi minimum adalah Rp 500 miliar di industri pionir|industri pionir dengan investasi Rp 500M\+|L'investimento minimo è di 500 miliardi di IDR|superiori a 500 miliardi di IDR|require IDR 500 billion or IDR 1 trillion minimum)/iu;
const wrongTier = /(?:\|\s*Above 15 trillion\s*\|\s*20 years|\|\s*Di atas 15T\s*\|\s*20 tahun|\|\s*Sopra 15 trilioni\s*\|\s*20 anni|\|\s*Oltre 15T\s*\|\s*20 anni|IDR 500B[-–]1T earns 7 years|IDR 100B[-–]500B earns 5 years[^.]{0,300}full CIT exemption|\|\s*500B - 1T\s*\|\s*7 (?:years|tahun|anni)|\|\s*1T - 5T\s*\|\s*10 (?:years|tahun|anni)|\|\s*5T - 15T\s*\|\s*15 (?:years|tahun|anni)|\|\s*100B - 500B\s*\|\s*5 (?:years|tahun|anni)\s*\||0\s?%[^|.\n]{0,40}(?:5-10 years|5 à 10 ans|5-10 лет|5-10 tahun|5-10 anni))/iu;
const wrongBase = /(?:Tax holiday eligible sectors \(PP 55\/2019\)|Settori idonei al tax holiday \(PP 55\/2019\)|Sektor yang memenuhi syarat tax holiday \(PP 55\/2019\)|Secteurs éligibles à l’exonération fiscale \(PP 55\/2019\)|Сектора, имеющие право на налоговые каникулы \(PP 55\/2019\)|pioneer industry classification under PP 78\/2019|berdasarkan PP 78\/2019|Presidential Regulation 10\/2021 \(Tax Holiday\)|Regolamento Presidenziale 10\/2021 \(Ferie Fiscali\)|Règlement présidentiel 10\/2021 \(Tax Holiday\)|Президентским указом 10\/2021 \(Налоговые каникулы\)|PP 7lam\/2019|PP 78\/209|subtitle:\s*"PP 78\/2019 — CIT exemption"|PMK 69\/2024 \(Global Minimum Tax\))/iu;
const openAvailability = /(?:how to apply via OSS|Apply (?:via|through) OSS|Ajukan melalui OSS|(?<!\bla )Domanda tramite OSS|Processo di domanda tramite OSS|Application Process via OSS|Proses Pengajuan melalui OSS|OSS application process|we continue to recommend pursuing the application|remain a live and valuable instrument|full 0% holiday remains viable|fasilitas 0% penuh tetap layak|esenzione totale allo 0% resta pienamente viable|congé de 0 % reste viable|полный 0% каникул остается жизнеспособным|Tax Holiday eligibility \(0% CIT for 5-20 years\)|initiate the tax holiday application process)/iu;
const wrongAllowanceHolidaySubtitle = /subtitle:\s*"PP 78\/2019 — CIT exemption"/iu;

const expectedArticles = [
  ...withLocales("tax/tax-holiday-pioneer-industries-list-2026", ["", "id", "it"]),
  ...withLocales("tax/tax-incentives-indonesia", ["", "id", "it"]),
  ...withLocales(
    "tax-legal/indonesias-tax-holiday-trap-gmt-threatens-to-hollow-out-pph-incentives",
    ["", "id", "it"],
  ),
  ...withLocales("business/kbli-2025-import-export-licenses", ["", "id", "it", "fr", "ru"]),
  ...withLocales("business/kbli-2025-agriculture-agritourism", ["", "id", "it", "fr", "ru"]),
  ...withLocales("business/kbli-2025-gold-rush-migration", ["", "id", "it", "fr", "ru"]),
  ...withLocales("tax/tax-allowance-30-investment-deduction-guide", ["", "id", "it"]),
];

const windowArticles = [
  ...withLocales("tax/tax-holiday-pioneer-industries-list-2026", ["", "id", "it"]),
  ...withLocales("tax/tax-incentives-indonesia", ["", "id", "it"]),
  ...withLocales(
    "tax-legal/indonesias-tax-holiday-trap-gmt-threatens-to-hollow-out-pph-incentives",
    ["", "id", "it"],
  ),
  ...withLocales("business/kbli-2025-agriculture-agritourism", ["", "id", "it", "fr", "ru"]),
  ...withLocales("business/kbli-2025-gold-rush-migration", ["", "id", "it", "fr", "ru"]),
];

function withLocales(slug: string, locales: string[]) {
  return locales.map((locale) => ({
    relativePath: `${slug}${locale ? `.${locale}` : ""}.mdx`,
    locale: locale || "en",
  }));
}

function readExpected(relativePath: string) {
  const file = path.join(articlesRoot, relativePath);
  if (!fs.existsSync(file)) {
    throw new Error(`Expected article is missing: ${file}`);
  }
  return fs.readFileSync(file, "utf8");
}

describe("tax holiday truth guards", () => {
  it.each([
    "Minimum investment is IDR 500 billion in pioneer industries",
    "pioneer industries investing IDR 500B+",
    "investasi minimum adalah Rp 500 miliar di industri pionir",
    "industri pionir dengan investasi Rp 500M+",
    "L'investimento minimo è di 500 miliardi di IDR",
    "investimenti superiori a 500 miliardi di IDR",
    "require IDR 500 billion or IDR 1 trillion minimum",
  ])("finds a wrong minimum: %s", (sample) => {
    expect(wrongMin500.test(sample)).toBe(true);
  });

  it.each([
    "The full exemption starts at IDR 500 billion",
    "IDR 100 billion minimum",
    "(100% from IDR 500 billion)",
    "IDR 500 billion - 1 trillion = 5 years",
    "| 500B - 1T | 5 years |",
  ])("spares a valid threshold: %s", (sample) => {
    expect(wrongMin500.test(sample)).toBe(false);
  });

  it.each([
    "| Above 15 trillion | 20 years |",
    "| Di atas 15T | 20 tahun |",
    "| Sopra 15 trilioni | 20 anni |",
    "| Oltre 15T | 20 anni |",
    "IDR 500B-1T earns 7 years",
    "IDR 100B-500B earns 5 years and provides full CIT exemption",
    "| 500B - 1T | 7 tahun |",
    "| 5T - 15T | 15 anni |",
    "| 100B - 500B | 5 years |",
    "| **Tax Holiday** | Plantation | 0 % d'impôt sur les sociétés pendant 5 à 10 ans |",
    "| **Tax Holiday** | Плантация | 0% CIT на 5-10 лет |",
    "(0% for 5-10 years)",
  ])("finds a wrong tier: %s", (sample) => {
    expect(wrongTier.test(sample)).toBe(true);
  });

  it.each([
    "| 15 - 30 trillion | 15 years |",
    "| 30 trillion and above | 20 years |",
    "| 100B - 500B | 5 years (50% reduction) |",
    "| 100B - 500B | 5 anni (riduzione del 50%) |",
    "| 500B - 1T | 5 tahun |",
    "| 1T - 5T | 7 years |",
    "Снижение CIT на 50% на 5 лет (100% от IDR 500B)",
  ])("spares a valid tier: %s", (sample) => {
    expect(wrongTier.test(sample)).toBe(false);
  });

  it.each([
    "Tax holiday eligible sectors (PP 55/2019)",
    "Sektor yang memenuhi syarat tax holiday (PP 55/2019)",
    "Settori idonei al tax holiday (PP 55/2019)",
    "Secteurs éligibles à l’exonération fiscale (PP 55/2019)",
    "Сектора, имеющие право на налоговые каникулы (PP 55/2019)",
    "pioneer industry classification under PP 78/2019",
    "berdasarkan PP 78/2019",
    "Presidential Regulation 10/2021 (Tax Holiday)",
    "Regolamento Presidenziale 10/2021 (Ferie Fiscali)",
    "Règlement présidentiel 10/2021 (Tax Holiday)",
    "Президентским указом 10/2021 (Налоговые каникулы)",
    "PP 7lam/2019",
    "PP 78/209",
    'subtitle: "PP 78/2019 — CIT exemption"',
    "PMK 69/2024 (Global Minimum Tax)",
  ])("finds a wrong legal base: %s", (sample) => {
    expect(wrongBase.test(sample)).toBe(true);
  });

  it.each([
    "30% investment deduction under PP 78/2019",
    "PP 78/2019 — investment deduction",
    "companies with tax holiday incentives under PP 94/2010",
    "Under PP 94/2010 (as amended), companies investing in priority sectors receive additional years of loss carryforward",
    "Perka BKPM 5/2021",
    "PMK 136/2024",
  ])("spares a valid legal reference: %s", (sample) => {
    expect(wrongBase.test(sample)).toBe(false);
  });

  it.each([
    "how to apply via OSS",
    "Apply through OSS (Online Single Submission).",
    "Ajukan melalui OSS.",
    "Domanda tramite OSS.",
    "Processo di domanda tramite OSS",
    "Application Process via OSS",
    "we continue to recommend pursuing the application",
    "the full 0% holiday remains viable",
    "Tax Holiday eligibility (0% CIT for 5-20 years)",
    "congé de 0 % reste viable",
  ])("finds a claim that the holiday is still open: %s", (sample) => {
    expect(openAvailability.test(sample)).toBe(true);
  });

  it.each([
    "Applied through OSS",
    "Come funzionava la domanda tramite OSS",
    "How the Application via OSS Worked",
    "Submit the Tax Allowance application via OSS.",
    "the tax holiday window closed on 31 December 2025",
  ])("spares a closed-window wording: %s", (sample) => {
    expect(openAvailability.test(sample)).toBe(false);
  });

  it.each(expectedArticles)("$relativePath contains no rejected tax-holiday claim", ({ relativePath }) => {
    const raw = readExpected(relativePath);
    expect(raw).not.toMatch(wrongMin500);
    expect(raw).not.toMatch(wrongTier);
    if (relativePath.includes("tax-allowance-30-investment-deduction-guide")) {
      expect(raw).not.toMatch(wrongAllowanceHolidaySubtitle);
    } else {
      expect(raw).not.toMatch(wrongBase);
    }
  });

  it.each(windowArticles)("$relativePath states the closed application window", ({ relativePath, locale }) => {
    const raw = readExpected(relativePath);
    expect(raw).not.toMatch(openAvailability);
    const dateByLocale: Record<string, RegExp> = {
      en: /31 December 2025/u,
      id: /31 Desember 2025/u,
      it: /31 dicembre 2025/u,
      fr: /31 décembre 2025/u,
      ru: /31 декабря 2025/u,
    };
    expect(raw).toMatch(/PMK 130\/PMK\.010\/2020/u);
    expect(raw).toMatch(dateByLocale[locale]);
  });

  it("does not mistake a tax allowance application for a live tax holiday", () => {
    const sample = "Submit the Tax Allowance application to BKPM.";
    expect(sample).not.toMatch(/PMK 130\/PMK\.010\/2020/u);
    expect(sample).not.toMatch(/31 December 2025/u);
  });
});
