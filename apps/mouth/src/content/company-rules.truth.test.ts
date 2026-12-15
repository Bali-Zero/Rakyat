import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const articles = process.env.ARTICLES_TEST_DIR
  ? path.resolve(process.env.ARTICLES_TEST_DIR)
  : path.join(process.cwd(), "src/content/articles");

const readArticle = (relative: string) =>
  fs.readFileSync(path.join(articles, relative), "utf8");

const walkMdx = (dir: string): string[] =>
  fs
    .readdirSync(dir, { withFileTypes: true })
    .flatMap((entry) => {
      const absolute = path.join(dir, entry.name);
      return entry.isDirectory()
        ? walkMdx(absolute)
        : entry.isFile() && entry.name.endsWith(".mdx")
          ? [absolute]
          : [];
    })
    .sort();

const wrongDirector =
  /(?:Requirements|Persyaratan|Exigences|Requisiti|Требования)[^\n]{0,120}(?:Indonesian director|direktur Indonesia|directeur indonésien|direttore indonesiano|индонезийский директор)|Minimal satu Direktur harus WNI/iu;

const wrongDomicile =
  /required by law to maintain a registered business address[^\n]{0,220}(?:Domicile Letter|SKDP)|diwajibkan oleh hukum untuk memiliki alamat usaha terdaftar[^\n]{0,220}SKDP|tenues par la loi de maintenir une adresse[^\n]{0,220}(?:Lettre de domiciliation|SKDP)|tenute per legge a mantenere un indirizzo commerciale[^\n]{0,220}(?:Lettera di Domicilio|SKDP)|обязаны по закону поддерживать зарегистрированный адрес[^\n]{0,220}SKDP|(?:SKDP|domicile letter|lettre de domicil\p{L}*|lettera di domicilio|surat (?:keterangan )?domisili|письм\p{L}* о домицил\p{L}*)[^.\n]{0,160}(?:annual renewal|renouvellement annuel|rinnovo annuale|perpanjangan tahunan|ежегодн\p{L}* продлен\p{L}*)|Know annual renewal procedure|Connaître la procédure de renouvellement annuel|Знать ежегодную процедуру|most expire annually/iu;

const wrongOssDocumentCount =
  /(?:four core documents|empat dokumen inti|quattro documenti principali|quatre documents principaux|четыре основных документа)[^\n]{0,520}SKDU/iu;

const wrongPp28Update =
  /PP 28\/2025[^.\n]{0,80}(?:aggiorna ma non sostituisce|memperbarui, tetapi tidak sepenuhnya menggantikan|updates but does not (?:fully )?replace|обновляет, но не полностью заменяет|met à jour mais ne remplace pas)/iu;

const pp5AsCurrent =
  /(?:current|saat ini|attual\p{L}*|actuel\p{L}*|действующ\p{L}*)[^.\n()]{0,60}\((?:PP|GR) ?5\/2021\)|PP 5\/2021[^.\n]{0,30}(?:governs|is in force|è in vigore|berlaku saat ini)/iu;

const historicalPp5 =
  /replaced|abrogat|sostitu|menggantikan|mencabut|remplac|замен|отмен|successor|previous|since/iu;

const wrongPp5 = (line: string) =>
  wrongPp28Update.test(line) ||
  (pp5AsCurrent.test(line) && !historicalPp5.test(line));

const locales = ["en", "id", "it", "fr", "ru"] as const;
const suffix = { en: "", id: ".id", it: ".it", fr: ".fr", ru: ".ru" };

const hospitalityExpected = {
  en: "- Requirements: IDR 2.5B paid-up + IDR 10B total investment",
  id: "- Persyaratan: modal disetor IDR 2,5B + total investasi IDR 10B",
  it: "- Requisiti: IDR 2,5B versati + IDR 10B di investimento totale",
  fr: "- Exigences : IDR 2,5B libérés + IDR 10B d’investissement total",
  ru: "- Требования: IDR 2.5B оплаченного капитала + IDR 10B общих инвестиций.",
};

const ptPmaExpected = {
  en: "The one director role closed to foreigners is the personnel director (PP 34/2021 art. 11(1); Kepmenaker 349/2019); Company Law art. 93 sets no nationality requirement.",
  id: "Satu-satunya jabatan direktur yang tertutup bagi orang asing adalah direktur personalia (PP 34/2021 Pasal 11 ayat (1); Kepmenaker 349/2019); Pasal 93 UU Perseroan Terbatas tidak menetapkan persyaratan kewarganegaraan.",
  it: "L’unico ruolo di direttore precluso agli stranieri è quello di direttore del personale (PP 34/2021 art. 11(1); Kepmenaker 349/2019); l’art. 93 della Legge sulle società non fissa alcun requisito di cittadinanza.",
};

const virtualOfficeExpected = {
  en: "A Domicile Letter, known as Surat Keterangan Domisili Perusahaan or SKDP, is not required by law, but some banks and offices ask for it.",
  id: "Surat Keterangan Domisili Perusahaan atau SKDP tidak diwajibkan oleh hukum, tetapi sebagian bank dan kantor masih memintanya.",
  it: "La Lettera di Domicilio, conosciuta come Surat Keterangan Domisili Perusahaan o SKDP, non è obbligatoria per legge, ma alcune banche e uffici la richiedono.",
  fr: "La lettre de domiciliation, connue sous le nom de Surat Keterangan Domisili Perusahaan ou SKDP, n'est pas exigée par la loi, mais certaines banques et administrations la demandent.",
  ru: "Surat Keterangan Domisili Perusahaan (SKDP, справка о домициле) не требуется по закону, но некоторые банки и ведомства её запрашивают.",
};

const domicileChecklistExpected = {
  en: 'description: "Not required by law, but some banks and offices ask for it"',
  id: 'description: "Not required by law, but some banks and offices ask for it"',
  it: 'description: "Not required by law, but some banks and offices ask for it"',
  fr: 'description: "Non exigée par la loi, mais certaines banques et administrations la demandent"',
  ru: 'description: "Не требуется по закону, но некоторые банки и ведомства её запрашивают"',
};

const nibExpected = {
  en: 'description: "Only if a bank or office asks for it (not required by law)"',
  id: 'description: "Hanya jika bank atau kantor memintanya (tidak wajib menurut hukum)"',
  it: 'description: "Solo se una banca o un ufficio la richiede (non obbligatoria per legge)"',
  fr: 'description: "Seulement si une banque ou une administration la demande (non exigée par la loi)"',
  ru: 'description: "Только если её запрашивает банк или ведомство (по закону не требуется)"',
};

const portalExpected = {
  en: "three core documents in digital format",
  id: "tiga dokumen inti dalam format digital",
  it: "tre documenti principali in formato digitale",
  fr: "trois documents principaux au format numérique",
  ru: "три основных документа в цифровом формате",
};

const pp28Expected = {
  en: "PP 28/2025 repealed PP 5/2021 (art. 550(b)).",
  id: "PP 28/2025 mencabut PP 5/2021 (Pasal 550 huruf b).",
  it: "il PP 28/2025 ha abrogato il PP 5/2021 (art. 550, lett. b).",
  fr: "le PP 28/2025 a abrogé le PP 5/2021 (art. 550, lettre b).",
  ru: "PP 28/2025 отменил PP 5/2021 (ст. 550, п. b).",
};

type ChangedCase = {
  file: string;
  expected: string;
  exactLine?: boolean;
};

const changedCases: ChangedCase[] = [
  ...locales.map((locale) => ({
    file: `business/kbli-2025-hospitality-villa-hotel-bali-investment-guide${suffix[locale]}.mdx`,
    expected: hospitalityExpected[locale],
    exactLine: true,
  })),
  {
    file: "immigration/bali-opens-new-dining-frontiers-march-2026s-restaurant-wave.id.mdx",
    expected: "Tidak ada syarat umum bahwa Direktur harus WNI.",
  },
  ...(["en", "id", "it"] as const).map((locale) => ({
    file: `business/pt-pma-2026-foreign-company-setup-rules${suffix[locale]}.mdx`,
    expected: ptPmaExpected[locale],
  })),
  ...locales.map((locale) => ({
    file: `business_regulations/virtual-offices-for-pt-pma-what-indonesias-address-rules-actually-require${suffix[locale]}.mdx`,
    expected: virtualOfficeExpected[locale],
  })),
  ...locales.map((locale) => ({
    file: `business/company-domicile-guide${suffix[locale]}.mdx`,
    expected: domicileChecklistExpected[locale],
  })),
  ...locales.map((locale) => ({
    file: `business/nib-oss-guide${suffix[locale]}.mdx`,
    expected: nibExpected[locale],
  })),
  ...locales.map((locale) => ({
    file: `business_regulations/indonesias-2026-oss-portal-makes-nib-registration-fully-digital${suffix[locale]}.mdx`,
    expected: portalExpected[locale],
  })),
  ...(["en", "id", "it"] as const).map((locale) => ({
    file: `immigration/indonesia-investor-kitas-the-complete-immigration-playbook-for-2025${suffix[locale]}.mdx`,
    expected:
      "domicile letter from the landlord or building management is current, if your immigration office or bank asks for one (it is not required by law)",
  })),
  ...locales.map((locale) => ({
    file: `business/oss-registration-guide${suffix[locale]}.mdx`,
    expected: pp28Expected[locale],
  })),
];

describe("company-law detector fixtures cover every article language", () => {
  const fixtures = [
    {
      locale: "en",
      directorBad: "Requirements: investment, Indonesian director",
      directorGood: "Option 1: Appoint an Indonesian Director",
      domicileBad: "A Domicile Letter typically requires annual renewal.",
      domicileGood: "The bank requires a domicile letter for this account.",
      ppBad:
        "PP 28/2025 updates but does not fully replace the previous rules.",
      ppGood: "PP 5/2021 was replaced by PP 28/2025.",
    },
    {
      locale: "id",
      directorBad: "Persyaratan: investasi, direktur Indonesia",
      directorGood: "Opsi 1: Menunjuk Direktur Indonesia",
      domicileBad: "Surat Keterangan Domisili memerlukan perpanjangan tahunan.",
      domicileGood: "Bank meminta surat domisili untuk rekening ini.",
      ppBad:
        "PP 28/2025 memperbarui, tetapi tidak sepenuhnya menggantikan aturan sebelumnya.",
      ppGood: "PP 5/2021 telah digantikan oleh PP 28/2025.",
    },
    {
      locale: "it",
      directorBad: "Requisiti: investimento, direttore indonesiano",
      directorGood: "Opzione 1: nominare un direttore indonesiano",
      domicileBad: "La lettera di domicilio richiede un rinnovo annuale.",
      domicileGood:
        "La banca richiede una lettera di domicilio per questo conto.",
      ppBad:
        "PP 28/2025 aggiorna ma non sostituisce completamente le regole precedenti.",
      ppGood: "Il PP 5/2021 è stato sostituito dal PP 28/2025.",
    },
    {
      locale: "fr",
      directorBad: "Exigences : investissement, directeur indonésien",
      directorGood: "Option 1 : nommer un directeur indonésien",
      domicileBad:
        "La lettre de domiciliation nécessite un renouvellement annuel.",
      domicileGood:
        "La banque exige une lettre de domiciliation pour ce compte.",
      ppBad:
        "Le PP 28/2025 met à jour mais ne remplace pas complètement les règles précédentes.",
      ppGood: "Le PP 5/2021 a été remplacé par le PP 28/2025.",
    },
    {
      locale: "ru",
      directorBad: "Требования: инвестиции, индонезийский директор",
      directorGood: "Вариант 1: назначить индонезийского директора",
      domicileBad: "Письмо о домициле требует ежегодного продления.",
      domicileGood: "Банк запрашивает письмо о домициле для этого счёта.",
      ppBad:
        "PP 28/2025 обновляет, но не полностью заменяет предыдущие правила.",
      ppGood: "PP 5/2021 был заменён PP 28/2025.",
    },
  ];

  it.each(fixtures)(
    "$locale rejects guilty and spares innocent phrases",
    (f) => {
      expect(wrongDirector.test(f.directorBad)).toBe(true);
      expect(wrongDirector.test(f.directorGood)).toBe(false);
      expect(wrongDomicile.test(f.domicileBad)).toBe(true);
      expect(wrongDomicile.test(f.domicileGood)).toBe(false);
      expect(wrongPp5(f.ppBad)).toBe(true);
      expect(wrongPp5(f.ppGood)).toBe(false);
    },
  );
});

describe("every corrected article carries its replacement", () => {
  it("covers every corrected article exactly once", () => {
    expect(new Set(changedCases.map(({ file }) => file)).size).toBe(
      changedCases.length,
    );
  });

  it.each(changedCases)("$file", ({ file, expected, exactLine }) => {
    const raw = readArticle(file);
    if (exactLine) {
      expect(raw.split("\n")).toContain(expected);
    } else {
      expect(raw).toContain(expected);
    }
  });
});

describe("domicile checklist entries are advisory, not legally required", () => {
  const checklistFiles = locales.flatMap((locale) => [
    `business/company-domicile-guide${suffix[locale]}.mdx`,
    `business/nib-oss-guide${suffix[locale]}.mdx`,
  ]);

  it.each(checklistFiles)("%s", (file) => {
    const block = readArticle(file).match(
      /id: "domicile"[\s\S]*?(?=\n\s*\{\n\s*id: "|\n\s*\],)/u,
    )?.[0];
    expect(block, `missing domicile checklist block in ${file}`).toBeDefined();
    expect(block).not.toMatch(/required:\s*true/u);
    expect(block).toMatch(/required:\s*false/u);
  });
});

it("scans the complete article corpus for all three retired claims", () => {
  const violations = walkMdx(articles).flatMap((file) =>
    fs
      .readFileSync(file, "utf8")
      .split("\n")
      .flatMap((line, index) => {
        const rules = [
          ["director", wrongDirector.test(line)],
          ["domicile", wrongDomicile.test(line)],
          ["oss-document-count", wrongOssDocumentCount.test(line)],
          ["pp5-current", wrongPp5(line)],
        ] as const;
        return rules
          .filter(([, matched]) => matched)
          .map(
            ([rule]) =>
              `${path.relative(articles, file)}:${index + 1} [${rule}] ${line}`,
          );
      }),
  );

  expect(violations).toEqual([]);
});
