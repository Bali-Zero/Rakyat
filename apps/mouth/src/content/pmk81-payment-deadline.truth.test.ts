import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: PMK 81/2024 art. 94(2) (income-tax payments are
// due on the 15th), art. 171(1) (SPT Masa is due on the 20th), and
// arts. 174-178 (annual-return filing may be extended by notice for up to
// two months, while payment is not extended). PMK 243/2014 was repealed.
const articlesDir =
  process.env.PMK81_ARTICLES_DIR ??
  path.join(process.cwd(), "src/content/articles");

const day10 =
  /\b10th\b|tanggal 10\b|tgl 10\b|entro il 10\b|giorno 10\b|\b10°|10 del mese|le 10 du mois|avant le 10\b|\b10\/(?:20)\b|10-(?:е|го)(?![\p{L}\p{N}])|10 (?:febbraio|Februari)|February 10|\|\s*10\s*\|/iu;
const incomeTaxPayment =
  /PPh|withhold|ritenut|remit|e-Billing|payment|\bpay\b|pembayaran|pagamento|menyetor|versare|verser|перечисл|уплат/iu;
// A heading, bold label or sentence that names a payment obligation without
// "PPh"/"payment" on the same line is still a payment claim.
const paymentLabel =
  /paling lambat|membayar|\bbayar\b|pagare|entro il|following month|next month|bulan berikutnya|mese successivo/iu;
const exempt = /BPJS|LKPM|ASEAN|owner|pemilik|proprietario/iu;
const day15 =
  /15th|tanggal 15|tgl 15|entro il 15|il 15 del|15 del mese|15°|15-(?:е|го)(?![\p{L}\p{N}])|avant le 15|15\/20|15 (?:febbraio|Februari)|February 15/iu;

const wrong10 = (line: string) =>
  day10.test(line) &&
  (incomeTaxPayment.test(line) || paymentLabel.test(line)) &&
  !exempt.test(line);
const right15 = (line: string) =>
  day15.test(line) && incomeTaxPayment.test(line) && !exempt.test(line);

const paymentTargets: [string, string[]][] = [
  ["tax/quarterly-tax-reporting-indonesia", ["", ".id", ".it"]],
  ["tax/tax-compliance-checklist-pt-pma", ["", ".id", ".it"]],
  ["tax/pph-23-withholding-tax-guide", ["", ".id", ".it"]],
  ["tax/pph-26-foreign-withholding-tax", ["", ".id", ".it"]],
  ["tax/withholding-tax-guide", ["", ".id", ".it"]],
  ["tax/rental-income-tax-indonesia", ["", ".id", ".it"]],
  ["business/pt-pma-first-year-compliance", ["", ".id", ".it", ".fr", ".ru"]],
  ["business/monthly-bookkeeping-indonesia", ["", ".id", ".it", ".fr", ".ru"]],
  ["business/hiring-indonesian-employees", ["", ".id", ".it", ".fr", ".ru"]],
];

const paymentFiles = paymentTargets.flatMap(([slug, locales]) =>
  locales.map((locale) => `${slug}${locale}.mdx`),
);

describe("PMK 81 monthly income-tax payment deadline", () => {
  it.each([
    "PPh 21 and PPh 23 payments are due by the 10th of the following month",
    "| **PPh 21** | Pajak pemotongan karyawan | Tanggal 10 bulan berikutnya |",
    "I pagamenti PPh 21 e PPh 23 scadono il 10 del mese successivo",
    "| Mensuel | Paiement et dépôt PPh 21 | DJP | 10/20 du mois suivant |",
    "| Ежемесячно | Уплата и подача PPh 21 | DJP | 10-е/20-е число следующего месяца |",
    "Pay IDR 1,360,000 by February 10",
    "**By 10th of Following Month:**",
    "**Paling Lambat Tanggal 10 Bulan Berikutnya:**",
    "**Deadline:** 10th of following month",
    "**Scadenza:** 10 del mese successivo",
    "Membayar IDR 10,250,000 tanggal 10 bulan berikutnya",
    "Pagare IDR 1,360,000 entro il 10 febbraio",
    "### Entro il 10 di ogni mese",
    "Versamento al giorno 10 del mese successivo",
  ])("rejects a day-10 payment claim: %s", (sample) => {
    expect(wrong10(sample)).toBe(true);
  });

  it.each([
    "- Deadline: 10th of each month (BPJS Kesehatan)",
    "| Monthly | BPJS contributions | BPJS | 10th of each month |",
    "Quarterly | LKPM report | BKPM/OSS | 10th of the month after the quarter",
    "PPh Final 10% (self-assessed) | 15th of next month",
    "PPh 21: Pay employee income tax by 15th, file by 20th",
    "File SPT Masa PPh 21 by the 20th",
    "Payment schedule to owner (typically by the 10th)",
    "Calculate overtime 2x for 10th+ hours",
    "File SPT Masa PPh 21 by the 20th of the following month",
    "**Deadline:** 15th of following month",
    "Scadenza: 15 del mese successivo",
    "Presentazione entro il 20 di ogni mese",
    "Pagare i contributi BPJS entro il 10 del mese successivo",
    "Tanggal 10 bulan berikutnya untuk LKPM",
  ])("spares an unrelated or correct claim: %s", (sample) => {
    expect(wrong10(sample)).toBe(false);
  });

  it.each(paymentFiles)("%s uses the 15th and has no day-10 payment claim", (file) => {
    const fullPath = path.join(articlesDir, file);
    expect(fs.existsSync(fullPath), `${file} must exist`).toBe(true);
    const lines = fs.readFileSync(fullPath, "utf8").split("\n");
    expect(lines.filter(wrong10)).toEqual([]);
    expect(lines.some(right15)).toBe(true);
  });
});

const wrongExtension =
  /rarely grants extensions|jarang memberikan perpanjangan|concede raramente proroghe|no automatic extension for individuals|tidak ada perpanjangan otomatis bagi orang pribadi|non esiste una proroga automatica per le persone fisiche|submit request before|ajukan sebelum 31 maret|ajukan sebelum 30 april|inviare richiesta entro/iu;
const wrongPaymentExtension =
  /payment(?:(?!\bnot\b)[^.]){0,60}extend/iu;

const extensionTargets: [string, string[]][] = [
  ["tax/tax-calendar-indonesia", ["", ".id", ".it"]],
  ["tax/tax-penalties-interest-indonesia", ["", ".id", ".it"]],
  ["tax/tax-residency-indonesia", ["", ".id", ".it"]],
];
const extensionEvidence: Record<string, RegExp> = {
  "": /payment (?:is )?not extended|still be (?:paid|made)|payable by the original/iu,
  ".id": /pembayaran (?:tetap|tidak)/iu,
  ".it": /pagamento (?:deve|non)/iu,
};

describe("PMK 81 annual-return extension is a filing notice only", () => {
  it.each([
    "These deadlines are firm and DJP rarely grants extensions.",
    "Batas waktu ini bersifat tetap dan DJP jarang memberikan perpanjangan.",
    "Queste scadenze sono tassative e il DJP concede raramente proroghe.",
    "There is no automatic extension for individuals, unlike for corporate entities.",
    "Tidak ada perpanjangan otomatis bagi orang pribadi.",
    "Non esiste una proroga automatica per le persone fisiche.",
    "Submit request before March 31",
    "Ajukan sebelum 30 April",
    "Inviare richiesta entro il 31 marzo",
  ])("rejects an unsupported extension claim: %s", (sample) => {
    expect(wrongExtension.test(sample)).toBe(true);
  });

  it.each([
    "Extension possible: up to 2 months (must apply by April 30)",
    "Late filing incurs penalties of IDR 100,000",
    "KEP-71/PJ/2026 is not an extension of the deadline",
    "Perpanjangan KITAS",
  ])("spares: %s", (sample) => {
    expect(wrongExtension.test(sample)).toBe(false);
  });

  it.each(extensionTargets.flatMap(([slug, locales]) =>
    locales.map((locale) => [slug, locale] as const),
  ))("%s%s cites PMK 81 and keeps payment at the original deadline", (slug, locale) => {
    const file = `${slug}${locale}.mdx`;
    const fullPath = path.join(articlesDir, file);
    expect(fs.existsSync(fullPath), `${file} must exist`).toBe(true);
    const raw = fs.readFileSync(fullPath, "utf8");
    const lines = raw.split("\n");
    expect(raw).not.toMatch(wrongExtension);
    expect(raw).not.toMatch(wrongPaymentExtension);
    expect(
      lines.some(
        (line) =>
          /PMK 81\/2024/iu.test(line) && extensionEvidence[locale].test(line),
      ),
    ).toBe(true);
  });

  it("rejects an extension of payment and spares an explicit denial", () => {
    expect(wrongPaymentExtension.test("payment can also be extended")).toBe(true);
    expect(wrongPaymentExtension.test("payment is not extended")).toBe(false);
  });
});
