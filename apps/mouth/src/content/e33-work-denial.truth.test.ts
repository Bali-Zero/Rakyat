import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Immigration lets the holder of an E33 or an E33E work by reporting the additional activity.
// The other guards stop a "yes" without that condition; this one stops a flat "no".
const permit =
  /(?<![\p{L}\d])(?:E33E?(?![\p{L}\d])|second[- ]home|rumah kedua|втор\p{L}+ дом)/iu;
const denial = new RegExp(
  "(?<!\\p{L})(?:" +
    [
      "(?:can(?:no|')t|(?:may|must|do|does) not|not (?:allowed|permitted|authori[sz]ed)|no|without)(?!\\p{L})[^.;|]{0,40}(?<!\\p{L})(?:work|employment)",
      "(?:tidak|tanpa|dilarang|bukan)(?!\\p{L})[^.;|]{0,40}(?<!\\p{L})(?:be)?kerja",
      "(?:non(?! è legat)|senza|nessun[ao]?)(?!\\p{L})[^.;|]{0,40}(?<!\\p{L})(?:lavor|impieg)\\p{L}*",
      "(?:ne|sans|aucune?)(?!\\p{L})[^.;|]{0,40}(?<!\\p{L})(?:travail|emploi)\\p{L}*",
      "(?:не(?! менее| связан)|нельзя|без|запрещ\\p{L}*)(?!\\p{L})[^.;|]{0,40}(?<!\\p{L})(?:работ|трудо)\\p{L}*",
    ].join("|") +
    ")(?!\\p{L})",
  "iu",
);
const condition =
  /report|segnal|lapor|d[ée]clar|сообщ|condi[tz]ion|syarat|услови/iu;

const denials = (text: string): string[] =>
  text.split(/(?<=[.!?])\s+|\\n|\n/).filter((sentence) => {
    const rest = sentence.replace(/E33[A-DFG]\s?:[^|.;]*/g, "");
    return permit.test(rest) && denial.test(rest) && !condition.test(rest);
  });

const files = (dir: string): string[] =>
  fs
    .readdirSync(dir, { recursive: true, encoding: "utf8" })
    .filter((file) => /\.(?:mdx|json)$/.test(file))
    .map((file) => path.join(dir, file));

describe("no page says that an E33 or E33E holder cannot work", () => {
  it.each([
    "The Second Home Visa (E33) grants multi-year residency but does not confer the right to work.",
    "| **Pensione** | E33F/E33E | Nessun requisito | No | Il titolare del KITAS pensione non può lavorare |",
    "KITAS E33E tidak mengizinkan pemegangnya bekerja.",
    "La Second Home Visa ne permet pas de travailler.",
    "Виза Second Home (E33) не даёт права на работу.",
  ])("rejects: %s", (text) => expect(denials(text)).toHaveLength(1));
  it.each([
    "The E33F gives no right to work.",
    "| Retirement | E33F/E33E | No direct KBLI requirement | E33F: cannot work. |",
    "An E33 holder cannot work without reporting the additional activity to the immigration office.",
    "KITAP: не менее 3 лет по KITAS для работника или владельца Second Home (E33).",
  ])("spares: %s", (text) => expect(denials(text)).toEqual([]));

  it("holds for every article, page text and language", () => {
    const all = ["src/content", "src/i18n/locales"].flatMap(files);
    expect(all.length).toBeGreaterThan(500);
    const found = all.flatMap((file) =>
      denials(fs.readFileSync(file, "utf8")).map((s) => `${file}: ${s.trim()}`),
    );
    expect(found).toEqual([]);
  });
});
