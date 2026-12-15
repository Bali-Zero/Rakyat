import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Sources read for this rule:
// - Permenkumham 22/2023 art. 173, 175(b), 179(1) with UU 6/2011 art. 60(1): the
//   ITAP of the work, director, investor and retirement classes (K3) can be granted
//   after at least three consecutive years, plus an Integration Statement; the
//   immigration office decides.
// - UU 6/2011 art. 71: every change of address is reported to the local immigration
//   office. The article fixes no number of hours or days.
// - UU 23/2006 art. 17(3): after a move the civil registry gets the arrival within
//   30 days (working days, says the elucidation) of the Surat Keterangan Pindah
//   Datang. This is the only day count spared.
// ARTICLES_TEST_DIR points a run at a copy of the articles (the RED check).
const articlesDir = path.resolve(
  process.env.ARTICLES_TEST_DIR ??
    path.join(process.cwd(), "src/content/articles"),
);
const relative = (file: string) => path.relative(articlesDir, file);

const walk = (dir: string): string[] =>
  fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) return walk(full);
    return entry.isFile() && entry.name.endsWith(".mdx") ? [full] : [];
  });
const files = walk(articlesDir);

type Unit = { line: number; text: string };
// One unit per sentence. A folded YAML value is joined first, and a table row stays
// whole, so a figure in its own cell is read with the label of its row.
const units = (raw: string): Unit[] => {
  const joined: Unit[] = [];
  let fences = 0;
  raw.split("\n").forEach((text, index) => {
    if (text === "---") fences += 1;
    const folded =
      fences === 1 &&
      /^\s{4,}(?!- |"|[\w]+:(?:\s|$))\S/u.test(text) &&
      joined.length > 0;
    if (folded) joined[joined.length - 1].text += " " + text.trim();
    else joined.push({ line: index + 1, text });
  });
  return joined.flatMap(({ line, text }) =>
    text.trimStart().startsWith("|")
      ? [{ line, text }]
      : text
          .split(/(?<=[.!?;])(?<!^\s*\d+\.)\s+/u)
          .map((part) => ({ line, text: part })),
  );
};

const yearWord = "(?:years?|tahun|anni|ans|années|лет|года?)(?!\\p{L})";
const filler =
  "(?:(?:consecutive|continuous|full|qualifying|последовательн\\p{L}*|полных|KITAS)\\s+){0,2}";
const five = "(?:five|5\\+?|lima|cinque|cinq|пят(?:ь|и))";
const fiveYears = new RegExp(
  "(?<![\\p{L}\\p{N}.,])(?:3\\s*(?:[-–]|to|hingga|sampai|a|à|до)\\s*)?" +
    five +
    "(?:\\s*[-–]\\s*|\\s+)" +
    filler +
    yearWord,
  "iu",
);
const kitapWord =
  /KITAP|(?<!\p{L})ITAP(?!\p{L})|permanent residen|izin tinggal (?:tetap|permanen)|residenza permanente|résidence permanente|постоянн\p{L}* (?:проживан|резидент|жительств)/iu;
// Five years that are not a qualifying period: the validity or the renewal of the
// KITAP, the length of a five-year stay permit, the cumulative limit of a KITAS,
// the Golden Visa, the years that naturalisation asks for.
const otherFive = [
  "(?:every|each|setiap|ogni|tous les|chaque|каждые)\\s+" +
    five +
    "\\s+" +
    yearWord,
  "(?:valid\\p{L}*|validità|valable\\p{L}*|validité|berlaku|действ\\p{L}*|срок\\p{L}*|lasts?|dura|dure|длится)(?!\\s+KITAS)[^.|]{0,40}?" +
    five +
    "[-–\\s]+" +
    yearWord,
  "(?:granted|issued|diberikan|pemberian pertama|concessione iniziale|rilasciat\\p{L}*|concess\\p{L}*|délivré\\p{L}*|accordé\\p{L}*|выда\\p{L}*)\\s+(?:(?:for|selama|per|di|pour|на)\\s+)?" +
    five +
    "\\s+" +
    yearWord,
  five +
    "[-–\\s]+" +
    yearWord +
    "\\s+(?:validity|masa berlaku|di validità|de validité|renewable|dapat diperpanjang|rinnovabil\\p{L}*|renouvelable\\p{L}*)",
  five +
    "[-–\\s]year\\s+(?:KITAS|KITAP|MERP|permit|stay|E33E|initial)(?!\\s+eligib)",
  "(?:izin|permesso di|permis de|разрешение на|блоками по)\\s+" +
    five +
    "\\s+" +
    yearWord,
  "(?:KITAS|KITAP|MERP|E33E)\\s+(?:di |de |на |tetap |permanente )?\\(?" +
    five +
    "[-–\\s]+" +
    yearWord,
  five + "\\s+" + yearWord + "\\s+(?:of|di|de)\\s+KITAP",
  "5\\+\\s+" + yearWord + "\\s+KITAP",
  "(?<!\\d\\s)(?:up to|hingga|fino a|jusqu['’]à|до)\\s+" +
    five +
    "\\s+" +
    yearWord,
  "Golden Visa[^.|]{0,20}" + five + "[-–\\s]+" + yearWord,
].map((source) => new RegExp(source, "giu"));
const otherSubject =
  /citizenship|kewarganegaraan|cittadinanza|citoyenneté|гражданств|expire permanently/iu;
// "5 years continuous valid KITAS" in a list of KITAP requirements names no KITAP.
const onKitas = new RegExp(
  five +
    "\\s+" +
    yearWord +
    "\\s+(?:on|with|di|dengan|su|con|avec|sur|по|с)\\s+(?:a |un |il |le )?KITAS(?!\\s+annu)",
  "iu",
);
const unbroken =
  /(?:consecutive|continuous|berturut-turut|berkelanjutan|consecutiv|continuativ|consécutiv|continu|подряд|непрерывн)\p{L}*/iu;

// Class KF (spouses and family, art. 179(2)-(3)) is on hold for the owner. Each held
// claim is named by its family and the words that identify it; nothing else is spared.
const held: { family: string; phrase: RegExp }[] = [
  { family: "e31b-spouse-dependent-kitas-guide", phrase: /E31B/u },
  {
    family: "e31b-spouse-dependent-kitas-guide",
    phrase: /^\s+- (?:Sponsor|Lo sponsor|Le parrain|Спонсор)/u,
  },
  {
    family:
      "indonesias-family-sponsored-kitas-e31-what-spouses-and-dependents-must-know",
    phrase:
      /qualifying period|periode yang memenuhi syarat|periodo qualificante/u,
  },
  {
    family: "kitap-permanent-residence-guide",
    phrase:
      /^- 5 .*(?:as dependent of|sebagai tanggungan|a carico del|à charge du|иждивенца)/u,
  },
  { family: "kitas-extension-renewal-guide", phrase: /E31A \/ E31B/u },
];
const familyOf = (file: string) =>
  path.basename(file).replace(/(?:\.(?:id|it|fr|ru))?\.mdx$/u, "");
const isHeld = (file: string, text: string) =>
  held.some(
    ({ family, phrase }) => family === familyOf(file) && phrase.test(text),
  );

const oldPeriod = (text: string) => {
  const subject =
    kitapWord.test(text) ||
    onKitas.test(text) ||
    (/KITAS/u.test(text) && unbroken.test(text));
  if (!subject || otherSubject.test(text)) return false;
  return fiveYears.test(
    otherFive.reduce((left, spare) => left.replace(spare, ""), text),
  );
};

const number =
  "(?:24|14|7|30|twenty[- ]four|fourteen|seven|thirty|dua puluh empat|empat belas|tujuh|tiga puluh|ventiquattro|quattordici|sette|trenta|vingt[- ]quatre|quatorze|sept|trente|двадцати четырёх|четырнадцати|семи|тридцати)";
const dayCount = new RegExp(
  "(?<![\\p{L}\\p{N}.,])" +
    number +
    "[ -]?(?:hours?|days?|jam|hari|ore|giorni|heures|jours|час\\p{L}*|дн\\p{L}*)(?!\\p{L})",
  "iu",
);
const move =
  /(?:change[sd]?|changing|new|update)\b[^.|]{0,25}address|address[- ]change|(?:perubahan|alamat)[^.|]{0,15}(?:alamat|baru)|(?:cambi\p{L}*|nuov\p{L}*|variazion\p{L}*)[^.|]{0,20}indirizz|(?:changement\p{L}*|nouvelle)[^.|]{0,15}adresse|(?:изменени\p{L}*|смен\p{L}*|нов\p{L}*)[^.|]{0,15}адрес|Wajib Lapor/iu;
const hourRule =
  /24[- ]hour (?:reporting )?rule|aturan (?:pelaporan )?24 jam|regola delle 24 ore|règle des 24 heures|правил\p{L}* 24 часов/iu;
const otherDuty =
  /Surat Keterangan Pindah Datang|Disnaker|Kemnaker|manpower|RT\/RW|expir|RPTKA|kedaluwarsa|scadenza|échéance|истечен/iu;
const addressTerm = (text: string) =>
  move.test(text) &&
  (dayCount.test(text) || hourRule.test(text)) &&
  !otherDuty.test(text);
const datedStep =
  /^#{2,4} .*\((?:days?|hari|giorn[oi]|jours?|день|дни|within|dalam|entro|dans les|в течение)\s/iu;

const violations = (file: string, raw: string) =>
  units(raw).flatMap(({ line, text }) => [
    ...(oldPeriod(text) && !isHeld(file, text)
      ? ["KITAP " + relative(file) + ":" + line]
      : []),
    ...(addressTerm(text) ||
    (familyOf(file) === "kitas-address-change-procedure" &&
      (datedStep.test(text) || hourRule.test(text)))
      ? ["ADDRESS " + relative(file) + ":" + line]
      : []),
  ]);

const kitapGuilty = [
  [
    "en",
    "Compile all KITAS cards from the qualifying years (5, or 5 years for the KITAP)",
  ],
  ["en", "KITAP permanent residence requires 5 consecutive KITAS years."],
  ["en", "KITAP needs 3 to 5 years of KITAS."],
  ["en", "| KITAP | After five years on a KITAS |"],
  [
    "en",
    "After 5 years KITAS, apply for KITAP, Dependent IDR 33M, MERP included.",
  ],
  ["en", "- **Retirement KITAS (E34):** 5 years continuous valid KITAS"],
  ["en", "- 3-5 years continuous KITAS (no gaps >60 days)"],
  ["en", 'Eligibility: "5 years on KITAS",'],
  ["en", "Hold a KITAS for 5+ years, then apply for KITAP."],
  ["id", 'Eligibility: "5 tahun di KITAS",'],
  [
    "en",
    "**Mistake**: Converting KITAS type in year 4 of 5-year KITAP eligibility.",
  ],
  [
    "en",
    "Start with a 5-year Golden Visa, then move to the KITAP after 5 years.",
  ],
  ["id", "Pemegang KITAS selama 5 tahun dapat mengajukan KITAP."],
  ["id", "KITAP umumnya diperlukan 3-5 tahun KITAS berturut-turut."],
  ["id", "Setelah lima tahun dengan KITAS, ajukan KITAP."],
  ["it", "Il KITAP richiede 3-5 anni consecutivi di KITAS."],
  ["it", "Dopo cinque anni di KITAS si può chiedere il KITAP."],
  ["fr", "Après 5 années consécutives de KITAS, demandez le KITAP."],
  ["fr", "| KITAP | cinq ans de KITAS |"],
  ["ru", "KITAP доступен после 5 последовательных лет с KITAS."],
  ["ru", "Через пять лет с KITAS можно подать на KITAP."],
] as const;
const kitapInnocent = [
  [
    "en",
    "KITAP can be granted after at least 3 consecutive years on the KITAS.",
  ],
  ["en", "Every 5 years, KITAP must be renewed."],
  ["en", "The KITAP is valid for 5 years and renewable."],
  [
    "en",
    "The E33E is a 5-year KITAS; KITAP can follow after 3 consecutive years.",
  ],
  ["en", "Always get the 5-year MERP at KITAP issuance."],
  ["en", "Choose the Golden Visa (5 or 10 years) or the KITAP."],
  [
    "en",
    "The Retirement KITAS is granted for five years for the E33E; the KITAP is permanent.",
  ],
  ["id", "Setiap 5 tahun, KITAP harus diperpanjang."],
  ["id", "KITAP berlaku selama 5 tahun."],
  ["id", "Pertimbangkan paspor 10 tahun untuk mencakup 5+ tahun KITAP."],
  ["it", "Ogni 5 anni il KITAP deve essere rinnovato."],
  ["fr", "Tous les 5 ans, le KITAP doit être renouvelé."],
  ["ru", "Каждые 5 лет KITAP необходимо продлевать."],
  [
    "ru",
    "KITAP может быть предоставлен после не менее чем 3 лет подряд по KITAS.",
  ],
] as const;
const addressGuilty = [
  ["en", "Report address changes within 30 days."],
  ["en", "| Report address change | 7 days |"],
  ["en", "Report the change of address and travel returns within 24 hours."],
  ["id", "Laporkan perubahan alamat dalam 30 hari."],
  ["id", "| Laporkan perubahan alamat | 7 hari |"],
  ["it", "Segnala i cambi di indirizzo entro 30 giorni."],
  ["it", "| Wajib Lapor (segnalazione dei cambiamenti) | 14 giorni |"],
  ["fr", "Déclarez les changements d'adresse dans les 14 jours."],
  ["fr", "| Wajib Lapor (déclaration des changements) | 14 jours |"],
  ["ru", "Сообщайте об изменении адреса в течение 14 дней."],
  ["ru", "| Wajib Lapor (отчётность об изменениях) | 14 дней |"],
] as const;
const addressInnocent = [
  ["en", "Report the change of address to the local immigration office."],
  ["en", "| Wajib Lapor initial (Disnaker) | 30 days |"],
  ["en", "Report travel returns within 24 hours."],
  ["id", "Laporkan perubahan alamat kepada Kantor Imigrasi setempat."],
  [
    "id",
    "Alamat baru: laporkan kedatangan ke Dukcapil paling lambat 30 hari sejak Surat Keterangan Pindah Datang.",
  ],
  ["it", "Comunica il cambio di indirizzo all'ufficio immigrazione locale."],
  ["fr", "Signalez le changement d’adresse au bureau d’immigration local."],
  ["ru", "Сообщите об изменении адреса в местное иммиграционное управление."],
] as const;

describe("KITAP qualifying period and address reporting", () => {
  it.each(kitapGuilty)("catches the old period (%s): %s", (_locale, text) => {
    expect(oldPeriod(text)).toBe(true);
  });
  it.each(kitapInnocent)("spares (%s): %s", (_locale, text) => {
    expect(oldPeriod(text)).toBe(false);
  });
  it.each(addressGuilty)("catches the day count (%s): %s", (_locale, text) => {
    expect(addressTerm(text)).toBe(true);
  });
  it.each(addressInnocent)("spares (%s): %s", (_locale, text) => {
    expect(addressTerm(text)).toBe(false);
  });
  it("joins a folded YAML value before reading it", () => {
    const raw =
      "---\nfaq:\n  - answer:\n      KITAP requires five\n      consecutive years of KITAS.\n---\n";
    expect(units(raw).some(({ text }) => oldPeriod(text))).toBe(true);
  });
  it("finds every held class-KF claim where it says it is", () => {
    const unused = held.filter(
      ({ family, phrase }) =>
        !files.some(
          (file) =>
            familyOf(file) === family &&
            units(fs.readFileSync(file, "utf8")).some(
              ({ text }) => oldPeriod(text) && phrase.test(text),
            ),
        ),
    );
    expect(unused).toEqual([]);
  });
  it("finds neither claim in any article", () => {
    const bad = files.flatMap((file) =>
      violations(file, fs.readFileSync(file, "utf8")),
    );
    expect(bad, bad.join("\n")).toEqual([]);
  });
});
