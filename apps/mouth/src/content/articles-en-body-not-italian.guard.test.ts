import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * immigration/immigration-lounge-bali-malls-2026.mdx, the English file, was
 * written in Italian end to end (title, body, card). The heading guard in
 * articles-en-no-italian-sections only knows three opinion-section words, so
 * it could not see it. This guard reads the body of every English article and
 * flags one where common Italian function words outweigh English ones.
 *
 * Declared limits: reads the MDX as text, English files only (no
 * `.<locale>.mdx` suffix). A word-count heuristic, not language detection: it
 * catches a body written in Italian, not a stray Italian sentence. Thresholds
 * measured on origin/main (14 Dec 2026): the Italian file scored 16 Italian to
 * 3 English words; no English article scored above the threshold.
 */
const ARTICLES_DIR = join(__dirname, "articles");
const TWIN = /\.[a-z]{2}\.mdx$/;
const ITALIAN =
  /\b(della|delle|degli|sono|nella|nei|perché|anche|questo|questa|dalla|alla|gli)\b/gi;
const ENGLISH = /\b(the|and|with|which|this|that|from|your)\b/gi;

const body = (src: string) => src.split(/^---$/m).slice(2).join("---");

const readsItalian = (src: string) => {
  const b = body(src);
  const itCount = (b.match(ITALIAN) ?? []).length;
  const enCount = (b.match(ENGLISH) ?? []).length;
  return itCount > 10 && itCount > enCount * 0.3;
};

function englishArticles(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = join(dir, e.name);
    if (e.isDirectory()) return englishArticles(p);
    return e.name.endsWith(".mdx") && !TWIN.test(e.name) ? [p] : [];
  });
}

describe("English articles are not written in Italian", () => {
  const files = englishArticles(ARTICLES_DIR);

  it("positive control: the scan reads the English articles", () => {
    expect(files.length).toBeGreaterThan(500);
  });

  it("positive control: an Italian twin is flagged", () => {
    const src = readFileSync(
      join(
        ARTICLES_DIR,
        "immigration/immigration-lounge-bali-malls-2026.it.mdx",
      ),
      "utf8",
    );
    expect(readsItalian(src)).toBe(true);
  });

  it("negative control: an English article is not flagged", () => {
    const src = readFileSync(
      join(ARTICLES_DIR, "tax/indonesia-tax-guide-for-foreigners.mdx"),
      "utf8",
    );
    expect(readsItalian(src)).toBe(false);
  });

  it("the mall lounge article has an English title", () => {
    const src = readFileSync(
      join(ARTICLES_DIR, "immigration/immigration-lounge-bali-malls-2026.mdx"),
      "utf8",
    );
    expect(src).toMatch(/^title: "Immigration Counters in Bali Malls/m);
    expect(src).not.toMatch(/Sportelli|Il Vero Vantaggio|I FATTI/);
  });

  it("no English article body reads as Italian", () => {
    const offenders = files
      .filter((f) => readsItalian(readFileSync(f, "utf8")))
      .map((f) => relative(ARTICLES_DIR, f));
    expect(offenders).toEqual([]);
  });
});
