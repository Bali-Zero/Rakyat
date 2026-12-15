import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const articlesDir = process.env.ARTICLES_TEST_DIR
  ? path.resolve(process.env.ARTICLES_TEST_DIR)
  : path.join(process.cwd(), "src/content/articles");
const locales = ["", ".id", ".it", ".fr", ".ru"];
const families = [
  "immigration/icann-brings-global-internet-forum-to-bali-bypassing-oman",
  "immigration/kitas-side-business-freelance",
  "immigration/indonesias-visa-landscape-for-bali-bound-foreigners-what-you-need-to-know",
  "immigration/spouse-dependent-work-rights",
  "immigration/kitas-upgrade-downgrade-conversion",
  "immigration/kitas-2026-the-complete-indonesia-work-stay-permit-roadmap",
  "property/villa-purchase-bali",
  "business/thailand-vs-bali-the-hidden-cost-of-picking-the-wrong-jurisdiction",
  "business/kbli-2025-professional-services-consulting-design-bali-2026",
  "business/kbli-2025-it-tech-software-cloud-bali-2026",
  "business/foreign-company-incorporation-steps",
  "business/starting-a-business-in-indonesia-complete-guide",
  "business/kbli-2025-creative-design-industry",
  "business/foreign-property-ownership-in-indonesia-what-the-law-actually-allows",
  "business/kbli-2025-food-beverage-fnb",
  "business/pt-pma-timeline",
  "business_regulations/setting-up-a-pt-pma-in-2026-costs-capital-and-ongoing",
  "business_regulations/pt-pma-in-bali-the-legal-vehicle-hospitality-investors-must-understand",
  "tech/indonesia-digital-economy-2026",
  "business/manufacturing-business-guide",
  "business/tech-startup-guide",
  "business/restaurant-business-guide",
  "business/tourism-hospitality-guide",
  "business/export-import-business-guide",
  "digital-nomad/freelancing-legally-indonesia",
  "business/kbli-2025-education-training-bali-2026",
  "business/kbli-2025-healthcare-wellness",
  "business_regulations/2026-guide-to-company-registration-in-indonesia-for-foreign",
  "business_regulations/how-to-set-up-a-company-in-indonesia-2026-complete-guide",
  "business_regulations/setting-up-a-company-in-indonesia-what-foreign-investors-actually-face",
  "business_regulations/setting-up-a-pt-pma-in-indonesia-what-actually-takes-time-and-money",
  "business_regulations/setting-up-a-pt-pma-in-indonesia-what-foreign-investors-must-know",
  "business/business-set-up-transaction-support-finance-and-accounting-outsourcing-regulatory-compliance-tax-advisory-transfer-prici",
  "business/kbli-2025-hospitality-accommodation",
  "immigration/divorce-kitas-implications",
  "immigration/eor-services-in-indonesia-reduce-hiring-costs-and-minimize-risk",
];
const untouchedFamilies = [
  "business/business-bank-account",
  "business/nib-oss-guide",
  "business/kbli-2025-license-permit-requirements",
  "immigration/e23-employee-kitas-guide",
];

// The closure article is about the 6-12 months a dissolution takes, not about
// constituting a company: it is read for its existence and nothing else.
const closureArticle = "business/pt-pma-closure-dissolution";

const LABELS: Array<[string, string]> = [
  ["en", "Bali Zero estimate, excluding bank account and KITAS"],
  ["id", "estimasi Bali Zero, di luar rekening bank dan KITAS"],
  ["it", "stima Bali Zero, esclusi conto bancario e KITAS"],
  ["fr", "estimation Bali Zero, hors compte bancaire et KITAS"],
  ["ru", "оценка Bali Zero, без банковского счёта и KITAS"],
];
const escapeRe = (s: string) => s.replace(/[.*+?^$()|[\]\\{}]/g, "\\$&");
const QUALIFIER =
  "(?:\\s+(?:in\\s+total|total|processing(?:\\s+time)?|untuk\\s+PT\\s+PMA\\s+baru|for\\s+a\\s+new\\s+PT\\s+PMA|per\\s+una\\s+nuova\\s+PT\\s+PMA|pour\\s+une\\s+nouvelle\\s+PT\\s+PMA|для\\s+новой\\s+PT\\s+PMA))?";
const labelAfter = (lang: string) => {
  const text = LABELS.find(([l]) => l === lang)?.[1] ?? "";
  return new RegExp(
    "^\\**" +
      QUALIFIER +
      "\\s*(?:\\(\\s*" +
      escapeRe(text) +
      "\\s*\\)|,\\s*" +
      escapeRe(text) +
      ")",
    "u",
  );
};
const unitLang = (unit: string) =>
  /^(?:weeks?)$/iu.test(unit)
    ? "en"
    : /^minggu$/iu.test(unit)
      ? "id"
      : /^settiman/iu.test(unit)
        ? "it"
        : /^semaine/iu.test(unit)
          ? "fr"
          : /^недел/iu.test(unit)
            ? "ru"
            : "";

const wordNumber =
  "one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|satu|dua|tiga|empat|lima|enam|tujuh|delapan|sembilan|sepuluh|sebelas|uno|una|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|undici|dodici|quindici|un|une|deux|trois|quatre|cinq|sept|huit|neuf|dix|onze|douze|quinze|од\\p{L}+|дв\\p{L}+|тр\\p{L}+|четыр\\p{L}+|пят\\p{L}+|шест\\p{L}+|сем\\p{L}+|восем\\p{L}+|восьм\\p{L}+|девят\\p{L}+|десят\\p{L}+";
const NUMBER =
  "(?:\\d+(?:[.,]\\d+)?|(?<!\\p{L})(?:" + wordNumber + ")(?!\\p{L}))";
const SEPARATOR =
  "\\s*(?:[-–—]|(?<!\\p{L})(?:to|and|hingga|sampai|dan|alle|alla|ou|до|и|à|a|e)(?!\\p{L}))\\s*";
const PREFIX =
  "(?:(?<!\\p{L})(?:from|between|da|dalle|dalla|dai|de|entre|dari|antara|от|с)\\s+)?";
const WEEKS = "weeks?|minggu|settimane|settimana|semaines?|недел\\p{L}*";
const MONTHS = "months?|bulan|mesi|mese|mois|месяц\\p{L}*";
const DAYS =
  "working\\s+days?|business\\s+days?|hari\\s+kerja|giorni\\s+lavorativi|jours\\s+ouvr\\p{L}+|рабоч\\p{L}+\\s+дн\\p{L}*|days?|hari|giorni|giorno|jours?|дн\\p{L}*|день";
const durationPattern = new RegExp(
  "(?<![\\p{L}\\d.,])" +
    PREFIX +
    "(" +
    NUMBER +
    ")(?:" +
    SEPARATOR +
    "(" +
    NUMBER +
    "))?\\s*((?:" +
    WEEKS +
    "|" +
    MONTHS +
    "|" +
    DAYS +
    "))(?!\\p{L})",
  "giu",
);
const wordValues: Record<string, number> = {
  one: 1,
  two: 2,
  three: 3,
  four: 4,
  five: 5,
  six: 6,
  seven: 7,
  eight: 8,
  nine: 9,
  ten: 10,
  satu: 1,
  dua: 2,
  tiga: 3,
  empat: 4,
  lima: 5,
  enam: 6,
  tujuh: 7,
  delapan: 8,
  sembilan: 9,
  sepuluh: 10,
  uno: 1,
  una: 1,
  due: 2,
  tre: 3,
  quattro: 4,
  cinque: 5,
  sei: 6,
  sette: 7,
  otto: 8,
  nove: 9,
  dieci: 10,
  un: 1,
  une: 1,
  deux: 2,
  trois: 3,
  quatre: 4,
  cinq: 5,
  sept: 7,
  huit: 8,
  neuf: 9,
  dix: 10,
};
const valueOf = (token: string) => {
  const t = token.toLowerCase();
  if (/^\d/u.test(t)) return Number(t.replace(",", "."));
  if (t in wordValues) return wordValues[t];
  if (/^четыр/u.test(t)) return 4;
  if (/^восьм|^восем/u.test(t)) return 8;
  if (/^шест/u.test(t)) return 6;
  if (/^дв/u.test(t)) return 2;
  if (/^тр/u.test(t)) return 3;
  if (/^пят/u.test(t)) return 5;
  if (/^сем/u.test(t)) return 7;
  if (/^девят/u.test(t)) return 9;
  if (/^десят/u.test(t)) return 10;
  if (/^од/u.test(t)) return 1;
  return Number.NaN;
};

type Duration = {
  start: number;
  end: number;
  from: number;
  to: number | undefined;
  unit: string;
};
// The months a bookkeeping package covers are not the time a company takes.
const servicePeriod = /pelaporan pajak bulanan selama\s*$/iu;
const durationsIn = (clause: string): Duration[] =>
  [...clause.matchAll(durationPattern)]
    .filter((m) => !servicePeriod.test(clause.slice(0, m.index ?? 0)))
    .map((m) => ({
      start: m.index ?? 0,
      end: (m.index ?? 0) + m[0].length,
      from: valueOf(m[1]),
      to: m[2] === undefined ? undefined : valueOf(m[2]),
      unit: m[3],
    }));

// The one approved claim: four to eight weeks, followed at once by the whole
// estimate label in the language of the unit it is written with.
const isApproved = (clause: string, d: Duration) =>
  d.from === 4 &&
  d.to === 8 &&
  unitLang(d.unit) !== "" &&
  labelAfter(unitLang(d.unit)).test(clause.slice(d.end));

const companyContext =
  /PT\s+PMA|company\s+(?:set[- ]?up|setup|formation|incorporation|registration)|(?:establish|register)(?:ing)?\s+(?:a\s+|the\s+)?company|incorpora\p{L}*|pendirian|mendirikan|costitu\p{L}*|constitu\p{L}*|cr[ée]ation|cr[ée]er|aprire\s+una\s+societ\p{L}*|создан\p{L}*|учрежден\p{L}*|учред\p{L}*|регистрац\p{L}*/iu;
const timeClaim =
  /\btotal\b|\btotale\b|jangka\s+waktu|timeline|tempistic\p{L}*|\btempi\b|délai|сроки?|durata|durée|lama|mise\s+en\s+place|impostazione|penyiapan|настройк\p{L}*|(?:PT\s+PMA|PMA)\**\s*(?:\(|:)|linimasa|PT\s+PMA\s+(?:incorporation|registration)\**\s*\(|complet\p{L}*|takes?|processing|duration|allow|comptez|prévoyez|закладывайте|(?<!\p{L})target(?!\p{L})|obiettivo|fast-track|runway|ready|opened|(?<!\p{L})siap(?!\p{L})|\bapre\b|prête|открывается|\brequires?\b|memerlukan|setup|establish|form\s+PT\s+PMA|memakan|membutuhkan|mendirikan|waktu|pendirian|richiede|tempo|costituire|prend|création|établir|занима\p{L}*|срок|создан\p{L}*|учред\p{L}*|регистрац\p{L}*|gap\s+period|periode\s+jeda|periodo\s+di\s+gap|période\s+d.interruption|период\s+ожидания|время\s+обработки/iu;
const structuredField = /duration\s*:|estimatedTotal\s*=|fastTrackNote\s*=/iu;
const structuredCompanyContext =
  /(?:title|description):\s*"[^"]*(?:Establish PT PMA|Form Company|PT PMA registration|Register the company|Pendirian (?:Perusahaan|PT PMA)|Pendaftaran PT PMA|Costitu\p{L}* PT PMA|Registrazione PT PMA|Istituire PT PMA|Formare società|Établir une PT PMA|Enregistrement PT PMA|Создание компании|Регистрация PT PMA|Учреждение PT PMA|Формирование компании|company formation|trading company)/iu;
// Words that, at the start of the part of the sentence that owns a duration,
// name a phase of the company file or a step that comes after it.
const phase = new RegExp(
  "^(?:the\\s+|second\\s+|secondo\\s+|deuxième\\s+|kedua\\s+|le\\s+|la\\s+|il\\s+|l['’]\\s*)?(?:" +
    [
      "name\\s+reservation",
      "company\\s+name",
      "notar\\p{L}*",
      "deed",
      "AHU",
      "Kemenkumham",
      "Menkumham",
      "NPWP",
      "NIB",
      "OSS",
      "bank\\s+account",
      "corporate\\s+bank",
      "capital\\s+deposit",
      "RPTKA",
      "KITAS",
      "work\\s+permit",
      "facility",
      "equipment",
      "virtual\\s+office",
      "tax\\s+(?:id|registration)",
      "approval",
      "Налоговая",
      "Регистрация\\s+(?:кодов|NIB|NITKU)",
      "pemesanan\\s+nama",
      "nama\\s+perusahaan",
      "akta\\s+notaris",
      "rekening\\s+bank",
      "pembukaan\\s+rekening",
      "setoran\\s+modal",
      "izin\\s+kerja",
      "Подготовка\\s+учреждения",
      "Строительство",
      "fasilitas",
      "konstruksi",
      "pengadaan",
      "persetujuan\\s+AHU",
      "riserva\\s+del\\s+nome",
      "prenotazione\\s+del\\s+nome",
      "atto\\s+notarile",
      "approvazione\\s+(?:AHU|dell['’]AHU)",
      "apertura\\s+del\\s+conto",
      "conto\\s+bancario",
      "deposito\\s+del\\s+capitale",
      "permesso\\s+di\\s+lavoro",
      "registrazione\\s+NIB",
      "réservation\\s+du\\s+nom",
      "acte\\s+notarié",
      "approbation\\s+AHU",
      "ouverture\\s+du\\s+compte",
      "compte\\s+bancaire",
      "dépôt\\s+de\\s+capital",
      "permis\\s+de\\s+travail",
      "enregistrement\\s+NIB",
      "резервирование",
      "нотариальн\\p{L}*",
      "одобрение\\s+AHU",
      "открытие\\s+банковск\\p{L}*",
      "банковск\\p{L}*",
      "депозит",
      "разрешение\\s+на\\s+работу",
      "Регистрация\\s+NIB",
    ].join("|") +
    ")",
  "iu",
);
const phaseAfter =
  /^\s*\**\s*(?:for|per|untuk|pour|на|для)\s+(?:(?:the|second|secondo|deuxième|del|du|di|le|la|l['’]|approval|approbation|approvazione|одобрения|второго|persetujuan|kedua)\s*)*RPTKA/iu;
const noCompanyNeeded =
  /[(;]\s?(?:no company establishment needed|tidak perlu mendirikan perusahaan|non è necessaria la costituzione di una società|aucune création de société nécessaire|учреждение компании не требуется)\)/iu;
const nonConstitutionDuration =
  /(?:passport|paspor|passaporto|passeport|паспорт).*(?:months?|bulan|mesi|mois|месяц)|(?:lease|sewa|locazione|bail|аренд).*(?:months?|bulan|mesi|mois|месяц)|BPJS|LKPM|(?:paid-up capital|modal disetor|capitale(?:\s+versato)?|capital(?:\s+versé)?|оплаченный капитал).*(?:stays|dikunci|dibatasi|resta|vincolato|bloqué|заблокирован)|(?:closing|penutupan|chiusura|fermeture|закрытие).*(?:PT\s+PMA)/iu;
const vagueMonths =
  /mesi\s+necessari\s+per\s+costituire|memakan\s+waktu\s+berbulan-bulan/iu;
const bankOwner =
  /^(?:the\s+)?(?:bank\s+account|rekening\s+bank|pembukaan\s+rekening|conto\s+bancario|apertura\s+del\s+conto|compte\s+bancaire|ouverture\s+du\s+compte|банковск\p{L}*|открытие\s+банковск\p{L}*)/iu;
const weekPhase =
  /(?:week|minggu|settimana|semaine|недел\p{L}*)\s+\d+\s*[-–—]\s*\d+\s*:\s*(?:bank\s+account|KITAS|rekening|conto|compte|банковск|work\s+permit)/iu;
const listSubject = /^\s*(?:(?:\d+\.|[-*•])\s+)?\*\*([^*]+)\*\*/u;

const pipes = (s: string) => (s.match(/\|/g) ?? []).length;
const clausesOf = (line: string) =>
  pipes(line) >= 2
    ? [line]
    : line
        .split(
          /(?:;\s+|(?<=[.!?])\s+|(?=duration\s*:)|(?=estimatedTotal\s*=)|(?=fastTrackNote\s*=))/u,
        )
        .filter(Boolean);

const ownerOf = (clause: string, start: number) => {
  const before = clause.slice(0, start);
  const subject = clause.match(listSubject);
  if (subject && start >= subject[0].length) return subject[1];
  if (pipes(clause) >= 2) {
    return before
      .split("|")
      .filter((cell) => cell.trim() !== "")
      .join(" ");
  }
  const cut = Math.max(
    ...[",", ";", ":", "|"].map((c) => before.lastIndexOf(c)),
  );
  return before.slice(cut + 1);
};

// Each sentence that is not about the time to constitute a PT PMA but names a
// duration next to one is listed here by name, never by a bare word.
const wrongLine = (
  line: string,
  nearby = line,
  spared: ReadonlySet<string> = new Set(),
) => {
  const structured = structuredField.test(line);
  return clausesOf(line).some((clause) => {
    const table = pipes(clause) >= 2;
    const subject = clause.match(listSubject);
    if (
      !timeClaim.test(clause) &&
      !structured &&
      !(table && companyContext.test(clause)) &&
      !(subject && companyContext.test(subject[1]))
    ) {
      return false;
    }
    const context = companyContext.test(clause)
      ? clause
      : /duration\s*:/iu.test(line)
        ? structuredCompanyContext.test(nearby)
          ? nearby
          : ""
        : /estimatedTotal\s*=|fastTrackNote\s*=/iu.test(line)
          ? /PT\s+PMA|company\s+(?:registration|formation|incorporation|setup)/iu.test(
              nearby,
            )
            ? nearby
            : ""
          : nearby;
    if (!companyContext.test(context) || spared.has(clause.trim())) {
      return false;
    }
    if (
      nonConstitutionDuration.test(clause) ||
      nonConstitutionDuration.test(nearby.replace(/\n/gu, " "))
    )
      return false;
    if (vagueMonths.test(clause)) return true;
    const found = durationsIn(clause);
    if (
      found.some((d) => isApproved(clause, d)) &&
      found.some((d) =>
        bankOwner.test(ownerOf(clause, d.start).replace(/^[^\p{L}]+/u, "")),
      )
    ) {
      return true;
    }
    if (found.some((d) => isApproved(line, d)) && weekPhase.test(line))
      return true;
    return found.some((d) => {
      if (isApproved(clause, d)) return false;
      if (phase.test(ownerOf(clause, d.start).replace(/^[^\p{L}]+/u, "")))
        return false;
      if (phaseAfter.test(clause.slice(d.end))) return false;
      return !noCompanyNeeded.test(line);
    });
  });
};

const conversionBundle = /E33G\s*(?:→|->)\s*E(?:25B|28A)|E25B\s*\/\s*E23/iu;
const wrongConversionClaim = (line: string) => {
  if (!conversionBundle.test(line)) return false;
  const durations = durationsIn(line);
  return (
    durations.length > 0 &&
    (!durations.some((duration) => isApproved(line, duration)) ||
      !quoteConfirmation.test(line))
  );
};

const sectoralScope = /izin\s+sektoral|licenze\s+settoriali/iu;
const wrongSectoralScope = (line: string) =>
  /^\s*answer:/u.test(line) &&
  sectoralScope.test(line) &&
  durationsIn(line).some((duration) => isApproved(line, duration));

const repeatedTotalLead =
  /Total\s+timeline\s*:|Total\s+waktu\s*:|Tempistica\s+totale\s*:|Délai\s+total\s*:|Общий\s+срок\s*:/iu;
const quoteConfirmation =
  /(?:total\s+)?(?:is\s+)?confirmed\s+in\s+the\s+quote|(?:total\s+)?dikonfirmasi\s+dalam\s+penawaran|(?:totale\s+)?(?:è\s+)?confermato\s+in\s+preventivo|(?:total\s+)?confirmé\s+dans\s+le\s+devis|(?:общий\s+срок\s+)?подтверждается\s+в\s+коммерческом\s+предложении/iu;
const wrongRepeatedTotal = (line: string) =>
  repeatedTotalLead.test(line) && quoteConfirmation.test(line);

const contextMarker =
  /^\s*(?:#{1,6}\s+|(?:-\s+)?question\s*:|(?:[-*]\s+)?\*\*[^*]+:\*\*)/iu;
const lastContextAbove = (lines: string[], index: number) => {
  for (let cursor = index - 1; cursor >= 0; cursor -= 1) {
    if (contextMarker.test(lines[cursor])) return lines[cursor];
  }
  return "";
};

const wrongClaims = (raw: string, spared: ReadonlySet<string> = new Set()) => {
  const lines = raw.split("\n");
  return lines.flatMap((line, index) => {
    const nearby = [
      lastContextAbove(lines, index),
      ...lines.slice(Math.max(0, index - 2), index + 3),
    ]
      .filter(Boolean)
      .join("\n");
    return (!conversionBundle.test(line) && wrongLine(line, nearby, spared)) ||
      wrongConversionClaim(line) ||
      wrongSectoralScope(line) ||
      wrongRepeatedTotal(line)
      ? [index + 1]
      : [];
  });
};

const targetFiles = [...families, ...untouchedFamilies].flatMap((family) =>
  locales
    .map((locale) => `${family}${locale}.mdx`)
    .filter((file) => fs.existsSync(path.join(articlesDir, file))),
);

// Sentences that name a duration beside a company word without being the time
// to constitute a PT PMA. Each is the exact sentence, grouped by why it is not.
const spared: Record<string, string[]> = {
  "the stay a B211A visa grants, not a company": [
    "Visa Sosial-Budaya B211A telah lama menjadi instrumen pilihan bagi orang asing yang mencari masa tinggal hingga 180 hari, umum digunakan oleh pensiunan, pekerja jarak jauh, dan individu yang mengelola properti atau urusan pribadi.",
    "Il B211A Social-Cultural Visa è da tempo lo strumento di riferimento per gli stranieri che cercano soggiorni fino a 180 giorni, comunemente utilizzato da pensionati, lavoratori da remoto e persone che gestiscono immobili o affari personali.",
  ],
  "amending the deed of a company that already exists": [
    "**Обновление учредительного акта компании** (2-3 недели) - назначение вас директором через нотариуса",
  ],
  "the official Kemnaker ceiling for the RPTKA, not the company": [
    "**Timeline:** official Kemnaker ceiling of 2 working days per step for the second RPTKA approval",
    "**Timeline:** 4-8 weeks (Bali Zero estimate, excluding bank account and KITAS) for company setup, official Kemnaker ceiling of 2 working days per step for the RPTKA",
    "**Tempistica:** termine massimo ufficiale Kemnaker di 2 giorni lavorativi per fase per l'approvazione del secondo RPTKA",
    "**Tempistica:** 4-8 settimane (stima Bali Zero, esclusi conto bancario e KITAS) per la costituzione della società, termine massimo ufficiale Kemnaker di 2 giorni lavorativi per fase per RPTKA",
    "**Délai :** délai maximal officiel de Kemnaker de 2 jours ouvrables par étape pour l'approbation du deuxième RPTKA",
    "**Délai :** 4 à 8 semaines (estimation Bali Zero, hors compte bancaire et KITAS) pour la création de l'entreprise, délai maximal officiel de Kemnaker de 2 jours ouvrables par étape pour le RPTKA",
    "**Срок:** официальный предельный срок Kemnaker 2 рабочих дня на этап для одобрения второго RPTKA",
    "**Срок:** 4–8 недель (оценка Bali Zero, без банковского счёта и KITAS) на создание компании, официальный предельный срок Kemnaker 2 рабочих дня на этап для RPTKA",
    "| 2    | Submit RPTKA to Ministry of Manpower                              | Official Kemnaker ceiling: 2 working days per step |",
    "| 2       | Mengajukan RPTKA ke Kementerian Ketenagakerjaan                  | Batas waktu resmi Kemnaker: 2 hari kerja per tahap |",
    "| 2         | Presentare l'RPTKA al Ministero della Manodopera                  | Termine massimo ufficiale Kemnaker: 2 giorni lavorativi per fase |",
    "| 2    | Soumettre le RPTKA au Ministry of Manpower                        | Délai maximal officiel de Kemnaker : 2 jours ouvrables par étape |",
    "| 2   | Подать RPTKA в Ministry of Manpower                              | Официальный предельный срок Kemnaker: 2 рабочих дня на этап |",
  ],
  "the stay a visa on arrival grants": [
    "Berbeda dengan visa-on-arrival turis, yang memberikan masa tinggal maksimum 60 hari, KITAS memberikan masa tinggal yang dapat diperpanjang selama enam bulan hingga lima tahun tergantung kategorinya, serta menjadi dasar untuk mengakses perbankan Indonesia, sewa properti, dan aktivitas bisnis.",
  ],
  "a compliance review of the owner's own structure": [
    "A compliance review of your current structure \\u2014 visa status, any existing business activity, property holdings \\u2014 takes two to three working days and identifies the gap between where you are and where the law requires you to be.",
    "Tinjauan kepatuhan struktur Anda saat ini — status visa, aktivitas bisnis apa pun yang ada, kepemilikan properti — memakan waktu dua hingga tiga hari kerja dan mengidentifikasi kesenjangan antara di mana Anda berada dan di mana hukum mengharuskan Anda berada.",
    "Una revisione di conformità della vostra struttura attuale — status del visto, eventuali attività commerciali esistenti, portafoglio immobiliare — richiede due a tre giorni lavorativi e individua il divario tra dove vi trovate e dove la legge richiede che siate.",
    "Une revue de conformité de votre structure actuelle — statut de visa, toute activité commerciale existante, biens immobiliers — prend deux à trois jours ouvrables et identifie l'écart entre où vous êtes et où la loi vous exige d'être.",
    "Обзор вашей текущей структуры — статус визы, любая существующая бизнес-деятельность, владение недвижимостью — занимает два-три рабочих дня и выявляет разрыв между тем, где вы находитесь, и тем, где требует закон.",
  ],
  "a demand window for consultancies": [
    "Perusahaan konsultansi butik PT PMA (KBLI 70203) yang berspesialisasi dalam lima area ini memiliki jendela permintaan intensif selama 12-18 bulan sebelum gelombang kepatuhan mencapai puncaknya.",
    "Une boutique de conseil PT PMA (KBLI 70203) spécialisée dans ces cinq domaines dispose d'une fenêtre de demande intensive de 12 à 18 mois avant que la vague de conformité n'atteigne son sommet.",
  ],
  "the 12 month lock on the paid-up capital": [
    "**Modal disetor IDR 2,5 miliar per perusahaan** — Sejak Oktober 2025 (Perka BKPM 5/2025 Pasal 26), modal disetor minimum saat pendirian ditetapkan **IDR 2,5 miliar per perusahaan** (tunduk pada ketentuan penguncian 12 bulan kecuali dibelanjakan untuk operasional sah), sedangkan komitmen total investasi tetap **> IDR 10 miliar per KBLI 5 digit per lokasi di luar tanah dan bangunan**.",
    "Modal disetor bukanlah dana menganggur. Dana tersebut milik perusahaan dan dapat digunakan membiayai rencana investasi. Namun, dana itu tidak dapat ditarik keluar secara bebas: berdasarkan Pasal 27, pemindahan dana keluar dari rekening perusahaan dibatasi selama 12 bulan sejak penyetoran, dengan pengecualian untuk pembelian aset, pembangunan gedung, serta pengadaan mesin, fasilitas, atau peralatan. Simpan kontrak, faktur, dan mutasi rekening bank atas setiap transaksi tersebut.",
    "**Capitale Versato e Investimento Totale (Reg. BKPM 5/2025 Art. 26):** Il capitale minimo versato è di **2,5 miliardi di IDR per società** (vincolato 12 mesi), mentre l'impegno di investimento totale resta **> 10 miliardi di IDR per codice KBLI a 5 cifre / sede (esclusi terreni ed edifici)**.",
    "26), il capitale minimo versato alla costituzione è pari a **2,5 miliardi di IDR per società** (con vincolo di 12 mesi salvo spese operative documentate), mentre l'impegno di investimento totale rimane **> 10 miliardi di IDR per codice KBLI a 5 cifre per sede, esclusi terreni ed edifici**.",
    "26), le capital versé minimum à la création est de **2,5 milliards IDR par société** (bloqué 12 mois sauf dépenses opérationnelles documentées), tandis que l'engagement d'investissement total reste **> 10 milliards IDR par code KBLI à 5 chiffres par site, hors terrains et bâtiments**.",
    "26) минимальный оплаченный капитал при регистрации составляет **2,5 миллиарда IDR на компанию** (с удержанием 12 месяцев, если средства не расходуются на подтвержденную деятельность), тогда как общие инвестиционные обязательства остаются **> 10 миллиардов IDR на 5-значный код KBLI и локацию без учета земли и зданий**.",
  ],
  "KBLI code audit rows": [
    "| Verifica e migrazione dei codici KBLI | Verifica completa dei codici attuali rispetto a quelli necessari | 1-2 settimane           |",
    "| Audit et migration des codes KBLI       | Audit complet des codes actuels et requis                             | 1-2 semaines                 |",
  ],
  "one AHU rejection attempt and one OSS/NIB step": [
    'answer: "Penundaan umum: penolakan nama perusahaan oleh AHU (1-3 hari ekstra per percobaan), dokumen pemegang saham tidak diapostille, bank memerlukan dokumen kepatuhan tambahan, kode KBLI ditolak oleh OSS, dan penutupan akhir pekan/libur di kantor pemerintah."',
    '"Généralement 3 à 5 jours au total",',
  ],
  "a tax filing default and an investment outlook, not incorporation": [
    "- **PER-19/PJ/2025:** DJP dapat secara otomatis menonaktifkan akses e-Faktur bagi perusahaan yang gagal menyampaikan SPT Masa PPN selama 3 bulan berturut-turut ATAU memiliki akumulasi kewajiban pajak belum dibayar di atas IDR 250 juta",
    "**Investment Outlook:** IDR 2.5B PT PMA setup unlocks the Bali hospitality automation market. AI subscription model targeting 20-30 villa operators can achieve IDR 200M+ ARR within 12 months.",
  ],
  "the import licence process": [
    'Process takes 2-4 months."',
    'Il processo richiede 2-4 mesi."',
  ],
  "one named approval, a phase of the file": [
    'answer: "Proses terlama biasanya adalah persetujuan Kemenkumham (1-2 minggu), registrasi NIB di OSS yang sering mengalami gangguan teknis, dan pengurusan izin sektoral yang bervariasi tergantung jenis bisnis."',
  ],
  "the villa project and the condotel review, not the company": [
    "Typical total timeline: 3–5 months.",
    "Estimasi total waktu: 3–5 bulan.",
    "Tempistica totale tipica: 3–5 mesi.",
    "Délai total typique : 3–5 mois.",
    "L'approbation du Gubernur et le délai de traitement de 14 jours pour les condotels constituent une véritable différence opérationnelle.",
    "Типичный общий срок: 3–5 месяцев.",
  ],
  "the EOR onboarding, set against the company file": [
    'answer: "La procedura richiede solitamente pochi giorni o una settimana, molto meno delle 4-8 settimane (stima Bali Zero, esclusi conto bancario e KITAS) necessarie per costituire una PT PMA."',
  ],
  "bank account processing, a phase after the company": [
    'Processing takes 2-4 weeks with in-person verification required."',
    "Processing takes 2-4 weeks with in-person verification required.",
    "L'elaborazione richiede 2-4 settimane con verifica di persona richiesta.\"",
  ],
  "permits that follow the NIB": [
    'Post-NIB permits (Sertifikat Standar, Izin) take additional 1-8 weeks depending on risk level."',
  ],
  "the deemed approval period of a permit": [
    "Если соответствующее министерство или местное правительственное учреждение не рассмотрит вашу заявку в течение определенного срока (обычно 10-15 рабочих дней для среднего риска, 20-30 для высокого риска), одобрение предоставляется по умолчанию.",
  ],
  "registering a local address after three months of residence": [
    "- Регистрация местного адреса (STTP) — если вы проживаете более 3 месяцев в одном районе",
  ],
};
const sparedSet: ReadonlySet<string> = new Set(Object.values(spared).flat());

// Lines this change rewrote that could not be red on origin/main: the sentence
// or the two lines around it name no company, so no reader of the text alone
// can tell the figure is a company file's. They are named, with the reason,
// and the test proves each old line is gone.
const retired: Array<[string, Array<[string, string]>]> = [
  [
    "the key points table and list of the incorporation article name no company within two lines",
    [
      [
        "business/foreign-company-incorporation-steps.fr.mdx",
        "| **Délai**              | 4-8 semaines                                                            |",
      ],
      [
        "business/foreign-company-incorporation-steps.fr.mdx",
        "  4. **Délai** : Prévoyez 6 à 8 semaines de bout en bout",
      ],
      [
        "business/foreign-company-incorporation-steps.id.mdx",
        "| **Jangka Waktu**               | 4-8 minggu                                                     |",
      ],
      [
        "business/foreign-company-incorporation-steps.id.mdx",
        "  4. **Jangka waktu**: Sisihkan 6–8 minggu secara keseluruhan",
      ],
      [
        "business/foreign-company-incorporation-steps.it.mdx",
        "| **Tempistiche**         | 4-8 settimane                                                   |",
      ],
      [
        "business/foreign-company-incorporation-steps.it.mdx",
        "  4. **Tempistiche**: Prevedi 6–8 settimane dall'inizio alla fine",
      ],
      [
        "business/foreign-company-incorporation-steps.mdx",
        "| **Timeline**          | 4-8 weeks                  |",
      ],
      [
        "business/foreign-company-incorporation-steps.mdx",
        "  4. **Timeline**: Allow 6–8 weeks end-to-end",
      ],
      [
        "business/foreign-company-incorporation-steps.ru.mdx",
        "| **Сроки**                  | 4-8 недель                                                                 |",
      ],
      [
        "business/foreign-company-incorporation-steps.ru.mdx",
        "  4. **Сроки**: Закладывайте 6–8 недель на весь процесс",
      ],
    ],
  ],
  [
    "a fast-track note whose journey map names the PT PMA more than two lines above it",
    [
      [
        "business/starting-a-business-in-indonesia-complete-guide.fr.mdx",
        '  fastTrackNote="L’utilisation d’un secrétaire d’entreprise professionnel peut réduire le délai total à 3-4 semaines"',
      ],
      [
        "business/starting-a-business-in-indonesia-complete-guide.id.mdx",
        '  fastTrackNote="Using a professional corporate secretary can reduce total timeline to 3-4 weeks"',
      ],
      [
        "business/starting-a-business-in-indonesia-complete-guide.it.mdx",
        '  fastTrackNote="Using a professional corporate secretary can reduce total timeline to 3-4 weeks"',
      ],
      [
        "business/starting-a-business-in-indonesia-complete-guide.mdx",
        '  fastTrackNote="Using a professional corporate secretary can reduce total timeline to 3-4 weeks"',
      ],
      [
        "business/starting-a-business-in-indonesia-complete-guide.ru.mdx",
        '  fastTrackNote="Использование профессионального корпоративного секретаря может сократить общий срок до 3-4 недель"',
      ],
    ],
  ],
  [
    "the map runs from site review to operating approval, not the incorporation, so it says that timing varies",
    [
      [
        "business_regulations/setting-up-a-pt-pma-in-2026-costs-capital-and-ongoing.id.mdx",
        '  estimatedTotal="4–6 minggu"',
      ],
      [
        "business_regulations/setting-up-a-pt-pma-in-2026-costs-capital-and-ongoing.mdx",
        '  estimatedTotal="4–6 weeks"',
      ],
    ],
  ],
  [
    "the conversion matrix and summary rows name no company in the row",
    [
      [
        "immigration/kitas-upgrade-downgrade-conversion.fr.mdx",
        "| **E33G → E28A**      | ✅ Oui      | ✅ Oui         | Élevée     | 4-6 semaines | IDR 42M+ (incl. PT) |",
      ],
      [
        "immigration/kitas-upgrade-downgrade-conversion.id.mdx",
        "| **E33G → E28A**     | ✅ Ya      | ✅ Ya     | Tinggi       | 4-6 minggu        | IDR 42M+ (termasuk PT) |",
      ],
      [
        "immigration/kitas-upgrade-downgrade-conversion.it.mdx",
        "| **E33G → E28A**     | ✅ Sì         | ✅ Sì        | Alta        | 4-6 settimane      | IDR 42M+ (incl. PT)  |",
      ],
      [
        "immigration/kitas-upgrade-downgrade-conversion.mdx",
        "| **E33G → E28A**     | ✅ Yes     | ✅ Yes    | High       | 4-6 weeks     | IDR 42M+ (incl. PT) |",
      ],
      [
        "immigration/kitas-upgrade-downgrade-conversion.ru.mdx",
        "| **E33G → E28A**     | ✅ Да      | ✅ Да        | Высокая   | 4-6 недель   | IDR 42M+ (вкл. PT) |",
      ],
      [
        "immigration/kitas-upgrade-downgrade-conversion.fr.mdx",
        "| **E33G → E25B**      | ✅ Oui      | ✅ Oui         | Élevée     | 4-8 semaines | IDR 61M+ (incl. PT) |",
      ],
      [
        "immigration/kitas-upgrade-downgrade-conversion.fr.mdx",
        "| E33G → E25B      | 4-6 semaines | 1 semaine  | 2-3 semaines     | 7-10 semaines |",
      ],
      [
        "immigration/kitas-upgrade-downgrade-conversion.fr.mdx",
        "- E33G → E25B (entreprise locale) : IDR 61M, 7-10 semaines",
      ],
      [
        "immigration/kitas-upgrade-downgrade-conversion.id.mdx",
        "| **E33G → E25B**     | ✅ Ya      | ✅ Ya     | Tinggi       | 4-8 minggu        | IDR 61M+ (termasuk PT) |",
      ],
      [
        "immigration/kitas-upgrade-downgrade-conversion.id.mdx",
        "| E33G → E25B     | 4-6 minggu | 1 minggu   | 2-3 minggu     | 7-10 minggu |",
      ],
      [
        "immigration/kitas-upgrade-downgrade-conversion.id.mdx",
        "- E33G → E25B (perusahaan lokal): IDR 61M, 7-10 minggu",
      ],
      [
        "immigration/kitas-upgrade-downgrade-conversion.it.mdx",
        "| **E33G → E25B**     | ✅ Sì         | ✅ Sì        | Alta        | 4-8 settimane      | IDR 61M+ (incl. PT)  |",
      ],
      [
        "immigration/kitas-upgrade-downgrade-conversion.it.mdx",
        "| E33G → E25B       | 4-6 settimane | 1 settimana  | 2-3 settimane | 7-10 settimane |",
      ],
      [
        "immigration/kitas-upgrade-downgrade-conversion.it.mdx",
        "- E33G → E25B (società locale): IDR 61M, 7-10 settimane",
      ],
      [
        "immigration/kitas-upgrade-downgrade-conversion.mdx",
        "| **E33G → E25B**     | ✅ Yes     | ✅ Yes    | High       | 4-8 weeks     | IDR 61M+ (incl. PT) |",
      ],
      [
        "immigration/kitas-upgrade-downgrade-conversion.mdx",
        "| E33G → E25B     | 4-6 weeks   | 1 week       | 2-3 weeks       | 7-10 weeks |",
      ],
      [
        "immigration/kitas-upgrade-downgrade-conversion.mdx",
        "- E33G → E25B (local company): IDR 61M, 7-10 weeks",
      ],
      [
        "immigration/kitas-upgrade-downgrade-conversion.ru.mdx",
        "| **E33G → E25B**     | ✅ Да      | ✅ Да        | Высокая   | 4-8 недель   | IDR 61M+ (вкл. PT) |",
      ],
      [
        "immigration/kitas-upgrade-downgrade-conversion.ru.mdx",
        "| E33G → E25B    | 4-6 недель | 1 неделя | 2-3 недели      | 7-10 недель |",
      ],
      [
        "immigration/kitas-upgrade-downgrade-conversion.ru.mdx",
        "- E33G → E25B (местная компания): IDR 61M, 7-10 недель",
      ],
    ],
  ],
  [
    "the total of a conversion names no company within two lines",
    [
      [
        "immigration/spouse-dependent-work-rights.fr.mdx",
        "**Délai total :** 6 à 10 semaines",
      ],
      [
        "immigration/spouse-dependent-work-rights.id.mdx",
        "**Total jangka waktu:** 6-10 minggu",
      ],
      [
        "immigration/spouse-dependent-work-rights.it.mdx",
        "**Tempistica totale:** 6-10 settimane",
      ],
      [
        "immigration/spouse-dependent-work-rights.mdx",
        "**Total timeline:** 6-10 weeks",
      ],
      [
        "immigration/spouse-dependent-work-rights.ru.mdx",
        "**Общий срок:** 6–10 недель",
      ],
    ],
  ],
];

const guilt: Array<[string, string?]> = [
  ["Pendirian PT PMA memakan waktu total 12 bulan"],
  ["PT PMA setup takes 4-12 weeks total."],
  ["Setup ~IDR 25M, 2-3 weeks processing.", "PT PMA setup"],
  [
    "PT PMA setup costs approximately IDR 25M-50M with 2-3 weeks processing time via OSS.",
  ],
  ["incorporation typically takes six to eight weeks from document submission"],
  ["| PT PMA Setup (Creative Industry) | ... | 8-12 weeks |"],
  ['duration: "4-6 weeks"', 'title: "Establish PT PMA"'],
  ["Establish PT PMA (~3-6 months)"],
  ["**PT PMA registration** (2-3 months)"],
  ["1. **PT PMA incorporation** — notary deed, AHU registration (~2–4 weeks)"],
  ["4-8 weeks for company setup"],
  ["La costituzione di una PT PMA richiede generalmente 4-12 settimane"],
  [
    "Il processo richiede 2-4 settimane con un agente professionale",
    "costituzione PT PMA",
  ],
  ["l'incorporazione richiede tipicamente da sei a otto settimane"],
  ["Tempo di elaborazione: 2-3 settimane", "PT PMA"],
  ["PT PMA registration (2-3 mesi)"],
  [
    "La costituzione PT PMA può ora essere completata in quattro a otto settimane",
  ],
  ["Mendirikan PT PMA membutuhkan 4-12 minggu"],
  [
    "Proses pendirian PT PMA memakan waktu 2-4 minggu dengan bantuan agen profesional",
  ],
  ["pendirian biasanya memakan waktu enam hingga delapan minggu"],
  ["Pendirian PT PMA memakan empat hingga enam minggu"],
  ["Establish PT PMA (~3-6 bulan)"],
  ["L'incorporation prend généralement six à huit semaines"],
  ["Délai de traitement : 2à3 semaines", "création PT PMA"],
  ["création d'une PT PMA de quatre à huit semaines"],
  ["PT PMA registration (2à3 mois)"],
  ["создание PT PMA занимает от четырех до восьми недель"],
  ["incorporation обычно занимает от шести до восьми недель"],
  ["Срок обработки: 2-3 недели", "регистрация PT PMA"],
  ["PT PMA registration (2–3 месяца)"],
  [
    "Fast-track possible in 4 weeks.",
    "How long does it take to set up a PT PMA?",
  ],
  [
    "Target 2-4 minggu untuk kegiatan berisiko rendah",
    "Berapa lama pendirian PT PMA?",
  ],
  [
    "Obiettivo di 2-4 settimane per attività a basso rischio",
    "Quanto tempo richiede la costituzione di una PT PMA?",
  ],
  [
    "Comptez 4 à 6 semaines pour un dossier simple",
    "Combien de temps prend la création d'une PT PMA ?",
  ],
  [
    "Закладывайте 4-6 недель на стандартный пакет",
    "Сколько времени занимает регистрация PT PMA?",
  ],
  ["Your PT PMA is ready in 2-3 weeks."],
  ["PT PMA siap dalam 2-3 minggu."],
  ["Una PT PMA si apre in 2-3 settimane."],
  ["Votre PT PMA est prête en 2 à 3 semaines."],
  ["PT PMA открывается за 2-3 недели."],
];

const guiltOnMain: Array<[string, string?]> = [
  [
    "Company setup takes 2-3 weeks (Bali Zero estimate, excluding bank account and KITAS).",
  ],
  ["PT PMA setup takes 2-3 weeks for low-risk sectors."],
  ["Создание PT PMA занимает 2-3 недели без риска"],
  [
    "PT PMA setup takes 4-8 weeks (Bali Zero estimate, excluding bank account and KITAS) or 2-3 weeks with an agent.",
  ],
  ["PT PMA setup with RPTKA takes 2-3 weeks."],
  ["PT PMA setup and facility checks take 2-3 weeks."],
  ["PT PMA setup takes 2-3 weeks (company setup is longest step)"],
  ["PT PMA setup takes 10-15 working days."],
  ["PT PMA setup takes 15 working days."],
  ["PT PMA setup takes 3 weeks."],
  ["PT PMA setup takes two to three weeks."],
  ["PT PMA setup takes six to ten weeks."],
  ["La costituzione di una PT PMA richiede due-tre settimane."],
  ["La costituzione di una PT PMA richiede dalle quattro alle sei settimane."],
  ["La création d'une PT PMA prend deux à trois semaines."],
  ["Pendirian PT PMA memakan waktu dua hingga tiga minggu."],
  ["Создание PT PMA занимает от двух до трех недель."],
  [
    "PT PMA setup takes 4-8 weeks (Bali Zero estimate, including bank account and KITAS).",
  ],
  [
    "PT PMA setup takes 4-8 weeks (stima Bali Zero, esclusi conto bancario e KITAS).",
  ],
  [
    "PT PMA setup takes 4-8 weeks (estimasi Bali Zero, di luar rekening bank dan KITAS).",
  ],
  [
    "PT PMA registration takes 4-8 weeks (Bali Zero estimate, excluding bank account and KITAS): notary deed (3-5 days), OSS/NIB (1-3 days), bank account (2-4 weeks).",
  ],
  [
    "PT PMA setup takes 4-8 weeks in total (Bali Zero estimate, excluding bank account and KITAS). Week 1-2: planning and documents. Week 4-8: bank account and capital deposit. Week 6-12: KITAS and work permit if needed.",
  ],
  ['estimatedTotal="2-3 weeks"', "Company registration journey"],
  ['duration: "2-3 weeks"', 'title: "Register the company"'],
  [
    "E33G to E25B conversion: 4-8 weeks including company setup, RPTKA and KITAS",
  ],
  [
    "La procedura richiede pochi giorni, molto meno rispetto ai mesi necessari per costituire una PT PMA.",
  ],
  ["Mendirikan PT PMA yang memakan waktu berbulan-bulan."],
];

const innocence = [
  "Biaya pendirian PT PMA mencakup akta, NIB, dan pelaporan pajak bulanan selama 12 bulan",
  "PT PMA setup takes 4-8 weeks (Bali Zero estimate, excluding bank account and KITAS).",
  "Bank account opening takes 2-4 weeks with in-person verification",
  "AHU approval (5-7 days), NPWP (2-3 days), OSS/NIB (1-3 days)",
  "RPTKA approval: 2-4 weeks",
  "Second RPTKA approval takes 2-4 weeks",
  "| NIB Registration (OSS) | Issued after the deed | 2-4 weeks |",
  "| Planning and documents | 1-2 weeks | Weeks 1-2 |",
  "| Notary deed and legal entity | 1-2 weeks | Weeks 2-4 |",
  "| Tax and OSS registration | 1 week | Weeks 3-5 |",
  "Week 1-2: planning and documents. Week 2-3: notary deed and AHU. Week 3-4: NPWP and OSS/NIB.",
  "Not counted in this total: bank account and capital deposit (week 4-8), KITAS and work permit if needed (week 6-12).",
  "PT PMA registration takes 4-8 weeks (Bali Zero estimate, excluding bank account and KITAS): company name reservation (1-3 days), notary deed (3-5 days), AHU approval (5-7 days), NPWP (2-3 days), OSS/NIB (1-3 days). Bank account opening (2-4 weeks) is separate and not counted in this total.",
  "PT PMA compliance: RUPS within six months of fiscal year-end",
  "Total timeline: 4-6 weeks (no company establishment needed)",
  "E33G to E25B conversion: company setup 4-8 weeks (Bali Zero estimate, excluding bank account and KITAS), plus RPTKA and KITAS; total confirmed in the quote",
  "Timeline varies by location and licences required",
  'estimatedTotal="Timing varies by site and required approvals."',
  "La costituzione di una PT PMA richiede 4-8 settimane (stima Bali Zero, esclusi conto bancario e KITAS)",
  "L'apertura del conto bancario richiede 2-4 settimane",
  "I tempi variano secondo la sede e le autorizzazioni richieste",
  "Proses pendirian PT PMA 4-8 minggu (estimasi Bali Zero, di luar rekening bank dan KITAS)",
  "Pembukaan rekening bank 2-4 minggu",
  "persetujuan AHU 5-7 hari",
  "La création d'une PT PMA prend 4 à 8 semaines (estimation Bali Zero, hors compte bancaire et KITAS)",
  "Ouverture du compte bancaire : 2 à 4 semaines",
  "создание PT PMA занимает 4-8 недель (оценка Bali Zero, без банковского счёта и KITAS)",
  "Открытие банковского счёта занимает 2-4 недели",
  "A PT PMA requires its director to hold a passport valid for 18 months.",
  "Pendirian PT PMA: modal disetor dikunci selama 12 bulan.",
  "La PT PMA richiede che il direttore abbia un passaporto valido per 18 mesi.",
  "Création de la PT PMA : le capital reste bloqué 12 mois.",
  "После регистрации PT PMA отчёт LKPM подаётся раз в 3 месяца.",
];

const conversionGuilt = [
  "| E33G → E25B | 4-6 weeks | 1 week | 2-3 weeks | 7-10 weeks |",
  "| E33G → E25B | 4-6 minggu | 1 minggu | 2-3 minggu | 7-10 minggu |",
  "| E33G → E25B | 4-6 settimane | 1 settimana | 2-3 settimane | 7-10 settimane |",
  "| E33G → E25B | 4-6 semaines | 1 semaine | 2-3 semaines | 7-10 semaines |",
  "| E33G → E25B | 4-6 недель | 1 неделя | 2-3 недели | 7-10 недель |",
];
const conversionInnocence = [
  "| E33G → E28A | company setup 4-8 weeks (Bali Zero estimate, excluding bank account and KITAS), plus KITAS; total confirmed in the quote |",
  "| E33G → E28A | pendirian perusahaan 4-8 minggu (estimasi Bali Zero, di luar rekening bank dan KITAS), ditambah KITAS; total dikonfirmasi dalam penawaran |",
  "| E33G → E28A | costituzione della società 4-8 settimane (stima Bali Zero, esclusi conto bancario e KITAS), più KITAS; totale confermato in preventivo |",
  "| E33G → E28A | création de la société 4 à 8 semaines (estimation Bali Zero, hors compte bancaire et KITAS), plus KITAS ; total confirmé dans le devis |",
  "| E33G → E28A | создание компании 4-8 недель (оценка Bali Zero, без банковского счёта и KITAS), плюс KITAS; общий срок подтверждается в коммерческом предложении |",
];

const sectoralGuilt = [
  'answer: "Pendirian PT PMA memakan waktu 4-8 minggu (estimasi Bali Zero, di luar rekening bank dan KITAS), termasuk izin sektoral."',
  'answer: "La costituzione di una PT PMA richiede 4-8 settimane (stima Bali Zero, esclusi conto bancario e KITAS), incluse le licenze settoriali."',
];
const sectoralInnocence = [
  'answer: "Izin sektoral memerlukan waktu tambahan setelah NIB."',
  'answer: "Le licenze settoriali richiedono tempo aggiuntivo dopo il NIB."',
];

const repeatedTotalGuilt = [
  "Total timeline: company setup 4-8 weeks; total confirmed in the quote",
  "Total waktu: pendirian perusahaan 4-8 minggu; total dikonfirmasi dalam penawaran",
  "Tempistica totale: costituzione della società 4-8 settimane; totale confermato in preventivo",
  "Délai total : création de la société 4 à 8 semaines ; total confirmé dans le devis",
  "Общий срок: создание компании 4-8 недель; общий срок подтверждается в коммерческом предложении",
];
const repeatedTotalInnocence = [
  "Timeline: company setup 4-8 weeks; total confirmed in the quote",
  "Jangka waktu: pendirian perusahaan 4-8 minggu; total dikonfirmasi dalam penawaran",
  "Tempistica: costituzione della società 4-8 settimane; totale confermato in preventivo",
  "Délai : création de la société 4 à 8 semaines ; total confirmé dans le devis",
  "Срок: создание компании 4-8 недель; общий срок подтверждается в коммерческом предложении",
];

describe("PT PMA constitution time has one labelled estimate", () => {
  it.each([...guilt, ...guiltOnMain])("rejects: %s", (line, context) =>
    expect(wrongLine(line, context ?? line)).toBe(true),
  );

  it.each(innocence)("spares: %s", (line) =>
    expect(wrongLine(line, `PT PMA setup guide\n${line}`, sparedSet)).toBe(
      false,
    ),
  );

  it.each(conversionGuilt)("rejects conversion bundle: %s", (line) =>
    expect(wrongConversionClaim(line)).toBe(true),
  );

  it.each(conversionInnocence)("spares conversion bundle: %s", (line) =>
    expect(wrongConversionClaim(line)).toBe(false),
  );

  it.each(sectoralGuilt)("rejects sectoral scope: %s", (line) =>
    expect(wrongSectoralScope(line)).toBe(true),
  );

  it.each(sectoralInnocence)("spares sectoral scope: %s", (line) =>
    expect(wrongSectoralScope(line)).toBe(false),
  );

  it.each(repeatedTotalGuilt)("rejects repeated total: %s", (line) =>
    expect(wrongRepeatedTotal(line)).toBe(true),
  );

  it.each(repeatedTotalInnocence)("spares repeated total: %s", (line) =>
    expect(wrongRepeatedTotal(line)).toBe(false),
  );

  it.each(families)("has the expected base article: %s", (family) => {
    expect(fs.existsSync(path.join(articlesDir, `${family}.mdx`))).toBe(true);
  });

  it("keeps the closure article it does not read", () => {
    expect(fs.existsSync(path.join(articlesDir, `${closureArticle}.mdx`))).toBe(
      true,
    );
  });

  it.each(targetFiles)("%s has no contradictory constitution time", (file) => {
    const raw = fs.readFileSync(path.join(articlesDir, file), "utf8");
    expect(wrongClaims(raw, sparedSet)).toEqual([]);
  });

  it("names only sentences that still stand in a target article", () => {
    const all = targetFiles
      .map((file) => fs.readFileSync(path.join(articlesDir, file), "utf8"))
      .join("\n");
    expect(
      [...sparedSet].filter((sentence) => !all.includes(sentence)),
    ).toEqual([]);
  });

  it.each(
    retired.flatMap(([why, lines]) =>
      lines.map(([file, text]) => [why, file, text] as const),
    ),
  )("retired line is gone (%s): %s", (_why, file, text) => {
    const lines = fs
      .readFileSync(path.join(articlesDir, file), "utf8")
      .split("\n");
    expect(lines).not.toContain(text);
  });

  it("labels the homepage FAQ estimate", () => {
    const faq = fs.readFileSync(
      path.resolve(articlesDir, "../../components/seo/HomepageFAQ.tsx"),
      "utf8",
    );
    expect(faq).toContain(
      "Company setup: 4-8 weeks (Bali Zero estimate, excluding bank account and KITAS).",
    );
  });
});
