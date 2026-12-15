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
const LOCALES: Locale[] = ["en", "id", "it", "fr", "ru"];

const localeFile = (slug: string, locale: Locale) =>
  `${slug}${locale === "en" ? "" : `.${locale}`}.mdx`;
const filesFor = (slug: string, concerns: Concern[]) =>
  LOCALES.map((locale) => ({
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
const joiner = "(?:\\s*(?:-|–|to|hingga|sampai|a|à|до|по)\\s*)";
const range = (a: number, b: number) =>
  new RegExp(`(?:${WORDS[a]})${joiner}(?:${WORDS[b]})`, "iu");

const days =
  /(?:working days?|days?|hari kerja|hari|giorni lavorativi|giorni|jours ouvrables|jours|рабоч(?:их|ие) (?:дней|дня)|дн(?:ей|я)?)/iu;
const weeks = /(?:weeks?|minggu|settimane|semaines|недел\p{L}*)/iu;
const months = /(?:months?|bulan|mesi|mois|месяц\p{L}*)/iu;
const customs =
  /(?:Bea Cukai|customs|douane|dogana|bea cukai|тамож|NIB|bureaucr|birokr|burocr|бюрократ)/iu;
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

function isRanged(line: string, a: number, b: number, unit: RegExp): boolean {
  return range(a, b).test(line) && unit.test(line);
}

function staleClaim(line: string): boolean {
  if (
    customs.test(line) &&
    (isRanged(line, 60, 90, days) ||
      (/NPBBKC|Bea Cukai/iu.test(line) && isRanged(line, 4, 8, weeks)))
  ) {
    return true;
  }

  const cancellation =
    /cancel|cancellation|resolve|grace|renew|before expiry|pembatal|menyelesaikan|perpanjang|sebelum berakhir|annull|rinnovo|prima della scadenza|résoudre|annulation|renouvel|avant l.expiration|отмен|аннулир|продлен|до истечения|решить/iu;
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
    (isRanged(line, 30, 45, days) || isRanged(line, 3, 5, weeks))
  ) {
    return true;
  }

  const rptkaFalseFriend =
    /cancel|pembatal|annull|annulation|отмен|аннулир|renew|perpanjang|rinnovo|renouvel|продлен|prepar|persiap|prépar|подготов|after RPTKA approval|setelah persetujuan RPTKA|dopo l.approvazione RPTKA|après l.approbation du RPTKA|после одобрения RPTKA|including RPTKA|termasuk RPTKA|inclus[oa] RPTKA|y compris RPTKA|comprenant le RPTKA|включая RPTKA|before .*expir|sebelum .*kedal|prima .*scad|avant .*expir|до .*истеч|(?:error|kesalahan|errore|erreur|ошибк).*(?:RPTKA)|RPTKA.*(?:error|kesalahan|errore|erreur|ошибк)/iu;
  const rptkaRanges = [
    [5, 7, days],
    [2, 4, weeks],
    [2, 3, weeks],
    [10, 15, days],
    [10, 20, days],
    [5, 14, days],
    [3, 5, days],
    [7, 14, days],
    [14, 30, days],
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

function staleInFile(file: string, line: string): boolean {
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
  return /\b2\b/u.test(raw) && working[locale].test(raw) && /RPTKA/iu.test(raw);
}

const readArticle = (file: string) =>
  fs.readFileSync(path.join(ARTICLES_DIR, file), "utf8");

describe("every edited processing-time article is independently guarded", () => {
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
      "RPTKA approval takes five to seven working days.",
      "RPTKA cancellation takes three to five days.",
    ],
    [
      "id",
      "Persetujuan RPTKA memerlukan lima hingga tujuh hari kerja.",
      "Pembatalan RPTKA memerlukan tiga hingga lima hari.",
    ],
    [
      "it",
      "L'approvazione RPTKA richiede da cinque a sette giorni lavorativi.",
      "L'annullamento RPTKA richiede da tre a cinque giorni.",
    ],
    [
      "fr",
      "L'approbation RPTKA prend cinq à sept jours ouvrables.",
      "L'annulation RPTKA prend trois à cinq jours.",
    ],
    [
      "ru",
      "Одобрение RPTKA занимает от пяти до семи рабочих дней.",
      "Отмена RPTKA занимает от трёх до пяти дней.",
    ],
  ])("%s", (_locale, guilty, innocent) => {
    expect(staleClaim(guilty)).toBe(true);
    expect(staleClaim(innocent)).toBe(false);
  });
});
