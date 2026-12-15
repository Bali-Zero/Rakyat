import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

type Locale = "en" | "id" | "it" | "fr" | "ru";
type Concern = "q19" | "q20" | "q26" | "q34";

const ARTICLES_DIR = process.env.ARTICLES_TEST_DIR
  ? path.resolve(process.env.ARTICLES_TEST_DIR)
  : path.join(process.cwd(), "src/content/articles");
const CONTENT_DIR = process.env.ARTICLES_TEST_DIR
  ? path.dirname(ARTICLES_DIR)
  : path.join(process.cwd(), "src/content");
const SRC_DIR = path.dirname(CONTENT_DIR);
const LOCALES: Locale[] = ["en", "id", "it", "fr", "ru"];

const localeFile = (slug: string, locale: Locale) =>
  `${slug}${locale === "en" ? "" : `.${locale}`}.mdx`;
const filesFor = (slug: string, concerns: Concern[]) =>
  LOCALES.map((locale) => ({
    file: localeFile(slug, locale),
    locale,
    concerns,
  }));
const filesForLocales = (
  slug: string,
  concerns: Concern[],
  locales: Locale[],
) =>
  locales.map((locale) => ({
    file: localeFile(slug, locale),
    locale,
    concerns,
  }));

const TARGETS = [
  ...filesFor("business/kbli-2025-automotive-food-textile-wholesale-bali", [
    "q19",
  ]),
  ...filesFor("business/kbli-2025-food-beverage-fnb", ["q19"]),
  ...filesFor("immigration/indonesia-visa-timeline-comparison", [
    "q20",
    "q26",
    "q34",
  ]),
  ...filesFor("immigration/visa-agent-vs-diy-indonesia", ["q20"]),
  ...filesFor("immigration/kitap-permanent-residence-guide", ["q20"]),
  ...filesFor("immigration/e31b-spouse-dependent-kitas-guide", ["q20"]),
  ...filesFor("immigration/family-reunification-indonesia", ["q26"]),
  ...filesFor("immigration/divorce-kitas-implications", ["q26"]),
  ...filesFor("immigration/business-visit-vs-work-visa-indonesia-guide", [
    "q34",
  ]),
  ...filesFor("immigration/kitas-renewal-denied-common-reasons", ["q34"]),
  ...filesFor("immigration/e23-employee-kitas-guide", ["q34"]),
  ...filesFor("immigration/spouse-dependent-work-rights", ["q34"]),
  ...filesFor("immigration/kitas-side-business-freelance", ["q34"]).filter(
    ({ locale }) => locale !== "id",
  ),
  ...filesFor("immigration/kitas-transfer-change-sponsor", ["q34"]),
  ...filesFor("immigration/e25b-director-kitas-guide", ["q34"]),
  ...filesFor("immigration/work-permit-timeline", ["q34"]),
  ...filesFor("immigration/rptka-foreign-worker-plan-guide", ["q34"]),
  ...filesFor("immigration/rptka-imta-explained", ["q34"]),
  ...filesFor("immigration/kitas-extension-renewal-guide", ["q34"]),
  ...filesForLocales(
    "immigration/inside-indonesias-toughest-visa-rules-for-foreign-talent-and-event-workers",
    ["q34"],
    ["en", "id", "it"],
  ),
  ...filesFor(
    "immigration/indonesia-work-visa-landscape-what-foreign-workers-must-know",
    [],
  ),
  ...filesFor("immigration/retirement-visa-indonesia", ["q26"]),
  ...filesFor("immigration/kitas-upgrade-downgrade-conversion", []),
  ...filesForLocales(
    "immigration/kitas-2026-the-complete-indonesia-work-stay-permit-roadmap",
    [],
    ["en", "id", "it"],
  ),
];

const WORDS: Record<number, string> = {
  2: "2|two|dua|due|deux|два",
  3: "3|three|tiga|tre|trois|три|трёх",
  4: "4|four|empat|quattro|quatre|четыре",
  5: "5|five|lima|cinque|cinq|пять|пяти",
  6: "6|six|enam|sei|шесть",
  7: "7|seven|tujuh|sette|sept|семь|семи",
  8: "8|eight|delapan|otto|huit|восемь",
  9: "9|nine|sembilan|nove|neuf|девять",
  10: "10|ten|sepuluh|dieci|dix|десять",
  12: "12|twelve|dua belas|dodici|douze|двенадцать",
  14: "14|fourteen|empat belas|quattordici|quatorze|четырнадцать",
  15: "15|fifteen|lima belas|quindici|quinze|пятнадцать",
  20: "20|twenty|dua puluh|venti|vingt|двадцать",
  30: "30|thirty|tiga puluh|trenta|trente|тридцать",
  45: "45|forty[- ]five|empat puluh lima|quarantacinque|quarante-cinq|сорок пять",
  60: "60|sixty|enam puluh|sessanta|soixante|шестьдесят",
  90: "90|ninety|sembilan puluh|novanta|quatre-vingt-dix|девяносто",
};
const joiner =
  "(?:\\s*(?:-|–|—|to|and|dan|e|et|и|hingga|sampai|a|à|до|по)\\s*)";
const rangeSource = (a: number, b: number) =>
  `(?<![\\p{L}\\p{N}])(?:${WORDS[a]})${joiner}(?:${WORDS[b]})(?![\\p{L}\\p{N}])`;
const range = (a: number, b: number) => new RegExp(rangeSource(a, b), "iu");

const days =
  /(?:working days?|days?|hari kerja|hari|giorni lavorativi|giorni|jours ouvrables|jours|рабоч(?:их|ие) (?:дней|дня)|дн(?:ей|я)?)/iu;
const weeks = /(?:weeks?|minggu|settimane|semaines|недел\p{L}*)/iu;
const months = /(?:months?|bulan|mesi|mois|месяц\p{L}*)/iu;
const customs =
  /(?:Bea Cukai|customs|douane|dogana|bea cukai|тамож|NPP?B+KC|NIB|bureaucr|birokr|burocr|бюрократ)/iu;
const quote = {
  en: /confirmed in the quote/iu,
  id: /dikonfirmasi dalam penawaran harga/iu,
  it: /confermat[oa] in preventivo/iu,
  fr: /confirmé dans le devis/iu,
  ru: /уточняется в коммерческом предложении/iu,
};
const working = {
  en: /working days?/iu,
  id: /hari kerja/iu,
  it: /giorni lavorativi/iu,
  fr: /jours ouvrables/iu,
  ru: /рабоч(?:их|ие) (?:дней|дня)/iu,
};
const officialRPTKAStep = {
  en: /(?:official Kemnaker ceiling|Kemnaker[’']s official ceiling)[^\n]{0,80}\b2\b\s+working days? per step/iu,
  id: /batas waktu resmi Kemnaker[^\n]{0,80}\b2\b\s+hari kerja per tahap/iu,
  it: /termine massimo ufficiale(?: di)? Kemnaker[^\n]{0,80}\b2\b\s+giorni lavorativi per fase/iu,
  fr: /délai maximal officiel de Kemnaker[^\n]{0,80}\b2\b\s+jours ouvrables par étape/iu,
  ru: /официальный предельный срок Kemnaker[^\n]{0,80}\b2\b\s+рабочих дня на этап/iu,
};

function isRanged(line: string, a: number, b: number, unit: RegExp): boolean {
  const attachedUnit = new RegExp(
    `${rangeSource(a, b)}(?:[\\s*_~:;,()[\\]{}'"-]{0,16})${unit.source}`,
    "iu",
  );
  return attachedUnit.test(line);
}

const legacyExactClaims = [
  /\*\*Total:?\*\*.*60[-–—]90\s+(?:working\s+)?days/iu,
  /\*\*Total:?\*\*.*30[-–—]45\s+(?:working\s+)?days/iu,
  /\*\*Timeline:?\*\*.*3[-–—]5\s+weeks/iu,
  /6[-–—]8\s+months\s+average/iu,
  /Full timeline from RPTKA to KITAS:\s*4[-–—]8\s+weeks/iu,
  /["']5[-–—]14\s+days for approval["']/iu,
  /RPTKA approval usually takes\s+1[-–—]2\s+weeks/iu,
  /E33F[^\n]{0,100}2[-–—]4\s+weeks/iu,
  /NPP?B+KC[^\n]{0,80}45\s*(?:-|–|—|à)\s*60\s+(?:days|hari|giorni|jours|дней)/iu,
];

function staleClaim(line: string): boolean {
  if (legacyExactClaims.some((claim) => claim.test(line))) return true;

  if (
    customs.test(line) &&
    (isRanged(line, 60, 90, days) ||
      (/NPBBKC|Bea Cukai/iu.test(line) && isRanged(line, 4, 8, weeks)))
  ) {
    return true;
  }

  const cancellation =
    /bank statement|rekening koran|estratti conto|relevés bancaires|банковск|cancel|cancellation|resolve|grace|renew|before expiry|pembatal|menyelesaikan|perpanjang|sebelum berakhir|annull|rinnovo|prima della scadenza|résoudre|annulation|renouvel|avant l.expiration|отмен|аннулир|продлен|до истечения|решить/iu;
  if (
    /KITAP/iu.test(line) &&
    !cancellation.test(line) &&
    (isRanged(line, 60, 90, days) ||
      isRanged(line, 6, 8, months) ||
      isRanged(line, 9, 12, months) ||
      isRanged(line, 3, 6, months))
  ) {
    return true;
  }
  if (
    /(?:Document review|Background check|Approval and KITAP issuance|Peninjauan dokumen|Pemeriksaan latar belakang|Persetujuan dan penerbitan KITAP|Revisione dei documenti|Controllo dei precedenti|Approvazione e rilascio del KITAP|Examen des documents|Vérification des antécédents|Approbation et délivrance du KITAP|Проверка документов|Проверка биографии|Одобрение и выдача KITAP)/iu.test(
      line,
    ) &&
    (isRanged(line, 2, 4, weeks) || isRanged(line, 4, 8, weeks))
  ) {
    return true;
  }

  if (
    /E33E|E33F/iu.test(line) &&
    (isRanged(line, 30, 45, days) ||
      isRanged(line, 3, 5, weeks) ||
      isRanged(line, 2, 4, weeks))
  ) {
    return true;
  }

  const rptkaFalseFriend =
    /cancel|pembatal|annull|annulation|отмен|аннулир|renew|perpanjang|rinnovo|renouvel|продлен|prepar|persiap|prépar|подготов|after RPTKA approval|setelah persetujuan RPTKA|dopo l.approvazione RPTKA|après l.approbation du RPTKA|после одобрения RPTKA|including RPTKA|termasuk RPTKA|inclus[oa] RPTKA|y compris RPTKA|comprenant le RPTKA|включая RPTKA|before .*expir|sebelum .*kedal|prima .*scad|avant .*expir|до .*истеч|(?:error|kesalahan|errore|erreur|ошибк).*(?:RPTKA)|RPTKA.*(?:error|kesalahan|errore|erreur|ошибк)/iu;
  const rptkaRanges = [
    [1, 2, weeks],
    [5, 7, days],
    [5, 10, days],
    [2, 4, weeks],
    [2, 3, weeks],
    [10, 15, days],
    [10, 20, days],
    [5, 14, days],
    [3, 5, days],
    [7, 14, days],
    [14, 21, days],
    [14, 30, days],
    [8, 12, weeks],
  ] as const;
  const officialRPTKA =
    /RPTKA[^\n]{0,100}(?:official|resmi|ufficiale|officiel|официальн)[^\n]{0,80}\b2\b|(?:official|resmi|ufficiale|officiel|официальн)[^\n]{0,80}\b2\b[^\n]{0,100}RPTKA/iu;
  const kitasIssuance =
    /E25B Director KITAS|KITAS Direktur E25B|E25B Director|KITAS directeur E25B|KITAS директора E25B/iu;
  return (
    /RPTKA/iu.test(line) &&
    !rptkaFalseFriend.test(line) &&
    !officialRPTKA.test(line) &&
    !kitasIssuance.test(line) &&
    rptkaRanges.some(([a, b, unit]) => isRanged(line, a, b, unit))
  );
}

const fileStaleClaims: Array<{ file: RegExp; claim: RegExp }> = [
  {
    file: /work-permit-timeline/iu,
    claim:
      /fastest processing[^\n]*3[-–—]4\s+weeks|pemrosesan tercepat[^\n]*3[-–—]4\s+minggu|tempo minimo[^\n]*3[-–—]4\s+settimane|estimatedTotal=.*4[-–—]8|plan(?: for)?[^\n]*6[-–—]8\s+weeks|rencanakan[^\n]*6[-–—]8\s+minggu|pianificate[^\n]*6[-–—]8\s+settimane|prévoyez[^\n]*6\s*(?:à|-)\s*8\s+semaines|планируйте[^\n]*6[-–—]8\s+недел|Total:\s*"(?:4\s+weeks|5[-–—]7\s+weeks|7[-–—]9\s+weeks|4\s+semaines|5[-–—]7\s+semaines|7[-–—]9\s+semaines|4\s+недел\p{L}*|5[-–—]7\s+недел\p{L}*|7[-–—]9\s+недел\p{L}*)"/iu,
  },
  {
    file: /e23-employee-kitas-guide/iu,
    claim:
      /(?:Timeline|Jangka waktu|Tempistiche|Délai|Срок)[^\n]*(?:2\s*(?:-|–|à)\s*4|6\s*(?:-|–|à)\s*10)\s+(?:weeks|minggu|settimane|semaines|недел\p{L}*)|3\s*(?:-|–|à)\s*6\s+(?:months|bulan|mesi|mois|месяц\p{L}*)/iu,
  },
  {
    file: /indonesia-visa-timeline-comparison/iu,
    claim:
      /(?:E23|E25B|Total|Totale|Всего)[^\n]*30\s*(?:-|–|à)\s*45\s+(?:working days|hari kerja|giorni lavorativi|jours ouvrables|рабочих дней)|KITAP[^\n]*(?:4\s*(?:-|–|à)\s*6\s+(?:months|bulan|mesi|mois|месяц\p{L}*)|6\+\s*(?:months|bulan|mesi|mois|месяц\p{L}*))/iu,
  },
  {
    file: /visa-agent-vs-diy-indonesia/iu,
    claim:
      /E25B[^\n]*30\s*(?:-|–|à)\s*45\s+(?:working days|hari kerja|giorni lavorativi|jours ouvrables|рабочих дней)/iu,
  },
  {
    file: /business-visit-vs-work-visa-indonesia-guide/iu,
    claim:
      /10\s*(?:-|–|à)\s*14\s+(?:working days|days|hari kerja|hari|giorni lavorativi|giorni|jours ouvrables|jours|рабочих дней|дней)[^\n]*RPTKA/iu,
  },
  {
    file: /e25b-director-kitas-guide/iu,
    claim:
      /\*\*(?:3\s*(?:-|–|à)\s*4|3\s*(?:-|–|à)\s*5)\s+(?:weeks|minggu|settimane|semaines|недел\p{L}*)\*\*/iu,
  },
  {
    file: /kitas-transfer-change-sponsor/iu,
    claim:
      /(?:Takes|takes|Membutuhkan|memerlukan|Richiede|zone grise|area abu|legal gray|zona grigia|серой зоне|Total estimated|Total perkiraan|Tempo totale|Durée totale|Общее предполагаемое|Budget|Anggarkan|Prevedi|Prévoyez|Запланируйте)[^\n]*2\s*(?:-|–|à)\s*4\s+(?:weeks|minggu|settimane|semaines|недел\p{L}*)/iu,
  },
  {
    file: /e31b-spouse-dependent-kitas-guide/iu,
    claim:
      /6\s*(?:-|–|à)\s*10\s+(?:weeks|minggu|settimane|semaines|недел\p{L}*)/iu,
  },
  {
    file: /spouse-dependent-work-rights/iu,
    claim:
      /(?:4\s*(?:-|–|à)\s*8|6\s*(?:-|–|à)\s*10)\s+(?:weeks|minggu|settimane|semaines|недел\p{L}*)/iu,
  },
  {
    file: /divorce-kitas-implications/iu,
    claim:
      /(?:4\s*(?:-|–|à)\s*8|3\s*(?:-|–|à)\s*6)\s+(?:weeks|minggu|settimane|semaines|недел\p{L}*)/iu,
  },
  {
    file: /kitap-permanent-residence-guide/iu,
    claim:
      /(?:Month|Bulan|Mese|Mois|Месяц)\s+(?:1\s*(?:-|–)\s*2|3\s*(?:-|–)\s*4|5\s*(?:-|–)\s*10|11\s*(?:-|–)\s*12)/iu,
  },
  {
    file: /rptka-imta-explained/iu,
    claim:
      /estimatedTotal=.*1\s*(?:-|–)\s*2|duration:\s*"5\s*(?:-|–)\s*10\s+(?:days|jours|дней)"/iu,
  },
  {
    file: /kitas-extension-renewal-guide/iu,
    claim:
      /14\s*(?:-|–|à)\s*21\s+(?:working days|hari kerja|giorni lavorativi|jours ouvrables|рабочий день)/iu,
  },
  {
    file: /inside-indonesias-toughest-visa-rules/iu,
    claim:
      /approval timelines[^\n]*four to six weeks|waktu persetujuan[^\n]*empat hingga enam minggu|tempi di approvazione[^\n]*quattro a sei settimane/iu,
  },
  {
    file: /indonesia-work-visa-landscape/iu,
    claim:
      /eight to twelve weeks|delapan hingga dua belas minggu|otto a dodici settimane|huit à douze semaines|восьми до двенадцати недель/iu,
  },
  {
    file: /retirement-visa-indonesia/iu,
    claim:
      /(?:2\s*(?:-|–|à)\s*4|2\s*(?:-|–)\s*3|7\s*(?:-|–)\s*14)\s+(?:weeks|minggu|settimane|semaines|недел\p{L}*|days|jours|дней)/iu,
  },
  {
    file: /retirement-visa-indonesia/u,
    claim: /^\s{6}duration:\s*"(?!Visa stage)/u,
  },
  {
    file: /kitas-upgrade-downgrade-conversion/iu,
    claim:
      /answerSnippet[^\n]*2\s*(?:-|–)\s*4\s+(?:weeks|minggu|settimane|semaines|недел\p{L}*)|E23\s*(?:→|↔)\s*E25B[^\n]*(?:2\s*(?:-|–)\s*4|5\s*(?:-|–)\s*7)\s+(?:weeks|minggu|settimane|semaines|недел\p{L}*)|E25B\s*→\s*E23[^\n]*2\s*(?:-|–)\s*4\s+(?:weeks|minggu|settimane|semaines|недел\p{L}*)|E28A\s*→\s*E25B[^\n]*3\s*(?:-|–)\s*5\s+(?:weeks|minggu|settimane|semaines|недел\p{L}*)|\*\*(?:Timeline|Jangka waktu|Tempistica|Délai|Сроки)\*\*[^\n]*(?:2\s*(?:-|–)\s*4|3\s*(?:-|–)\s*5)\s+(?:weeks|minggu|settimane|semaines|недел\p{L}*)/iu,
  },
  {
    file: /kitas-2026-the-complete-indonesia-work-stay-permit-roadmap/iu,
    claim:
      /14\s+(?:and|dan|e)\s+30\s+(?:business days|hari kerja|giorni lavorativi)/iu,
  },
];

const DAYS =
  "(?:(?:working |business )?days?|hari(?: kerja)?|giorni(?: lavorativi)?|jours(?: ouvrables)?|(?:рабочих )?дн\\p{L}*)";
const WEEKS = "(?:weeks?|minggu|settimane|semaines|недел\\p{L}*)";
const MONTHS = "(?:months?|bulan|mesi|mois|месяц\\p{L}*)";
const span = (a: number, b: number, unit: string) =>
  `(?<!\\d)${a}\\s*(?:-|–|à)\\s*${b}\\s+${unit}`;
const claimOf = (...parts: string[]) => new RegExp(parts.join("|"), "iu");
const BOLD = "^\\*\\*[^*]+\\*\\*\\s*(?::\\s*)?";
const removedClaims: Array<{ file: RegExp; claim: RegExp }> = [
  {
    file: /indonesia-visa-timeline-comparison/u,
    claim: claimOf(
      span(60, 90, DAYS),
      span(15, 20, DAYS),
      span(20, 30, DAYS),
      `KITAP[^\n]*${span(10, 15, DAYS)}`,
    ),
  },
  {
    file: /rptka-foreign-worker-plan-guide/u,
    claim: claimOf(span(4, 8, WEEKS)),
  },
  {
    file: /kitap-permanent-residence-guide/u,
    claim: claimOf(
      span(6, 8, MONTHS),
      span(9, 12, MONTHS),
      BOLD + span(3, 6, MONTHS),
      "6-month KITAP|KITAP 6 bulan|6 mesi di elaborazione|6 mois de traitement|6-месячн",
      "(?:Year|Tahun|Anno|Année|Год) 3[^\\n]*(?:1\\s*[-–]\\s*6|7\\s*[-–]\\s*12)",
    ),
  },
  {
    file: /e25b-director-kitas-guide/u,
    claim: claimOf(
      `${span(3, 5, DAYS)}[^\n]*SIAP-TKA`,
      `(?:RPTKA|review|peninjauan|revisione|examen|рассмотрения)[^\n]*${span(3, 5, DAYS)}`,
    ),
  },
  {
    file: /e31b-spouse-dependent-kitas-guide/u,
    claim: claimOf(
      BOLD + span(3, 6, MONTHS),
      `^[245]\\.[^\n]*(?:${span(2, 4, WEEKS)}|${span(4, 8, WEEKS)})`,
    ),
  },
  {
    file: /kitas-transfer-change-sponsor/u,
    claim: claimOf(
      `^seoDescription[^\n]*${span(2, 4, WEEKS)}`,
      `${BOLD}${span(7, 14, DAYS)}\\.$`,
      "^### [^\\n]*\\((?:Week|Minggu|Settimana|Semaines|Неделя) [12]\\s*[-–]\\s*[24]\\)",
    ),
  },
  {
    file: /divorce-kitas-implications/u,
    claim: claimOf(span(3, 5, WEEKS)),
  },
  {
    file: /e23-employee-kitas-guide/u,
    claim: claimOf(
      span(6, 10, WEEKS),
      "^\\*\\*(?:Week|Minggu|Settimana|Semaine|Неделя) [13]",
    ),
  },
  {
    file: /work-permit-timeline/u,
    claim: claimOf(`"${span(5, 14, DAYS)}`),
  },
  {
    file: /kitas-upgrade-downgrade-conversion/u,
    claim: claimOf(span(4, 8, WEEKS), span(7, 10, WEEKS)),
  },
];

// The labelled estimate for setting up the company alone (fv-Q22) is right;
// the same weeks as a total, or with a shorter label, stay stale.
const companySetupEstimate =
  /4\s*(?:-|–|à)\s*8\s+(?:weeks|minggu|settimane|semaines|недел\p{L}*)[^|()\n]{0,40}[(,]\s?(?:Bali Zero estimate, excluding|estimasi Bali Zero, di luar|stima Bali Zero, esclus|estimation Bali Zero, hors|оценка Bali Zero, без)/giu;

function fileSpecificStale(file: string, line: string): boolean {
  const rest = line.replace(companySetupEstimate, "");
  return [...fileStaleClaims, ...removedClaims].some(
    ({ file: filePattern, claim }) =>
      filePattern.test(file) && claim.test(rest),
  );
}

function staleInFile(file: string, line: string): boolean {
  if (fileSpecificStale(file, line)) return true;
  if (
    file.includes("kitas-renewal-denied-common-reasons") &&
    /Expired RPTKA|RPTKA kedaluwarsa|RPTKA scaduto|RPTKA expiré|Просроченный RPTKA/iu.test(
      line,
    ) &&
    isRanged(line, 5, 7, days)
  ) {
    return true;
  }
  if (staleClaim(line)) return true;
  if (
    file.includes("kitap-permanent-residence-guide") &&
    /(?:Phase|Fase|Этап) [34].*(?:Month|Bulan|Mese|Mois|Месяц)/iu.test(line)
  ) {
    return true;
  }
  return (
    file.includes("rptka-foreign-worker-plan-guide") &&
    /(?:Simple cases|Complex cases|clarification|Kasus sederhana|Kasus kompleks|klarifikasi|Casi semplici|Casi complessi|chiarimenti|Cas simples|Cas complexes|éclaircissements|Простые случаи|Сложные случаи|разъяснений|Standard cases|Kasus standar|Casi standard|Cas standards|Стандартные случаи)/iu.test(
      line,
    ) &&
    (isRanged(line, 3, 5, days) ||
      isRanged(line, 7, 14, days) ||
      isRanged(line, 14, 30, days))
  );
}

function formulaPresent(
  raw: string,
  concern: Concern,
  locale: Locale,
): boolean {
  if (concern === "q19") {
    return (
      /\b3\b/u.test(raw) && working[locale].test(raw) && quote[locale].test(raw)
    );
  }
  if (concern === "q20") {
    return /3\s*\+\s*5/u.test(raw) && quote[locale].test(raw);
  }
  if (concern === "q26") {
    return (
      /E33E/iu.test(raw) &&
      /E33F/iu.test(raw) &&
      new RegExp(`(?:${WORDS[4]}).*E33E|E33E.*(?:${WORDS[4]})`, "isu").test(
        raw,
      ) &&
      new RegExp(`(?:${WORDS[5]}).*E33F|E33F.*(?:${WORDS[5]})`, "isu").test(raw)
    );
  }
  return officialRPTKAStep[locale].test(raw) || officialRPTKAStep.en.test(raw);
}

const readArticle = (file: string) =>
  fs.readFileSync(path.join(ARTICLES_DIR, file), "utf8");

describe("every edited processing-time article is independently guarded", () => {
  it("covers all 115 edited article files with changed claims", () => {
    expect(TARGETS.length).toBe(115);
  });

  it.each(TARGETS)("$file", ({ file, locale, concerns }) => {
    const raw = readArticle(file);
    const errors = raw
      .split("\n")
      .filter((line) => staleInFile(file, line))
      .map((line) => `stale: ${line.trim().slice(0, 160)}`);
    for (const concern of concerns) {
      if (!formulaPresent(raw, concern, locale))
        errors.push(`missing ${concern}`);
    }
    expect(errors).toEqual([]);
  });

  it("updates the three NPBBKC test fixtures without changing their price verdict", () => {
    const raw = fs.readFileSync(
      path.join(CONTENT_DIR, "licence-prices-1017.test.ts"),
      "utf8",
    );
    const fixtureLines = raw
      .split("\n")
      .filter((line) => /NPBBKC/iu.test(line) && isRanged(line, 4, 8, weeks));
    expect(fixtureLines).toEqual([]);
    expect(raw).toContain("confirmed in the quote");
    expect(raw).toContain("confermato in preventivo");
  });

  it("updates the KITAS comparison page", () => {
    const raw = fs.readFileSync(
      path.join(CONTENT_DIR, "visa/kitas/page.mdx"),
      "utf8",
    );
    expect(raw).not.toMatch(/30[–-]45 hari|14[–-]30 hari/iu);
    expect(raw).toContain("4–6 minggu (Bali Zero estimate)");
    expect(raw).toContain("5 hari kerja (official visa stage)");
    expect(raw).toContain("4 hari kerja (official visa stage)");
  });

  it("updates the NPBBKC service card", () => {
    const raw = fs.readFileSync(
      path.join(SRC_DIR, "data/services_data.ts"),
      "utf8",
    );
    expect(raw).not.toContain("45-60 days processing");
    expect(raw).toContain(
      "Bea Cukai decision within 3 working days after the business-process presentation; total confirmed in the quote",
    );
  });
});

describe("the complete article corpus has no identical unsupported claim", () => {
  const files = (
    fs.readdirSync(ARTICLES_DIR, { recursive: true }) as string[]
  ).filter((file) => file.endsWith(".mdx"));

  it("scans every article", () => {
    expect(files.length).toBeGreaterThan(1000);
    const hits = files.flatMap((file) =>
      readArticle(file)
        .split("\n")
        .filter((line) => staleInFile(file, line))
        .map((line) => `${file}: ${line.trim().slice(0, 180)}`),
    );
    expect(hits).toEqual([]);
  });
});

describe("five-language range grammar catches guilt and spares neighbours", () => {
  it.each([
    [
      "en",
      "RPTKA approval takes between five and seven working days.",
      "The RPTKA guarantee covers 12-40 weeks.",
    ],
    [
      "id",
      "Persetujuan RPTKA memerlukan lima dan tujuh hari kerja.",
      "Berkas RPTKA mencakup 2-3 posisi; tahap visa berlangsung empat minggu.",
    ],
    [
      "it",
      "L'approvazione RPTKA richiede tra tre e cinque giorni lavorativi.",
      "Validità RPTKA: conservare 10-15 copie per 60 giorni.",
    ],
    [
      "fr",
      "L'approbation RPTKA prend entre cinq et sept jours ouvrables.",
      "Le dossier RPTKA couvre 2-3 postes ; l'étape du visa dure quatre semaines.",
    ],
    [
      "ru",
      "Одобрение RPTKA занимает пять и семь рабочих дней.",
      "Гарантия RPTKA действует 12-40 недель.",
    ],
  ])("%s", (_locale, guilty, innocent) => {
    expect(staleClaim(guilty)).toBe(true);
    expect(staleClaim(innocent)).toBe(false);
  });

  it("recognizes an em-dash range without reading a larger number inside it", () => {
    expect(staleClaim("RPTKA approval takes 5 — 7 working days.")).toBe(true);
    expect(staleClaim("RPTKA validity: 10-15 copies for 60 days.")).toBe(false);
  });
});

describe("new claim detectors have guilty and innocent examples", () => {
  it.each([
    [
      "customs/en",
      "business/example.mdx",
      "NPPBKC: 45-60 days processing",
      "NPPBKC: Bea Cukai decides within 3 working days after the presentation",
    ],
    [
      "customs/id",
      "business/example.id.mdx",
      "NPPBKC: pemrosesan 45-60 hari",
      "NPPBKC: Bea Cukai memutuskan dalam 3 hari kerja setelah pemaparan",
    ],
    [
      "customs/it",
      "business/example.it.mdx",
      "NPPBKC: elaborazione 45-60 giorni",
      "NPPBKC: Bea Cukai decide entro 3 giorni lavorativi dalla presentazione",
    ],
    [
      "customs/fr",
      "business/example.fr.mdx",
      "NPPBKC : traitement de 45 à 60 jours",
      "NPPBKC : Bea Cukai statue sous 3 jours ouvrables après la présentation",
    ],
    [
      "customs/ru",
      "business/example.ru.mdx",
      "NPPBKC: обработка 45–60 дней",
      "NPPBKC: Bea Cukai принимает решение в течение 3 рабочих дней после презентации",
    ],
    [
      "work-permit/en",
      "immigration/work-permit-timeline.mdx",
      "The fastest processing is approximately 3-4 weeks.",
      "The process takes 4-6 weeks (Bali Zero estimate).",
    ],
    [
      "work-permit/id",
      "immigration/work-permit-timeline.id.mdx",
      "Pemrosesan tercepat adalah sekitar 3-4 minggu.",
      "Proses ini memakan waktu 4-6 minggu (estimasi Bali Zero).",
    ],
    [
      "work-permit/it",
      "immigration/work-permit-timeline.it.mdx",
      "Il tempo minimo è di circa 3-4 settimane.",
      "Il processo richiede 4-6 settimane (stima Bali Zero).",
    ],
    [
      "work-permit/fr",
      "immigration/work-permit-timeline.fr.mdx",
      "Prévoyez 6 à 8 semaines.",
      "Le processus prend 4 à 6 semaines (estimation Bali Zero).",
    ],
    [
      "work-permit/ru",
      "immigration/work-permit-timeline.ru.mdx",
      "Планируйте 6-8 недель.",
      "Процесс занимает 4–6 недель (оценка Bali Zero).",
    ],
    [
      "kitap-schedule/en",
      "immigration/kitap-permanent-residence-guide.mdx",
      "Month 5-10: Processing, interview, approval",
      "Then: processing, interview, approval",
    ],
    [
      "kitap-schedule/id",
      "immigration/kitap-permanent-residence-guide.id.mdx",
      "Bulan 5-10: Pemrosesan, wawancara, persetujuan",
      "Berikutnya: pemrosesan, wawancara, persetujuan",
    ],
    [
      "kitap-schedule/it",
      "immigration/kitap-permanent-residence-guide.it.mdx",
      "Mese 5-10: elaborazione, colloquio, approvazione",
      "Poi: elaborazione, colloquio, approvazione",
    ],
    [
      "kitap-schedule/fr",
      "immigration/kitap-permanent-residence-guide.fr.mdx",
      "Mois 5-10 : Traitement, entretien, approbation",
      "Ensuite : traitement, entretien, approbation",
    ],
    [
      "kitap-schedule/ru",
      "immigration/kitap-permanent-residence-guide.ru.mdx",
      "Месяц 5–10: рассмотрение, интервью, одобрение",
      "Затем: рассмотрение, интервью, одобрение",
    ],
    [
      "retirement/en",
      "immigration/retirement-visa-indonesia.mdx",
      '      duration: "7-14 days",',
      'duration: "Visa stage: 4 working days (E33E) or 5 (E33F) after the visa fee is paid",',
    ],
    [
      "retirement/id",
      "immigration/retirement-visa-indonesia.id.mdx",
      "Waktu pemrosesan bervariasi: 2-4 minggu.",
      "Tahap visa memakan waktu empat hari kerja (E33E) atau lima hari kerja (E33F).",
    ],
    [
      "retirement/it",
      "immigration/retirement-visa-indonesia.it.mdx",
      "I tempi di elaborazione variano: 2-4 settimane.",
      "La fase del visto richiede quattro giorni lavorativi (E33E) o cinque giorni lavorativi (E33F).",
    ],
    [
      "retirement/fr",
      "immigration/retirement-visa-indonesia.fr.mdx",
      "Les délais de traitement varient : 2 à 4 semaines.",
      "L'étape du visa prend quatre jours ouvrables (E33E) ou cinq jours ouvrables (E33F).",
    ],
    [
      "retirement/ru",
      "immigration/retirement-visa-indonesia.ru.mdx",
      "Сроки обработки различаются: 2–4 недели.",
      "Визовый этап занимает четыре рабочих дня (E33E) или пять рабочих дней (E33F).",
    ],
    [
      "conversion/en",
      "immigration/kitas-upgrade-downgrade-conversion.mdx",
      "| E23 → E25B | 2-4 weeks |",
      "| E23 → E25B | Confirmed in the quote |",
    ],
    [
      "conversion/id",
      "immigration/kitas-upgrade-downgrade-conversion.id.mdx",
      "| E23 → E25B | 2-4 minggu |",
      "| E23 → E25B | Dikonfirmasi dalam penawaran |",
    ],
    [
      "conversion/it",
      "immigration/kitas-upgrade-downgrade-conversion.it.mdx",
      "| E23 → E25B | 2-4 settimane |",
      "| E23 → E25B | Confermato in preventivo |",
    ],
    [
      "conversion/fr",
      "immigration/kitas-upgrade-downgrade-conversion.fr.mdx",
      "| E23 → E25B | 2-4 semaines |",
      "| E23 → E25B | Confirmé dans le devis |",
    ],
    [
      "conversion/ru",
      "immigration/kitas-upgrade-downgrade-conversion.ru.mdx",
      "| E23 → E25B | 2-4 недели |",
      "| E23 → E25B | Уточняется в коммерческом предложении |",
    ],
    [
      "event-rptka/en",
      "immigration/inside-indonesias-toughest-visa-rules-for-foreign-talent-and-event-workers.mdx",
      "RPTKA approval timelines can run four to six weeks.",
      "Kemnaker’s official ceiling is 2 working days per step.",
    ],
    [
      "event-rptka/id",
      "immigration/inside-indonesias-toughest-visa-rules-for-foreign-talent-and-event-workers.id.mdx",
      "Waktu persetujuan RPTKA dapat berjalan empat hingga enam minggu.",
      "Batas waktu resmi Kemnaker adalah 2 hari kerja per tahap.",
    ],
    [
      "event-rptka/it",
      "immigration/inside-indonesias-toughest-visa-rules-for-foreign-talent-and-event-workers.it.mdx",
      "I tempi di approvazione RPTKA possono durare da quattro a sei settimane.",
      "Il termine massimo ufficiale di Kemnaker è di 2 giorni lavorativi per fase.",
    ],
    [
      "indonesia-visa-timeline/en",
      "immigration/indonesia-visa-timeline-comparison.mdx",
      "**Total: 60-90 working days**",
      "**Official phase: 3 + 5 working days; total confirmed in the quote**",
    ],
    [
      "indonesia-visa-timeline/id",
      "immigration/indonesia-visa-timeline-comparison.id.mdx",
      "**Total: 60-90 hari kerja**",
      "**Tahap resmi 3 + 5 hari kerja; total dikonfirmasi dalam penawaran harga**",
    ],
    [
      "indonesia-visa-timeline/it",
      "immigration/indonesia-visa-timeline-comparison.it.mdx",
      "**Totale: 60-90 giorni lavorativi**",
      "**Fase ufficiale 3 + 5 giorni lavorativi; totale confermato in preventivo**",
    ],
    [
      "indonesia-visa-timeline/fr",
      "immigration/indonesia-visa-timeline-comparison.fr.mdx",
      "**Total : 60-90 jours ouvrables**",
      "**Phase officielle 3 + 5 jours ouvrables ; total confirmé dans le devis**",
    ],
    [
      "indonesia-visa-timeline/ru",
      "immigration/indonesia-visa-timeline-comparison.ru.mdx",
      "**Всего: 60–90 рабочих дней**",
      "**Официальный этап 3 + 5 рабочих дней; общий срок уточняется в коммерческом предложении**",
    ],
    [
      "rptka-foreign-worker/en",
      "immigration/rptka-foreign-worker-plan-guide.mdx",
      "5. **Start early** - full RPTKA to KITAS process takes 4-8 weeks",
      "5. **Start early** - 4-6 weeks for the whole path (Bali Zero estimate)",
    ],
    [
      "rptka-foreign-worker/id",
      "immigration/rptka-foreign-worker-plan-guide.id.mdx",
      "5. **Mulai lebih awal** - proses penuh dari RPTKA hingga KITAS membutuhkan 4-8 minggu",
      "5. **Mulai lebih awal** - 4-6 minggu untuk seluruh proses (estimasi Bali Zero)",
    ],
    [
      "rptka-foreign-worker/it",
      "immigration/rptka-foreign-worker-plan-guide.it.mdx",
      "5. **Iniziate presto** - l’intero processo dal RPTKA al KITAS richiede 4-8 settimane",
      "5. **Iniziate presto** - 4-6 settimane per l’intero percorso (stima Bali Zero)",
    ],
    [
      "rptka-foreign-worker/fr",
      "immigration/rptka-foreign-worker-plan-guide.fr.mdx",
      "**Délai complet du RPTKA au KITAS :** Généralement 4 à 8 semaines",
      "**Délai complet du RPTKA au KITAS :** 4-6 semaines pour l’ensemble du parcours (estimation Bali Zero)",
    ],
    [
      "rptka-foreign-worker/ru",
      "immigration/rptka-foreign-worker-plan-guide.ru.mdx",
      "**Полный срок от RPTKA до KITAS:** обычно 4-8 недель",
      "**Полный срок от RPTKA до KITAS:** 4-6 недель на весь путь (оценка Bali Zero)",
    ],
    [
      "kitap-permanent-residence/en",
      "immigration/kitap-permanent-residence-guide.mdx",
      "- Year 3 (Month 7-12): Collect KITAP",
      "- Then: Collect KITAP",
    ],
    [
      "kitap-permanent-residence/id",
      "immigration/kitap-permanent-residence-guide.id.mdx",
      "- Tahun 3 (Bulan 7-12): Ambil KITAP",
      "- Berikutnya: Ambil KITAP",
    ],
    [
      "kitap-permanent-residence/it",
      "immigration/kitap-permanent-residence-guide.it.mdx",
      "- Anno 3 (mese 7-12): ritira il KITAP",
      "- Poi: ritira il KITAP",
    ],
    [
      "kitap-permanent-residence/fr",
      "immigration/kitap-permanent-residence-guide.fr.mdx",
      "- Année 3 (Mois 7-12) : Retirer le KITAP",
      "- Ensuite : Retirer le KITAP",
    ],
    [
      "kitap-permanent-residence/ru",
      "immigration/kitap-permanent-residence-guide.ru.mdx",
      "- Год 3 — месяц 7–12: получите KITAP",
      "- Затем: получите KITAP",
    ],
    [
      "e25b-director-kitas/en",
      "immigration/e25b-director-kitas-guide.mdx",
      "   - Wait for review (3-5 working days)",
      "   - Wait for review (official Kemnaker ceiling: 2 working days per step)",
    ],
    [
      "e25b-director-kitas/id",
      "immigration/e25b-director-kitas-guide.id.mdx",
      "   - Menunggu peninjauan (3-5 hari kerja)",
      "   - Menunggu peninjauan (batas waktu resmi Kemnaker: 2 hari kerja per tahap)",
    ],
    [
      "e25b-director-kitas/it",
      "immigration/e25b-director-kitas-guide.it.mdx",
      "   - Attendere la revisione (3-5 giorni lavorativi)",
      "   - Attendere la revisione (termine massimo ufficiale Kemnaker: 2 giorni lavorativi per fase)",
    ],
    [
      "e25b-director-kitas/fr",
      "immigration/e25b-director-kitas-guide.fr.mdx",
      "   - Attente de l’examen (3 à 5 jours ouvrables)",
      "   - Attente de l’examen (délai maximal officiel de Kemnaker : 2 jours ouvrables par étape)",
    ],
    [
      "e25b-director-kitas/ru",
      "immigration/e25b-director-kitas-guide.ru.mdx",
      "   - Ожидание рассмотрения (3–5 рабочих дней)",
      "   - Ожидание рассмотрения (официальный предельный срок Kemnaker: 2 рабочих дня на этап)",
    ],
    [
      "e31b-spouse-dependent/en",
      "immigration/e31b-spouse-dependent-kitas-guide.mdx",
      "2. Document review (2-4 weeks)",
      "2. Document review",
    ],
    [
      "e31b-spouse-dependent/id",
      "immigration/e31b-spouse-dependent-kitas-guide.id.mdx",
      "2. Peninjauan dokumen (2-4 minggu)",
      "2. Peninjauan dokumen",
    ],
    [
      "e31b-spouse-dependent/it",
      "immigration/e31b-spouse-dependent-kitas-guide.it.mdx",
      "2. Esame dei documenti, 2-4 settimane",
      "2. Esame dei documenti",
    ],
    [
      "e31b-spouse-dependent/fr",
      "immigration/e31b-spouse-dependent-kitas-guide.fr.mdx",
      "2. Examen des documents (2-4 semaines)",
      "2. Examen des documents",
    ],
    [
      "e31b-spouse-dependent/ru",
      "immigration/e31b-spouse-dependent-kitas-guide.ru.mdx",
      "2. Проверка документов (2-4 недели)",
      "2. Проверка документов",
    ],
    [
      "kitas-transfer-change/en",
      "immigration/kitas-transfer-change-sponsor.mdx",
      "### Phase 2: New Sponsor Application (Week 2-4)",
      "### Phase 2: New Sponsor Application",
    ],
    [
      "kitas-transfer-change/id",
      "immigration/kitas-transfer-change-sponsor.id.mdx",
      "### Fase 2: Pengajuan Sponsor Baru (Minggu 2-4)",
      "### Fase 2: Pengajuan Sponsor Baru",
    ],
    [
      "kitas-transfer-change/it",
      "immigration/kitas-transfer-change-sponsor.it.mdx",
      "### Fase 2: Richiesta del Nuovo Sponsor (Settimana 2-4)",
      "### Fase 2: Richiesta del Nuovo Sponsor",
    ],
    [
      "kitas-transfer-change/fr",
      "immigration/kitas-transfer-change-sponsor.fr.mdx",
      "### Phase 2 : Demande du nouveau sponsor (Semaines 2-4)",
      "### Phase 2 : Demande du nouveau sponsor",
    ],
    [
      "kitas-transfer-change/ru",
      "immigration/kitas-transfer-change-sponsor.ru.mdx",
      "### Этап 2: Подача заявления новым спонсором (Неделя 2-4)",
      "### Этап 2: Подача заявления новым спонсором",
    ],
    [
      "divorce-kitas-implications/en",
      "immigration/divorce-kitas-implications.mdx",
      "**Timeline:** 3-5 weeks",
      "**Timeline:** The visa stage takes four working days (E33E) or five working days (E33F) after the visa fee is paid.",
    ],
    [
      "divorce-kitas-implications/id",
      "immigration/divorce-kitas-implications.id.mdx",
      "**Linimasa:** 3-5 minggu",
      "**Linimasa:** Tahap visa memakan waktu empat hari kerja (E33E) atau lima hari kerja (E33F) setelah biaya visa dibayar.",
    ],
    [
      "divorce-kitas-implications/it",
      "immigration/divorce-kitas-implications.it.mdx",
      "**Tempistiche:** 3-5 settimane",
      "**Tempistiche:** La fase del visto richiede quattro giorni lavorativi (E33E) o cinque giorni lavorativi (E33F) dopo il pagamento della tassa visto.",
    ],
    [
      "divorce-kitas-implications/fr",
      "immigration/divorce-kitas-implications.fr.mdx",
      "**Délai :** 3-5 semaines",
      "**Délai :** L'étape du visa prend quatre jours ouvrables (E33E) ou cinq jours ouvrables (E33F) après paiement des frais de visa.",
    ],
    [
      "divorce-kitas-implications/ru",
      "immigration/divorce-kitas-implications.ru.mdx",
      "**Сроки:** 3–5 недель",
      "**Сроки:** Визовый этап занимает четыре рабочих дня (E33E) или пять рабочих дней (E33F) после оплаты визового сбора.",
    ],
    [
      "e23-employee-kitas/en",
      "immigration/e23-employee-kitas-guide.mdx",
      "**Week 1-2:**",
      "**Filing:**",
    ],
    [
      "e23-employee-kitas/id",
      "immigration/e23-employee-kitas-guide.id.mdx",
      "**Minggu 1-2:**",
      "**Pengajuan:**",
    ],
    [
      "e23-employee-kitas/it",
      "immigration/e23-employee-kitas-guide.it.mdx",
      "**Settimana 1-2:**",
      "**Presentazione:**",
    ],
    [
      "e23-employee-kitas/fr",
      "immigration/e23-employee-kitas-guide.fr.mdx",
      "**Semaine 1 à 2 :**",
      "**Dépôt :**",
    ],
    [
      "e23-employee-kitas/ru",
      "immigration/e23-employee-kitas-guide.ru.mdx",
      "**Неделя 1–2:**",
      "**Подача:**",
    ],
    [
      "work-permit-timeline/en",
      "immigration/work-permit-timeline.mdx",
      '        "5-14 days for approval",',
      '        "Official Kemnaker ceiling: 2 working days per step",',
    ],
    [
      "work-permit-timeline/id",
      "immigration/work-permit-timeline.id.mdx",
      '        "5-14 days for approval",',
      '        "Official Kemnaker ceiling: 2 working days per step",',
    ],
    [
      "work-permit-timeline/it",
      "immigration/work-permit-timeline.it.mdx",
      '        "5-14 days for approval",',
      '        "Official Kemnaker ceiling: 2 working days per step",',
    ],
    [
      "work-permit-timeline/fr",
      "immigration/work-permit-timeline.fr.mdx",
      '        "5-14 jours pour l\'approbation",',
      '        "Délai maximal officiel de Kemnaker : 2 jours ouvrables par étape",',
    ],
    [
      "work-permit-timeline/ru",
      "immigration/work-permit-timeline.ru.mdx",
      '        "5-14 дней на одобрение",',
      '        "Официальный предельный срок Kemnaker: 2 рабочих дня на этап",',
    ],
    [
      "kitas-upgrade-downgrade/en",
      "immigration/kitas-upgrade-downgrade-conversion.mdx",
      "IDR 61M, 7-10 weeks",
      "IDR 61M; total time confirmed in the quote",
    ],
    [
      "kitas-upgrade-downgrade/id",
      "immigration/kitas-upgrade-downgrade-conversion.id.mdx",
      "IDR 61M, 7-10 minggu",
      "IDR 61M; total waktu dikonfirmasi dalam penawaran",
    ],
    [
      "kitas-upgrade-downgrade/it",
      "immigration/kitas-upgrade-downgrade-conversion.it.mdx",
      "IDR 61M, 7-10 settimane",
      "IDR 61M; tempo totale confermato in preventivo",
    ],
    [
      "kitas-upgrade-downgrade/fr",
      "immigration/kitas-upgrade-downgrade-conversion.fr.mdx",
      "**Délai** : 4-8 semaines (la",
      "**Délai** : Confirmé dans le devis (la",
    ],
    [
      "kitas-upgrade-downgrade/ru",
      "immigration/kitas-upgrade-downgrade-conversion.ru.mdx",
      "IDR 61M, 7-10 недель",
      "IDR 61M; общий срок уточняется в коммерческом предложении",
    ],
  ])("%s", (_name, file, guilty, innocent) => {
    expect(staleInFile(file, guilty)).toBe(true);
    expect(staleInFile(file, innocent)).toBe(false);
  });

  it.each([
    [
      "en",
      "Official Kemnaker ceiling: 2 working days per step",
      "RPTKA takes 2 working days in total",
    ],
    [
      "id",
      "Batas waktu resmi Kemnaker: 2 hari kerja per tahap",
      "RPTKA memerlukan 2 hari kerja secara total",
    ],
    [
      "it",
      "Termine massimo ufficiale Kemnaker: 2 giorni lavorativi per fase",
      "RPTKA richiede 2 giorni lavorativi in totale",
    ],
    [
      "fr",
      "Délai maximal officiel de Kemnaker : 2 jours ouvrables par étape",
      "Le RPTKA prend 2 jours ouvrables au total",
    ],
    [
      "ru",
      "Официальный предельный срок Kemnaker: 2 рабочих дня на этап",
      "RPTKA занимает 2 рабочих дня всего",
    ],
  ])("q34 formula/%s", (locale, guilty, innocent) => {
    expect(formulaPresent(guilty, "q34", locale as Locale)).toBe(true);
    expect(formulaPresent(innocent, "q34", locale as Locale)).toBe(false);
  });
});

describe("the company estimate is not a total", () => {
  const setup = [
    "**Timeline:** company setup 4-8 weeks (Bali Zero estimate, excluding bank account and KITAS), plus RPTKA and KITAS; total confirmed in the quote",
    "**Linimasa:** pendirian perusahaan 4-8 minggu (estimasi Bali Zero, di luar rekening bank dan KITAS), ditambah RPTKA dan KITAS; total dikonfirmasi dalam penawaran",
    "**Tempistiche:** costituzione della società 4-8 settimane (stima Bali Zero, esclusi conto bancario e KITAS), più RPTKA e KITAS; totale confermato in preventivo",
    "**Délai :** création de la société 4 à 8 semaines (estimation Bali Zero, hors compte bancaire et KITAS), plus RPTKA et KITAS ; total confirmé dans le devis",
    "**Сроки:** создание компании 4-8 недель (оценка Bali Zero, без банковского счёта и KITAS), плюс RPTKA и KITAS; общий срок подтверждается в коммерческом предложении",
  ];
  const total = [
    "**Total timeline:** 4-8 weeks (Bali Zero estimate)",
    "**Linimasa:** 4-8 minggu (estimasi Bali Zero)",
    "**Tempistiche:** 4-8 settimane",
    "**Délai :** 4 à 8 semaines (estimation Bali Zero)",
    "**Сроки:** 4-8 недель",
  ];
  const file = "immigration/divorce-kitas-implications.mdx";

  it.each(setup)("spares: %s", (line) =>
    expect(fileSpecificStale(file, line)).toBe(false),
  );
  it.each(total)("rejects: %s", (line) =>
    expect(fileSpecificStale(file, line)).toBe(true),
  );
});
