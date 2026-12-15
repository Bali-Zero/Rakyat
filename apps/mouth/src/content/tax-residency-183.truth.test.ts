import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: UU 36/2008 (UU PPh) art. 2(3)(a): an individual is a
// domestic taxpayer if domiciled in Indonesia, OR present in Indonesia MORE
// THAN 183 days within 12 months counted from the arrival, OR present in a tax year with the
// intention to reside. It is not a calendar-year, tax-year or per-year count,
// and the threshold is "more than 183", never "183 or more".
const root = path.join(process.cwd(), "src/content/articles");
const locales = ["", ".id", ".it", ".fr", ".ru"];
// [folder/slug, locales that exist, minimum lines naming 183 AND a 12-month window]
const targets: [string, string[], number][] = [
  ["immigration/second-home-visa-indonesia", locales, 1],
  ["immigration/e23-employee-kitas-guide", locales, 1],
  ["immigration/e31b-spouse-dependent-kitas-guide", locales, 1],
  ["immigration/kitap-permanent-residence-guide", locales, 3],
  ["immigration/kitas-for-digital-nomads-reality", locales, 1],
  [
    "immigration/balis-informal-economy-crackdown-what-tighter-rules-mean-for-expats",
    locales,
    1,
  ],
  [
    "tax-legal/us-expats-get-higher-tax-exclusion-in-2026-what-it-means-abroad",
    ["", ".id", ".it"],
    1,
  ],
  ["tax/tax-deductions-expats-indonesia", ["", ".id", ".it"], 3],
];

// Entity: a line that names 183 days. Within it, a year-bound or "or more" framing is wrong.
const names183 = /(?<![\d.])183(?![\d])/;
const wrongFraming = new RegExp(
  [
    "183\\+",
    "calendar year|fiscal year|per year|/year|a year(?![\\p{L}])",
    "across the year",
    "année civile|jours/an|par an(?![\\p{L}])|sur l[’']année",
    "anno solare|giorni/anno|all'anno|nell'arco dell'anno",
    "tahun kalender|tahun kalendar|per tahun|hari/tahun|selama satu tahun|dalam satu tahun",
    "календарном году|в году(?![\\p{L}])|в год(?![\\p{L}])|дней/год|за год(?![\\p{L}])",
    "(?<![\\p{L}])(?:or more|atau lebih|ou plus|o più|или более)",
  ].join("|"),
  "iu",
);
// "Tax year" is wrong as the test itself, but Pasal 2(3)(a) names it in the
// third limb (present in a tax year WITH THE INTENTION to reside), so the year
// words only count against a line that does not name that intention.
const taxYearWords =
  /tax year|année fiscale|anno fiscale|tahun pajak|налоговом году/iu;
const intentionLimb = /intention|niat|intenzione|намерен/iu;
const twelveMonths =
  /12[- ]month|12 bulan|12 mois|12 mesi|12-месячн|12 месяц/iu;
const wrongLine = (line: string) =>
  names183.test(line) &&
  (wrongFraming.test(line) ||
    (taxYearWords.test(line) && !intentionLimb.test(line)));
const rightLine = (line: string) =>
  names183.test(line) && twelveMonths.test(line) && !wrongLine(line);

describe("183-day tax residency is more than 183 days within 12 months counted from arrival", () => {
  it.each([
    "If you spend more than 183 days in a calendar year in Indonesia, you become a tax resident.",
    "defined as 183 days or more in a tax year",
    "Present 183+ days in a calendar year = tax resident",
    "Se trascorri più di 183 giorni in un anno solare in Indonesia",
    "plus de 183 jours au cours d’une année civile en Indonesia",
    "lebih dari 183 hari dalam satu tahun kalender di Indonesia",
    "более 183 дней в календарном году",
    "Sponsor doesn't exceed 183 days outside Indonesia per year",
  ])("rejects the wrong framing: %s", (sample) =>
    expect(wrongLine(sample)).toBe(true),
  );
  it.each([
    "more than 183 days within 12 months counted from arrival",
    "more than 183 days within 12 months counted from arrival, or present in a tax year with the intention to reside",
    "lebih dari 183 hari dalam jangka waktu 12 bulan, atau dalam suatu tahun pajak berada di Indonesia dan mempunyai niat untuk bertempat tinggal di Indonesia",
    "dopo più di 183 giorni di presenza in 12 mesi contati dall’arrivo",
    "plus de 183 jours sur 12 mois comptés à partir de l’arrivée",
    "oltre 183 giorni in 12 mesi contati dall’arrivo",
    "lebih dari 183 hari dalam jangka waktu 12 bulan sejak kedatangan",
    "более 183 дней в течение 12 месяцев с даты прибытия",
    "Filing is due by March 31 of the following year.",
    "A calendar year ends on 31 December.",
    "Stay up to 5 years and keep your NPWP active.",
  ])("spares: %s", (sample) => expect(wrongLine(sample)).toBe(false));

  describe.each(targets)("%s", (slug, langs, minRight) => {
    it.each(langs)("%s states the test per the law", (locale) => {
      const lines = fs
        .readFileSync(path.join(root, `${slug}${locale}.mdx`), "utf8")
        .split("\n");
      expect(lines.filter(wrongLine)).toEqual([]);
      expect(lines.filter(rightLine).length).toBeGreaterThanOrEqual(minRight);
    });
  });
});
