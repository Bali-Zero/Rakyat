import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// A translated article may carry letters of a script its language does not
// write only where its English source carries the same run. Machine
// translation once left "剩余", "雇佣", "시설", "характеризует", "चाहे" and
// "במסגרת" inside Italian, Indonesian and Russian articles, in the middle of
// a sentence, with no test failing (fixed 2026-12-08).

const ROOT = path.join(__dirname, "articles");
const TWIN = /\.(fr|id|it|ru)\.mdx$/;

const FOREIGN_BLOCKS: ReadonlyArray<readonly [number, number]> = [
  [0x0370, 0x03ff], // Greek
  [0x1f00, 0x1fff], // Greek Extended
  [0x0400, 0x052f], // Cyrillic, the Russian twin's own script
  [0x0530, 0x058f], // Armenian
  [0x0590, 0x05ff], // Hebrew
  [0x0600, 0x06ff], // Arabic
  [0x0750, 0x077f], // Arabic Supplement
  [0x0900, 0x0dff], // Devanagari to Sinhala
  [0x0e00, 0x0eff], // Thai, Lao
  [0x10a0, 0x10ff], // Georgian
  [0x1100, 0x11ff], // Hangul Jamo
  [0x1780, 0x17ff], // Khmer
  [0x3000, 0x303f], // CJK punctuation
  [0x3040, 0x30ff], // Hiragana, Katakana
  [0x3400, 0x4dbf], // CJK Extension A
  [0x4e00, 0x9fff], // CJK Unified Ideographs
  [0xac00, 0xd7af], // Hangul syllables
  [0xf900, 0xfaff], // CJK Compatibility Ideographs
  [0xff00, 0xffef], // Halfwidth and Fullwidth Forms
];

function isForeign(ch: string, locale: string): boolean {
  const cp = ch.codePointAt(0) ?? 0;
  if (locale === "ru" && cp >= 0x0400 && cp <= 0x052f) return false;
  return FOREIGN_BLOCKS.some(([lo, hi]) => cp >= lo && cp <= hi);
}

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

  it("a run the source carries, Cyrillic in Russian and accented Latin are not", () => {
    expect(
      leaks("il carattere 中 indica", "the character 中 means", "it"),
    ).toEqual([]);
    expect(leaks("Современное оборудование", "Modern equipment", "ru")).toEqual(
      [],
    );
    expect(leaks("città — «perché» 1–2 € µg ½ ° ×", "city", "it")).toEqual([]);
    expect(leaks("Préfecture, ğ, ş, ñ, ø", "prefecture", "fr")).toEqual([]);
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
