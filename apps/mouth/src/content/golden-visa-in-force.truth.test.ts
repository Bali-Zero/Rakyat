import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Sources read for this rule: Permenkumham 22/2023, in force since 24 August 2023,
// Chapter V (arts. 184-190), with arts. 39, 40, 186 and 189 as amended by
// Permenkumham 11/2024. The Golden Visa is in force: no page may say that it is
// planned or that its regulation is still to come.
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
const read = (rel: string) =>
  fs.readFileSync(path.join(articlesDir, rel), "utf8");

const golden =
  /golden[ -]visa|visa emas|visto d['’]oro|visa d['’]or|золот\S+ виз/iu;
const toCome =
  /no binding regulation|once details are confirmed|as soon as a draft|if implemented well|intention to introduce|belum ada peraturan mengikat|niatnya untuk memperkenalkan|non esiste ancora una regolament|nessuna regolamentazione vincolante|intenzione di introdurre|intention d['’]introduire|намерени\S* ввести/iu;
const saysToCome = (line: string) => toCome.test(line);

const PAGE =
  "immigration/indonesias-golden-visa-what-the-government-is-actually-planning";

describe("the Golden Visa is in force", () => {
  it.each([
    "No binding regulation or peraturan has been published to date.",
    "Indonesia has signalled its intention to introduce a golden visa scheme.",
    "Belum ada peraturan mengikat atau peraturan yang diterbitkan.",
    "L'Indonesia ha segnalato l'intenzione di introdurre un visto d'oro.",
  ])("catches: %s", (line) => {
    expect(saysToCome(line)).toBe(true);
  });
  it.each([
    "That was wrong: the rule is in force.",
    "Itu keliru: aturannya sudah berlaku.",
    "Era sbagliato: la norma è in vigore.",
    "The minister hopes the Golden Visa will bring investment.",
  ])("spares: %s", (line) => {
    expect(saysToCome(line)).toBe(false);
  });

  it("no page about the Golden Visa says it is still to come", () => {
    const pages = files.filter(
      (rel) => golden.test(rel) || golden.test(read(rel)),
    );
    expect(pages.length).toBeGreaterThan(120);
    const offenders = pages.flatMap((rel) =>
      read(rel)
        .split("\n")
        .flatMap((line, i) =>
          saysToCome(line) ? [`${rel}:${i + 1}: ${line.slice(0, 120)}`] : [],
        ),
    );
    expect(offenders).toEqual([]);
  });

  it.each([
    ["", /350,000/, /2,500,000/, /700,000/, /5,000,000/],
    [".id", /350\.000/, /2\.500\.000/, /700\.000/, /5\.000\.000/],
    [".it", /350\.000/, /2\.500\.000/, /700\.000/, /5\.000\.000/],
  ] as [string, ...RegExp[]][])(
    "the page%s names the regulation and the four amounts of the individual investor",
    (locale, ...amounts) => {
      const text = read(`${PAGE}${locale}.mdx`);
      expect(text).toMatch(/Permenkumham 22\/2023/);
      expect(text).toMatch(/Permenkumham 11\/2024/);
      for (const amount of amounts) expect(text).toMatch(amount);
    },
  );
});
