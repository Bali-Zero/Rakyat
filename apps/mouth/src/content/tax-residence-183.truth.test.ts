import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: UU 36/2008 art. 2(3)(a). Presence makes an individual a
// domestic taxpayer only after more than 183 days in any 12-month period.
const articlesDir = process.env.ARTICLES_TEST_DIR
  ? path.resolve(process.env.ARTICLES_TEST_DIR)
  : path.join(process.cwd(), "src/content/articles");

const families: [string, string[]][] = [
  [
    "business/kbli-2025-legal-accounting-tax-advisory-bali-2026",
    ["", ".id", ".it", ".fr", ".ru"],
  ],
  [
    "business/retiring-in-bali-2026-what-foreign-buyers-must-know-before-they-sign",
    ["", ".id", ".it", ".fr", ".ru"],
  ],
  ["digital-nomad/freelancing-legally-indonesia", ["", ".id", ".ru"]],
  ["digital-nomad/remote-work-tax", ["", ".id", ".it", ".fr", ".ru"]],
  [
    "immigration/golden-visa-case-studies-indonesia",
    ["", ".id", ".it", ".fr", ".ru"],
  ],
  [
    "immigration/golden-visa-investment-vehicles",
    ["", ".id", ".it", ".fr", ".ru"],
  ],
  [
    "immigration/indonesia-tax-for-expats-who-owes-what-in-2026",
    ["", ".id", ".it"],
  ],
  [
    "immigration/kitas-decoded-which-indonesian-residence-permit-actually-fits-your-life",
    ["", ".id", ".it"],
  ],
  [
    "immigration/kitas-transfer-change-sponsor",
    ["", ".id", ".it", ".fr", ".ru"],
  ],
  [
    "immigration/kitas-upgrade-downgrade-conversion",
    ["", ".id", ".it", ".fr", ".ru"],
  ],
  [
    "immigration/stm-exit-reentry-permit-guide",
    ["", ".id", ".it", ".fr", ".ru"],
  ],
  [
    "immigration/zero-tax-countries-are-temptingbut-indonesia-has-rules-of-its-own",
    ["", ".id", ".it"],
  ],
  [
    "tax-legal/digital-nomads-in-bali-face-2026-insurance-blind-spots",
    ["", ".id", ".it"],
  ],
  [
    "tax-legal/indonesia-tax-2024-what-every-expat-and-investor-must-know-now",
    [".id"],
  ],
  [
    "tax-legal/indonesias-tax-filing-amnesty-fails-to-move-the-compliance-needle",
    ["", ".id", ".it"],
  ],
  ["tax/double-tax-agreement-claiming-benefits", ["", ".id", ".it"]],
  ["tax/freelancer-tax-guide", ["", ".id", ".it"]],
  ["tax/indonesia-tax-guide-for-foreigners", ["", ".id", ".it"]],
  ["tax/indonesia-zero-tax-foreign-income-2026", ["", ".id", ".it"]],
  ["tax/pph-21-expat-guide", ["", ".id", ".it"]],
  ["tax/pph-26-foreign-withholding-tax", ["", ".id"]],
  ["tax/tax-residency-indonesia", ["", ".id", ".it"]],
  ["tech/blockchain-crypto-indonesia-2026", ["", ".id", ".it", ".ru"]],
];

const targets = families.flatMap(([family, locales]) =>
  locales.map((locale) => `${family}${locale}.mdx`),
);

const names183 = /(?<![\d.])183(?![\d])/u;
const wrongFrame = new RegExp(
  [
    "183\\+",
    "calendar year|fiscal year|per year|annually|/year|a year(?![\\p{L}])",
    "across the year",
    "année civile|jours/an|par an(?![\\p{L}])|sur l[’']année",
    "anno solare|giorni/anno|all'anno|nell'arco dell'anno",
    "tahun kalender|tahun kalendar|per tahun|hari/tahun|selama satu tahun|dalam satu tahun",
    "календарном году|в году(?![\\p{L}])|в год(?![\\p{L}])|дней/год|за год(?![\\p{L}])",
    "(?<![\\p{L}])(?:or more|atau lebih|ou plus|o più|или более)",
  ].join("|"),
  "iu",
);
const taxYear =
  /tax year|année fiscale|anno fiscale|tahun pajak|налоговом году/iu;
const intention =
  /intend|intention|bermaksud|niat|intende|intenzione|entend|намерен/iu;
const negatedYear =
  /not (?:the )?(?:calendar|fiscal|tax) year|bukan tahun|non (?:l['’])?anno|pas (?:l['’])?ann[ée]e|не календарн/iu;

const wrongSentence = (sentence: string) => {
  if (/\?|placeholder=/iu.test(sentence)) return false;
  return (
    names183.test(sentence) &&
    !negatedYear.test(sentence) &&
    (wrongFrame.test(sentence) ||
      (taxYear.test(sentence) && !intention.test(sentence)))
  );
};

const sentences = (raw: string) => {
  const result: string[] = [];
  for (const line of raw.split("\n")) {
    let start = 0;
    const boundary = /[.!?](?:["'’”\)\]}]*)?(?=\s+[\p{Lu}\d_*`"']|$)/gu;
    for (const match of line.matchAll(boundary)) {
      const end = (match.index ?? 0) + match[0].length;
      result.push(line.slice(start, end));
      start = end;
    }
    if (start < line.length) result.push(line.slice(start));
  }
  return result.filter(Boolean);
};

const wrongClaims = (raw: string) => sentences(raw).filter(wrongSentence);

const allArticles = (dir: string): string[] =>
  fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const absolute = path.join(dir, entry.name);
    if (entry.isDirectory()) return allArticles(absolute);
    return entry.isFile() && entry.name.endsWith(".mdx") ? [absolute] : [];
  });

// PRICE-1 owns the six overlapping simify lines until that branch lands on main.
const price1Simify = new Map<string, RegExp>([
  [
    "tax-legal/bali-digital-nomad-visa-how-to-apply-simify.mdx",
    /more than 183 days per year/iu,
  ],
  [
    "tax-legal/bali-digital-nomad-visa-how-to-apply-simify.id.mdx",
    /lebih dari 183 hari per tahun/iu,
  ],
  [
    "tax-legal/bali-digital-nomad-visa-how-to-apply-simify.it.mdx",
    /più di 183 giorni all'anno/iu,
  ],
  [
    "tax-legal/bali-digital-nomad-visa-how-to-apply-simify.fr.mdx",
    /plus de 183 jours par an/iu,
  ],
  [
    "tax-legal/bali-digital-nomad-visa-how-to-apply-simify.ru.mdx",
    /более 183 дней в год/iu,
  ],
]);

describe("tax residence starts after more than 183 days in any 12-month period", () => {
  it.each([
    ["en", "Present 183+ days in a calendar year"],
    ["id", "Lebih dari 183 hari per tahun"],
    ["it", "183 giorni o più in un anno solare"],
    ["fr", "183 jours ou plus par an"],
    ["ru", "183+ дней в календарном году"],
  ])("rejects the wrong %s framing", (_locale, sample) => {
    expect(wrongSentence(sample)).toBe(true);
  });

  it.each([
    ["en", "more than 183 days in any 12-month period"],
    ["id", "lebih dari 183 hari dalam periode 12 bulan mana pun"],
    ["it", "più di 183 giorni in un qualsiasi periodo di 12 mesi"],
    ["fr", "plus de 183 jours sur une période de 12 mois quelconque"],
    ["ru", "более 183 дней в течение любого 12-месячного периода"],
  ])("spares the correct %s framing", (_locale, sample) => {
    expect(wrongSentence(sample)).toBe(false);
  });

  it.each(targets)(
    "%s contains no wrong threshold or annual window",
    (file) => {
      const raw = fs.readFileSync(path.join(articlesDir, file), "utf8");
      expect(wrongClaims(raw)).toEqual([]);
    },
  );

  it("finds no wrong framing anywhere in the article corpus", () => {
    const hits = allArticles(articlesDir).flatMap((file) => {
      const relative = path.relative(articlesDir, file);
      const excluded = price1Simify.get(relative);
      return wrongClaims(fs.readFileSync(file, "utf8"))
        .filter((sentence) => !excluded?.test(sentence))
        .map((sentence) => `${relative}: ${sentence.trim()}`);
    });
    expect(hits).toEqual([]);
  });
});
