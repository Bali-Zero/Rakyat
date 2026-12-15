import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const articlesRoot = process.env.ARTICLES_TEST_DIR
  ? path.resolve(process.env.ARTICLES_TEST_DIR)
  : path.join(process.cwd(), "src/content/articles");

// The old news pipeline cut the TL;DR and the Facts by characters, in the
// middle of a sentence, and escaped its own bold marks around a heading.
// FIX-1212 v2-Q7 ends both blocks on a whole sentence, in every language.
// A teaser that the current generator shortens and marks with «…» is not a
// silent cut, so the ellipsis counts as an ending here.
const TLDR =
  /^#{2,3}\s+(?:TL;?DR\b|(?:The 30-Second Brief|Ringkasan(?: Singkat| Eksekutif.*)?|In breve|In sintesi|En bref|Кратко|Краткое содержание|Краткий обзор|Коротко|Короче говоря)\s*$)/iu;
const FACTS =
  /^##\s+(?:The Facts|Facts|I fatti|Fatti|Fakta(?:-fakta(?:nya)?)?|Faktanya|Fakta Utama|Les faits|Faits|Факты)\s*$/iu;
const END = /[.!?…:;]["'”»’)*\]_]*$/u;
// «Law No.» is an abbreviation that lost its number, not the end of a sentence.
const LOST_NUMBER = /(?:^|[\s(])(?:No|Nomor|Nr|n|art|Pasal)\.["'”»’)*\]_]*$/iu;
const SOURCE_LINE = /https?:\/\/\S+$/u;
const LIST_OR_TABLE = /^(?:[-*+]\s|\d+\.\s|[|>])/u;

// This page closes its TL;DR on a headline, which is whole as it is.
const WHOLE_AS_WRITTEN = [
  "property/badung-seizes-12-villas-in-major-nominee-crackdown",
];

const section = (raw: string, heading: RegExp): string[] => {
  const lines = raw
    .replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n/u, "")
    .split(/\r?\n/u);
  const start = lines.findIndex((line) => heading.test(line));
  if (start < 0) return [];
  const out: string[] = [];
  let component = false;
  for (const line of lines.slice(start + 1)) {
    const text = line.trim();
    if (component) {
      if (/\/>$|^<\//u.test(text)) component = false;
      continue;
    }
    if (/^---\s*$/u.test(line) || (/^##\s/u.test(line) && out.length > 0)) {
      break;
    }
    if (text.startsWith("<")) {
      component = !/\/>$|<\/\w+>$/u.test(text);
      continue;
    }
    if (text && !/^#{1,6}\s/u.test(text)) out.push(text);
  }
  return out;
};

const cutEnding = (raw: string, heading: RegExp): string[] => {
  const lines = section(raw, heading);
  const last = lines[lines.length - 1];
  if (last === undefined || LIST_OR_TABLE.test(last)) return [];
  if (SOURCE_LINE.test(last)) return [];
  return END.test(last) && !LOST_NUMBER.test(last) ? [] : [last];
};

const brokenMarkup = (raw: string): string[] =>
  section(raw, TLDR).filter(
    (line) =>
      line.includes("\\*\\*") ||
      (line.match(/\*\*/gu) ?? []).length % 2 === 1 ||
      /^(?:keywords|geo|faq|answerSnippet):/u.test(line),
  );

const articleFiles = (dir: string): string[] =>
  fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const absolute = path.join(dir, entry.name);
    if (entry.isDirectory()) return articleFiles(absolute);
    return entry.name.endsWith(".mdx") ? [absolute] : [];
  });

const guilty = (find: (raw: string) => string[]): string[] =>
  articleFiles(articlesRoot).flatMap((file) => {
    const name = path.relative(articlesRoot, file);
    if (WHOLE_AS_WRITTEN.some((page) => name.startsWith(page))) return [];
    return find(fs.readFileSync(file, "utf8")).map(
      (line) => `${name}: ${line.slice(-60)}`,
    );
  });

const page = (heading: string, text: string) =>
  `---\ntitle: "x"\n---\n\n## ${heading}\n\n${text}\n\n---\n\n## Next\n\nOne line.\n`;

describe("the TL;DR and the Facts end on a whole sentence", () => {
  const whole =
    "Indonesia's immigration authority has issued emergency stay permits, providing relief to foreign nationals.";

  it.each(["TL;DR", "Ringkasan", "In breve", "En bref", "Кратко"])(
    "rejects a cut «%s» and spares a whole one",
    (heading) => {
      expect(cutEnding(page(heading, whole.slice(0, -14)), TLDR)).toHaveLength(
        1,
      );
      expect(cutEnding(page(heading, `**${whole} It Di**`), TLDR)).toHaveLength(
        1,
      );
      expect(cutEnding(page(heading, `**${whole}**`), TLDR)).toEqual([]);
      expect(cutEnding(page(heading, `"${whole}"`), TLDR)).toEqual([]);
      expect(cutEnding(page(heading, "- One item"), TLDR)).toEqual([]);
    },
  );

  it.each(["The Facts", "Fakta-fakta", "I Fatti", "Les Faits", "Факты"])(
    "rejects cut «%s» and spares whole ones",
    (heading) => {
      const cut = `${whole}\n\nThe name refers to wide`;
      const source = `${whole}\n\nSource: https://www.imigrasi.go.id/x`;
      expect(cutEnding(page(heading, cut), FACTS)).toHaveLength(1);
      expect(cutEnding(page(heading, whole), FACTS)).toEqual([]);
      expect(cutEnding(page(heading, source), FACTS)).toEqual([]);
    },
  );

  it("rejects a sentence that stops before the number of a law", () => {
    for (const cut of ["under Law No.", "la Legge n.", "Peraturan Nomor."]) {
      expect(cutEnding(page("TL;DR", `**${cut}**`), TLDR)).toHaveLength(1);
    }
    expect(cutEnding(page("TL;DR", "**Under Law No. 5.**"), TLDR)).toEqual([]);
  });

  it("rejects markup and frontmatter that show on the page", () => {
    const swallowed = "\\*\\*## The Data\n\nOne line.\\*\\*";
    expect(brokenMarkup(page("TL;DR", swallowed))).toHaveLength(2);
    expect(brokenMarkup(page("TL;DR", "**One line."))).toHaveLength(1);
    expect(brokenMarkup(page("TL;DR", "keywords:"))).toHaveLength(1);
    expect(brokenMarkup(page("TL;DR", "**One line.**"))).toEqual([]);
  });

  it("reads the whole corpus", () => {
    const files = articleFiles(articlesRoot);
    const withTldr = files.filter(
      (file) => section(fs.readFileSync(file, "utf8"), TLDR).length > 0,
    );
    expect(withTldr.length).toBeGreaterThan(2500);
  });

  it("finds no cut TL;DR in the article corpus", () => {
    expect(guilty((raw) => cutEnding(raw, TLDR))).toEqual([]);
  });

  it("finds no cut Facts in the article corpus", () => {
    expect(guilty((raw) => cutEnding(raw, FACTS))).toEqual([]);
  });

  it("finds no broken markup in a TL;DR", () => {
    expect(guilty(brokenMarkup)).toEqual([]);
  });
});
