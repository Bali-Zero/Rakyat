import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Sources read for this rule: Law 6/2011 art. 64 as amended by Law 63/2024
// (the re-entry permit is given to KITAS and KITAP holders, lasts as long as
// the stay permit, covers several trips) and Permenkumham 22/2023 arts. 78(6)
// and 159 (it is issued together with the stay permit). No page may tell a
// holder to get one before a trip, or say that the stay permit is cancelled
// without it.
// ARTICLES_TEST_DIR points a run at a copy of the articles (the RED check).
const articlesDir = path.resolve(
  process.env.ARTICLES_TEST_DIR ??
    path.join(process.cwd(), "src/content/articles"),
);
const files = fs
  .readdirSync(articlesDir, { withFileTypes: true })
  .filter((entry) => entry.isDirectory())
  .flatMap((dir) =>
    fs
      .readdirSync(path.join(articlesDir, dir.name))
      .filter((name) => name.endsWith(".mdx"))
      .map((name) => `${dir.name}/${name}`),
  );

const permit =
  "(?:MERP|(?<![\\p{L}/-])ERP(?![\\p{L}-])|STM(?!-\\p{L})|(?:re-?entry|exit|exit-reentry) permit|izin (?:masuk kembali|keluar)|permess\\p{L} di (?:rientro|reingresso|uscita)|permis de (?:rentrée|retour|réentrée|sortie)|разрешени\\p{L}* на (?:повторный въезд|выезд))";
const cancelled =
  "(?:cancel|annull|annul|batal|membatalkan|dibatalkan|hangus|аннулир|отмен)\\p{L}*";
const without = "(?:without|tanpa|senza|sans|без)";
const lostWithoutIt = new RegExp(
  [
    `(?<!\\p{L})${without}(?!\\p{L})[^.|]{0,40}${permit}[^.|]{0,90}${cancelled}`,
    `${cancelled}[^.|]{0,70}(?<!\\p{L})${without}(?!\\p{L})[^.|]{0,25}${permit}`,
  ].join("|"),
  "giu",
);
const reentry =
  "(?:MERP|STM/MERP|(?:re-?entry|exit-reentry) permit|izin masuk kembali|permess\\p{L} di (?:rientro|reingresso)|permis de (?:rentrée|retour|réentrée)|разрешени\\p{L}* на повторный въезд)";
const article =
  "(?:an? |a valid |your |the |un |una |il |l['’]|le |la |votre )?";
const kind = "(?:valid |separate |5-year |1-year |new )?";
const mustGetOne = new RegExp(
  [
    `(?<!\\p{L})(?:must (?:have|get|obtain|buy)|always (?:obtain|get)|requires?|needs?|apply for|obtain|get|buy|purchase|renew) ${article}${kind}${reentry}(?! applications?)`,
    `${reentry}s? (?:is|are) (?:required|mandatory|necessary|needed|compulsory)`,
    `(?<!\\p{L})(?:harus memiliki|wajib memiliki|memerlukan|membutuhkan|butuh|ajukan|mengajukan|dapatkan|perpanjang|beli|membeli) (?:permohonan )?${reentry}`,
    `${reentry} (?:wajib|diwajibkan|diperlukan|harus dimiliki)`,
    `(?<!\\p{L})(?:devono avere|devi avere|serve|occorre|richiede|richiedere|richiedi|ottenere|ottieni|ottenete|acquistare|acquista|comprare|rinnova|rinnovare) (?:sempre )?${article}${reentry}`,
    `${reentry} è (?:obbligatorio|necessario|richiesto)`,
    `(?<!\\p{L})(?:doivent avoir|devez avoir|nécessite|demandez|demander|obtenez|obtenir|achetez|acheter|renouvelez|renouveler|(?:avez )?besoin d['’]un) (?:toujours )?${article}${reentry}`,
    `${reentry} est (?:obligatoire|nécessaire|requis)`,
    `(?<!\\p{L})(?:требуется|нужно|нужен|получите|получить|оформите|оформить|купите|купить|подайте заявление на|продлите) (?:всегда )?${reentry}`,
    `${reentry} (?:обязательно|необходимо)`,
  ].join("|"),
  "giu",
);
// What excuses a match is a denial that governs it (just before it, or inside it),
// never a «not» elsewhere in the sentence.
const denied =
  /(?:\b(?:no|not|nothing|never|don't|cannot|neither)\b|n't\b|(?<!\p{L})(?:tidak|tanpa perlu|bukan|non|nessun\p{L}*|niente|ne|n['’]\p{L}+|pas|aucun\p{L}*|rien|не|нет|нечего)(?!\p{L}))[^.;:|]{0,45}$/iu;
// A question, a belief or a mistake the page corrects, or «together with» the stay permit.
const reported =
  /\?["”»]?,?$|séparé en tant que titulaire|separato da titolari|terpisah sebagai pemegang|\b(?:think|believing|together with)\b|(?<!\p{L})(?:mengira|bersama|pensi|credere|insieme|viene concesso|pensez|croire|est accordé|думаете|считать|вместе)(?!\p{L})/iu;
const wrong = (sentence: string) =>
  !reported.test(sentence) &&
  [...sentence.matchAll(lostWithoutIt), ...sentence.matchAll(mustGetOne)].some(
    (m) =>
      !denied.test(sentence.slice(0, m.index)) &&
      !/(?:\bnot\b|(?<!\p{L})(?:tidak|non|pas|не)(?!\p{L}))/iu.test(m[0]),
  );

// A KITAP also ends when the holder stays abroad for more than one year, or has no
// intention to come back (Law 6/2011 art. 62(1)(a)): «before the permit expires» is
// not the whole rule on a page that speaks to KITAP holders.
const oneYear =
  /one year|satu tahun|1 \(satu\) tahun|un anno|un an(?!\p{L})|одного года|одного календарного года/iu;
const pagesForKitapHolders = [
  "exit-reentry-permits",
  "stm-exit-reentry-permit-guide",
  "emergency-visa-procedures-indonesia-guide",
  "immigration-fines-penalties-complete",
  "kitap-permanent-residence-guide",
];
const statesOneYear = (raw: string) =>
  raw
    .split("\n")
    .some(
      (line) =>
        oneYear.test(line) && /KITAP/u.test(line) && /62\(1\)/u.test(line),
    );

// Every rule names the permit: a line without its name is skipped before the slow
// expressions read it.
const namesPermit = new RegExp(`${permit}|${reentry}`, "iu");
const sentences = (raw: string) =>
  raw
    .split("\n")
    .flatMap((line, i) =>
      !namesPermit.test(line)
        ? []
        : line
            .split(/(?<=[.!?])["'”»)*]*\s+(?=[\p{Lu}\d*"'“«])/u)
            .map((text) => ({ line: i + 1, text })),
    );

describe("the re-entry permit comes with the stay permit", () => {
  it.each([
    "Without MERP, exiting Indonesia cancels your KITAP.",
    "Without STM, leaving the country cancels your KITAS.",
    "Tanpa MERP, keluar dari Indonesia membatalkan KITAP Anda.",
    "Senza MERP, uscire dall'Indonesia annulla il tuo KITAP.",
    "Sans MERP, quitter l'Indonésie annule votre KITAP.",
    "Без MERP выезд из Индонезии аннулирует ваш KITAP.",
    "KITAS holders must have a valid re-entry permit before leaving Indonesia.",
    "Obtain STM/MERP before any international travel during extension period.",
    "**Travel:** Requires MERP (Multiple Exit Re-entry Permit)",
    "Your KITAS is cancelled on exit if you leave without a re-entry permit.",
    "MERP is REQUIRED if you plan to travel internationally.",
    "You need a MERP before every trip.",
    "You need a MERP before every trip, and do not forget your passport.",
    "It is not optional: buy a MERP before you fly.",
    "KITAS Anda dibatalkan jika Anda keluar tanpa izin masuk kembali.",
    "MERP wajib jika Anda berencana bepergian ke luar negeri.",
    "Devi acquistare un MERP prima di ogni viaggio.",
    "Il KITAS viene annullato se esci senza un permesso di rientro.",
    "Vous avez besoin d'un MERP avant chaque voyage.",
    "Le MERP est obligatoire pour voyager.",
    "Вам нужно разрешение на повторный въезд перед каждой поездкой.",
  ])("catches: %s", (text) => {
    expect(wrong(text)).toBe(true);
  });
  it.each([
    "You do not need a separate re-entry permit: it is granted with the stay permit.",
    "The re-entry permit is granted together with the KITAS, so there is nothing separate to get.",
    "You think leaving without a MERP cancels your KITAP.",
    "Do I need to get a re-entry permit before leaving Indonesia?",
    "KITAS holders get the re-entry permit together with the stay permit.",
    "Apply for EPO (IDR 700,000) at the immigration office.",
    "Apply for an Exit Permit Only before a final departure.",
    "Tidak perlu mengajukan izin masuk kembali sebelum bepergian.",
    "Non devi richiedere un permesso di rientro prima di partire.",
    "You do not need a MERP before every trip.",
    "No separate MERP is needed.",
    "Vous n'avez pas besoin d'un MERP : il est accordé avec le KITAS.",
    "Отдельно получать разрешение на повторный въезд не нужно.",
  ])("spares: %s", (text) => {
    expect(wrong(text)).toBe(false);
  });

  it("no article asks for a separate one or cancels a stay permit without it", () => {
    const offenders = files.flatMap((rel) =>
      sentences(fs.readFileSync(path.join(articlesDir, rel), "utf8"))
        .filter(({ text }) => wrong(text))
        .map(({ line, text }) => `${rel}:${line}: ${text.slice(0, 170)}`),
    );
    expect(offenders).toEqual([]);
  });

  it("a page for KITAP holders states the one-year limit", () => {
    const missing = pagesForKitapHolders.flatMap((slug) =>
      ["", ".id", ".it", ".fr", ".ru"]
        .map((locale) => `immigration/${slug}${locale}.mdx`)
        .filter(
          (rel) =>
            !statesOneYear(
              fs.readFileSync(path.join(articlesDir, rel), "utf8"),
            ),
        ),
    );
    expect(missing).toEqual([]);
  });
});
