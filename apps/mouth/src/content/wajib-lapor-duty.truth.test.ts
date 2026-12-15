import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

// The duty to report to immigration is event-based (UU 6/2011 art. 71: changes of
// civil status, nationality, occupation, guarantor, address) and its sanction is the
// one of art. 116 (confinement up to 3 months or a fine up to Rp25,000,000). No source
// read fixes a periodic cadence (every 3 months, annual) or a fine of IDR 5,000,000 /
// IDR 100,000-500,000 per report. Owner decision 2026-12-15 (rows fv-Q28, fv-Q36).
const slugs = [
  "wajib-lapor-reporting-obligations-guide",
  "kitas-renewal-denied-common-reasons",
  "ina-digital-immigration-indonesia-2026",
  "indonesia-immigration-blacklist-guide",
  "second-home-visa-indonesia",
  "immigration-fines-penalties-complete",
];
const locales = ["", ".id", ".it", ".fr", ".ru"];
const root = path.join(
  process.env.WAJIB_LAPOR_ROOT ?? process.cwd(),
  "src/content/articles/immigration",
);
const files = slugs.flatMap((slug) =>
  locales.map((locale) => `${slug}${locale}.mdx`),
);

const SP = "[\\s,.\\u00a0\\u202f]?";
// A line is about the reporting duty when it names it, or when the whole file is the guide to it.
const DUTY = /wajib lapor|lapor diri/i;
const isDutyLine = (line: string, file: string) =>
  DUTY.test(line) || file.startsWith("wajib-lapor-reporting-obligations-guide");

const fiveMillion = new RegExp(`(?<![\\d.,])5${SP}000${SP}000|(?<!\\d)5 млн|(?<!\\d)5 juta`, "iu");
const rangeFine = new RegExp(
  [
    `100${SP}000\\s*[-–]\\s*[35]00${SP}000`,
    "100\\s?K\\s*[-–]\\s*[35]00\\s?K",
    "100\\s?rb\\s*[-–]\\s*[35]00\\s?rb",
    "100\\s*[-–]\\s*500 тыс",
  ].join("|"),
  "iu",
);
const cadence =
  /(?:every|each) (?:3|three) months|every 90 days|quarterly|annual(?:ly)?\b|setiap 3 bulan|triwulan|tahunan|setiap tahun|ogni 3 mesi|trimestral|annual[ei]|annuo|tous les 3 mois|trimestri|annuel|chaque ann[ée]e|каждые 3 месяца|ежекварт|ежегодн|3-month|3 bulanan|(?:rapports?|déclarations?) de 3 mois|3-месячн/iu;
const caseStudyFine =
  /(?:late reporting fine|denda pelaporan terlambat|multa per segnalazione tardiva|amende pour déclaration tardive|штраф за просрочку отчетности)[^\n]{0,40}500\s?(?:K|тыс)/iu;
const e33Report =
  /E33[^.\n|]{0,100}(?:report|lapor|déclar|segnal|отчет)[^.\n|]{0,60}\b90\s*(?:days|hari|jours|giorni|дн)/iu;

const guilty = (line: string, file = "wajib-lapor-reporting-obligations-guide.mdx") =>
  rangeFine.test(line) ||
  (isDutyLine(line, file) && (fiveMillion.test(line) || cadence.test(line))) ||
  caseStudyFine.test(line) ||
  e33Report.test(line);

describe("immigration reporting duty: event-based, sanction is art. 116", () => {
  it.each([
    "Fine: IDR 100,000-500,000 per missed report",
    "Late fines (typically IDR 100K-500K per report)",
    "Payez les amendes de retard (généralement IDR 100K-500K par rapport)",
    "Denda: IDR 100.000-500.000 untuk setiap laporan yang terlewat",
    "Fine of IDR 100,000-300,000 per day, up to a maximum of IDR 5,000,000.",
    "| Failure to report address change (Wajib Lapor) | IDR 5,000,000 administrative fine |",
    "| Wajib Lapor (Annual Reporting) | 14 days | IDR 5,000,000 administrative fine |",
    "Wajib Lapor is mandatory reporting every 3 months.",
    "### 1. Quarterly Report (Every 3 Months)",
    "Every SHV holder must report to the local immigration office annually (Wajib Lapor).",
    "KITAS holders must report every 3 months (lapor diri)",
    "Pemegang KITAS wajib Wajib Lapor setiap 3 bulan",
    "Les titulaires de KITAS doivent faire un Wajib Lapor tous les 3 mois",
    "Владельцы KITAS должны сообщать каждые 3 месяца (lapor diri)",
    "3. Paid late reporting fine (IDR 500K)",
    "E33 holders must file a report every 90 days with the immigration office",
  ])("rejects the old claim: %s", (sample) => {
    expect(guilty(sample)).toBe(true);
  });

  it.each([
    "The sanction of art. 116 of Law 6/2011 (confinement of up to 3 months or a fine of up to IDR 25,000,000).",
    "The duty is event-based: report any change of civil status, nationality, occupation, guarantor or address (Law 6/2011, art. 71).",
    "Late or missing quarterly foreign worker reports (LKPM)",
    "Use a bookkeeper/tax consultant for quarterly LKPM filings",
    "Review the company's KBLI codes annually",
    "Conduct compliance audit 90 days before KITAS expiry",
    "| Sponsor failure to report foreign worker departure | IDR 25,000,000-50,000,000 |",
    "| Hotel/villa failure to report foreign guest | IDR 5,000,000-25,000,000 |",
    "E33 holders prove the deposit or the property within 90 days of the permit.",
    "You must file an annual SPT (tax return) by the statutory deadline",
  ])("spares the legitimate sentence: %s", (sample) => {
    expect(guilty(sample, "second-home-visa-indonesia.mdx")).toBe(false);
  });

  it.each(files)("%s carries no periodic cadence and no invented fine", (file) => {
    const raw = fs.readFileSync(path.join(root, file), "utf8");
    const bad = raw
      .split("\n")
      .map((line, i) => [i + 1, line] as const)
      .filter(([, line]) => guilty(line, file));
    expect(bad, `${file}: ${bad.map(([n]) => n).join(",")}`).toEqual([]);
    expect(matter(raw).content.length).toBeGreaterThan(1000);
  });

  it.each(locales)("the guide%s states the duty by event and the art. 116 sanction", (locale) => {
    const raw = fs.readFileSync(
      path.join(root, `wajib-lapor-reporting-obligations-guide${locale}.mdx`),
      "utf8",
    );
    expect(raw).toMatch(/(?:art\.|Pasal|ст\.) 71/u);
    expect(raw).toMatch(/(?:art\.|Pasal|ст\.) 116/u);
    expect(raw).toMatch(/25[,.\s\u00a0\u202f]000[,.\s\u00a0\u202f]000/u);
  });
});
