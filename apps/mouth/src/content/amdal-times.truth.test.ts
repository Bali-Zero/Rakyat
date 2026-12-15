import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// AMDAL timing (lane veritas-3, rows fv-Q29 and fv-Q31). PP 22/2021
// art. 48 caps the government review at 50 working days from the file being
// declared complete.
// The owner-set estimate for the typical total is 3-6 months, or 6-12 months
// or more for large projects. Stage durations, AMDAL costs and UKL-UPL
// durations are outside this decision and must keep passing.
// ARTICLES_TEST_DIR points the same checks at another revision's article tree.
const root = process.env.ARTICLES_TEST_DIR
  ? path.resolve(process.env.ARTICLES_TEST_DIR)
  : path.join(process.cwd(), "src/content/articles");

const locales = ["", ".id", ".it", ".fr", ".ru"] as const;
type Locale = (typeof locales)[number];

const touched = [
  ["business", "business-licenses-overview"],
  ["business", "environmental-permits"],
  ["business", "kbli-2025-construction-building"],
  ["business", "kbli-2025-environmental-permits-amdal"],
  ["business", "kbli-2025-future-proofing-flexibility"],
  ["business", "kbli-2025-green-economy-waste"],
  ["business", "kbli-2025-hospitality-villa-hotel-bali-investment-guide"],
  ["business", "kbli-2025-license-permit-requirements"],
  ["business", "kbli-2025-manufacturing-production"],
  ["business", "kbli-2025-real-estate-property-investment-bali-2026"],
  ["business", "manufacturing-business-guide"],
  ["business", "pt-pma-first-year-compliance"],
  [
    "immigration",
    "inside-komodos-last-village-life-on-the-edge-of-a-world-heritage-zone",
  ],
] as const;

const files = touched.flatMap(([section, slug]) =>
  locales.map((locale) => ({
    locale,
    rel: path.join(section, `${slug}${locale}.mdx`),
  })),
);

const finalAnchors: Record<Locale, RegExp> = {
  "": /50 working days from the file being declared complete/iu,
  ".id": /50 hari kerja sejak berkas dinyatakan lengkap/iu,
  ".it": /50 giorni lavorativi dal fascicolo dichiarato completo/iu,
  ".fr":
    /50 jours ouvrables (?:max\. |au maximum )?à partir du dossier déclaré complet/iu,
  ".ru": /50 рабочих дней с момента признания комплекта документов полным/iu,
};

const englishAnchor = finalAnchors[""];
const anyFinalAnchor = new RegExp(
  Object.values(finalAnchors)
    .map((r) => r.source)
    .join("|"),
  "iu",
);
const fiftyDays =
  /50 (?:working days|hari kerja|giorni lavorativi|jours ouvrables|рабочих дней)/iu;
const amdal = /\bAMDAL\b/iu;
const numericMonthRange =
  /(?<!\d)(?:3|4|6|12)(?:\s?[-–]\s?|\s+(?:to|hingga|sampai|a|à|до)\s+)(?:5|6|8|12|18)\s+(?:months?|bulan|mesi|mois|месяц(?:ев|а)?)|(?<!\d)\d{1,2}\s+(?:months?|bulan|mesi|mois|месяц(?:ев|а)?)\s+minimum|(?:minimal|almeno|minimo di|минимум)\s+\d{1,2}\s+(?:bulan|mesi|месяц(?:ев|а)?)/iu;
const writtenMonthRange =
  /(?:three\s+(?:to|through)\s+six\s+months?|six\s+to\s+twelve\s+months?|tiga\s+hingga\s+enam\s+bulan|da\s+tre\s+a\s+sei\s+mesi|de\s+trois\s+à\s+six\s+mois|от\s+тр[её]х\s+до\s+шести\s+месяц(?:ев|а)?)/iu;
const formula =
  /50 (?:working days from the file being declared complete|hari kerja sejak berkas dinyatakan lengkap|giorni lavorativi dal fascicolo dichiarato completo|jours ouvrables (?:max\. |au maximum )?à partir du dossier déclaré complet|рабочих дней с момента признания комплекта документов полным)[^\n|]*?(?:3\s?[-–]\s?6\s+(?:months?|bulan|mesi|месяц(?:ев|а)?)|3\s+à\s+6\s+mois)(?:[^.\n|]*(?:large projects|proyek besar|grandi progetti|grands projets|и более(?: для крупных проектов)?))?/giu;
const familyArticle =
  /(?:^|\/)(?:environmental-permits|kbli-2025-environmental-permits-amdal)(?:\.(?:id|it|fr|ru))?\.mdx$/u;
const familyStaleTiming =
  /\bTime:\s*["“]?6\s?[-–]\s?12\s+(?:months?|bulan|mesi|mois|месяц(?:ев|а)?)|(?:Timeline|Jangka waktu|Tempistiche|Calendrier|Сроки)\s*:\s*3\s?[-–]\s?6\s+(?:months?|bulan|mesi|mois|месяц(?:ев|а)?)|(?:Total|Totale|Итого)\s*:\s*4\s?[-–]\s?5\s+(?:months?|bulan|mesi|mois|месяц(?:ев|а)?)|(?:Project delays|Penundaan proyek|Ritardi del progetto|Retards du projet|Задержки проекта)[^\n]{0,30}6\s?[-–]\s?12\s+(?:months?|bulan|mesi|mois|месяц(?:ев|а)?)/iu;
const unrelatedAmdalMention = /\bAMDAL (?:included|is a separate file)\b/iu;
const staleFortyFiveDayReview =
  /(?:AMDAL|Commission|Komisi|Commissione|Commission|Комисси)[^\n]{0,100}45\+?\s+(?:days?|hari|giorni|jours|дн(?:ей|я))/iu;
const staleCommitteeMonth =
  /(?:Assessment by committee|Penilaian oleh komite|Valutazione da parte del comitato|Évaluation par le comité|Оценка комитетом)[^\n]{0,80}1\s?[-–]\s?2\s+(?:months?|bulan|mesi|mois|месяц(?:ев|а)?)/iu;

const normalized = (text: string) => text.normalize("NFC").replace(/\*\*/g, "");

export const staleAmdalTiming = (unit: string, rel = "") => {
  const text = normalized(unit);
  if (unrelatedAmdalMention.test(text)) return false;
  if (anyFinalAnchor.test(text)) {
    return text
      .replace(formula, "")
      .split(/(?<=[.!?])\s+/)
      .some(
        (sentence) =>
          amdal.test(sentence) &&
          (numericMonthRange.test(sentence) ||
            writtenMonthRange.test(sentence)),
      );
  }
  if (familyArticle.test(rel) && familyStaleTiming.test(text)) return true;
  if (fiftyDays.test(text) && amdal.test(text)) return true;
  if (
    amdal.test(text) &&
    (numericMonthRange.test(text) || writtenMonthRange.test(text))
  ) {
    return true;
  }
  return staleFortyFiveDayReview.test(text) || staleCommitteeMonth.test(text);
};

const walk = (dir: string): string[] =>
  fs
    .readdirSync(dir, { withFileTypes: true })
    .flatMap((entry) =>
      entry.isDirectory()
        ? walk(path.join(dir, entry.name))
        : entry.name.endsWith(".mdx")
          ? [path.join(dir, entry.name)]
          : [],
    );

const units = (text: string) => {
  const lines = normalized(text).split("\n");
  return lines.flatMap((line, index) => {
    if (!line.trim()) return [];
    const next = lines[index + 1]?.trim();
    return [
      { line: index + 1, text: line },
      ...(next ? [{ line: index + 1, text: `${line} ${next}` }] : []),
    ];
  });
};

const scanCorpus = () =>
  walk(root).flatMap((file) =>
    units(fs.readFileSync(file, "utf8"))
      .filter(({ text }) => staleAmdalTiming(text, path.relative(root, file)))
      .map(
        ({ line, text }) =>
          `${path.relative(root, file)}:${line}: ${text.trim().slice(0, 180)}`,
      ),
  );

describe("AMDAL timing detector", () => {
  const cases: [string, string, string][] = [
    [
      "en",
      "An AMDAL takes three to six months.",
      "The government review of an AMDAL takes at most 50 working days from the file being declared complete; our estimate of the typical total is 3-6 months.",
    ],
    [
      "id",
      "AMDAL memerlukan tiga hingga enam bulan.",
      "Penilaian pemerintah atas AMDAL paling lama 50 hari kerja sejak berkas dinyatakan lengkap; estimasi kami untuk total tipikal 3-6 bulan.",
    ],
    [
      "it",
      "Un AMDAL richiede da tre a sei mesi.",
      "L'esame governativo di un AMDAL dura al massimo 50 giorni lavorativi dal fascicolo dichiarato completo; totale tipico, nostra stima, 3-6 mesi.",
    ],
    [
      "fr",
      "Un AMDAL prend de trois à six mois.",
      "L'examen gouvernemental d'un AMDAL dure 50 jours ouvrables à partir du dossier déclaré complet ; total typique, selon notre estimation, 3 à 6 mois.",
    ],
    [
      "ru",
      "AMDAL занимает от трёх до шести месяцев.",
      "Государственная экспертиза AMDAL занимает не более 50 рабочих дней с момента признания комплекта документов полным; типичный общий срок, по нашей оценке, 3-6 месяцев.",
    ],
  ];

  it.each(cases)("flags a written-number claim in %s", (_language, guilty) => {
    expect(staleAmdalTiming(guilty)).toBe(true);
  });

  it.each(cases)(
    "spares the decided formula in %s",
    (_language, _guilty, innocent) => {
      expect(staleAmdalTiming(innocent)).toBe(false);
    },
  );

  const numericCases: [string, string, string][] = [
    [
      "en",
      "An AMDAL takes 6 to 12 months.",
      "The factory build takes 6 to 12 months.",
    ],
    [
      "id",
      "AMDAL memerlukan 6 hingga 12 bulan.",
      "Pembangunan pabrik memerlukan 6 hingga 12 bulan.",
    ],
    [
      "it",
      "Un AMDAL richiede da 6 a 12 mesi.",
      "La costruzione della fabbrica richiede da 6 a 12 mesi.",
    ],
    [
      "fr",
      "Un AMDAL prend de 6 à 12 mois.",
      "La construction de l'usine prend de 6 à 12 mois.",
    ],
    [
      "ru",
      "AMDAL занимает от 6 до 12 месяцев.",
      "Строительство завода занимает от 6 до 12 месяцев.",
    ],
  ];

  it.each(numericCases)(
    "flags a numeric-range AMDAL claim in %s",
    (_language, guilty) => {
      expect(staleAmdalTiming(guilty)).toBe(true);
    },
  );

  it.each(numericCases)(
    "spares a numeric range unrelated to AMDAL in %s",
    (_language, _guilty, innocent) => {
      expect(staleAmdalTiming(innocent)).toBe(false);
    },
  );

  const formulaResidueCases: [string, string, string][] = [
    [
      "en",
      "Government review is 50 working days from the file being declared complete; our estimated typical total is 3-6 months, 6-12 or more for large projects. An AMDAL typically takes 12-18 months.",
      cases[0][2],
    ],
    [
      "id",
      "Penilaian pemerintah paling lama 50 hari kerja sejak berkas dinyatakan lengkap; estimasi kami untuk total tipikal 3-6 bulan, 6-12 bulan atau lebih untuk proyek besar. AMDAL biasanya memerlukan 12-18 bulan.",
      cases[1][2],
    ],
    [
      "it",
      "L'esame governativo dura 50 giorni lavorativi dal fascicolo dichiarato completo; totale tipico, nostra stima, 3-6 mesi, 6-12 o più per i grandi progetti. Un AMDAL richiede in genere 12-18 mesi.",
      cases[2][2],
    ],
    [
      "fr",
      "L'examen gouvernemental dure 50 jours ouvrables à partir du dossier déclaré complet ; total typique, selon notre estimation, 3 à 6 mois, 6 à 12 mois ou plus pour les grands projets. Un AMDAL prend généralement 12 à 18 mois.",
      cases[3][2],
    ],
    [
      "ru",
      "Государственная экспертиза занимает 50 рабочих дней с момента признания комплекта документов полным; типичный общий срок, по нашей оценке, 3-6 месяцев, 6-12 месяцев и более для крупных проектов. AMDAL обычно занимает 12-18 месяцев.",
      cases[4][2],
    ],
  ];

  it.each(formulaResidueCases)(
    "flags a stale claim after the decided formula in %s",
    (_language, guilty) => {
      expect(staleAmdalTiming(guilty)).toBe(true);
    },
  );

  it.each(formulaResidueCases)(
    "spares the formula with no stale residue in %s",
    (_language, _guilty, innocent) => {
      expect(staleAmdalTiming(innocent)).toBe(false);
    },
  );

  const familyCases: [string, string, string, string][] = [
    [
      "en",
      "business/environmental-permits.mdx",
      'Time: "6-12 months"',
      'Time: "Depends on the project"',
    ],
    [
      "id",
      "business/environmental-permits.id.mdx",
      'Time: "6-12 bulan"',
      'Time: "Tergantung proyek"',
    ],
    [
      "it",
      "business/environmental-permits.it.mdx",
      'Time: "6-12 mesi"',
      'Time: "A seconda del progetto"',
    ],
    [
      "fr",
      "business/environmental-permits.fr.mdx",
      'Time: "6-12 mois"',
      'Time: "Selon le projet"',
    ],
    [
      "ru",
      "business/environmental-permits.ru.mdx",
      'Time: "6-12 месяцев"',
      'Time: "Зависит от проекта"',
    ],
  ];

  it.each(familyCases)(
    "flags a legacy family phrase in %s",
    (_language, rel, guilty) => {
      expect(staleAmdalTiming(guilty, rel)).toBe(true);
    },
  );

  it.each(familyCases)(
    "spares the corrected family phrase in %s",
    (_language, rel, _guilty, innocent) => {
      expect(staleAmdalTiming(innocent, rel)).toBe(false);
    },
  );

  it.each([
    "UKL-UPL takes 1-2 months.",
    "AMDAL costs IDR 50-200M.",
    "The baseline study takes 1-2 months.",
    "Factory setup takes 6-12 months.",
    "The whole factory project takes 6-12 months, AMDAL included.",
    "PBG and SLF take 3-6 months; an AMDAL is a separate file.",
    "50 working days once the file is declared complete.",
  ])("spares an out-of-scope statement: %s", (innocent) => {
    expect(staleAmdalTiming(innocent)).toBe(false);
  });
});

describe("every AMDAL timing article carries the decided formula", () => {
  it.each(files)("$rel", ({ locale, rel }) => {
    const text = fs.readFileSync(path.join(root, rel), "utf8");
    const localOrEnglish =
      locale === ""
        ? englishAnchor
        : new RegExp(
            `${finalAnchors[locale].source}|${englishAnchor.source}`,
            "iu",
          );
    expect(text).toMatch(localOrEnglish);
  });
});

describe("the whole article corpus has no stale AMDAL timing claim", () => {
  it("scans every MDX article in every directory", () => {
    expect(walk(root).length).toBeGreaterThan(files.length);
    expect(scanCorpus()).toEqual([]);
  });
});
