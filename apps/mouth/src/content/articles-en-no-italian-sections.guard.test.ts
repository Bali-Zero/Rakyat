import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * Three English articles ended with an Italian section ("Opinioni e
 * Discussioni in Corso" + "Possibili sviluppi … (OPINIONE)") listing
 * speculation the section itself called unconfirmed. An English page must not
 * carry it: wrong language, and claims nobody stands behind.
 *
 * Declared limits: reads the MDX as text. English files only (no
 * `.<locale>.mdx` suffix); the Italian twins may keep the section or drop it,
 * the guard never reads them. Matches the three heading words used by that template.
 */
const ARTICLES_DIR = join(__dirname, "articles");
const TWIN = /\.[a-z]{2}\.mdx$/;
const ITALIAN_HEADING =
  /^#{1,6}\s.*\b(Opinioni|Possibili sviluppi|Discussioni)\b/m;

function englishArticles(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = join(dir, e.name);
    if (e.isDirectory()) return englishArticles(p);
    return e.name.endsWith(".mdx") && !TWIN.test(e.name) ? [p] : [];
  });
}

describe("English articles carry no Italian opinion section", () => {
  const files = englishArticles(ARTICLES_DIR);

  it("positive control: the scan reads the English articles", () => {
    expect(files.length).toBeGreaterThan(500);
    const tax = readFileSync(
      join(ARTICLES_DIR, "tax/indonesia-tax-guide-for-foreigners.mdx"),
      "utf8",
    );
    expect(tax).toMatch(/^## .*Tax/m);
  });

  it.each([
    "## Opinioni e Discussioni in Corso",
    "### Possibili sviluppi (OPINIONE)",
    "## Discussioni",
  ])("positive control: the pattern matches %j", (heading) => {
    expect(heading).toMatch(ITALIAN_HEADING);
    expect(`# Title\n\nIntro text.\n\n${heading}\n\nBody.\n`).toMatch(
      ITALIAN_HEADING,
    );
  });

  it("negative control: the pattern ignores English headings and prose", () => {
    expect("## Tax residency").not.toMatch(ITALIAN_HEADING);
    expect("# Title\n\n## Tax residency\n\nBody.\n").not.toMatch(
      ITALIAN_HEADING,
    );
    expect("Le Opinioni e le Discussioni restano libere.").not.toMatch(
      ITALIAN_HEADING,
    );
    expect("# Title\n\nSee Discussioni in the text.\n").not.toMatch(
      ITALIAN_HEADING,
    );
  });

  it("no English article has an Opinioni / Possibili sviluppi heading", () => {
    const offenders = files
      .filter((f) => ITALIAN_HEADING.test(readFileSync(f, "utf8")))
      .map((f) => relative(ARTICLES_DIR, f));
    expect(offenders).toEqual([]);
  });
});
