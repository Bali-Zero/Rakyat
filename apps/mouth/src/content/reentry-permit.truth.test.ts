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
  "(?:cancel|annull|annul|batal|membatalkan|hangus|аннулир|отмен)\\p{L}*";
const without = "(?:without|tanpa|senza|sans|без)";
const lostWithoutIt = new RegExp(
  `(?<!\\p{L})${without}(?!\\p{L})[^.|]{0,40}${permit}[^.|]{0,90}${cancelled}`,
  "iu",
);
const reentry =
  "(?:MERP|STM/MERP|(?:re-?entry|exit-reentry) permit|izin masuk kembali|permess\\p{L} di (?:rientro|reingresso)|permis de (?:rentrée|retour|réentrée)|разрешени\\p{L}* на повторный въезд)";
const mustGetOne = new RegExp(
  [
    `(?:must (?:have|get|obtain)|always (?:obtain|get)|requires?|apply for|obtain|get|renew)(?: an?| a valid| your| the)? (?:valid |separate |5-year |1-year |new )?${reentry}(?! applications?)`,
    `(?:harus memiliki|wajib memiliki|memerlukan|ajukan|mengajukan|dapatkan|perpanjang) (?:permohonan )?${reentry}`,
    `(?:devono avere|devi avere|richiede|richiedere|richiedi|ottenere|ottieni|ottenete|rinnova|rinnovare) (?:sempre )?(?:un |il |l['’])?${reentry}`,
    `(?:doivent avoir|nécessite|demandez|demander|obtenez|obtenir|renouvelez|renouveler) (?:toujours )?(?:un |le |l['’])?${reentry}`,
    `(?:требуется|получите|получить|оформите|оформить|подайте заявление на|продлите) (?:всегда )?${reentry}`,
  ].join("|"),
  "iu",
);
// A question, a denial, a belief the page corrects, or «together with» the stay permit.
const spared =
  /\?["”»]?$|\b(?:no|not|nothing|never|don't|think|believing|together with)\b|(?<!\p{L})(?:tidak|tanpa perlu|mengira|bersama|non|nessun\p{L}*|pensi|credere|insieme|viene concesso|ne|pas|aucun\p{L}*|pensez|croire|est accordé|не|нет|думаете|считать|вместе)(?!\p{L})/iu;
const wrong = (sentence: string) =>
  (lostWithoutIt.test(sentence) || mustGetOne.test(sentence)) &&
  !spared.test(sentence);

const sentences = (raw: string) =>
  raw
    .split("\n")
    .flatMap((line, i) =>
      line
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
});
