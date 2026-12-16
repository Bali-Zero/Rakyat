import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// The immigration guides described systems and scores of the immigration office that no
// official page names, and one page printed the score of our own news filter. They were
// removed in every language; this keeps the translations from bringing them back.
// ARTICLES_TEST_DIR points a run at a copy of the articles (the RED check).
// Limits: these phrases only. It cannot tell whether another sentence has a source.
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

const inventedSystem = /SIMKIM 2\.0|ASEAN-NIPO/u;
const internalScore =
  /^\W*(?:relevance|relevansi|rilevanza|pertinence|релевантность)\W{1,6}\d{1,3} ?\/ ?100\W*$/iu;
// «Risk score» is also a tax and a business term: only the immigration guides are read.
const riskScore =
  /risk scores?|skor risiko|punteggi?o? di rischio|scores? de risque|оценк\p{L}* риск\p{L}*/iu;

const unsourced = (line: string, dir = "immigration") =>
  inventedSystem.test(line) ||
  internalScore.test(line) ||
  (dir === "immigration" && riskScore.test(line));

describe("guides name no invented system and print no internal score", () => {
  it.each([
    "Indonesia rolled out **SIMKIM 2.0** in late 2024",
    "**Mechanism:** ASEAN-NIPO (ASEAN Network of Immigration and Police Offices)",
    "- Provides real-time risk scores to officers at immigration counters",
    "Petugas melihat skor risiko Anda.",
    "L'agente vede un punteggio di rischio.",
    "L'agent voit un score de risque.",
    "Офицер видит панель с оценкой риска.",
    "**Relevance:** 98/100",
    "**Rilevanza:** 98/100",
  ])("catches: %s", (line) => {
    expect(unsourced(line)).toBe(true);
  });
  it.each([
    "SIMKIM is the immigration information system.",
    "Officers can check your entry and exit history.",
    "The test is scored out of 100: the pass mark is 70/100.",
    "Overstaying carries a risk of a re-entry ban.",
  ])("spares: %s", (line) => {
    expect(unsourced(line)).toBe(false);
  });
  it("spares a risk score in a tax guide", () => {
    expect(unsourced("The KLU feeds the risk score.", "business")).toBe(false);
  });

  it("no article carries them", () => {
    expect(files.length).toBeGreaterThan(500);
    const offenders = files.flatMap((rel) =>
      fs
        .readFileSync(path.join(articlesDir, rel), "utf8")
        .split("\n")
        .flatMap((line, i) =>
          unsourced(line, rel.split("/")[0]) ? [`${rel}:${i + 1}`] : [],
        ),
    );
    expect(offenders).toEqual([]);
  });
});
