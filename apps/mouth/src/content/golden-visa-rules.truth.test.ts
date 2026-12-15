import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

type Locale = "en" | "id" | "it" | "fr" | "ru";
type Article = { locale: Locale; file: string };

const LOCALES: Locale[] = ["en", "id", "it", "fr", "ru"];
const ARTICLES_DIR = process.env.ARTICLES_TEST_DIR
  ? path.resolve(process.env.ARTICLES_TEST_DIR)
  : path.join(process.cwd(), "src/content/articles");
const IMMIGRATION_DIR = path.join(ARTICLES_DIR, "immigration");

const fileOf = (slug: string, locale: Locale) =>
  path.join(
    IMMIGRATION_DIR,
    `${slug}${locale === "en" ? "" : `.${locale}`}.mdx`,
  );
const group = (slug: string, locales: Locale[] = LOCALES): Article[] =>
  locales.map((locale) => ({ locale, file: fileOf(slug, locale) }));
const read = (file: string) => fs.readFileSync(file, "utf8");
const withoutStamp = (text: string) => text.replace(/^source_sha256:.*$/m, "");
const flat = (file: string) =>
  withoutStamp(read(file)).replace(/\*/g, "").replace(/\s+/g, " ");

const UPDATES = group("golden-visa-2026-updates");
const CASE_STUDIES = group("golden-visa-case-studies-indonesia");
const TIMELINE = group("indonesia-visa-timeline-comparison");
const VISA_AGENT = group("visa-agent-vs-diy-indonesia");
const TICKET_350K = group(
  "indonesias-golden-visa-the-350k-ticket-to-long-term-residency",
  ["en", "id", "it"],
);
const RULES_2026 = group(
  "indonesias-golden-visa-what-the-2026-rules-mean-for-high-net-worth-investors",
  ["en", "id", "it"],
);
const E31B = group(
  "indonesias-golden-visa-now-covers-spouses-what-e31b-means-for-expat-families",
);
const COMPLETE_GUIDE = group("golden-visa-indonesia-complete-guide");
const ALL_TARGETS = [
  ...UPDATES,
  ...CASE_STUDIES,
  ...TIMELINE,
  ...VISA_AGENT,
  ...TICKET_350K,
  ...RULES_2026,
  ...E31B,
];

const GV = String.raw`(?:golden visa|visa emas|visa d['’]or|золот\S+ виз\S*)`;
const CITE = String.raw`(?:PP|Peraturan Pemerintah|Government Regulation|Regolamento (?:del Governo|Governativo)|R[eè]glement du Gouvernement|Правительственного регламента)\s*(?:No\.?|Nomor|n\.|№)?\s*(?:42\s*(?:\/|Tahun\s*|of\s*|del\s*)2024|(?:39|37)\s*(?:\/|Tahun\s*|of\s*|del\s*)2021)`;
const WRONG_BASIS = new RegExp(
  `${CITE}[^|]{0,60}${GV}|${GV}[^|]{0,200}${CITE}`,
  "i",
);

const TIME = String.raw`(?:3\s*[-–]\s*6|2\s*[-–]\s*4|4\s*[-–]\s*8|90\s*(?:[-–]|à)\s*120|14\s*(?:to|[-–]|hingga)\s*30|3 (?:à|a|to) 6|2 (?:à|a) 4|two to eight|due a otto|dua hingga delapan|up to 9 months)`;
const UNIT = String.raw`\s*(?:months?|weeks?|working days|bulan|minggu|hari kerja|mesi|settimane|giorni lavorativi|mois|semaines|jours ouvrables|месяц\S*|недел\S+|рабочих дн\S+)`;
const UNSOURCED_TIME = new RegExp(`${TIME}${UNIT}`, "i");
const TOTAL_TIMELINE =
  /^\*\*(?:Total timeline|Total waktu|Tempistica totale|Délai total|Общий срок)/m;

const WRONG_PASSPORT =
  /(passport|paspor|passaporto|passeport|паспорт)[^.|;]{0,80}?\b(18|24|60|120)\+? ?(months?|bulan|mesi|mois|месяц|мес)|(18|24|60|120)\+? ?(months?|bulan|mesi|mois|месяц|мес)[^.|;]{0,40}(passport|paspor|passaporto|passeport|паспорт)|\b6\+ (months?|bulan|mois|мес\.?) min[^|]{0,40}\b(24|60)/i;
const WRONG_GOLDEN_LINE =
  /golden visa[^\n]{0,70}90\s*(?:[-–]|à)\s*120|120[- ](?:day|дней|hari|giorni)[^\n]{0,30}golden visa|golden visa[^\n]{0,35}\b120[- ]?(?:day|дней|hari|giorni)/i;
const WRONG_GOLDEN_STAGE =
  /\d+\s*[-–]\s*\d+\s*(?:working|hari|giorni|jours|рабоч|days|дн)/i;
const VISA_STAGE =
  /(five|5) working days after the visa fee is paid|(lima|5) hari kerja setelah biaya visa dibayar|(cinque|5) giorni lavorativi dopo il pagamento della tassa visto|(cinq|5) jours ouvrables après paiement des frais de visa|(пять|5) рабочих дней после оплаты визового сбора/i;

function goldenSection(file: string): string {
  const raw = withoutStamp(read(file));
  const start = raw.search(/^### Golden Visa\b/m);
  expect(
    start,
    `Golden Visa section missing in ${file}`,
  ).toBeGreaterThanOrEqual(0);
  const tail = raw.slice(start);
  const next = tail.slice(1).search(/^##\s/m);
  return next < 0 ? tail : tail.slice(0, next + 1);
}

const SAMPLES: Record<
  "basis" | "time" | "passport" | "timeline",
  Record<Locale, { guilt: string; innocence: string }>
> = {
  basis: {
    en: {
      guilt:
        "Indonesia launched its Golden Visa program under Government Regulation No. 37 of 2021",
      innocence:
        "Golden Visa rests on Permenkumham 22/2023, as amended by Permenkumham 11/2024",
    },
    id: {
      guilt:
        "Program Visa Emas Indonesia diluncurkan di bawah Peraturan Pemerintah No. 39/2021",
      innocence:
        "Visa Emas diatur dalam Permenkumham Nomor 22 Tahun 2023 sebagaimana telah diubah dengan Permenkumham Nomor 11 Tahun 2024",
    },
    it: {
      guilt:
        "Il Golden Visa è stato introdotto ai sensi del Regolamento Governativo n. 39 del 2021",
      innocence:
        "Il Golden Visa è disciplinato dal Permenkumham 22/2023 come modificato dal Permenkumham 11/2024",
    },
    fr: {
      guilt:
        "Le Visa d’Or a été lancé sous le Règlement du Gouvernement No. 39/2021",
      innocence:
        "Le Visa d’Or est régi par le Permenkumham 22/2023 tel que modifié par le Permenkumham 11/2024",
    },
    ru: {
      guilt:
        "Золотая виза введена на основании Правительственного регламента № 39/2021",
      innocence:
        "Золотая виза регулируется Permenkumham 22/2023 в редакции Permenkumham 11/2024",
    },
  },
  time: {
    en: {
      guilt: "Processing takes 3-6 months",
      innocence:
        "The visa stage takes five working days after the visa fee is paid",
    },
    id: {
      guilt: "Pemrosesan memakan waktu 3-6 bulan",
      innocence:
        "Tahap visa memakan waktu lima hari kerja setelah biaya visa dibayar",
    },
    it: {
      guilt: "La procedura richiede 3-6 mesi",
      innocence:
        "La fase del visto richiede cinque giorni lavorativi dopo il pagamento della tassa visto",
    },
    fr: {
      guilt: "Délai de traitement moyen : 2 à 4 semaines",
      innocence:
        "L’étape du visa prend cinq jours ouvrables après paiement des frais de visa",
    },
    ru: {
      guilt: "Среднее время обработки: 2-4 недели",
      innocence:
        "Визовый этап занимает пять рабочих дней после оплаты визового сбора",
    },
  },
  passport: {
    en: {
      guilt: "Passport valid 60+ months for a 5-year Golden Visa",
      innocence:
        "Passport: minimum 6 months (Imigrasi requirement); better still, a passport that covers the whole permit duration",
    },
    id: {
      guilt: "Paspor berlaku 60+ bulan untuk Golden Visa 5 tahun",
      innocence:
        "Paspor: minimal 6 bulan (persyaratan Imigrasi); sebaiknya paspor yang mencakup seluruh masa izin tinggal",
    },
    it: {
      guilt: "Passaporto valido almeno 60 mesi per il Golden Visa",
      innocence:
        "Passaporto: minimo 6 mesi (requisito Imigrasi); meglio un passaporto che copra tutta la durata del permesso",
    },
    fr: {
      guilt: "Passeport valide pendant plus de 60 mois pour le Golden Visa",
      innocence:
        "Passeport : minimum 6 mois (exigence de l’Imigrasi) ; mieux vaut un passeport couvrant toute la durée du permis",
    },
    ru: {
      guilt: "Паспорт действителен не менее 60 месяцев для Golden Visa",
      innocence:
        "Паспорт: минимум 6 месяцев (требование Imigrasi); лучше паспорт, покрывающий весь срок действия разрешения",
    },
  },
  timeline: {
    en: {
      guilt: "Golden Visa takes 90-120 working days",
      innocence:
        "Golden Visa visa stage: 5 working days after the visa fee is paid",
    },
    id: {
      guilt: "Golden Visa membutuhkan 90-120 hari kerja",
      innocence:
        "Tahap visa Golden Visa: 5 hari kerja setelah biaya visa dibayar",
    },
    it: {
      guilt: "Golden Visa richiede 90-120 giorni lavorativi",
      innocence:
        "Fase del visto Golden Visa: 5 giorni lavorativi dopo il pagamento della tassa visto",
    },
    fr: {
      guilt: "Golden Visa prend 90 à 120 jours ouvrables",
      innocence:
        "Étape du visa Golden Visa : 5 jours ouvrables après paiement des frais de visa",
    },
    ru: {
      guilt: "Golden Visa занимает 90–120 рабочих дней",
      innocence:
        "Визовый этап Golden Visa: 5 рабочих дней после оплаты визового сбора",
    },
  },
};

describe("Golden Visa rule patterns", () => {
  const patterns = {
    basis: WRONG_BASIS,
    time: UNSOURCED_TIME,
    passport: WRONG_PASSPORT,
    timeline: WRONG_GOLDEN_LINE,
  };
  for (const [rule, pattern] of Object.entries(patterns)) {
    for (const locale of LOCALES) {
      const { guilt, innocence } =
        SAMPLES[rule as keyof typeof SAMPLES][locale];
      it(`${rule} catches ${locale} guilt`, () => {
        expect(guilt).toMatch(pattern);
      });
      it(`${rule} spares ${locale} innocence`, () => {
        expect(innocence).not.toMatch(pattern);
      });
    }
  }
});

describe("Golden Visa articles use the sourced legal basis", () => {
  it("finds every target file", () => {
    expect(ALL_TARGETS).toHaveLength(31);
    expect(ALL_TARGETS.filter(({ file }) => fs.existsSync(file))).toHaveLength(
      31,
    );
  });

  it.each(ALL_TARGETS)("$locale: $file has no false PP basis", ({ file }) => {
    expect(flat(file)).not.toMatch(WRONG_BASIS);
  });

  it.each([...TICKET_350K, ...RULES_2026, ...E31B])(
    "$locale: $file names Permenkumham 22/2023",
    ({ file }) => {
      expect(flat(file)).toMatch(/Permenkumham[^.]{0,24}22[^.]{0,12}2023/i);
    },
  );

  it.each(UPDATES)(
    "$locale: Golden Visa entity names the regulation",
    ({ file }) => {
      expect(read(file)).toContain(
        'name: "Permenkumham No. 22 Tahun 2023 sebagaimana diubah dengan Permenkumham No. 11 Tahun 2024 (Golden Visa)"',
      );
    },
  );
});

describe("Golden Visa articles carry no unsupported total duration", () => {
  it.each([...UPDATES, ...CASE_STUDIES, ...TICKET_350K, ...RULES_2026])(
    "$locale: $file has no unsupported duration",
    ({ file }) => {
      expect(flat(file)).not.toMatch(UNSOURCED_TIME);
    },
  );

  it.each(CASE_STUDIES)(
    "$locale: $file has no total journey line",
    ({ file }) => {
      expect(withoutStamp(read(file))).not.toMatch(TOTAL_TIMELINE);
    },
  );

  it.each([...TIMELINE, ...VISA_AGENT])(
    "$locale: $file has no 90-120 day Golden Visa line",
    ({ file }) => {
      expect(withoutStamp(read(file))).not.toMatch(WRONG_GOLDEN_LINE);
    },
  );

  it.each(TIMELINE)(
    "$locale: Golden Visa stages in $file have no duration range",
    ({ file }) => {
      expect(goldenSection(file)).not.toMatch(WRONG_GOLDEN_STAGE);
    },
  );
});

describe("Golden Visa passport requirement is six months", () => {
  it.each([...UPDATES, ...TICKET_350K])(
    "$locale: $file has no inflated passport validity",
    ({ file }) => {
      expect(flat(file)).not.toMatch(WRONG_PASSPORT);
    },
  );

  it.each(TIMELINE)(
    "$locale: Golden Visa section in $file has no inflated passport validity",
    ({ file }) => {
      expect(goldenSection(file).replace(/\s+/g, " ")).not.toMatch(
        WRONG_PASSPORT,
      );
    },
  );
});

describe("official five-day visa stage remains present", () => {
  it.each(UPDATES)(
    "$locale: updates article has the official stage",
    ({ file }) => {
      expect(flat(file)).toMatch(VISA_STAGE);
    },
  );

  it.each(COMPLETE_GUIDE)(
    "$locale: complete guide keeps the canonical stage",
    ({ file }) => {
      expect(flat(file)).toMatch(VISA_STAGE);
    },
  );
});
