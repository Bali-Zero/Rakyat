import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// UKL-UPL cost (lane veritas-3, row fv-Q23). PP 22/2021 Pasal 103 only says the
// proponent funds the preparation of the document; no UKL-UPL fee or tariff
// figure appears in it. The owner decided: every UKL-UPL cost figure goes and
// the text says the cost is quoted per project; the government-fee cell of the
// licence-cost table is "—". AMDAL cost figures, phase durations and the costs
// of other permits are NOT part of this decision and must keep passing.
// ARTICLES_TEST_DIR (optional) points at a copy of the articles tree, so the
// same test can be run against the content of another revision.
const root =
  process.env.ARTICLES_TEST_DIR ??
  path.join(process.cwd(), "src/content/articles");
const slugs = [
  "business-licenses-overview",
  "environmental-permits",
  "kbli-2025-environmental-permits-amdal",
  "kbli-2025-green-economy-waste",
];
const locales = ["", ".id", ".it", ".fr", ".ru"];
const files = slugs.flatMap((s) => locales.map((l) => `${s}${l}.mdx`));

const pairs = [
  [10, 30],
  [20, 100],
  [5, 20],
  [15, 25],
  [20, 50],
];
const dash = "\\s?[-\u2013]\\s?";
const unit =
  "(?:M\\b|million|millions|juta|milioni|\u043c\u0438\u043b\u043b\u0438\u043e\u043d|\u043c\u043b\u043d)";
const figure = pairs
  .flatMap(([a, b]) => [
    `(?:IDR|Rp\\.?)\\s?${a}${dash}${b}\\s?${unit}`,
    `\\b${a}${dash}${b}\\s?(?:million|millions|juta|milioni|\u043c\u0438\u043b\u043b\u0438\u043e\u043d|\u043c\u043b\u043d)`,
    `\\b${a} et ${b} millions`,
  ])
  .join("|");
const costFigure = new RegExp(figure, "i");
// The only row that legitimately carries "IDR 5-20M": the sectoral licences
// row of the licence-cost table, which is not UKL-UPL.
const sectoral =
  /Sectoral|Settoriale|Sectoriel|Sektoral|\u0421\u0435\u043a\u0442\u043e\u0440\u0430\u043b\u044c\u043d\u043e\u0435/;
// Any other spelling: a line that names UKL-UPL and carries a sum of money,
// once the AMDAL cost (50-200 million) is taken out of it.
const amdalCost =
  /(?:IDR\s+|Rp\.?\s*)?50\s?[-–]\s?200\s?(?:M\b|\p{L}*illion\p{L}*|juta|milioni|м\p{L}+)\+?/giu;
const money =
  /(?:IDR|Rp\.?|USD|US\$)\s?\d|\d\s?(?:millions?|juta|jt|mln|milioni|миллион\p{L}*|млн)(?!\p{L})|\d\s?M?\s?IDR/iu;
const isGuilty = (line: string) =>
  line.includes("UKL-UPL")
    ? costFigure.test(line) || money.test(line.replace(amdalCost, ""))
    : costFigure.test(line) && !sectoral.test(line);

const quote: Record<string, RegExp> = {
  "": /by quote,? according to the project/i,
  ".id": /sesuai penawaran, menurut proyek/i,
  ".it": /a preventivo secondo il progetto/i,
  ".fr": /sur devis selon le projet/i,
  ".ru":
    /\u043f\u043e \u0441\u043c\u0435\u0442\u0435 \u0432 \u0437\u0430\u0432\u0438\u0441\u0438\u043c\u043e\u0441\u0442\u0438 \u043e\u0442 \u043f\u0440\u043e\u0435\u043a\u0442\u0430/i,
};

const read = (f: string) =>
  fs.readFileSync(path.join(root, "business", f), "utf8");

describe("UKL-UPL cost detector", () => {
  it.each([
    "**Cost:** IDR 10-30M (UKL-UPL), IDR 50-200M+ (AMDAL)",
    "**Cost:** IDR 10-30 million (consultant fees + technical review)",
    "**Biaya:** IDR 10-30 juta (biaya konsultan + penelaahan teknis)",
    "**Costo:** IDR 10-30 milioni (tariffe del consulente)",
    "**Co\u00fbt :** IDR 10-30 millions (honoraires du consultant)",
    "**\u0421\u0442\u043e\u0438\u043c\u043e\u0441\u0442\u044c:** IDR 10-30 \u043c\u0438\u043b\u043b\u0438\u043e\u043d\u043e\u0432 (\u0433\u043e\u043d\u043e\u0440\u0430\u0440\u044b)",
    '        Cost: "IDR 20-100M",',
    "It takes 1-3 months, costs IDR 20-100 million, and is approved",
    "Proses ini memerlukan 1-3 bulan, berbiaya IDR 20-100 juta, dan disetujui",
    "Richiede 1-3 mesi, costa IDR 20-100 milioni ed \u00e8 approvato",
    "Il prend 1 \u00e0 3 mois, co\u00fbte entre 20 et 100 millions IDR et est approuv\u00e9",
    "\u0421\u0442\u043e\u0438\u0442 IDR 20\u2013100 \u043c\u0438\u043b\u043b\u0438\u043e\u043d\u043e\u0432 \u0438 \u0443\u0442\u0432\u0435\u0440\u0436\u0434\u0430\u0435\u0442\u0441\u044f",
    "| Environmental (UKL-UPL) | IDR 5-20M      | IDR 20-50M |",
    "Budget IDR 15-25M and 6-8 weeks",
    "Anggarkan IDR 15-25M dan 6-8 minggu",
    "Prevedi IDR 15-25M e 6-8 settimane",
    "Pr\u00e9voyez IDR 15-25M et 6-8 semaines",
    "**UKL-UPL consultant:** IDR 10-30M depending on complexity",
    "UKL-UPL: IDR 10M-30M",
    "UKL-UPL costs 10 to 30 million",
    "UKL-UPL: da IDR 10 a 30 milioni",
    "UKL-UPL: IDR 10-30 jt",
    "UKL-UPL: Rp 10.000.000-30.000.000",
    "UKL-UPL costs about IDR 25 million, AMDAL IDR 50-200M",
    "UKL-UPL: USD 600-1,800",
    "| Sectoral UKL-UPL | Varies | IDR 20-50M |",
  ])("flags: %s", (line) => expect(isGuilty(line)).toBe(true));

  it.each([
    "| Sectoral (varies)       | Varies         | IDR 5-20M  |",
    "| Settoriale (variabile)   | Variabile          | IDR 5-20M      |",
    "| Environmental (UKL-UPL) | \u2014 | By quote, according to the project |",
    "**Cost:** IDR 50-200M+ depending on project complexity",
    "AMDAL typically costs IDR 50-200 million+ depending on complexity",
    "Medium businesses need UKL-UPL (1-2 months, cost by quote, according to the project).",
    "Budget 6-8 weeks for the UKL-UPL review",
    "AMDAL (IDR 50-200M, 3-6 months), UKL-UPL (cost by quote, according to the project; 1-2 months)",
    '        Cost: "IDR 1-5M",',
    '        Cost: "IDR 100M-500M+",',
    "| 17xxx | Paper manufacturing | > 100 tons/month | 20-100 tons/month | < 20 tons/month |",
    "Timeline: 3-6 months, cost: Rp 20,000,000+",
  ])("spares: %s", (line) => expect(isGuilty(line)).toBe(false));
});

describe("UKL-UPL cost is quoted per project in every language", () => {
  it.each(files)("%s carries no UKL-UPL cost figure", (f) => {
    const guilty = read(f)
      .split("\n")
      .map((line, i) => ({ n: i + 1, line }))
      .filter(({ line }) => isGuilty(line))
      .map(({ n, line }) => `${f}:${n}: ${line.trim().slice(0, 120)}`);
    expect(guilty).toEqual([]);
  });

  it.each(slugs.flatMap((s) => locales.map((l) => [s, l] as const)))(
    "%s%s says the cost is quoted per project",
    (s, l) => {
      expect(read(`${s}${l}.mdx`)).toMatch(quote[l]);
    },
  );

  it.each(locales)(
    "the licence-cost table has no government fee for UKL-UPL%s",
    (l) => {
      const row = read(`business-licenses-overview${l}.mdx`)
        .split("\n")
        .find((x) => x.startsWith("|") && x.includes("(UKL-UPL)"));
      expect(row).toBeDefined();
      const cells = row!
        .split("|")
        .slice(1, -1)
        .map((c) => c.trim());
      expect(cells).toHaveLength(3);
      expect(cells[1]).toBe("\u2014");
      expect(cells[2]).toMatch(quote[l]);
    },
  );
});

describe("what this decision leaves alone", () => {
  it.each(locales)("the sectoral row keeps its IDR 5-20M%s", (l) => {
    const row = read(`business-licenses-overview${l}.mdx`)
      .split("\n")
      .find((x) => x.startsWith("|") && sectoral.test(x));
    expect(row).toMatch(/IDR 5-20M/);
  });

  it.each(locales)("the AMDAL cost IDR 50-200M stays%s", (l) => {
    expect(read(`kbli-2025-environmental-permits-amdal${l}.mdx`)).toMatch(
      /IDR 50-200(?:M\+?| juta(?: atau lebih)?) \(AMDAL\)/,
    );
    expect(read(`environmental-permits${l}.mdx`)).toMatch(/IDR\s+50-200M/);
  });

  it.each(locales)("the UKL-UPL durations stay%s", (l) => {
    const t = read(`kbli-2025-environmental-permits-amdal${l}.mdx`);
    expect(t).toMatch(
      /UKL-UPL[^\n]{0,160}1-2 (months|mois|mesi|bulan|\u043c\u0435\u0441\u044f\u0446\u0430)/,
    );
    expect(read(`kbli-2025-green-economy-waste${l}.mdx`)).toMatch(
      /1[-\u2013]3|1 \u00e0 3/,
    );
  });

  // The SPPL comes out of OSS with the NIB: the two guides give the same cost.
  it("the two guides agree that the SPPL is free", () => {
    expect(read("environmental-permits.mdx")).toContain('Cost: "Free"');
    expect(read("environmental-permits.mdx")).not.toContain("IDR 1-5M");
    expect(read("kbli-2025-environmental-permits-amdal.mdx")).toMatch(
      /\| \*\*SPPL\*\*\s+\| Free /,
    );
  });
});
