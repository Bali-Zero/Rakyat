import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// PP 18/2021 arts. 37 and 52: a building right (HGB) and a right to use (Hak
// Pakai) with a term last 30 years, an extension of 20 and a renewal of 30 on
// State or management land: 80 in all, not 70. The check reads the sum as it
// is written (30+20+20); a term told in words is not read here.
// ARTICLES_TEST_DIR points a run at a copy of the articles (the RED check).
const articlesDir = path.resolve(
  process.env.ARTICLES_TEST_DIR ??
    path.join(process.cwd(), "src/content/articles"),
);

const wrongTerm =
  /\b(?:30 ?\+ ?20 ?\+ ?20|25 ?\+ ?20 ?\+ ?25)(?!\d)|\b30 (?:years|tahun|anni|ans|лет)[^.|\n]{0,30}20\+20(?!\d)/i;

describe("the term of a land right is the one of PP 18/2021", () => {
  it.each([
    'Duration: "30+20+20 years",',
    "**Hak Pakai term:** 30 + 20 + 20 years = 70 years total",
    'Duration: "25+20+25 years or 30+20+30",',
    "- Maximum Hak Pakai duration: 30 years, extendable to 20+20",
  ])("catches: %s", (line) => {
    expect(wrongTerm.test(line)).toBe(true);
  });

  it.each([
    'Duration: "30+20+30 years",',
    "HGB: 30 + 20 + 30 years = 80 years total",
    "The fee is 30+20+200 thousand rupiah.",
    "A lease of 30 years, with an option of 20.",
  ])("spares: %s", (line) => {
    expect(wrongTerm.test(line)).toBe(false);
  });

  it("no article gives another term", () => {
    const files = fs
      .readdirSync(articlesDir, { withFileTypes: true })
      .filter((entry) => entry.isDirectory())
      .flatMap((dir) =>
        fs
          .readdirSync(path.join(articlesDir, dir.name))
          .filter((name) => name.endsWith(".mdx"))
          .map((name) => `${dir.name}/${name}`),
      );
    const offenders = files.flatMap((rel) =>
      fs
        .readFileSync(path.join(articlesDir, rel), "utf8")
        .split("\n")
        .flatMap((line, i) =>
          wrongTerm.test(line) ? [`${rel}:${i + 1}: ${line.trim()}`] : [],
        ),
    );
    expect(files.length).toBeGreaterThan(1000);
    expect(offenders).toEqual([]);
  });
});
