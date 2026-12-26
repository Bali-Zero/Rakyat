import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Immigration lets the holder of an E33 or an E33E work by reporting the additional activity.
// The other guards stop a "yes" without that condition; this one stops a flat "no" in its common wordings.
const permit =
  /(?<![\p{L}\d])(?:E33E?(?![\p{L}\d])|second[- ]home|rumah kedua|втор\p{L}+ дом)/iu;
const denial = new RegExp(
  "(?<!\\p{L})(?:" +
    [
      "(?:can(?:no|')t|(?:may|must|do|does) not|not(?: allowed| permitted| authori[sz]ed)?|no|without|prohibits?|forbids?)(?!\\p{L})[^.;|]{0,40}(?<!\\p{L})(?:work(?:ing)?|employment)",
      "(?:tidak(?! terikat)|tanpa|dilarang|melarang|bukan)(?!\\p{L})[^.;|]{0,40}(?<!\\p{L})(?:be|pe)?kerja(?:an)?",
      "(?:non(?! è legat| meno)|senza|nessun[ao]?|vieta(?:no)?)(?!\\p{L})[^.;|]{0,40}(?<!\\p{L})(?:lavor|impieg)\\p{L}*",
      "(?:n['’](?!est lié)|(?:ne|sans|aucune?|interdi(?:t|sent))(?!\\p{L}))[^.;|]{0,40}(?<!\\p{L})(?:travail|emploi)\\p{L}*",
      "(?:не(?! менее| связан)|нет|нельзя|без|запрещ\\p{L}*)(?!\\p{L})[^.;|]{0,40}(?<!\\p{L})(?:работ|трудо)\\p{L}*",
    ].join("|") +
    ")(?!\\p{L})",
  "iu",
);
const condition =
  /report|notif|segnal|comunic|lapor|d[ée]clar|signal|сообщ|уведом/iu;
const denials = (text: string): string[] =>
  text.split(/(?<=[.!?])\s+|\\n|\n/).filter((sentence) => {
    const rest = sentence.replace(/E33[A-DFG]\s?:[^|.;,]*/g, "");
    return permit.test(rest) && denial.test(rest) && !condition.test(rest);
  });

const files = (dir: string): string[] =>
  fs
    .readdirSync(dir, { recursive: true, encoding: "utf8" })
    .filter((file) => /\.(?:mdx|json)$/.test(file))
    .map((file) => path.join(dir, file));

describe("no page says that an E33 or E33E holder cannot work", () => {
  it.each([
    "The Second Home Visa (E33) does not allow working under any condition.",
    "| **Pensione** | E33F/E33E | Nessun requisito | No | Il titolare del KITAS pensione non può lavorare |",
    "Persyaratan Visa Rumah Kedua melarang pemegangnya bekerja.",
    "Le titulaire d'un E33 n'a pas le droit de travailler.",
    "У владельца визы второго дома нет права на работу ни при каких условиях.",
  ])("rejects: %s", (text) => expect(denials(text)).toHaveLength(1));
  it.each([
    "The E33F gives no right to work.",
    "| Retirement | E33F/E33E | No direct KBLI requirement | E33F: cannot work. |",
    "An E33 holder cannot work without reporting the additional activity to the immigration office.",
    "KITAP: non meno di 3 anni di KITAS per lavoratori o titolari Second Home (E33).",
  ])("spares: %s", (text) => expect(denials(text)).toEqual([]));

  it("holds for every article, page text and language", () => {
    const all = ["src/content", "src/i18n/locales"].flatMap(files);
    expect(all.length).toBeGreaterThan(500);
    expect(all.some((file) => file.endsWith("en.json"))).toBe(true);
    const found = all.flatMap((file) =>
      denials(fs.readFileSync(file, "utf8")).map((s) => `${file}: ${s.trim()}`),
    );
    expect(found).toEqual([]);
  });
});
