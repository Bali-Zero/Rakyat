import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// AMDAL timing (lane veritas-3, rows fv-Q29 and fv-Q31). PP 22/2021
// art. 48 caps the government review at 50 working days from a complete file.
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
  "": /50 working days from a complete file/iu,
  ".id": /50 hari kerja sejak berkas dinyatakan lengkap/iu,
  ".it": /50 giorni lavorativi dal fascicolo completo/iu,
  ".fr": /50 jours ouvrables à partir d'un dossier complet/iu,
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
  /(?:3\s?[-–]\s?6|6\s?[-–]\s?12|12\s?[-–]\s?18|6\s?[-–]\s?18|4\s?[-–]\s?5|6\s?[-–]\s?8|3\s+(?:to|hingga|a|à)\s+12|от\s+3\s+до\s+12)\s+(?:months?|bulan|mesi|mois|месяц(?:ев|а)?)/iu;
const writtenMonthRange =
  /(?:three\s+(?:to|through)\s+six\s+months?|tiga\s+hingga\s+enam\s+bulan|da\s+tre\s+a\s+sei\s+mesi|de\s+trois\s+à\s+six\s+mois|от\s+тр[её]х\s+до\s+шести\s+месяц(?:ев|а)?)/iu;
const staleFortyFiveDayReview =
  /(?:AMDAL|Commission|Komisi|Commissione|Commission|Комисси)[^\n]{0,100}45\+?\s+(?:days?|hari|giorni|jours|дн(?:ей|я))/iu;
const staleCommitteeMonth =
  /(?:Assessment by committee|Penilaian oleh komite|Valutazione da parte del comitato|Évaluation par le comité|Оценка комитетом)[^\n]{0,80}1\s?[-–]\s?2\s+(?:months?|bulan|mesi|mois|месяц(?:ев|а)?)/iu;

const normalized = (text: string) => text.normalize("NFC").replace(/\*\*/g, "");

export const staleAmdalTiming = (unit: string) => {
  const text = normalized(unit);
  if (anyFinalAnchor.test(text)) return false;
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
      .filter(({ text }) => staleAmdalTiming(text))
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
      "The government review of an AMDAL takes at most 50 working days from a complete file; our estimate of the typical total is 3-6 months.",
    ],
    [
      "id",
      "AMDAL memerlukan tiga hingga enam bulan.",
      "Penilaian pemerintah atas AMDAL paling lama 50 hari kerja sejak berkas dinyatakan lengkap; estimasi total tipikal 3-6 bulan.",
    ],
    [
      "it",
      "Un AMDAL richiede da tre a sei mesi.",
      "L'esame governativo di un AMDAL dura al massimo 50 giorni lavorativi dal fascicolo completo; totale tipico stimato 3-6 mesi.",
    ],
    [
      "fr",
      "Un AMDAL prend de trois à six mois.",
      "L'examen gouvernemental d'un AMDAL dure 50 jours ouvrables à partir d'un dossier complet; total typique estimé 3 à 6 mois.",
    ],
    [
      "ru",
      "AMDAL занимает от трёх до шести месяцев.",
      "Государственная экспертиза AMDAL занимает не более 50 рабочих дней с момента признания комплекта документов полным; общий срок 3-6 месяцев.",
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

  it.each([
    "UKL-UPL takes 1-2 months.",
    "AMDAL costs IDR 50-200M.",
    "The baseline study takes 1-2 months.",
    "Factory setup takes 6-12 months.",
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
