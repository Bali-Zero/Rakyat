import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: the verified rule lkpm_quarterly of
// apps/backend-rag/backend/data/obligations_catalog.yaml, from Permen
// Investasi/BKPM 5/2025 art. 286(5): the quarterly LKPM is due on the 15th of
// April, July, October and January. No rule ever set the 5th.
const slug = "pt-pma-compliance-in-indonesia-what-foreign-investors-must-track";
const root = path.join(
  process.cwd(),
  "src/content/articles/business_regulations",
);
const locales = ["", ".id", ".it", ".fr", ".ru"];
const months =
  "April|July|October|January|Juli|Oktober|Januari|aprile|luglio|ottobre|gennaio|avril|juillet|octobre|janvier|апреля|июля|октября|января";
const day = (n: number, flags: string) =>
  new RegExp(
    `(?<![\\d.])${n}\\s+(?:${months})(?![\\p{L}])|(?:April|July|October|January)\\s+${n}\\b`,
    flags,
  );
const wrongDay = day(5, "iu");
const rightDay = day(15, "giu");

describe("LKPM quarterly deadline is the 15th", () => {
  it.each(["April 5", "5 Juli", "5 gennaio", "5 octobre", "5 апреля"])(
    "rejects the 5th: %s",
    (sample) => expect(wrongDay.test(sample)).toBe(true),
  );
  it.each(["April 15", "15 Juli", "15 gennaio", "15 octobre", "2025 April"])(
    "spares: %s",
    (sample) => expect(wrongDay.test(sample)).toBe(false),
  );
  it.each(locales)("%s names the 15th and never the 5th", (locale) => {
    const raw = fs.readFileSync(
      path.join(root, `${slug}${locale}.mdx`),
      "utf8",
    );
    expect(raw).not.toMatch(wrongDay);
    expect(raw.match(rightDay)?.length ?? 0).toBeGreaterThanOrEqual(4);
  });
});

// Second sweep (same source): the filing-schedule tables and the "within 10
// days" row of three more articles said the 10th, the deadline Perka BKPM 5/2021
// set and Permen 5/2025 art. 286(5) replaced. Scoped to the LKPM entity: the
// quarter-end months with a 10, or a "within 10 days" phrase, never "IDR 10
// billion" or an unrelated 10 January.
const tenthPhrase = new RegExp(
  "(?:within|dalam|entro|dans les|\u0432 \u0442\u0435\u0447\u0435\u043d\u0438\u0435)\\s+10\\s+(?:days|hari|giorni|jours|\u0434\u043d\u0435\u0439)",
  "iu",
);
// The one exception: OSS set the window for Q4 2026 and Semester II 2026 at
// 1-10 January 2027 (notice of 14 December 2026, under art. 286(7) as amended
// by Permen 7/2026). Only that full date is spared, year included.
const ossNotice =
  "https://oss.go.id/id/pengumuman/penyampaian-lkpm-triwulan-iv-dan-semester-ii-tahun-2026";
const announcedQ4 =
  /(?<![\d.])10\s+(?:January|Januari|gennaio|janvier|\u044f\u043d\u0432\u0430\u0440\u044f)\s+2027(?!\d)/giu;
const withoutAnnouncedQ4 = (s: string) => s.replace(announcedQ4, "");
const wrongLkpm10 = (s: string) =>
  day(10, "iu").test(withoutAnnouncedQ4(s)) || tenthPhrase.test(s);
const sweepArticles: [string, string, string[]][] = [
  ["business", "kbli-2025-capital-investment-requirements", locales],
  ["tax", "quarterly-tax-reporting-indonesia", ["", ".id", ".it"]],
  ["tax", "tax-compliance-checklist-pt-pma", ["", ".id", ".it"]],
];
const articlesRoot = path.join(process.cwd(), "src/content/articles");

describe("LKPM schedule tables and rows follow the verified 15th", () => {
  it.each([
    "April 10",
    "10 Juli",
    "10 ottobre",
    "10 janvier",
    "10 \u0430\u043f\u0440\u0435\u043b\u044f",
    "Within 10 days after quarter-end",
    "Dalam 10 hari setelah akhir triwulan",
    "Entro 10 giorni dalla fine del trimestre",
    "10 January 2028",
    "10 gennaio",
    "1\u201310 January 2027, then 10 April",
  ])("rejects the 10th: %s", (sample) =>
    expect(wrongLkpm10(sample)).toBe(true),
  );
  it.each([
    "April 15",
    "15 Juli",
    "IDR 10 billion total investment",
    "10 tahun",
    "IDR 10 billion, reported each January",
    "Entro il 15 del mese successivo",
    "By the 15th of the month after quarter-end",
    "1\u201310 January 2027",
    "1\u201310 Januari 2027",
    "dall'1 al 10 gennaio 2027",
    "du 1er au 10 janvier 2027",
    "\u0441 1 \u043f\u043e 10 \u044f\u043d\u0432\u0430\u0440\u044f 2027 \u0433\u043e\u0434\u0430",
  ])("spares: %s", (sample) => expect(wrongLkpm10(sample)).toBe(false));

  const cases = sweepArticles.flatMap(([dir, slug, locs]) =>
    locs.map((l) => [dir, slug, l] as const),
  );
  it.each(cases)(
    "%s/%s%s: LKPM names the 15th, never the 10th",
    (dir, slug, l) => {
      const raw = fs.readFileSync(
        path.join(articlesRoot, dir, `${slug}${l}.mdx`),
        "utf8",
      );
      expect(wrongLkpm10(raw)).toBe(false);
      expect(raw.match(rightDay)?.length ?? 0).toBeGreaterThanOrEqual(4);
    },
  );
});

// Every guide that gives the January deadline also names the Q4 2026 window
// and links the notice, or a reader filing now would stop at the 15th.
const q4Guides: [string, string, string[]][] = [
  ["business", "is-nib-enough-bali-pma-risk-based-licensing-check", locales],
  ["business", "kbli-2025-capital-investment-requirements", locales],
  ["business", "pt-pma-first-year-compliance", locales],
  ["business", "pt-pma-q4-lkpm-year-end-preparation-2026", ["", ".id", ".it"]],
  [
    "business",
    "q3-2026-lkpm-deadline-bali-pt-pma-follow-up",
    ["", ".id", ".it"],
  ],
  [
    "business_regulations",
    "bkpm-regulation-52025-what-foreign-investors-must-know-now",
    locales,
  ],
  [
    "business_regulations",
    "indonesia-extends-lkpm-quarterly-deadline-to-day-15-under-new-bkpm-rules",
    locales,
  ],
  [
    "business_regulations",
    "lkpm-q3-2026-foreign-investors-have-until-october-15-to-file",
    ["", ".id", ".it"],
  ],
  ["business_regulations", slug, locales],
  [
    "business_regulations",
    "setting-up-a-pt-pma-in-2026-costs-capital-and-ongoing",
    locales,
  ],
  ["tax", "quarterly-tax-reporting-indonesia", ["", ".id", ".it"]],
  ["tax", "tax-compliance-checklist-pt-pma", ["", ".id", ".it"]],
];

describe("Q4 2026 is filed from 1 to 10 January 2027", () => {
  const cases = q4Guides.flatMap(([dir, name, locs]) =>
    locs.map((l) => [dir, name, l] as const),
  );
  it.each(cases)(
    "%s/%s%s names the window and the OSS notice",
    (dir, name, l) => {
      const raw = fs.readFileSync(
        path.join(articlesRoot, dir, `${name}${l}.mdx`),
        "utf8",
      );
      expect(raw.match(announcedQ4)?.length ?? 0).toBeGreaterThanOrEqual(1);
      expect(raw).toContain(ossNotice);
    },
  );

  // One mention per file is not enough: a schedule row that lists the four
  // quarters on one line must carry the exception itself. Months may be
  // abbreviated there ("Jan 15", "15 gen").
  const januaryRow =
    /(?:Q4|K4|T4)\s?:\s*(?:15\s+(?:jan|gen|\u044f\u043d\u0432)|jan[a-z]*\.?\s+15)/iu;
  it.each(["Q4: Jan 15", "Q4: 15 gen", "T4 : 15 janvier", "Q4: 15 Januari"])(
    "sees a January schedule row: %s",
    (sample) => expect(januaryRow.test(sample)).toBe(true),
  );
  it.each(cases)(
    "%s/%s%s: no four-quarter row stops at the 15th",
    (dir, name, l) => {
      const raw = fs.readFileSync(
        path.join(articlesRoot, dir, `${name}${l}.mdx`),
        "utf8",
      );
      const bare = raw
        .split("\n")
        .filter((line) => januaryRow.test(line))
        .filter((line) => line.search(announcedQ4) === -1);
      expect(bare).toEqual([]);
    },
  );

  // Art. 286(1): medium and large file every three months, small every six.
  // Art. 26(1): a PT PMA is a large business. The first version of this article
  // sent medium businesses to the six-monthly report.
  const news =
    "lkpm-filing-window-opens-january-1-ten-days-to-comply-or-face-sanctions";
  const mediumQuarterly: Record<string, RegExp> = {
    "": /\*\*Medium and large businesses\*\* file every three months/,
    ".id": /\*\*Usaha menengah dan besar\*\* melapor setiap tiga bulan/,
    ".it": /\*\*Le medie e grandi imprese\*\* la presentano ogni tre mesi/,
    ".fr":
      /\*\*Les moyennes et grandes entreprises\*\* d\u00e9posent tous les trois mois/,
    ".ru":
      /\*\*\u0421\u0440\u0435\u0434\u043d\u0438\u0435 \u0438 \u043a\u0440\u0443\u043f\u043d\u044b\u0435 \u043f\u0440\u0435\u0434\u043f\u0440\u0438\u044f\u0442\u0438\u044f\*\* \u043e\u0442\u0447\u0438\u0442\u044b\u0432\u0430\u044e\u0442\u0441\u044f \u043a\u0430\u0436\u0434\u044b\u0435 \u0442\u0440\u0438 \u043c\u0435\u0441\u044f\u0446\u0430/,
  };
  it.each(locales)(
    "the January article%s puts medium businesses on the quarterly report",
    (l) => {
      const raw = fs.readFileSync(path.join(root, `${news}${l}.mdx`), "utf8");
      expect(raw).toMatch(mediumQuarterly[l]);
      expect(raw).toContain(ossNotice);
      expect(raw).not.toMatch(
        /Medium-scale|file semi-annually|no grace period|or Face Sanctions/i,
      );
    },
  );

  // Art. 285(1) and 286(5): the duty starts with the NIB and follows the
  // quarters. No rule sets a first report "within 30 days of the NIB".
  it.each(locales)(
    "the first-year guide%s ties the first LKPM to the quarter of the NIB",
    (l) => {
      const raw = fs.readFileSync(
        path.join(
          articlesRoot,
          "business",
          `pt-pma-first-year-compliance${l}.mdx`,
        ),
        "utf8",
      );
      expect(raw).not.toMatch(
        /30 (?:days|hari|giorni|jours|\u0434\u043d\u0435\u0439)[^|."]{0,30}NIB/i,
      );
    },
  );

  // The hourly translator rewrites a twin whose stamp is not the hash of the
  // English body, final newline included.
  it.each(locales.filter(Boolean))(
    "the January article%s carries the stamp of the English body",
    (l) => {
      const read = (suffix: string) =>
        fs.readFileSync(path.join(root, `${news}${suffix}.mdx`), "utf8");
      const english = read("").replace(/^---\s*\n([\s\S]*?)\n---\s*\n/, "");
      const digest = createHash("sha256").update(english, "utf8").digest("hex");
      expect(read(l)).toContain(`source_sha256: "${digest}"`);
    },
  );
});
