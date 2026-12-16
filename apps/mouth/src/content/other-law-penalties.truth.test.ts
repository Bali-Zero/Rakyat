import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Law 1/2026 (in force since 2 January 2026) removed the special minimums and
// the short detention, and tied the fines to the categories of KUHP art. 79.
// Law 27/2026 (in force since 28 October 2026) replaced the labour law 13/2003:
// art. 288, wage below the minimum, up to 4 years and/or category IV (IDR 200
// million), category IV to VI (IDR 2 billion) for a company.
// BPJS law art. 55: up to 8 years or category V (IDR 500 million). Halal law
// art. 56: up to 5 years or category IV. Traffic law art. 281: the fine only.
// ITE law art. 51(1): up to 12 years and/or category VII (IDR 5 billion).
// This guard looks for the old figures on a line that names the subject.
const articlesDir =
  process.env.ARTICLES_TEST_DIR ?? path.join(__dirname, "articles");
const CUTOFF = "2026-12-16";
const files = fs
  .readdirSync(articlesDir, { withFileTypes: true })
  .filter((dir) => dir.isDirectory())
  .flatMap((dir) =>
    fs
      .readdirSync(path.join(articlesDir, dir.name))
      .filter((name) => name.endsWith(".mdx"))
      .map((name) => `${dir.name}/${name}`),
  );

const penal =
  /prison|jail|imprison|criminal|penjara|pidana|kurungan|carcere|prigione|reclusione|penal|emprisonnement|pénal|лишени|тюрьм|тюремн|уголовн/iu;
const million = "(?:M\\b|million|juta|milioni|millions|млн|миллион)";
const money = "(?:IDR|Rp\\.?)";
const amount = `[.,\\s]?(?:000[.,\\s]000|${million})`;
const billion = "(?:billion|miliar|miliard|milliard|млрд|миллиард)";
const OLD: [name: string, subject: RegExp, figure: RegExp][] = [
  // Naming the old law next to the new one («27/2026 replaced 13/2003») is fine.
  [
    "repealed labour law",
    /./u,
    /^(?!.*27\/2026).*(?:13\/2003|13 (?:Tahun|of) 2003)/iu,
  ],
  [
    "labour law art. 185",
    /./u,
    new RegExp(
      `(?<![\\d-])1\\s?[-–]\\s?4 (?:years|tahun|anni|ans|года|лет)|${money}\\s?400${amount}|(?<!\\d)400${amount}\\s?(?:d['’]|di )?(?:IDR|rupiah|рупи)`,
      "iu",
    ),
  ],
  [
    "immigration law art. 122",
    /(?<!\d)122(?!\d)|immigra|imigrasi|KITAS|иммигра|deport|expuls|депорт/iu,
    new RegExp(`(?<!\\d)500${amount}`, "iu"),
  ],
  [
    "BPJS law art. 55",
    /BPJS|24\/2011/iu,
    new RegExp(`(?<!\\d)1 ${billion}`, "iu"),
  ],
  [
    "halal law art. 56",
    /halal|33\/2014|халял/iu,
    // The new maximum for a company is also 2 billion, next to the 200 million
    // of a person: only the old figure alone is guilty.
    new RegExp(`^(?!.*200${amount}).*(?<!\\d)2 ${billion}`, "iu"),
  ],
  [
    "traffic law art. 281",
    /licen[cs]e|SIM\b|patente|22\/2009/iu,
    /\b4 (?:months|bulan|mesi|mois|месяц\p{L}*)/iu,
  ],
  [
    "ITE law art. 51",
    /\bITE\b|11 Tahun 2008|11\/2008/iu,
    new RegExp(`(?<!\\d)12 ${billion}`, "iu"),
  ],
];
const oldPenalty = (line: string) =>
  line
    .split(/(?<=[.!?;])(?<!\b(?:No|art|arts|ст)\.)\s+/iu)
    .flatMap((s) =>
      OLD.filter(
        ([, subject, figure]) =>
          penal.test(s) && subject.test(s) && figure.test(s),
      ).map(([name]) => name),
    );
const published = (raw: string) =>
  raw.match(/^publishedAt: ["']?(\d{4}-\d{2}-\d{2})/m)?.[1] ?? "";

describe("penalties of other laws after Law 1/2026", () => {
  it.each([
    "Paying below minimum wage is a criminal offense: imprisonment of 1-4 years and/or fines of IDR 100 million to IDR 400 million.",
    "- **Criminal penalties** - Fines up to IDR 400,000,000 for employing foreign workers without proper permits",
    "Under UU 24/2011, criminal penalties of up to 8 years imprisonment or IDR 1 billion fine can apply.",
    "- Criminal penalties (up to 5 years prison, IDR 2 billion fine) for false halal claims",
    "Driving without a valid license carries fines up to Rp 1,000,000 and up to 4 months imprisonment.",
    "UU ITE: hingga dua belas tahun penjara dan denda hingga 12 miliar rupiah",
    "- Criminal penalties up to IDR 400,000,000",
    "5. **Criminal charges** - Up to 5 years imprisonment and/or IDR 500,000,000 fine under Immigration Law Article 122",
    "- Denda pidana hingga Rp400.000.000.",
    "- Sanctions pénales pouvant aller jusqu'à 400 000 000 IDR",
    "Sanksi pidana: denda sampai Rp 400 juta bagi yang mempekerjakan orang asing tanpa izin",
    "Pagare meno del salario minimo è un reato penale: 1-4 anni di carcere",
    "Paying below minimum wage is a criminal offence under UU 13/2003 (art. 185)",
    "UU ITE No. 11 Tahun 2008: penjara dan denda hingga 12 miliar rupiah",
    "Law 13/2003 art. 185 punishes the employer with prison",
    "| Working without any permit | Deportation | Up to 5 years prison + IDR 500M fine | Case by case |",
  ])("catches an old penalty: %s", (line) => {
    expect(oldPenalty(line)).not.toEqual([]);
  });
  it.each([
    "Paying below minimum wage: up to 4 years in prison and/or a fine of up to IDR 200 million (UU 27/2026 art. 288).",
    "Up to 8 years in prison or a fine of up to IDR 500 million (UU 24/2011 art. 55, as changed by UU 1/2026)",
    "In this example, the accounting profit is IDR 400 million.",
    "La cybercriminalité a causé 400 millions d'attaques : un crime pénal",
    "BPJS contributions on a payroll of IDR 1 billion a month; failure to remit them is a criminal offence.",
    "A fine of up to Rp 1,000,000 (since UU 1/2026 there is no prison term)",
    "Law 27/2026 has replaced Law 13/2003: the prison term for unpaid wages is up to 4 years",
    "A halal production line with an investment of IDR 2 billion",
    "Criminal penalties (up to 5 years in prison or a fine of up to IDR 200 million, up to IDR 2 billion for a company) for a halal business",
  ])("spares: %s", (line) => {
    expect(oldPenalty(line)).toEqual([]);
  });

  it("no article gives the old figures", () => {
    expect(files.length).toBeGreaterThan(1000);
    const offenders = files.flatMap((rel) => {
      const raw = fs
        .readFileSync(path.join(articlesDir, rel), "utf8")
        .replace(/[  ]/g, " ");
      if (published(raw) > CUTOFF) return [];
      return raw
        .split("\n")
        .flatMap((line, i) =>
          oldPenalty(line).map(
            (name) => `${rel}:${i + 1}: ${name}: ${line.slice(0, 140)}`,
          ),
        );
    });
    expect(offenders).toEqual([]);
  });
});
