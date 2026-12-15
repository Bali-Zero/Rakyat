import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record (read 2026-12-14/15):
// - Overstay fine: UU 6/2011 art. 78 (up to 60 days a "biaya beban" is paid, beyond
//   60 days "Deportasi dan Penangkalan") and the PP 45/2024 PNBP annex, "Biaya Beban":
//   "Melampaui Waktu Tidak Lebih dari 60 Hari ... per hari Rp 1.000.000". So the fine
//   is IDR 1,000,000 per day for up to 60 days; beyond 60 days it is deportation and a
//   re-entry ban. There is no "no cap", no "capped at 5 years' worth", no IDR 500M cap
//   and no 180-day IDR 180M fine. (The IDR 500M / 5 years of art. 122 is the criminal
//   penalty, a different claim.)
// - Re-entry ban (penangkalan): UU 6/2011 art. 102(1) as amended by UU 63/2024 (in force
//   17 October 2024): at most 10 years, extendable by at most 10 years; for life for a
//   foreigner considered a threat to security and public order (art. 102(3)). The old
//   "6 months renewable" is the 2011 text, and "1-5 years" or fixed tables of years by
//   offence are not in any text.
// ARTICLES_TEST_DIR lets a run point at a copy of the content (the RED check on the
// pre-fix files); by default the real articles are scanned.
const articles =
  process.env.ARTICLES_TEST_DIR ??
  path.join(process.cwd(), "src/content/articles");
const locales = ["", ".id", ".it", ".fr", ".ru"];

const slugs = [
  "immigration/au-pair-visa-indonesia",
  "immigration/balis-visa-crackdown-reaches-digital-nomads-as-australia-raises-alert",
  "immigration/border-runs-indonesia-reality-check-2026",
  "immigration/business-visit-vs-work-visa-indonesia-guide",
  "immigration/e31b-spouse-dependent-kitas-guide",
  "immigration/foreign-nationals-busted-in-surabaya-love-scam-syndicate-operation",
  "immigration/germany-national-deported-after-unauthorized-research-in-indonesian-park",
  "immigration/immigration-checks-documents-carry-indonesia",
  "immigration/immigration-fines-penalties-complete",
  "immigration/indonesia-immigration-blacklist-guide",
  "immigration/indonesia-tightens-immigration-enforcement-what-april-2026-means-for-expats",
  "immigration/kitas-extension-renewal-guide",
  "immigration/kitas-side-business-freelance",
  "immigration/multiple-kitas-indonesia",
  "immigration/overstay-case-studies-resolution",
  "immigration/visa-agent-vs-diy-indonesia",
  "immigration/visa-overstay-penalties-indonesia-guide",
  "immigration/wajib-lapor-reporting-obligations-guide",
  "lifestyle/bali-sets-663m-tourist-target-while-raising-the-bar-for-entry",
  "lifestyle/tougher-citizenship-rules-in-bali-what-tourists-and-expats-need-to-know",
  "tax-legal/bali-cracks-down-social-media-work-on-tourist-visas-risks-deportation",
];

const yearsW = "(?:years?|yrs?|tahun|thn|anni|ans|лет|года|год)";
const monthsW = "(?:months?|bulan|mesi|mois|месяц\\p{L}*)";
const banEntity =
  "(?:re-?entry|entry ban|\\bban(?:ned|s)?\\b|blacklist|black-list|cekal|daftar hitam|larangan|penangkalan|divieto|lista nera|liste noire|interdiction|запрет|чёрн\\p{L}* списк)";
// A fixed duration said as a rule: ranges of years, "minimum 5 years", six months.
const wrongDuration =
  "(?:\\b[1-9]\\s*(?:[-–]|to|à|a|hingga|sampai|до|по)\\s*(?:5|10)\\s*" +
  yearsW +
  "|\\b[0-9]+\\s*[-–]\\s*\\d+\\s*" +
  yearsW +
  "|\\bminimum (?:of )?\\d+ " +
  yearsW +
  "|\\b(?:six|6|enam|sei|шесть)\\s*" +
  monthsW +
  "|\\b[1-5][ -]?" +
  yearsW +
  "[ -]?(?:ban|blacklist|entry ban)|\\b(?:[1-5]|10)[ -]year (?:ban|entry ban|blacklist)|\\b(?:ban|banned|blacklist|blacklisted) (?:for )?(?:[1-5]|7) " +
  yearsW +
  ")";
const prisonParen =
  /\((?:[^)\n]*(?:prison|penjara|carcere|prison de|тюрем|jail)[^)\n]*)\)/giu;
const prisonRange =
  /(?:prison|penjara|carcere|imprisonment|тюремное заключение на)\s+(?:de\s+|di\s+|selama\s+)?(?:up to\s+|fino a\s+|hingga\s+)?\d+(?:\s*[-–]\s*\d+)?\s*\p{L}+/giu;
const banWrong = new RegExp(
  `${banEntity}[^\\n]{0,130}?${wrongDuration}|${wrongDuration}[^\\n]{0,80}?${banEntity}|\\b(?:banned|blacklisted) for [1-9] ${yearsW}`,
  "iu",
);
const banLine = (line: string) =>
  line.replace(prisonParen, "").replace(prisonRange, "");

const overstayWord =
  "(?:overstay|over-stay|dépassement de séjour|sconfinament|превышени\\p{L}* срок|просроч\\p{L}*)";
const criminal =
  /(?:prison|imprison|penjara|pidana|carcere|penale|pénal|тюрьм|лишени|уголов|criminal|art(?:icle|\.)? 122|pasal 122|company|perusahaan|azienda|entreprise|sponsor|working|bekerja|lavorare|travail)/iu;
const capWrong = new RegExp(
  [
    "no (?:maximum |max )?cap\\b",
    "without (?:a )?(?:maximum )?cap\\b",
    "(?:fine|amende|multa|denda|штраф\\p{L}*) (?:does not|doesn't|n'est pas|non|tidak)[^\\n]{0,20}(?:cap|plafonn|tetto|batas|огранич)",
    "capped at 5",
    "plafonné[e]? à 5",
    "tetto massimo pari a 5",
    "dibatasi[^\\n]{0,10}5 tahun",
    "IDR 180(?:,000,000|\\.000\\.000|M\\b| million| juta)",
    "180 (?:million|juta|milioni|millions|млн)",
    "(?:max(?:imum)?|maks(?:imum)?|massimo|максимум|up to|jusqu'à|fino a|hingga|до|cap|plafond|tetto|batas|лимит|лимит\\p{L}*)[^\\n|]{0,40}(?:IDR|Rp)\\s?500(?:[.,]000[.,]000|\\s?M\\b|\\s?(?:million|juta|milioni|millions|млн|jt))",
    "(?:IDR|Rp)\\s?500(?:[.,]000[.,]000|\\s?M\\b|\\s?(?:million|juta|milioni|millions|млн))[^\\n|]{0,20}\\((?:cap|plafond|tetto|batas|лимит)",
    "500 (?:days|jours|giorni|hari|дней)",
  ].join("|"),
  "iu",
);
const overstayCapLine = (line: string) =>
  new RegExp(overstayWord + "|per day|/day|per hari|al giorno|par jour|в день", "iu").test(
    line,
  ) &&
  !criminal.test(line) &&
  capWrong.test(line);

const cases = slugs.flatMap((slug) =>
  locales.map((locale) => [slug, locale] as const),
);
const read = (slug: string, locale: string) => {
  const file = path.join(articles, `${slug}${locale}.mdx`);
  return fs.existsSync(file) ? fs.readFileSync(file, "utf8") : null;
};
const lines = (raw: string) => raw.split("\n");

describe("a re-entry ban is described by the art. 102 rule, not by fixed years", () => {
  it.each([
    "Deportation carries an automatic re-entry ban of six months to five years.",
    "Penalties include detention, deportation and an immigration blacklist entry of 1-5 years.",
    "Blacklist entry: minimum 5 years",
    "Ban from Indonesia (1-5 years)",
    "Deportation + 2-5 year entry ban",
    "Deported and banned for 5 years.",
    "Larangan masuk 1-5 tahun",
    "Espulso, lista nera da 6 mesi a 5 anni",
    "Interdiction d'entrée en Indonésie pendant 1 à 5 ans",
    "Запрет на въезд в Индонезию сроком от 1 до 5 лет",
    "Entry ban: 6 months to lifetime ban from re-entering Indonesia",
  ])("rejects: %s", (s) => expect(banWrong.test(banLine(s))).toBe(true));
  it.each([
    "The re-entry ban can last up to 10 years, extendable by up to 10 more (Law 6/2011 art. 102 as amended by Law 63/2024).",
    "Larangan masuk kembali paling lama 10 tahun, dapat diperpanjang paling lama 10 tahun.",
    "Re-entry ban (max 10 years, extendable), possible criminal prosecution (prison 1-5 years + fine up to IDR 500 million).",
    "Interdiction de retour, poursuites pénales possibles (prison de 1-5 ans + amende de 500 millions IDR).",
    "Up to 5 years prison and IDR 500M fine for working without a permit.",
    "The STM exit-reentry permit is valid for 1-12 months.",
    "KITAS validity is 1-2 years, then you can extend.",
    "Appeal timeline: 6-12 months; the ban stays in force meanwhile.",
  ])("spares: %s", (s) => expect(banWrong.test(banLine(s))).toBe(false));

  it.each(cases)("%s%s carries no fixed ban duration", (slug, locale) => {
    const raw = read(slug, locale);
    if (raw === null) return;
    const hits = lines(raw).filter((l) => banWrong.test(banLine(l)));
    expect(hits).toEqual([]);
  });
});

describe("the overstay fine is IDR 1,000,000 per day up to 60 days, then deportation", () => {
  it.each([
    "IDR 1,000,000 per day with no maximum cap",
    "Overstay: IDR 1,000,000 per day (capped at 5 years' worth)",
    "| 61+ days | IDR 1,000,000/day | IDR 500,000,000 (cap) | Mandatory deportation |",
    "Overstay IDR 1M/day (max IDR 500M)",
    "Overstay during processing | IDR 1,000,000/day (maximum IDR 500,000,000)",
    "The fine does not cap - 180 days at IDR 1M/day is IDR 180M",
    "L'overstay prevede una multa di Rp 1 milione al giorno (max Rp 500 milioni)",
    "Overstay dikenai denda Rp 1 juta per hari (maks Rp 500 juta)",
    "after 500 days of overstay, the fine stops accumulating",
  ])("rejects: %s", (s) => expect(overstayCapLine(s)).toBe(true));
  it.each([
    "Overstay fine: IDR 1,000,000 per day for up to 60 days (at most IDR 60,000,000), then deportation and a re-entry ban.",
    "Overstay can be treated as a violation subject to up to 5 years imprisonment and/or IDR 500,000,000 fine (art. 122).",
    "Company fine IDR 500M for employing an illegal foreign worker",
    "Sanzioni: multe fino a 500 milioni di IDR per chi lavora senza permesso",
    "Overstay: IDR 1M per day, 30 days = IDR 30,000,000",
  ])("spares: %s", (s) => expect(overstayCapLine(s)).toBe(false));

  it.each(cases)("%s%s states no cap beyond the 60-day fine", (slug, locale) => {
    const raw = read(slug, locale);
    if (raw === null) return;
    const hits = lines(raw).filter(overstayCapLine);
    expect(hits).toEqual([]);
  });
});

describe("the blacklist guide states the art. 102 rule in every language", () => {
  it.each(locales)("blacklist guide%s names Law 63/2024 and 10 years", (locale) => {
    const raw = read("immigration/indonesia-immigration-blacklist-guide", locale);
    if (raw === null) return;
    expect(raw).toMatch(/63\/2024/u);
    expect(raw).toMatch(
      new RegExp(`\\b10\\s*${yearsW}|\\bdix ans|dieci anni|sepuluh tahun|десят\\p{L}* лет`, "iu"),
    );
  });
});
