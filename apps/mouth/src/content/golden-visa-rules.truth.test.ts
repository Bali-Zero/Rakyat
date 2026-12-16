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
const bare = (file: string) => withoutStamp(read(file)).replace(/\*/g, "");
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
const INVESTMENT_VEHICLES = group("golden-visa-investment-vehicles");
const LMI = group(
  "indonesia-golden-visa-for-foreign-investments-global-talents-lmi-consultancy",
);
const KITAP_GUIDE = group("kitap-permanent-residence-guide");
const PROPERTY_DOOR = group(
  "indonesias-golden-visa-opens-property-investment-door-for-foreigners",
  ["en", "id", "it"],
);
const LABUAN_BAJO = group(
  "menparekraf-golden-visa-tingkatkan-investasi-di-labuan-bajo-ntt-antara-news-yogyakarta-berita-terkini-yogyakarta",
);
const GCI: Article[] = (["en", "id", "it"] as Locale[]).map((locale) => ({
  locale,
  file: path.join(
    ARTICLES_DIR,
    "tax-legal",
    `indonesia-draws-the-line-gci-is-for-diaspora-golden-visa-is-for-investors${locale === "en" ? "" : `.${locale}`}.mdx`,
  ),
}));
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
const CITE = String.raw`(?:PP|GR|Peraturan Pemerintah(?:\s*\(PP\))?|Government Regulation|Regolamento (?:del Governo|Governativo)|R[eè]glement (?:du Gouvernement|gouvernemental)|Правительственного регламента|Постановлени[ея] Правительства)\s*(?:No\.?|Nomor|n\.|№)?\s*(?:42\s*(?:\/|Tahun\s*|of\s*|del\s*)2024|(?:39|37|59)\s*(?:\/|Tahun\s*|of\s*|del\s*)2021)`;
const WRONG_BASIS = new RegExp(
  `${CITE}[^|]{0,60}${GV}|${GV}[^|]{0,200}${CITE}`,
  "i",
);

const NUM = String.raw`(?:\d+(?:[.,]\d+)?|two|three|four|six|eight|nine|dua|tiga|empat|enam|delapan|due|tre|quattro|sei|otto|deux|trois|quatre|huit|дву[а-яё]*|тр[её][а-яё]*|четыр[а-яё]*|шести|восьми)`;
const UNIT = String.raw`\s*(?:months?|weeks?|working days|bulan|minggu|hari kerja|mesi|settimane|giorni lavorativi|mois|semaines|jours ouvrables|месяц|недел|рабочих дн)`;
const UNSOURCED_TIME = new RegExp(
  String.raw`(?<![\w.,-])` +
    NUM +
    String.raw`\s*(?:[-–—]|to|à|a|hingga|sampai|до)\s*` +
    NUM +
    UNIT +
    "|up to 9 months",
  "i",
);
const TOTAL_TIMELINE =
  /^\*\*(?:Total timeline|Total waktu|Tempistica totale|Délai total|Общий срок)/m;

// Run on bare(file): no stamp, no asterisks, not flat(file).
const MONTH_COLUMN = /^\|\s*(?:Month|Bulan|Mese|Mois|Месяц)(?=[\s|])/im;
const LAUNCH_YEAR =
  /(?:(?:launch|diluncurkan|meluncurkan|lanciat|lanc[ée]|запу[сщ])[^.|]{0,80}\b|(?:operational since|beroperasi sejak|operativ[oa] dal|op[ée]rationnel(?:le)? depuis|действ\S+ с)\s*)20(?:21|22|23|24)\b/i;
const MONTH_APPROVAL =
  /(?:three|four|five|six|nine)-month approval|persetujuan dalam (?:tiga|empat|lima|enam|sembilan) bulan|approvazione in (?:tre|quattro|cinque|sei|nove) mesi/i;
const LAUNCH_SPAN =
  /golden visa[^.|\n]{0,60}(?:\(?2023\s*[-–]\s*(?:present|sekarang|oggi|à aujourd)|\bdal 2023\b|\sс 2023 года)/i;
const SINCE_LAUNCH =
  /one year (?:later|review|verdict)|after (?:12 months|one year)(?! in Indonesia)|(?:setahun|satu tahun) kemudian|setelah (?:12 bulan|setahun|satu tahun)|dopo (?:12 mesi|un anno)(?! di soggiorno)|un anno dopo|anno dal lancio|après (?:12 mois|un an)\b|un an plus tard|год спустя|спустя 12 месяцев/i;
const WRONG_PRESIDENTIAL_BASIS =
  /(?:Perpres|Peraturan Presiden|Presidential Regulation|Regolamento Presidenziale|règlement présidentiel|Постановлени\S+ Президента)\s*(?:No\.?|Nomor|n\.|n°|№)?\s*(?:62\/2023|63\/2024)/i;
const FAST_TRACK =
  /fast[- ]track|jalur cepat|elaborazione accelerata|corsia preferenziale|traitement accéléré|voie rapide|ускоренн(?:ое|ая) (?:рассмотрение|обработка)|быстрый путь|premium processing track|jalur pemrosesan premium|corsia di elaborazione premium|voie de traitement premium|приоритетный тракт/i;
const WRONG_PASSPORT =
  /(?:passport|paspor|passaporto|passeport|паспорт)[^|\n]{0,80}?\b(?:18|24|36|60|120)\+?\s?(?:months?|bulan|mesi|mois|мес)|(18|24|60|120)\+? ?(months?|bulan|mesi|mois|месяц|мес)[^.|;]{0,40}(passport|paspor|passaporto|passeport|паспорт)|\b6\+ (months?|bulan|mois|мес\.?) min[^|]{0,40}\b(24|60)/i;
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
  const next = tail.slice(4).search(/^##\s/m);
  const section = next < 0 ? tail : tail.slice(0, next + 4);
  expect(section, "Golden Visa section is empty in " + file).toContain("|");
  return section;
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
    for (const { file } of [...INVESTMENT_VEHICLES, ...LMI, ...GCI]) {
      expect(fs.existsSync(file), file).toBe(true);
    }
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
    "$locale: $file has no month-by-month column",
    ({ file }) => {
      expect(bare(file)).not.toMatch(MONTH_COLUMN);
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
      expect(bare(file)).not.toMatch(WRONG_PASSPORT);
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

const IMMEDIATE =
  /immediate permanen|\| Immediate \(with|(?:izin tinggal tetap|menetap) segera|permanen\S+ immediata|permanen\S+ immédiate|немедленн\S+ (?:получить )?постоянный/i;

function chooseGoldenList(file: string): string {
  const raw = withoutStamp(read(file)).replace(/\*/g, "");
  const start = raw.search(
    /^(?:Choose|Pilih|Scegli il|Choisissez le|Выберите) Golden Visa/m,
  );
  expect(start, "Choose Golden Visa list missing in " + file).toBeGreaterThan(
    0,
  );
  return raw.slice(start, start + 600);
}

function kitapGoldenSection(file: string): string {
  const raw = withoutStamp(read(file)).replace(/\*/g, "");
  const start = raw.search(/^## .*Golden Visa/m);
  expect(start, "Golden Visa section missing in " + file).toBeGreaterThan(0);
  const tail = raw.slice(start + 3);
  const next = tail.search(/^### .*KITAP.*Golden Visa/m);
  expect(next, "comparison heading missing in " + file).toBeGreaterThan(0);
  return tail.slice(0, next);
}

describe("other articles that describe the Golden Visa", () => {
  it.each(KITAP_GUIDE)(
    "$locale: the KITAP guide gives no total time or launch year",
    ({ file }) => {
      const section = kitapGoldenSection(file);
      expect(section).not.toMatch(UNSOURCED_TIME);
      expect(section).not.toMatch(FAST_TRACK);
      expect(section).not.toMatch(LAUNCH_SPAN);
      expect(chooseGoldenList(file)).not.toMatch(FAST_TRACK);
      expect(bare(file)).not.toMatch(IMMEDIATE);
    },
  );

  it.each([...KITAP_GUIDE, ...PROPERTY_DOOR, ...LABUAN_BAJO])(
    "$locale: $file cites Permenkumham 22/2023",
    ({ file }) => {
      const text = flat(file);
      expect(text).not.toMatch(WRONG_BASIS);
      expect(text).not.toMatch(WRONG_PRESIDENTIAL_BASIS);
      expect(text).toMatch(/Permenkumham (?:No\. )?22(?:\/| Tahun )2023/i);
    },
  );

  it.each(UPDATES)(
    "$locale: the updates article counts no time since a launch",
    ({ file }) => {
      expect(flat(file)).not.toMatch(SINCE_LAUNCH);
      expect(flat(file)).not.toMatch(FAST_TRACK);
    },
  );
});

describe("Golden Visa launch year is not stated", () => {
  it.each([
    ...UPDATES,
    ...TICKET_350K,
    ...RULES_2026,
    ...E31B,
    ...INVESTMENT_VEHICLES,
    ...LMI,
    ...GCI,
  ])("$locale: $file has no launch year", ({ file }) => {
    expect(bare(file)).not.toMatch(LAUNCH_YEAR);
    expect(bare(file)).not.toMatch(MONTH_APPROVAL);
  });
});

const CORPUS_RULES: [string, RegExp][] = [
  ["launch year", LAUNCH_YEAR],
  ["launch span", LAUNCH_SPAN],
  ["time since launch", SINCE_LAUNCH],
  ["unsourced duration", UNSOURCED_TIME],
  ["month-long approval", MONTH_APPROVAL],
  ["fast track", FAST_TRACK],
  ["superseded basis", WRONG_BASIS],
  ["presidential basis", WRONG_PRESIDENTIAL_BASIS],
  ["passport longer than six months", WRONG_PASSPORT],
  ["old Golden Visa duration", WRONG_GOLDEN_LINE],
];

function goldenSentences(text: string): string[] {
  const golden = new RegExp(GV, "i");
  return text
    .split(/\n+|(?<=[.!?])\s+/)
    .filter((sentence) => golden.test(sentence));
}

describe("every sentence of the corpus that names the Golden Visa", () => {
  const files = (
    fs.readdirSync(ARTICLES_DIR, { recursive: true }) as string[]
  ).filter((name) => name.endsWith(".mdx"));

  it("reads the whole corpus", () => {
    expect(files.length).toBeGreaterThan(1000);
  });

  it.each(CORPUS_RULES)("states no %s", (_label, pattern) => {
    const hits = files.flatMap((name) =>
      goldenSentences(bare(path.join(ARTICLES_DIR, name)))
        .filter((sentence) => pattern.test(sentence))
        .map((sentence) => name + ": " + sentence.trim().slice(0, 160)),
    );
    expect(hits).toEqual([]);
  });
});

describe("reviewed guilt is caught and innocence spared", () => {
  const cases: [string, RegExp, string[], string[]][] = [
    [
      "time",
      UNSOURCED_TIME,
      [
        "Corporate applications: 4-6 months (not 1-2 months)",
        "Combined investments: 3-5 months",
        "Single vehicle (bonds): 3-4 months",
        "Wait 1-2 weeks",
        "Wait 1-3 weeks",
        "three to six months",
        "da tre a sei mesi",
        "tiga hingga enam bulan",
        "trois à six mois",
        "от трёх до шести месяцев",
      ],
      [
        "The visa stage takes five working days after the visa fee is paid",
        "Investment valid for 5-10 years",
      ],
    ],
    [
      "month column",
      MONTH_COLUMN,
      [
        "| Month 1-2 | Preparation |",
        "| Bulan 1-2 | Persiapan |",
        "| Mese 1-2 | Preparazione |",
        "| Mois 1-2 | Préparation |",
        "| Месяц 1-2 | Подготовка |",
      ],
      ["| Step | Preparation |", "| Langkah | Persiapan |"],
    ],
    [
      "passport",
      WRONG_PASSPORT,
      [
        "Paspor berlaku (min. 6+ bulan; 24+ bulan disarankan)",
        "Паспорт действителен (мин. 6+ мес.; 24+ мес. рекомендуется)",
        "Passport valid for 36 months",
      ],
      ["Passport: minimum 6 months (Imigrasi requirement)"],
    ],
    [
      "launch year",
      LAUNCH_YEAR,
      [
        "Indonesia launched its Golden Visa program in late 2024",
        "Indonesia meluncurkan program Golden Visa pada akhir 2024",
        "Indonesia ha lanciato il programma Golden Visa nel 2023",
        "L'Indonésie a lancé son Golden Visa en 2023",
        "Индонезия запустила программу в 2023 году",
      ],
      ["Indonesia's Golden Visa program grants long-term residence"],
    ],
    [
      "launch span",
      LAUNCH_SPAN,
      [
        "Indonesia's new Golden Visa (2023-present) offers an alternative path",
        "Golden Visa Indonesia yang baru (2023-sekarang) menawarkan",
        "Il nuovo Golden Visa indonesiano (dal 2023) offre",
        "Le nouveau Golden Visa d’Indonésie (2023-à aujourd’hui) offre",
        "Новая Golden Visa Индонезии, действующая с 2023 года, предлагает",
      ],
      ["Golden Visa rests on Permenkumham 22/2023"],
    ],
    [
      "since launch",
      SINCE_LAUNCH,
      [
        "Golden Visa 2026: One Year Later",
        "Setelah 12 bulan, kita memiliki cukup data",
        "# Golden Visa 2026: Satu Tahun Kemudian",
        "Analisis setelah satu tahun.",
        "Golden Visa 2026: Un anno dopo",
        "Après 12 mois, nous disposons de données",
        "Золотая виза 2026: год спустя",
      ],
      [
        "Total first year cost can reach $380,000-$420,000",
        "Il costo totale del primo anno",
        "Le coût total de la première année",
      ],
    ],
    [
      "presidential basis",
      WRONG_PRESIDENTIAL_BASIS,
      [
        "Perpres 63/2024 (Golden Visa)",
        "under Presidential Regulation No. 62/2023",
        "berdasarkan Peraturan Presiden No. 62/2023",
        "ai sensi del Regolamento Presidenziale n. 62/2023",
        "par le règlement présidentiel n° 62/2023",
        "с Постановлением Президента № 62/2023",
      ],
      ["UU No. 63 Tahun 2024", "Law 63/2024"],
    ],
    [
      "operational since",
      LAUNCH_YEAR,
      [
        "The Golden Visa, operational since 2024",
        "Golden Visa yang beroperasi sejak 2024",
        "Il Golden Visa, operativo dal 2024",
      ],
      ["The GCI has been open since January 2026"],
    ],
    [
      "month-long approval",
      MONTH_APPROVAL,
      [
        "a six-month approval",
        "persetujuan dalam enam bulan",
        "approvazione in sei mesi",
      ],
      ["a passport valid for at least six months"],
    ],
    [
      "premium track",
      FAST_TRACK,
      [
        "which carried its own premium processing track",
        "yang memiliki jalur pemrosesan premium tersendiri",
        "che aveva la propria corsia di elaborazione premium",
        "qui comportait sa propre voie de traitement premium",
        "имело свой собственный приоритетный тракт обработки",
      ],
      ["formally established premium service tiers"],
    ],
    [
      "time since arrival is not time since launch",
      SINCE_LAUNCH,
      ["After one year, the program shows modest adoption"],
      [
        "After one year in Indonesia you may renew",
        "Dopo un anno di soggiorno si può rinnovare",
      ],
    ],
    [
      "immediate permanence",
      IMMEDIATE,
      [
        "You want immediate permanent residence",
        "Anda menginginkan izin tinggal tetap segera",
        "Desideri una residenza permanente immediata",
        "Vous souhaitez une résidence permanente immédiate",
        "Вы хотите немедленно получить постоянный статус",
      ],
      ["You want a 5- or 10-year stay permit"],
    ],
    [
      "fast track",
      FAST_TRACK,
      [
        "Fast-track processing (3-6 months)",
        "Pemrosesan jalur cepat (3-6 bulan)",
        "elaborazione accelerata (3-6 mesi)",
        "Traitement accéléré (3-6 mois)",
        "ускоренное рассмотрение — 3–6 месяцев",
        "Критически важна ускоренная обработка",
        "Pemrosesan jalur cepat sangat penting",
      ],
      ["Work authorization, family inclusion"],
    ],
    [
      "basis",
      WRONG_BASIS,
      [
        "Golden Visa program, formally established under Government Regulation No. 59 of 2021",
        "Golden Visa Règlement gouvernemental 39/2021",
        "Золотая виза Постановление Правительства 39/2021",
        "Golden Visa under GR 39/2021",
        "Golden Visa Peraturan Pemerintah (PP) Nomor 39 Tahun 2021",
      ],
      ["Golden Visa rests on Permenkumham 22/2023"],
    ],
  ];
  for (const [name, pattern, guilty, innocent] of cases) {
    it.each(guilty)(`${name} catches: %s`, (text) => {
      expect(text).toMatch(pattern);
    });
    it.each(innocent)(`${name} spares: %s`, (text) => {
      expect(text).not.toMatch(pattern);
    });
  }
});

describe("official five-day visa stage remains present", () => {
  it.each([
    ...CASE_STUDIES,
    ...TIMELINE,
    ...VISA_AGENT,
    ...TICKET_350K,
    ...RULES_2026,
  ])("$locale: $file keeps the visa stage", ({ file }) => {
    expect(flat(file)).toMatch(VISA_STAGE);
  });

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
