import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Sources read for this rule:
// - Law 7/2021 (HPP), General Tax Provisions (KUP) art. 13(2), (3), (3a)-(3c): an
//   assessment carries interest, and an increase of 75% only on VAT and on income
//   tax withheld but not remitted. The old increases of 50% and 100% are gone.
// - KUP art. 13A (increase of 200%) was deleted (Law 6/2023 art. 113). The only
//   200% left is Law 11/2016 art. 18(3), for a participant in the 2016 amnesty.
// - KUP art. 15(2): 100% on an additional assessment after new data (SKPKBT).
// - KUP arts. 25(9) and 27(5d): 30% after an objection, 60% after an appeal.
// - KUP arts. 13(1) and 40: an assessment within 5 years, also without a return;
//   no prosecution after 10 years.
// Land and building tax is a regional tax with its own rule and is not read here.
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

const sanction =
  /penalt|surcharge|kenaikan|sanksi|denda|sanzion|maggiorazion|supplement|pénalité|majoration|amende|штраф|санкц|надбавк/iu;
const unpaid =
  /underpa|unpaid|underreport|not withh|unwithheld|undeclared|undisclosed|audit|tax owed|kurang (?:di)?bayar|kekurangan pajak|tidak (?:di)?potong|belum dilaporkan|tidak dilaporkan|pemeriksaan|pajak terutang|non versat|non dichiarat|insufficient|non trattenut|accertament|verifica|controllo fiscale|impay|non déclar|contrôle|неуплач|недоплач|незадеклар|проверк/iu;
const oldIncrease =
  /(?<![\d.,])(?:50|100|50\s?[-–]\s?200|100\s?[-–]\s?200|200)\s?(?:%|percent|persen|per ?cento|pour cent|процент\p{L}*)/iu;
// What may stand beside such a figure: a waiver of penalties, the additional assessment, the disclosure
// during a criminal inquiry, and the amnesty of 2016.
const allowed =
  /waiv|relief|reduction|condono|riduzion|esonero|pengurangan|penghapusan|SKPKBT|8\(3a\)|18\(3\)|Pasal 18 ayat \(3\)|2016|ekspor|export|PBB/iu;
const oldPenalty = (line: string) =>
  oldIncrease.test(line) &&
  sanction.test(line) &&
  unpaid.test(line) &&
  !allowed.test(line);

// The same increase told as a share of the tax, without the word penalty.
const shareOfTax =
  /(?<![\d.,])(?:50|100|200)\s?% (?:(?:of|dari|del|dell'|della|di|de l'|от)\s?)?[^.|;]{0,25}(?:underpaid|unpaid|unwithheld|not withheld|withholding not|kurang (?:di)?bayar|tidak (?:di)?potong|non versat|non trattenut|impay|неуплач|неудерж)/iu;

const noLimit =
  /(?:5-year (?:period|limitation) does not (?:start|begin)|no statute of limitations|(?:periode|jangka waktu|masa) 5 tahun (?:ini )?tidak (?:di)?mulai|tidak ada (?:batas waktu|daluwarsa)|(?:periodo|termine) di 5 anni non (?:inizia|decorre)|nessun termine di prescrizione|non (?:esiste|c'è) (?:un termine di )?prescrizione)/iu;

// Art. 13(3) adds 75% in the cases it lists, so «no flat increase» holds only
// for an assessment under art. 13(2), and the 75% only under art. 13(3).
const withoutItsArticle = (line: string) =>
  (/no flat increase|(?:tanpa|tidak ada) kenaikan tetap|(?:nessuna|alcuna|senza|non c.è) maggiorazione fissa|aucune majoration fixe|без фиксированной надбавки/iu.test(
    line,
  ) &&
    !/13\(2\)/.test(line)) ||
  (/(?:increase|kenaikan|maggiorazione|majoration|надбавк\p{L}*)[^.|]{0,20}75\s?%/iu.test(
    line,
  ) &&
    !/13\(3\)/.test(line));

describe("tax penalties follow the law of 2021", () => {
  it.each([
    "| Underpayment found during audit | Underpaid tax + interest set by KMK; no flat increase |",
    "Tidak ada kenaikan tetap yang ditambahkan pada penetapan hasil pemeriksaan.",
    "Dopo una verifica non si aggiunge alcuna maggiorazione fissa.",
    "| Mancata ritenuta | Imposta + interessi; maggiorazione del 75% se trattenuta ma non riversata |",
  ])("catches a rule told without its cases: %s", (line) => {
    expect(withoutItsArticle(line)).toBe(true);
  });
  it.each([
    "No flat increase is added in this example, an assessment under Pasal 13(2).",
    "In an assessment under Pasal 13(3), an increase of 75% if withheld but not remitted.",
    "La société mère détient 75 % des parts.",
  ])("spares: %s", (line) => {
    expect(withoutItsArticle(line)).toBe(false);
  });

  it.each([
    "| PPh underpayment found during standard audit | 50% of underpaid PPh (penalty) |",
    "| DJP audit discovery | Tax owed + 50-200% penalty |",
    "Undeclared crypto found in an audit can bring penalties of up to 200% of the unpaid tax.",
    "Aset yang tidak dilaporkan dapat dikenai sanksi hingga 200% dari pajak.",
    "Sanzioni fino al 200% dell'imposta non versata.",
    "| Not withheld (audit) | Tax + 100% penalty |",
    "Les pénalités vont jusqu'à 200 % de l'impôt impayé.",
    "Штрафы до 200% от неуплаченного налога.",
  ])("catches an old increase: %s", (line) => {
    expect(oldPenalty(line)).toBe(true);
  });
  it.each([
    "| New data after an assessment (SKPKBT, Pasal 15) | Increase of 100% of the additional underpayment |",
    "The 200% increase applies to a participant in the 2016 amnesty whose undeclared assets are found.",
    "PPN unpaid in the same cases: increase of 75% (penalty).",
    "If the objection is rejected, a fine of 30% of the unpaid tax is charged.",
    "Untuk SKP hasil pemeriksaan, pengurangan sanksi 100% paling lambat 31 Desember 2026, sesudahnya 50%.",
    "Norma perhitungan 50% dari omzet, tanpa pemeriksaan.",
    "Il 100% delle quote è intestato alla società.",
    "L’associé détient 100 % des parts de la société.",
    "Иностранцу может принадлежать 100% долей компании.",
  ])("spares: %s", (line) => {
    expect(oldPenalty(line)).toBe(false);
  });

  it.each([
    "If no SPT was filed, the 5-year limitation does not begin.",
    "| Criminal tax prosecution | No statute of limitations |",
    "Jika SPT tidak pernah disampaikan, periode 5 tahun tidak dimulai.",
    "Per i reati fiscali non esiste un termine di prescrizione.",
  ])("catches an assessment without a term: %s", (line) => {
    expect(noLimit.test(line)).toBe(true);
  });
  it("spares the 5 years that run without a return", () => {
    expect(
      noLimit.test("| SPT never filed | Same 5 years; except a tax crime |"),
    ).toBe(false);
  });

  it.each([
    "| Underpayment (from audit) | 50% or 100% of underpaid tax |",
    "- 100% of tax not withheld",
    "- 100% dari pajak yang tidak dipotong",
    "- 100% dell'imposta non trattenuta",
  ])("catches a share of the tax: %s", (line) => {
    expect(shareOfTax.test(line)).toBe(true);
  });
  it.each([
    "- The tax not withheld, plus interest at the monthly rate",
    "- Increase of 75% on tax withheld but not remitted",
    "The company holds 100% of the shares.",
  ])("spares: %s", (line) => {
    expect(shareOfTax.test(line)).toBe(false);
  });

  it("no article keeps one of them", () => {
    const offenders = files.flatMap((rel) =>
      fs
        .readFileSync(path.join(articlesDir, rel), "utf8")
        .replace(/[\u00a0\u202f]/g, " ")
        .split("\n")
        .flatMap((line, i) =>
          oldPenalty(line) ||
          withoutItsArticle(line) ||
          (/^tax\//.test(rel) &&
            shareOfTax.test(line) &&
            !allowed.test(line)) ||
          (/\/[^/]*tax/.test(rel) && noLimit.test(line))
            ? [`${rel}:${i + 1}: ${line.slice(0, 160)}`]
            : [],
        ),
    );
    expect(files.length).toBeGreaterThan(1000);
    expect(offenders).toEqual([]);
  });
});
