import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const articlesRoot = path.resolve(
  process.env.ARTICLES_DIR ?? path.join(process.cwd(), "src/content/articles"),
);

const wrongMin500 =
  /(?:Minimum investment is IDR 500 billion in pioneer industries|pioneer industries investing IDR 500B\+|investasi minimum adalah Rp 500 miliar di industri pionir|industri pionir dengan investasi Rp 500M\+|L'investimento minimo è di 500 miliardi di IDR|superiori a 500 miliardi di IDR|require IDR 500 billion or IDR 1 trillion minimum)/iu;
const wrongTier =
  /(?:\|\s*Above 15 trillion\s*\|\s*20 years|\|\s*Di atas 15T\s*\|\s*20 tahun|\|\s*Sopra 15 trilioni\s*\|\s*20 anni|\|\s*Oltre 15T\s*\|\s*20 anni|IDR 500B[-–]1T earns 7 years|IDR 100B[-–]500B earns 5 years[^.]{0,300}full CIT exemption|\|\s*500B - 1T\s*\|\s*7 (?:years|tahun|anni)|\|\s*1T - 5T\s*\|\s*10 (?:years|tahun|anni)|\|\s*5T - 15T\s*\|\s*15 (?:years|tahun|anni)|\|\s*100B - 500B\s*\|\s*5 (?:years|tahun|anni)\s*\||0\s?%[^|.\n]{0,40}(?:5-10 years|5 à 10 ans|5-10 лет|5-10 tahun|5-10 anni))/iu;
const wrongBase =
  /(?:Tax holiday eligible sectors \(PP 55\/2019\)|Settori idonei al tax holiday \(PP 55\/2019\)|Sektor yang memenuhi syarat tax holiday \(PP 55\/2019\)|Secteurs éligibles à l’exonération fiscale \(PP 55\/2019\)|Сектора, имеющие право на налоговые каникулы \(PP 55\/2019\)|pioneer industry classification under PP 78\/2019|berdasarkan PP 78\/2019|Presidential Regulation 10\/2021 \(Tax Holiday\)|Regolamento Presidenziale 10\/2021 \(Ferie Fiscali\)|Règlement présidentiel 10\/2021 \(Tax Holiday\)|Президентским указом 10\/2021 \(Налоговые каникулы\)|PP 7lam\/2019|PP 78\/209|subtitle:\s*"PP 78\/2019 — CIT exemption"|PMK 69\/2024 \(Global Minimum Tax\))/iu;
const openAvailability =
  /(?:how to apply via OSS|(?<!label: ")Apply (?:via|through) OSS(?![^.\n]{0,100}(?:Tax Allowance|tax allowance|before operations begin))|Ajukan melalui OSS|(?<!\bla )Domanda tramite OSS|Processo di domanda tramite OSS|Application Process via OSS|Proses Pengajuan melalui OSS|OSS application process|we continue to recommend pursuing the application|remain a live and valuable instrument|full 0% holiday remains viable|fasilitas 0% penuh tetap layak|esenzione totale allo 0% resta pienamente viable|congé de 0 % reste viable|полный 0% каникул остается жизнеспособным|Tax Holiday eligibility \(0% CIT for 5-20 years\)|initiate the tax holiday application process)/iu;
const wrongAllowanceHolidaySubtitle =
  /subtitle:\s*"PP 78\/2019 — CIT exemption"/iu;

// The tax holiday cannot be applied for today: nothing may invite, present as open, or ask the reader to act.
const openInvitation =
  /(?:Who Can Apply(?! for the (?:Tax Allowance|Super Deduction))|Siapa yang Dapat Mengajukan(?! (?:Dahulu|Tax Allowance|Super Deduction))|Chi può presentare domanda(?! per (?:il tax allowance|la super deduction))|Can a PT PMA apply for the tax holiday|Apakah PT PMA dapat mengajukan tax holiday|Una PT PMA può richiedere il tax holiday|How do I apply for Indonesia's tax holiday|Bagaimana cara mengajukan tax holiday|Come posso richiedere il tax holiday|Engage a tax consultant before submitting|Konsultasikan dengan konsultan pajak sebelum mengajukan|Consultare un consulente fiscale prima|Before applying,\s+verify|Sebelum mengajukan,\s+verifikasi|Prima di presentare la domanda, verificare|before committing to a tax holiday application|You need a\s+completed investment plan(?! for the Tax Allowance)|Anda memerlukan rencana investasi|È necessario un piano di investimento|\*\*Create or log into your OSS account|\*\*Submit the Tax Holiday application|\*\*Ajukan permohonan Tax Holiday|\*\*Presentare la domanda di Tax Holiday|Indonesia offers \*{0,2}tax holidays|Indonesia menawarkan \*{0,2}tax holiday|L'Indonesia offre \*{0,2}tax holiday|L’Indonésie offre des \*{0,2}exonérations fiscales|Индонезия предоставляет \*{0,2}налоговые каникулы|with tax holiday eligibility|Tax Holiday availability|Ketersediaan Tax Holiday|Accesso al Tax Holiday|Submit Tax Holiday or Tax Allowance|Ajukan Tax Holiday atau Tax Allowance|Presentare domanda Ferie Fiscali o|Soumettre la demande de Tax Holiday ou|Подайте заявку на Tax Holiday или|\|\s*Tax Holiday\s*\|\s*OSS \/|Tax Holiday provides:|Does my business qualify for tax holiday|Can I apply for tax holiday)/iu;
// One minimum only: IDR 100 billion. No sector-by-sector minimum, no export commitment the source does not carry.
const variableMinimum =
  /(?:IDR 100B-500B\+|IDR 100 billion\+ \(some sectors\)|IDR 100 miliar\+ \(beberapa sektor\)|IDR 100 miliardi\+ \(alcuni settori\)|below the sector threshold|di bawah ambang batas sektor|inferiore alla soglia del settore|minimum 30% export commitment|komitmen ekspor minimum 30%|impegno minimo di esportazione del 30%|engagement d’exportation minimum de 30 %|минимальным обязательством по экспорту 30%)/iu;
// 100% is the band from IDR 500 billion only: a reduction stated as 100% or "entire" with no band is false for the first tier,
// and the reduction after the holiday is 25% for that tier, not 50%.
const unbandedReduction =
  /(?:100% corporate\s+income tax reductions|Benefit: "100% CIT exemption"|"Core benefit": "100% corporate income tax exemption"|title="Full CIT Exemption"|Mechanism: "Eliminates CIT entirely"|tax holiday eliminates (?:corporate income tax|CIT)(?:\s+entirely)?|gives 100% CIT exemption for 5–20 years|offers 100% corporate income tax exemption|offers 100% corporate tax exemption|100% corporate tax exemption for up to 20 years|100% CIT exemption up to 20 years|tax holiday 0% CIT up to 20 years|memberikan pembebasan PPh Badan sebesar 100%|menawarkan pembebasan pajak penghasilan badan sebesar 100%|tax holiday menghapus CIT sepenuhnya|offre un'esenzione totale \(100%\)|esenzione dall'imposta sul\s+reddito delle società \(CIT\) del 100%|Pembebasan Corporate Income Tax 100%|Esenzione del 100% dalla Corporate Income Tax|tax holiday elimina completamente la CIT|The 50% CIT reduction after the main holiday period|Pengurangan PPh Badan sebesar 50% setelah masa holiday utama|La riduzione della CIT del 50% dopo il periodo principale|After the holiday period: 50% CIT reduction|pengurangan PPh Badan sebesar 50% selama 2 tahun tambahan|riduzione della CIT del 50% per ulteriori 2 anni|Pengurangan 50% selama 2 tahun setelahnya|- 50% reduction for 2 years after)/iu;
// The holiday is closed: nothing may present it as obtainable today, invite the reader to check eligibility, or leave its card unmarked.
const stillOpen =
  /(?:eligible\s+for\s+Indonesia's\s+(?:CIT\s+)?tax\s+holiday|tax holiday[^\n.]{0,40}\bin 2026|tax holiday[^\n.]{0,40}\bpada 2026|tax holiday[^\n.]{0,40}\bnel 2026|Pioneer industries qualify for(?! the Tax Allowance)|Industri pionir memenuhi syarat untuk|Le industrie pioneer possono ottenere|if you are evaluating whether your business qualifies|Jika Anda sedang mengevaluasi apakah bisnis Anda memenuhi syarat|Se stai valutando se la tua azienda sia idonea|eligible investors can ob|name:\s*"Tax Holiday",\s*subtitle:\s*"CIT reduction",|Minimum:\s*"IDR 100B",\s*\},\s*highlight:\s*true|\|\s*Pioneer industries\s*\|\s*(?:Service businesses|Imprese di servizi)|\|\s*Industri pionir\s*\|\s*Bisnis jasa|Cara Kerja Pengajuan melalui OSS|Pengajuan lengkap dilakukan melalui platform OSS|Masa peninjauan secara resmi adalah|The full application is handled through the OSS platform)/iu;
const offeredToday =
  /(?:(?<!\bKEK\b[^.\n]{0,80})\b(?:can|may)\s+(?:still\s+)?(?:apply\s+for|claim|obtain|request)\s+(?:the\s+|a\s+)?tax\s+holiday(?![^.\n]{0,80}\bKEK\b)|\btax\s+holidays?\s+(?:is|are)\s+(?:still\s+)?(?:available|open)\b|(?<!dahulu\s)(?<!dulu\s)\b(?:dapat|bisa)\s+mengajukan\s+tax\s+holiday|\btax\s+holiday\s+(?:masih\s+)?tersedia\b|tersedia[^.\n]{0,60}\.\s*Penjelasan\s+tax\s+holiday(?!\s*\()|\b(?:può|possono|puoi)\s+(?:ancora\s+)?(?:richiedere|ottenere)\s+(?:il\s+)?tax\s+holiday|\btax\s+holiday\s+è\s+(?:ancora\s+)?disponibile|disponibili[^.\n]{0,60}\.\s*Spiegazione\s+di\s+tax\s+holiday(?!\s*\()|ouvre\s+l['’]éligibilité\s+aux\s+congés\s+fiscaux|(?:peut|peuvent|pouvez)\s+(?:encore\s+)?demander\s+(?:le|un)\s+(?:congé\s+fiscal|tax\s+holiday)|мо(?:жет|гут)\s+подать\s+заявку\s+на\s+налоговые\s+каникулы|\|\s*\*\*(?:Tax Holiday|Ferie Fiscali)\*\*\s*\||22\s?%\s+margin advantage|keunggulan margin 22\s?%|vantaggio di margine del 22\s?%|avantage de 22\s?% sur la marge|22\s?%\s+преимуществ|name:\s*"Tax Holiday")/iu;
const incentivesFiles = withLocales("tax/tax-incentives-indonesia", [
  "",
  "id",
  "it",
]);
const cardClosed =
  /name:\s*"Tax Holiday \(closed\)",\s*subtitle:\s*"CIT reduction, closed to new applications since 31 December 2025"/u;
const closingNamesHoliday =
  /(?:Tax Holiday applications under PMK 130|Permohonan Tax Holiday berdasarkan PMK 130|Le domande di Tax Holiday ai sensi del PMK 130)/u;

const closingSentence: Record<string, RegExp> = {
  en: /had to be submitted by 31 December 2025/gu,
  id: /harus diajukan paling lambat 31 Desember 2025/gu,
  it: /dovevano essere presentate entro il 31 dicembre 2025/gu,
  fr: /devaient être déposées au plus tard le 31 décembre 2025/gu,
  ru: /нужно было подать не позднее 31 декабря 2025/gu,
};

function bodyOf(raw: string) {
  const match = raw.match(/^---\s*\n([\s\S]*?)\n---\s*\n/u);
  return match ? raw.slice(match[0].length) : raw;
}

const expectedArticles = [
  ...withLocales("tax/tax-holiday-pioneer-industries-list-2026", [
    "",
    "id",
    "it",
  ]),
  ...withLocales("tax/tax-incentives-indonesia", ["", "id", "it"]),
  ...withLocales(
    "tax-legal/indonesias-tax-holiday-trap-gmt-threatens-to-hollow-out-pph-incentives",
    ["", "id", "it"],
  ),
  ...withLocales("business/kbli-2025-import-export-licenses", [
    "",
    "id",
    "it",
    "fr",
    "ru",
  ]),
  ...withLocales("business/kbli-2025-agriculture-agritourism", [
    "",
    "id",
    "it",
    "fr",
    "ru",
  ]),
  ...withLocales("business/kbli-2025-gold-rush-migration", [
    "",
    "id",
    "it",
    "fr",
    "ru",
  ]),
  ...withLocales("tax/tax-allowance-30-investment-deduction-guide", [
    "",
    "id",
    "it",
  ]),
];

const windowArticles = [
  ...withLocales("business/kbli-2025-import-export-licenses", [
    "",
    "id",
    "it",
    "fr",
    "ru",
  ]),
  ...withLocales("tax/tax-holiday-pioneer-industries-list-2026", [
    "",
    "id",
    "it",
  ]),
  ...withLocales("tax/tax-incentives-indonesia", ["", "id", "it"]),
  ...withLocales(
    "tax-legal/indonesias-tax-holiday-trap-gmt-threatens-to-hollow-out-pph-incentives",
    ["", "id", "it"],
  ),
  ...withLocales("business/kbli-2025-agriculture-agritourism", [
    "",
    "id",
    "it",
    "fr",
    "ru",
  ]),
  ...withLocales("business/kbli-2025-gold-rush-migration", [
    "",
    "id",
    "it",
    "fr",
    "ru",
  ]),
  ...withLocales("tax/tax-allowance-30-investment-deduction-guide", [
    "",
    "id",
    "it",
  ]),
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
    "Apply through OSS for the Tax Allowance.",
    "Submit the Tax Allowance application via OSS.",
    "the tax holiday window closed on 31 December 2025",
  ])("spares a closed-window wording: %s", (sample) => {
    expect(openAvailability.test(sample)).toBe(false);
  });

  it.each([
    "Who Can Apply",
    "Can a PT PMA apply for the tax holiday in Indonesia?",
    "How do I apply for Indonesia's tax holiday?",
    "Engage a tax consultant before submitting",
    "Before applying, verify\nyour exact KBLI code",
    "commission a Pillar Two ETR analysis before committing to a tax holiday application",
    "You need a\ncompleted investment plan (RKAP)",
    "1. **Create or log into your OSS account** at oss.go.id",
    "4. **Submit the Tax Holiday application** through the OSS investment",
    "Indonesia offers **tax holidays** and **super deductions**",
    "Factoryless Goods Producers gain manufacturer status with tax holiday eligibility and API-P import licenses",
    "- Tax Holiday availability",
    "- [ ] Submit Tax Holiday or Tax Allowance application to BKPM",
    "| Tax Holiday     | OSS / Investment Ministry |",
    "Siapa yang Dapat Mengajukan",
    "Apakah PT PMA dapat mengajukan tax holiday?",
    "Chi può presentare domanda",
    "Una PT PMA può richiedere il tax holiday?",
    "Indonesia menawarkan tax holiday untuk investasi baru",
    "L'Indonesia offre tax holiday per nuovi investimenti",
    "**Tax Holiday provides:**",
  ])(
    "finds an invitation or a present-tense offer of the tax holiday: %s",
    (sample) => {
      expect(openInvitation.test(sample)).toBe(true);
    },
  );

  it.each([
    "Who Could Apply",
    "Could a PT PMA apply for the tax holiday in Indonesia?",
    "How did the application for Indonesia's tax holiday work?",
    "The application required a completed investment plan (RKAP)",
    "1. **The OSS account was created or logged into** at oss.go.id",
    "Indonesia offered **tax holidays** and offers **super deductions**",
    "gain manufacturer status and API-P import licenses",
    "- [ ] Submit Tax Allowance application to BKPM",
    "Who Can Apply for the Tax Allowance",
    "You need a completed investment plan for the Tax Allowance",
    "Siapa yang Dapat Mengajukan Dahulu",
    "Chi poteva presentare domanda",
    "Indonesia offers 4 main tax incentives for investors.",
    "Apply via OSS (Online Single Submission) at oss.go.id before operations begin.",
  ])(
    "spares a tax-holiday wording in the past or about another incentive: %s",
    (sample) => {
      expect(openInvitation.test(sample)).toBe(false);
    },
  );

  it.each([
    "IDR 100B-500B+",
    "IDR 100 billion+ (some sectors)",
    "IDR 100 miliar+ (beberapa sektor)",
    "IDR 100 miliardi+ (alcuni settori)",
    "the investment amount is below the sector threshold",
    "jumlah investasi di bawah ambang batas sektor",
    "l'importo dell'investimento è inferiore alla soglia del settore",
    "- Manufacturing (10xxx-33xxx) with minimum 30% export commitment",
    "- Manufaktur (10xxx-33xxx) dengan komitmen ekspor minimum 30%",
    "- Fabrication (10xxx-33xxx) avec un engagement d’exportation minimum de 30 %",
  ])(
    "finds a minimum other than IDR 100 billion or an unsourced export commitment: %s",
    (sample) => {
      expect(variableMinimum.test(sample)).toBe(true);
    },
  );

  it.each([
    'Minimum: "IDR 100B"',
    "| Minimum investment | IDR 100 billion |",
    "the investment amount was below the IDR 100 billion minimum",
    "- Manufacturing (10xxx-33xxx)",
  ])("spares the single IDR 100 billion minimum: %s", (sample) => {
    expect(variableMinimum.test(sample)).toBe(false);
  });

  it.each([
    "Pioneer industries qualify for 100% corporate\nincome tax reductions under PMK 130",
    'Benefit: "100% CIT exemption"',
    '- 100% Corporate Income Tax exemption\ntitle="Full CIT Exemption"',
    'Mechanism: "Eliminates CIT entirely"',
    "The tax holiday eliminates corporate income tax entirely for 5 to 20 years.",
    "Tax holiday menghapus CIT sepenuhnya",
    "il tax holiday elimina completamente la CIT",
    "The 50% CIT reduction after the main holiday period applies automatically",
    "Pengurangan PPh Badan sebesar 50% setelah masa holiday utama berlaku",
    "La riduzione della CIT del 50% dopo il periodo principale di esenzione",
    "After the holiday period: 50% CIT reduction for 2 additional years.",
    "Indonesia's Tax Holiday offers 100% corporate income tax exemption for",
  ])("finds a reduction without its band: %s", (sample) => {
    expect(unbandedReduction.test(sample)).toBe(true);
  });

  it.each([
    "Pioneer industries qualify for corporate\nincome tax reductions under PMK 130",
    'Benefit: "50% (from IDR 100B) or 100% (from IDR 500B) CIT reduction"',
    "The CIT reduction after the main holiday period (25% for investments below IDR 500 billion, 50% for the others)",
    "| 100 billion – below 500 billion | 5 years (50% reduction) | 25% CIT reduction for 2 years |",
    "After the holiday period: a 25% or 50% CIT reduction (depending on the tier) for 2 additional years.",
  ])("spares a reduction stated with its band: %s", (sample) => {
    expect(unbandedReduction.test(sample)).toBe(false);
  });

  it.each([
    "The complete list of pioneer industries eligible for Indonesia's tax holiday in 2026.",
    "Complete list of pioneer industries eligible for Indonesia's CIT tax holiday. Talk to a consultant →",
    "Daftar lengkap industri pionir yang memenuhi syarat untuk tax holiday Indonesia pada 2026.",
    "L'elenco completo delle industrie pioneer ammesse al tax holiday indonesiano nel 2026.",
    "Pioneer industries qualify for corporate income tax reductions",
    "Industri pionir memenuhi syarat untuk pengurangan PPh Badan",
    "Le industrie pioneer possono ottenere riduzioni della CIT",
    "If you are evaluating whether your business qualifies before committing capital",
    "Jika Anda sedang mengevaluasi apakah bisnis Anda memenuhi syarat sebelum menanamkan modal",
    "Se stai valutando se la tua azienda sia idonea prima di impegnare capitale",
    "## Cara Kerja Pengajuan melalui OSS",
    "Pengajuan lengkap dilakukan melalui platform OSS, dengan peninjauan",
    "The full application is handled through the OSS platform, with BKPM review",
    "Masa peninjauan secara resmi adalah 5 hari kerja",
    "eligible investors can ob",
    '      name: "Tax Holiday",\n      subtitle: "CIT reduction",',
    '        Minimum: "IDR 100B",\n      },\n      highlight: true,',
    "| Pioneer industries   | Service businesses        |",
    "| Industri pionir          | Bisnis jasa                  |",
    "| Pioneer industries | Imprese di servizi |",
  ])("finds a tax holiday presented as obtainable today: %s", (sample) => {
    expect(stillOpen.test(sample)).toBe(true);
  });

  it.each([
    "pioneer industries that could qualify for Indonesia's tax holiday, which closed to new applications on 31 December 2025.",
    "Indonesia Tax Holiday 2026: Complete Pioneer Industries List",
    "Pioneer industries qualified for corporate income tax reductions",
    "Industri pionir dahulu memenuhi syarat untuk pengurangan PPh Badan",
    "Le industrie pioneer potevano ottenere riduzioni della CIT",
    "## Bagaimana Pengajuan melalui OSS Dahulu Berjalan",
    "Pengajuan lengkap dahulu dilakukan melalui platform OSS",
    "The full application was handled through the OSS platform",
    "Masa peninjauan secara resmi dahulu adalah 5 hari kerja",
    "eligible investors could ob",
    '      name: "Tax Holiday (closed)",\n      subtitle: "CIT reduction, closed to new applications since 31 December 2025",',
    "| Tax Allowance sectors | Service businesses        |",
    "Pioneer industries qualify for the Tax Allowance",
    "Tax Allowance: pioneer sectors eligible for the 30% deduction in 2026",
  ])("spares a tax holiday written as closed: %s", (sample) => {
    expect(stillOpen.test(sample)).toBe(false);
  });

  it.each([
    "Your company can still apply for the tax holiday",
    "Investors may claim a tax holiday",
    "Tax holidays are still available",
    "| **Tax Holiday** | New investment |",
    "The project gains a 22% margin advantage",
    'name: "Tax Holiday"',
    "Perusahaan dapat mengajukan tax holiday",
    "Perusahaan bisa mengajukan tax holiday",
    "Tax holiday masih tersedia",
    "Insentif tersedia bagi investor. Penjelasan tax holiday",
    "La società può richiedere il tax holiday",
    "Le società possono ancora ottenere il tax holiday",
    "Il tax holiday è ancora disponibile",
    "| **Ferie Fiscali** | Nuovo investimento |",
    "Le statut ouvre l’éligibilité aux congés fiscaux",
    "La société peut demander le congé fiscal",
    "Vous pouvez encore demander le tax holiday",
    "Компания может подать заявку на налоговые каникулы",
  ])("finds a present-day tax-holiday offer: %s", (sample) => {
    expect(offeredToday.test(sample)).toBe(true);
  });

  it.each([
    "The tax holiday has been closed to new applications",
    "Companies could apply for the tax holiday",
    "Pioneer industries qualify for the Tax Allowance",
    "Perusahaan dahulu dapat mengajukan tax holiday",
    "Il tax holiday era disponibile fino al 2025",
    "Le congé fiscal est fermé aux nouvelles demandes",
    "Компания могла подать заявку на налоговые каникулы",
  ])("spares a closed or historical tax-holiday mention: %s", (sample) => {
    expect(offeredToday.test(sample)).toBe(false);
  });

  it.each(incentivesFiles)(
    "$relativePath marks the tax holiday card closed and names it in the closing sentence",
    ({ relativePath }) => {
      const raw = readExpected(relativePath);
      expect(raw).toMatch(cardClosed);
      expect(bodyOf(raw)).toMatch(closingNamesHoliday);
    },
  );

  it("does not take a closed card for an open one", () => {
    expect(
      cardClosed.test('name: "Tax Holiday",\n      subtitle: "CIT reduction",'),
    ).toBe(false);
    expect(
      closingNamesHoliday.test(
        "Applications under PMK 130/PMK.010/2020, as amended",
      ),
    ).toBe(false);
  });

  it.each(expectedArticles)(
    "$relativePath contains no rejected tax-holiday claim",
    ({ relativePath }) => {
      const raw = readExpected(relativePath);
      expect(raw).not.toMatch(wrongMin500);
      expect(raw).not.toMatch(wrongTier);
      expect(raw).not.toMatch(openInvitation);
      expect(raw).not.toMatch(variableMinimum);
      expect(raw).not.toMatch(unbandedReduction);
      expect(raw).not.toMatch(stillOpen);
      expect(raw).not.toMatch(offeredToday);
      expect(raw.endsWith("\n")).toBe(true);
      if (
        relativePath.includes("tax-allowance-30-investment-deduction-guide")
      ) {
        expect(raw).not.toMatch(wrongAllowanceHolidaySubtitle);
      } else {
        expect(raw).not.toMatch(wrongBase);
      }
    },
  );

  it.each(windowArticles)(
    "$relativePath states the closed application window",
    ({ relativePath, locale }) => {
      const raw = readExpected(relativePath);
      if (
        !relativePath.includes("tax-allowance-30-investment-deduction-guide")
      ) {
        expect(raw).not.toMatch(openAvailability);
      }
      const dateByLocale: Record<string, RegExp> = {
        en: /31 December 2025/u,
        id: /31 Desember 2025/u,
        it: /31 dicembre 2025/u,
        fr: /31 décembre 2025/u,
        ru: /31 декабря 2025/u,
      };
      expect(raw).toMatch(/PMK 130\/PMK\.010\/2020/u);
      expect(raw).toMatch(dateByLocale[locale]);
      const closings = bodyOf(raw).match(closingSentence[locale]) ?? [];
      expect(closings.length).toBeLessThanOrEqual(1);
    },
  );

  it("counts the closing sentence once in a body and not in the front matter", () => {
    const raw =
      "---\ntitle: x\nfaq: had to be submitted by 31 December 2025\n---\n\nhad to be submitted by 31 December 2025.";
    expect(bodyOf(raw).match(closingSentence.en)?.length).toBe(1);
  });

  it("does not mistake a tax allowance application for a live tax holiday", () => {
    const sample = "Submit the Tax Allowance application to BKPM.";
    expect(sample).not.toMatch(/PMK 130\/PMK\.010\/2020/u);
    expect(sample).not.toMatch(/31 December 2025/u);
  });
});

// Two articles of other topics named the tax holiday as an incentive of today: the line that names it carries the closing.
const passingMentions = [
  ...withLocales("business/kbli-2025-bali-transformation", [
    "",
    "id",
    "it",
    "fr",
    "ru",
  ]),
  ...withLocales("business/kbli-2025-brand-positioning-strategy", [
    "",
    "id",
    "it",
    "fr",
    "ru",
  ]),
];
const namesHoliday =
  /tax holidays?|congés? fiscaux?|exonérations fiscales \(Peraturan|налоговые каникулы/iu;
const closedOnTheLine =
  /31 (?:December|Desember|dicembre|décembre|декабря) 2025/u;

describe("a passing mention of the tax holiday says that it is closed", () => {
  it.each(passingMentions)("$relativePath", ({ relativePath }) => {
    const raw = fs.readFileSync(path.join(articlesRoot, relativePath), "utf8");
    const mentions = raw.split("\n").filter((line) => namesHoliday.test(line));
    expect(raw).not.toMatch(offeredToday);
    expect(mentions.length).toBeGreaterThan(0);
    expect(mentions.filter((line) => !closedOnTheLine.test(line))).toEqual([]);
  });
});

const offeredInAList =
  /planning to apply for (?:BKPM incentives|investment incentives)[^.]{0,60}tax holidays|berencana mengajukan insentif investasi[^.]{0,30}tax holiday|intendono richiedere incentivi agli investimenti[^.]{0,30}esenzioni fiscali|demander des incitations à l[’']investissement[^.]{0,30}exonérations fiscales|подать заявку на инвестиционные стимулы[^.]{0,30}налоговые каникулы|\|\s*(?:Tax holiday up to|Congedo fiscale fino a) 20|tax holidays?[^.\n]{0,60}(?:tetap berlaku secara formal|restano formalmente in vigore)|(?:tax holidays?|esenzioni fiscali)[^.\n]{0,200}(?<!dahulu )\b(?:can|dapat|possono) (?:reduce|menurunkan|ridurre) [^.]{0,60}(?:near zero|mendekati nol|quasi a zero)|(?:focuses on|Insentif pajak seperti|Sector-specific incentives\*\*:|Insentif khusus sektor\*\*:|Incentivi settoriali\*\*:) \*?(?:tax holidays?|esenzioni fiscali)/iu;

const stillPromised =
  /(?:redefines tax holidays|Cuti pajak hingga|pending BKPM tax holiday applications|complete (?:list of )?pioneer industr|Daftar lengkap industri pionir|klasifikasi lengkap industri pionir|elenco completo delle industrie pioneer|classificazione completa delle industrie pioneer|requiring\s+large capital investment|kebutuhan investasi modal besar|memerlukan investasi modal yang besar|grandi investimenti di capitale|\bBelow\s+The Tax Allowance)/iu;

const listMentions = [
  ...withLocales(
    "business_regulations/indonesia-ties-investment-incentives-to-mandatory-msme-partnerships",
    ["", "id", "it", "fr", "ru"],
  ),
  ...withLocales("tax/corporate-income-tax", ["", "id", "it"]),
  ...withLocales(
    "tax-legal/indonesias-15-global-minimum-tax-the-end-of-the-tax-holiday-era",
    ["", "id", "it"],
  ),
  ...withLocales(
    "tax-legal/global-minimum-tax-arrives-in-indonesia-what-investors-need-to-know",
    ["id", "it"],
  ),
  ...withLocales("tax/tax-amnesty-indonesia-history", ["", "id", "it"]),
  ...withLocales(
    "immigration/leasehold-or-freehold-in-bali-what-foreign-buyers-must-know-in-2026",
    ["id"],
  ),
];

describe("other articles do not list the tax holiday among open incentives", () => {
  it.each(listMentions)("$relativePath", ({ relativePath }) => {
    const raw = fs.readFileSync(path.join(articlesRoot, relativePath), "utf8");
    expect(raw).not.toMatch(offeredInAList);
    expect(raw.endsWith("\n")).toBe(true);
  });

  it.each([...expectedArticles, ...listMentions])(
    "$relativePath promises nothing the closed holiday cannot give",
    ({ relativePath }) => {
      const raw = fs.readFileSync(
        path.join(articlesRoot, relativePath),
        "utf8",
      );
      expect(raw).not.toMatch(stillPromised);
    },
  );

  it.each([
    "KEK operators may claim a tax holiday under separate KEK rules",
    "The retailer keeps a 22% margin on each product",
    "Who Can Apply for the Super Deduction",
  ])("spares another regime or another subject: %s", (innocent) => {
    expect(innocent).not.toMatch(offeredToday);
    expect(innocent).not.toMatch(openInvitation);
  });

  it.each([
    "Clients planning to apply for investment incentives — particularly tax holidays or import duty exemptions",
    "Investors planning to apply for BKPM incentives \\u2014 including tax holidays, import duty exemptions",
    "Klien yang berencana mengajukan insentif investasi — terutama tax holiday atau pembebasan bea masuk",
    "I clienti che intendono richiedere incentivi agli investimenti — in particolare esenzioni fiscali",
    "Les clients prévoyant de demander des incitations à l’investissement — notamment des exonérations fiscales",
    "Клиентам, планирующим подать заявку на инвестиционные стимулы — особенно налоговые каникулы",
    "| Pioneer Industry | Tax holiday up to 20 years | Large investments |",
    "Tax holidays of up to 20 years can reduce effective tax rates to near zero for qualifying pioneer industries",
    "Insentif seperti tax holiday dan super deduction tetap berlaku secara formal, tetapi",
  ])("catches: %s", (guilty) => {
    expect(guilty).toMatch(offeredInAList);
  });

  it.each([
    "Investors planning to apply for BKPM incentives, including import duty exemptions or investment allowances",
    "| Pioneer Industry | Tax holiday, closed to new applications since 31 December 2025 | Holidays already granted |",
    "Companies that receive tax holiday incentives also receive extended loss carryforward periods",
    "could reduce effective tax rates to near zero for qualifying pioneer industries",
    "dahulu dapat menurunkan tarif pajak efektif hingga mendekati nol bagi industri pionir",
  ])("spares: %s", (innocent) => {
    expect(innocent).not.toMatch(offeredInAList);
  });
});
