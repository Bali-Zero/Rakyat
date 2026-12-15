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

const negatedRule =
  /not required|\bno\b|tidak ada|tidak berlaku|nessun|non è|n'est pas|aucun|не требуется/iu;

const sentenceViolates = (line: string, claim: RegExp) =>
  line
    .split(/[.;]/u)
    .some((sentence) => claim.test(sentence) && !negatedRule.test(sentence));

const directorClaim =
  /(?:Requirements|Persyaratan|Exigences|Requisiti|Требования)[^;\n]{0,120}(?:Indonesian director|direktur Indonesia|directeur indonésien|direttore indonesiano|индонезийский директор)|Minimal satu Direktur harus WNI|Every PT PMA must appoint an Indonesian director|At least one director must be an Indonesian citizen|(?:direktur|direttori|directors|directeurs|директор\p{L}*|komisaris|commissari|commissioners|commissaires|комиссар\p{L}*)[^.;\n]{0,40}(?:salah satunya|di cui uno|one of whom|dont un|один из которых)[^.;\n]{0,40}(?:warga negara Indonesia|berkewarganegaraan Indonesia|WNI|cittadino indonesiano|Indonesian (?:citizen|national)|indonésien|гражданин\p{L}* Индонезии)/iu;

const wrongDirector = (line: string) => sentenceViolates(line, directorClaim);

const domicileClaim =
  /required by law to maintain a registered business address[^;\n]{0,220}(?:Domicile Letter|SKDP)|diwajibkan oleh hukum untuk memiliki alamat usaha terdaftar[^;\n]{0,220}SKDP|tenues par la loi de maintenir une adresse[^;\n]{0,220}(?:Lettre de domiciliation|SKDP)|tenute per legge a mantenere un indirizzo commerciale[^;\n]{0,220}(?:Lettera di Domicilio|SKDP)|обязаны по закону поддерживать зарегистрированный адрес[^;\n]{0,220}SKDP|(?:SKDP|domicile letter|lettre de domicil\p{L}*|lettera di domicilio|surat (?:keterangan )?domisili|письм\p{L}* о домицил\p{L}*)[^.;\n]{0,160}(?:annual renewal|renouvellement annuel|rinnovo annuale|perpanjangan tahunan|ежегодн\p{L}* продлен\p{L}*|most expire annually)|SKDP[^.;\n]{0,80}perlu diperpanjang setiap tahun|Know annual renewal procedure|Connaître la procédure de renouvellement annuel|Знать ежегодную процедуру/iu;

const wrongDomicile = (line: string) => sentenceViolates(line, domicileClaim);

const wrongRegisteredAddress = /required by law to maintain a registere/iu;

const skduClaim =
  /SKDU (?:must be collected|harus diambil|deve essere ritirato|doit être recueilli|должен быть получен)|(?:obtain the|obtenez le|получите) SKDU/iu;

const wrongSkdu = (line: string) => sentenceViolates(line, skduClaim);

const nibDomicileClaim =
  /Match domicile letter|(?:Sesuaikan|Perbarui) dengan surat domisili|Corrispondi alla lettera di domicilio|Correspondre à la lettre de domicile|Соответствие письму о домициле/iu;

const wrongNibDomicile = (line: string) =>
  sentenceViolates(line, nibDomicileClaim);

const wrongOssDocumentCount =
  /(?:four core documents|empat dokumen inti|quattro documenti principali|quatre documents principaux|четыре основных документа)[^\n]{0,520}SKDU/iu;

const wrongPp28Update =
  /PP 28\/2025[^.\n]{0,80}(?:aggiorna ma non sostituisce|memperbarui, tetapi tidak sepenuhnya menggantikan|updates but does not (?:fully )?replace|обновляет, но не полностью заменяет|met à jour mais ne remplace pas)/iu;

const pp5AsCurrent =
  /(?:current|saat ini|attual\p{L}*|actuel\p{L}*|действующ\p{L}*)[^.\n()]{0,60}\((?:PP|GR) ?5\/2021\)|PP 5\/2021[^.\n]{0,30}(?:governs|is (?:the regulation )?in force|è in vigore|berlaku saat ini)/iu;

const historicalPp5 =
  /replaced|abrogat|sostitu|menggantikan|mencabut|remplac|замен|отмен|successor|previous|since/iu;

const wrongPp5 = (line: string) =>
  line
    .split(/[.;]/u)
    .some(
      (sentence) =>
        wrongPp28Update.test(sentence) ||
        (pp5AsCurrent.test(sentence) && !historicalPp5.test(sentence)),
    );

const logicalLines = (raw: string) =>
  raw.replace(/\n[ \t]+(?=[^\s*#\-])/g, " ").split("\n");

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
  en: "On the general list of positions closed to foreign workers, the only director role is the personnel director (PP 34/2021 art. 11(1); Kepmenaker 349/2019). Company Law art. 93 sets no nationality requirement, but the authority for a sector can add its own conditions (art. 93(2)).",
  id: "Dalam daftar umum jabatan yang tertutup bagi tenaga kerja asing, satu-satunya jabatan direktur adalah direktur personalia (PP 34/2021 Pasal 11 ayat (1); Kepmenaker 349/2019). Pasal 93 UU Perseroan Terbatas tidak menetapkan persyaratan kewarganegaraan, tetapi instansi teknis yang berwenang dapat menetapkan persyaratan tambahan (Pasal 93 ayat (2)).",
  it: "Nell’elenco generale delle posizioni precluse ai lavoratori stranieri, l’unico ruolo di direttore è quello di direttore del personale (PP 34/2021 art. 11(1); Kepmenaker 349/2019). L’art. 93 della Legge sulle società non fissa alcun requisito di cittadinanza, ma l’autorità competente di un settore può aggiungere condizioni proprie (art. 93(2)).",
};

const companyLawSources = [
  "https://peraturan.go.id/files/uu40-2007.pdf",
  "https://peraturan.go.id/files/pp34-2021bt.pdf",
  "https://tka-online.kemnaker.go.id/pdf/Kepmen_349_2019.pdf",
];

const virtualOfficeExpected = {
  en: "A Domicile Letter, known as Surat Keterangan Domisili Perusahaan or SKDP, is not required by law, but some banks and offices ask for it.",
  id: "Surat Keterangan Domisili Perusahaan atau SKDP tidak diwajibkan oleh hukum, tetapi sebagian bank dan kantor masih memintanya.",
  it: "La Lettera di Domicilio, conosciuta come Surat Keterangan Domisili Perusahaan o SKDP, non è obbligatoria per legge, ma alcune banche e uffici la richiedono.",
  fr: "La lettre de domiciliation, connue sous le nom de Surat Keterangan Domisili Perusahaan ou SKDP, n'est pas exigée par la loi, mais certaines banques et administrations la demandent.",
  ru: "Surat Keterangan Domisili Perusahaan (SKDP, справка о домициле) не требуется по закону, но некоторые банки и ведомства её запрашивают.",
};

const virtualOfficeAddressExpected = {
  en: "must have a registered seat in Indonesia, set in their Articles of Association (Akta Pendirian), and a full address that matches it (Company Law, UU 40/2007, art. 5).",
  id: "harus memiliki tempat kedudukan di Indonesia yang ditentukan dalam Anggaran Dasar (Akta Pendirian) mereka dan alamat lengkap yang sesuai dengan tempat kedudukan itu (UU 40/2007 tentang Perseroan Terbatas, Pasal 5).",
  it: "devono avere una sede in Indonesia, fissata nel loro Atto Costitutivo (Akta Pendirian), e un indirizzo completo corrispondente a quella sede (Legge sulle società, UU 40/2007, art. 5).",
  fr: "doivent avoir en Indonésie un siège, fixé dans leurs statuts (Akta Pendirian), et une adresse complète correspondant à ce siège (loi sur les sociétés, UU 40/2007, art. 5).",
  ru: "должны иметь в Индонезии место нахождения, определённое в их уставе (Akta Pendirian), и полный адрес, соответствующий этому месту нахождения (Закон о компаниях, UU 40/2007, ст. 5).",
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

const nibAddressExpected = {
  en: "Use the company's registered full address",
  id: "Gunakan alamat lengkap perusahaan yang terdaftar",
  it: "Usa l'indirizzo completo registrato della società",
  fr: "Utiliser l'adresse complète enregistrée de la société",
  ru: "Укажите полный зарегистрированный адрес компании",
};

const investorKitasExpected = {
  en: "a company domicile letter if the office asks for one,",
  id: "surat domisili perusahaan jika kantor imigrasi memintanya,",
  it: "una lettera di domicilio della società se l’ufficio la richiede,",
};

const propertyAddressExpected = {
  en: "7. **Confirm the registered address**; a domicile letter (Surat Keterangan Domisili) is not required by law, but some banks and offices ask for it",
  id: "7. **Pastikan alamat terdaftar**; surat domisili (Surat Keterangan Domisili) tidak diwajibkan oleh hukum, tetapi sebagian bank dan kantor memintanya",
  it: "7. **Confermare l'indirizzo registrato**; la lettera di domicilio (Surat Keterangan Domisili) non è obbligatoria per legge, ma alcune banche e uffici la richiedono",
  fr: "7. **Confirmer l'adresse enregistrée** ; l'attestation de domicile (Surat Keterangan Domisili) n'est pas exigée par la loi, mais certaines banques et administrations la demandent",
  ru: "7.  **Подтвердите зарегистрированный адрес**; справка о домициле (Surat Keterangan Domisili) по закону не требуется, но некоторые банки и ведомства её запрашивают",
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
  expected: string | string[];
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
    expected: [ptPmaExpected[locale], ...companyLawSources],
  })),
  ...locales.map((locale) => ({
    file: `business_regulations/virtual-offices-for-pt-pma-what-indonesias-address-rules-actually-require${suffix[locale]}.mdx`,
    expected: [
      virtualOfficeExpected[locale],
      virtualOfficeAddressExpected[locale],
    ],
  })),
  ...locales.map((locale) => ({
    file: `business/company-domicile-guide${suffix[locale]}.mdx`,
    expected: domicileChecklistExpected[locale],
  })),
  ...locales.map((locale) => ({
    file: `business/nib-oss-guide${suffix[locale]}.mdx`,
    expected: [nibExpected[locale], nibAddressExpected[locale]],
  })),
  ...locales.map((locale) => ({
    file: `business_regulations/indonesias-2026-oss-portal-makes-nib-registration-fully-digital${suffix[locale]}.mdx`,
    expected: portalExpected[locale],
  })),
  ...(["en", "id", "it"] as const).map((locale) => ({
    file: `immigration/indonesia-investor-kitas-the-complete-immigration-playbook-for-2025${suffix[locale]}.mdx`,
    expected: [
      investorKitasExpected[locale],
      "domicile letter from the landlord or building management is current, if your immigration office or bank asks for one",
    ],
  })),
  ...locales.map((locale) => ({
    file: `business/oss-registration-guide${suffix[locale]}.mdx`,
    expected: pp28Expected[locale],
  })),
  {
    file: "immigration/jakarta-hotels-court-eid-travelers-with-sudirman-staycation-deals.id.mdx",
    expected: [
      "Tidak ada syarat umum bahwa direktur harus WNI.",
      "Alamat lengkap yang sesuai dengan tempat kedudukan perusahaan",
    ],
  },
  {
    file: "immigration/indonesia-extends-2024-annual-tax-return-deadline-to-april-30.id.mdx",
    expected: [
      "Tidak ada syarat umum bahwa direktur harus WNI.",
      "Tidak ada syarat umum bahwa komisaris harus WNI.",
    ],
  },
  {
    file: "business_regulations/ifc-calls-on-indonesia-to-cultivate-a-stronger-base-of-productive-firms.id.mdx",
    expected: [
      "Non esiste un obbligo generale di avere un direttore indonesiano.",
      "Tidak ada syarat umum bahwa direktur harus WNI.",
    ],
  },
  {
    file: "immigration/indonesia-doubles-down-on-foreign-surveillance-amid-wfa-boom.id.mdx",
    expected: "Tidak ada syarat umum bahwa komisaris harus WNI.",
  },
  {
    file: "immigration/indonesia-lawmakers-push-visa-free-access-to-rival-thailand-and-vietnam.id.mdx",
    expected: [
      "Tidak ada syarat umum bahwa komisaris harus WNI.",
      "**Pembuatan NPWP dan TDP:** Mengurus perizinan terkait seperti NPWP dan TDP.",
    ],
  },
  {
    file: "immigration/indonesia-malaysia-summit-signals-deeper-asean-strategic-alignment.id.mdx",
    expected: "Tidak ada syarat umum bahwa komisaris harus WNI.",
  },
  ...locales.map((locale) => ({
    file: `property/property-via-pt-pma-indonesia${suffix[locale]}.mdx`,
    expected: propertyAddressExpected[locale],
    exactLine: true,
  })),
];

describe("company-law detector fixtures cover every article language", () => {
  const fixtures = [
    {
      locale: "en",
      directorBad: "Requirements: investment, Indonesian director",
      directorGood:
        "Requirements: investment; an Indonesian director is not required",
      directorNationalityBad:
        "At least one director must be an Indonesian citizen.",
      directorNationalityGood: "Option 1: Appoint an Indonesian Director",
      domicileBad: "A Domicile Letter typically requires annual renewal.",
      domicileGood:
        "The SKDP is not required by law and has no annual renewal.",
      skduBad: "The SKDU must be collected before registration.",
      skduGood: "The SKDU is not required by law.",
      nibDomicileBad: "Match domicile letter before filing.",
      nibDomicileGood: "Use the registered address before filing.",
      ppBad:
        "PP 28/2025 updates but does not fully replace the previous rules.",
      ppGood: "PP 5/2021 was replaced by PP 28/2025.",
    },
    {
      locale: "id",
      directorBad: "Persyaratan: investasi, direktur Indonesia",
      directorGood: "Persyaratan: tidak ada kewajiban direktur Indonesia.",
      directorNationalityBad:
        "Dua direktur, salah satunya harus warga negara Indonesia.",
      directorNationalityGood:
        "Minimal satu Direktur harus WNI tidak berlaku sebagai aturan umum.",
      domicileBad: "SKDP perlu diperpanjang setiap tahun.",
      domicileGood: "SKDP tidak ada kewajiban perpanjangan tahunan.",
      skduBad: "SKDU harus diambil sebelum pendaftaran.",
      skduGood: "SKDU tidak diwajibkan untuk pendaftaran.",
      nibDomicileBad: "Perbarui dengan surat domisili.",
      nibDomicileGood: "Perbarui dengan alamat domisili baru.",
      ppBad:
        "PP 28/2025 memperbarui, tetapi tidak sepenuhnya menggantikan aturan sebelumnya.",
      ppGood: "PP 5/2021 telah digantikan oleh PP 28/2025.",
    },
    {
      locale: "it",
      directorBad: "Requisiti: investimento, direttore indonesiano",
      directorGood: "Nessun direttore indonesiano è richiesto.",
      directorNationalityBad:
        "Due direttori, di cui uno deve essere cittadino indonesiano.",
      directorNationalityGood: "Opzione 1: nominare un direttore indonesiano",
      domicileBad: "La lettera di domicilio richiede un rinnovo annuale.",
      domicileGood:
        "La lettera di domicilio non è richiesta e non ha un rinnovo annuale.",
      skduBad: "Lo SKDU deve essere ritirato prima della registrazione.",
      skduGood: "Nessun SKDU deve essere ritirato.",
      nibDomicileBad: "Corrispondi alla lettera di domicilio.",
      nibDomicileGood: "Usa l'indirizzo registrato della società.",
      ppBad:
        "PP 28/2025 aggiorna ma non sostituisce completamente le regole precedenti.",
      ppGood: "Il PP 5/2021 è stato sostituito dal PP 28/2025.",
    },
    {
      locale: "fr",
      directorBad: "Exigences : investissement, directeur indonésien",
      directorGood: "Aucun directeur indonésien n'est exigé.",
      directorNationalityBad:
        "Deux directeurs, dont un doit être un citoyen indonésien.",
      directorNationalityGood: "Option 1 : nommer un directeur indonésien",
      domicileBad:
        "La lettre de domiciliation nécessite un renouvellement annuel.",
      domicileGood:
        "La lettre de domiciliation n'est pas exigée et n'a aucun renouvellement annuel.",
      skduBad: "Le SKDU doit être recueilli avant l'enregistrement.",
      skduGood: "Aucun SKDU ne doit être recueilli.",
      nibDomicileBad: "Correspondre à la lettre de domicile.",
      nibDomicileGood: "Utiliser l'adresse enregistrée de la société.",
      ppBad:
        "Le PP 28/2025 met à jour mais ne remplace pas complètement les règles précédentes.",
      ppGood: "Le PP 5/2021 a été remplacé par le PP 28/2025.",
    },
    {
      locale: "ru",
      directorBad: "Требования: инвестиции, индонезийский директор",
      directorGood: "Индонезийский директор не требуется.",
      directorNationalityBad:
        "Два директора, один из которых должен быть гражданином Индонезии.",
      directorNationalityGood: "Вариант 1: назначить индонезийского директора",
      domicileBad: "Письмо о домициле требует ежегодного продления.",
      domicileGood:
        "Письмо о домициле не требуется и не имеет ежегодного продления.",
      skduBad: "SKDU должен быть получен до регистрации.",
      skduGood: "SKDU не требуется для регистрации.",
      nibDomicileBad: "Соответствие письму о домициле.",
      nibDomicileGood: "Укажите зарегистрированный адрес компании.",
      ppBad:
        "PP 28/2025 обновляет, но не полностью заменяет предыдущие правила.",
      ppGood: "PP 5/2021 был заменён PP 28/2025.",
    },
  ];

  it.each(fixtures)(
    "$locale rejects guilty and spares innocent phrases",
    (f) => {
      expect(wrongDirector(f.directorBad)).toBe(true);
      expect(wrongDirector(f.directorGood)).toBe(false);
      expect(wrongDirector(f.directorNationalityBad)).toBe(true);
      expect(wrongDirector(f.directorNationalityGood)).toBe(false);
      expect(wrongDomicile(f.domicileBad)).toBe(true);
      expect(wrongDomicile(f.domicileGood)).toBe(false);
      expect(wrongSkdu(f.skduBad)).toBe(true);
      expect(wrongSkdu(f.skduGood)).toBe(false);
      expect(wrongNibDomicile(f.nibDomicileBad)).toBe(true);
      expect(wrongNibDomicile(f.nibDomicileGood)).toBe(false);
      expect(wrongPp5(f.ppBad)).toBe(true);
      expect(wrongPp5(f.ppGood)).toBe(false);
    },
  );

  it("covers the reported English metadata and missed guilty samples", () => {
    expect(
      wrongRegisteredAddress.test(
        "Companies are required by law to maintain a registered address.",
      ),
    ).toBe(true);
    expect(
      wrongRegisteredAddress.test("Companies must keep a registered address."),
    ).toBe(false);
    expect(
      wrongDirector("Every PT PMA must appoint an Indonesian director."),
    ).toBe(true);
    expect(wrongPp5("PP 5/2021 is the regulation in force.")).toBe(true);
  });
});

describe("every corrected article carries its replacement", () => {
  it("covers every corrected article exactly once", () => {
    expect(new Set(changedCases.map(({ file }) => file)).size).toBe(
      changedCases.length,
    );
  });

  it.each(changedCases)("$file", ({ file, expected, exactLine }) => {
    const raw = readArticle(file);
    for (const expectedText of Array.isArray(expected)
      ? expected
      : [expected]) {
      if (exactLine) {
        expect(raw.split("\n")).toContain(expectedText);
      } else {
        expect(raw).toContain(expectedText);
      }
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

it("scans the complete article corpus for the retired company-rule claims", () => {
  const violations = walkMdx(articles).flatMap((file) =>
    logicalLines(fs.readFileSync(file, "utf8")).flatMap((line, index) => {
      const rules = [
        ["director", wrongDirector(line)],
        ["domicile", wrongDomicile(line)],
        ["registered-address", wrongRegisteredAddress.test(line)],
        ["skdu-obligation", wrongSkdu(line)],
        ["nib-domicile-letter", wrongNibDomicile(line)],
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
