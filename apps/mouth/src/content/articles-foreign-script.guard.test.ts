import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// A translated article may carry letters of a script its language does not
// write only where its English source carries the same run. Machine
// translation once left "剩余", "雇佣", "시설", "характеризует", "चाहे" and
// "במסגרת" inside Italian, Indonesian and Russian articles, in the middle of
// a sentence, with no test failing (fixed 2026-12-08), and Latin letters
// inside Russian words ("Проvincиальные", "КITAS", "Семенyak", fixed
// 2026-12-09).

const ROOT = path.join(__dirname, "articles");
const TWIN = /\.(fr|id|it|ru)\.mdx$/;

// Every twin writes Latin, plus the script-neutral characters (digits,
// punctuation, symbols, emoji: Script=Common) and combining marks
// (Script=Inherited); a Russian twin also writes Cyrillic. Anything else is
// another writing system, whatever block it sits in.
const NEUTRAL = /[\p{Script=Latin}\p{Script=Common}\p{Script=Inherited}]/u;
const CYRILLIC = /\p{Script=Cyrillic}/u;
// East Asian typography is Script=Common or (fullwidth Latin) Script=Latin,
// yet no fr/id/it/ru twin writes it: CJK symbols and punctuation, kana,
// bopomofo, enclosed and compatibility CJK, CJK compatibility forms,
// halfwidth and fullwidth forms.
const EAST_ASIAN_FORMS: ReadonlyArray<readonly [number, number]> = [
  [0x3000, 0x33ff],
  [0xfe30, 0xfe4f],
  [0xff00, 0xffef],
];

function isForeign(ch: string, locale: string): boolean {
  const cp = ch.codePointAt(0) ?? 0;
  if (EAST_ASIAN_FORMS.some(([lo, hi]) => cp >= lo && cp <= hi)) return true;
  if (NEUTRAL.test(ch)) return false;
  return !(locale === "ru" && CYRILLIC.test(ch));
}

// In a Russian twin a word that mixes Latin and Cyrillic letters is a
// translation defect (in the other twins every Cyrillic letter is already a
// foreign run). Escapes inside JSX strings (\n, \u201c) are not words.
const WORD = /[\p{L}\p{M}]+/gu;
const ESCAPE = /\\(?:u\{[0-9a-fA-F]+\}|u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|[A-Za-z])/g;
const LATIN = /\p{Script=Latin}/u;

function leaks(
  twin: string,
  source: string,
  locale: string,
): Array<{ line: number; run: string }> {
  const found: Array<{ line: number; run: string }> = [];
  twin.split("\n").forEach((text, i) => {
    let run = "";
    for (const ch of [...text, "\n"]) {
      if (isForeign(ch, locale)) {
        run += ch;
        continue;
      }
      if (run && !source.includes(run)) found.push({ line: i + 1, run });
      run = "";
    }
    if (locale !== "ru") return;
    for (const [word] of text.replace(ESCAPE, " ").matchAll(WORD)) {
      if (LATIN.test(word) && CYRILLIC.test(word) && !source.includes(word))
        found.push({ line: i + 1, run: word });
    }
  });
  return found;
}

function twins(dir: string): string[] {
  return fs.readdirSync(dir).flatMap((name) => {
    const full = path.join(dir, name);
    if (fs.statSync(full).isDirectory()) return twins(full);
    return TWIN.test(name) ? [full] : [];
  });
}

describe("foreign-script runs in a translation", () => {
  it("a run the source does not carry is a leak", () => {
    expect(leaks("30 giorni剩余 e", "30 days remaining", "it")).toEqual([
      { line: 1, run: "剩余" },
    ]);
    expect(
      leaks("ok\nlayanan kon\u0441\u044ce lokal", "concierge", "id"),
    ).toEqual([{ line: 2, run: "\u0441\u044c" }]);
    expect(
      leaks("оборудование и 시설", "equipment and facilities", "ru"),
    ).toEqual([{ line: 1, run: "시설" }]);
    expect(
      leaks("Hal ini berlaku चाहे:", "This applies whether:", "id"),
    ).toEqual([{ line: 1, run: "चाहे" }]);
  });

  it("scripts outside the old block table and mixed words are leaks", () => {
    // Ethiopic, Balinese, Javanese, Tibetan, Myanmar, CJK Extension B
    for (const run of ["ሰላም", "ᬩᬮᬶ", "ꦗꦮ", "བོད", "မြန်", "\u{20000}"])
      expect(leaks(`kata ${run} lain`, "word", "id")).toEqual([
        { line: 1, run },
      ]);
    expect(leaks("prezzo ＵＳＤ e ー", "price USD", "it")).toEqual([
      { line: 1, run: "ＵＳＤ" },
      { line: 1, run: "ー" },
    ]);
    expect(
      leaks("Проvincиальные власти и КITAS", "Provincial and KITAS", "ru"),
    ).toEqual([
      { line: 1, run: "Проvincиальные" },
      { line: 1, run: "КITAS" },
    ]);
  });

  it("a run the source carries, Cyrillic in Russian and accented Latin are not", () => {
    expect(
      leaks("il carattere 中 indica", "the character 中 means", "it"),
    ).toEqual([]);
    expect(leaks("Современное оборудование", "Modern equipment", "ru")).toEqual(
      [],
    );
    expect(leaks("città — «perché» 1–2 € µg ½ ° ×", "city", "it")).toEqual([]);
    expect(leaks("Préfecture, ğ, ş, ñ, ø", "prefecture", "fr")).toEqual([]);
    expect(leaks("e\u0301 🙂 ✓ № ™", "e", "fr")).toEqual([]);
    expect(
      leaks('KITAS и PT PMA, \\u201cслово\\u201d\\nДля', "KITAS, PT PMA", "ru"),
    ).toEqual([]);
  });

  it("no translated article carries a run its English source does not", () => {
    const files = twins(ROOT);
    expect(files.length).toBeGreaterThan(3000);
    const found: string[] = [];
    for (const file of files) {
      const locale = (TWIN.exec(file) as RegExpExecArray)[1];
      const sourcePath = file.replace(TWIN, ".mdx");
      const source = fs.existsSync(sourcePath)
        ? fs.readFileSync(sourcePath, "utf8")
        : "";
      for (const { line, run } of leaks(
        fs.readFileSync(file, "utf8"),
        source,
        locale,
      )) {
        found.push(`${path.relative(ROOT, file)}:${line} ${run}`);
      }
    }
    expect(found).toEqual([]);
  }, 120_000);
});