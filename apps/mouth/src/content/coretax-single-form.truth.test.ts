import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Sources of record (read 15 December 2026):
// - DJP, Formulir SPT Tahunan PPh Wajib Pajak Orang Pribadi, Petunjuk Umum
//   points 1 and 5: one form for tax year 2025 and later, with a main form and
//   attachments; Lampiran 1 Bagian A and Bagian C are mandatory for everyone.
// - DJP Coretaxpedia, "Lapor SPT tahunan orang pribadi" (27 February 2026):
//   choose PPh Orang Pribadi and SPT Tahunan, then create and post the draft.
// ARTICLES_TEST_DIR lets the RED proof scan an origin/main article snapshot.
const articles =
  process.env.ARTICLES_TEST_DIR ??
  path.join(process.cwd(), "src/content/articles");

const targetFiles = [
  "tax/coretax-efiling-spt-guide.mdx",
  "tax/coretax-efiling-spt-guide.id.mdx",
  "tax/coretax-efiling-spt-guide.it.mdx",
  "tax/annual-tax-return-guide.mdx",
  "tax/annual-tax-return-guide.id.mdx",
  "tax/annual-tax-return-guide.it.mdx",
  "tax/coretax-spt-tahunan-2025-panduan-bali-zero.mdx",
  "tax/coretax-spt-tahunan-2025-panduan-bali-zero.id.mdx",
  "tax/coretax-spt-tahunan-2025-panduan-bali-zero.it.mdx",
  "tax/tax-compliance-checklist-pt-pma.mdx",
  "tax/tax-compliance-checklist-pt-pma.id.mdx",
  "tax/tax-compliance-checklist-pt-pma.it.mdx",
  "tax/indonesia-tax-guide-for-foreigners.mdx",
  "tax/indonesia-tax-guide-for-foreigners.id.mdx",
  "tax/indonesia-tax-guide-for-foreigners.it.mdx",
  "tax/freelancer-tax-guide.mdx",
  "tax/freelancer-tax-guide.id.mdx",
  "tax/freelancer-tax-guide.it.mdx",
  "tax/tax-for-freelancers-indonesia-2026.mdx",
  "tax/tax-for-freelancers-indonesia-2026.id.mdx",
  "tax/tax-for-freelancers-indonesia-2026.it.mdx",
  "tax/tax-treaties-explained.mdx",
  "tax/tax-treaties-explained.id.mdx",
  "tax/tax-treaties-explained.it.mdx",
  "tech/blockchain-crypto-indonesia-2026.mdx",
  "tech/blockchain-crypto-indonesia-2026.id.mdx",
  "tech/blockchain-crypto-indonesia-2026.it.mdx",
  "tech/blockchain-crypto-indonesia-2026.fr.mdx",
  "tech/blockchain-crypto-indonesia-2026.ru.mdx",
  "digital-nomad/freelancing-legally-indonesia.mdx",
  "digital-nomad/freelancing-legally-indonesia.id.mdx",
  "digital-nomad/freelancing-legally-indonesia.it.mdx",
  "digital-nomad/freelancing-legally-indonesia.fr.mdx",
  "digital-nomad/freelancing-legally-indonesia.ru.mdx",
  "property/rental-income-tax.mdx",
  "property/rental-income-tax.id.mdx",
  "property/rental-income-tax.it.mdx",
  "property/rental-income-tax.fr.mdx",
  "property/rental-income-tax.ru.mdx",
  "tax/pph-final-umkm-profesi-khusus.mdx",
  "tax/pph-final-umkm-profesi-khusus.id.mdx",
  "tax/pph-final-umkm-profesi-khusus.it.mdx",
] as const;

const requiredMarkers = new Map<string, string[]>([
  [
    "tax/coretax-efiling-spt-guide.mdx",
    ["PER-11/PJ/2025", "Lampiran 1 Bagian A", "Buat Konsep SPT", "Posting"],
  ],
  [
    "tax/coretax-efiling-spt-guide.id.mdx",
    ["PER-11/PJ/2025", "Lampiran 1 Bagian A", "Buat Konsep SPT", "Posting"],
  ],
  [
    "tax/coretax-efiling-spt-guide.it.mdx",
    ["PER-11/PJ/2025", "Lampiran 1 Bagian A", "Buat Konsep SPT", "Posting"],
  ],
  [
    "tax/annual-tax-return-guide.mdx",
    ["PER-11/PJ/2025", "Attachment 1 Part A"],
  ],
  [
    "tax/annual-tax-return-guide.id.mdx",
    ["PER-11/PJ/2025", "Lampiran 1 Bagian A"],
  ],
  [
    "tax/annual-tax-return-guide.it.mdx",
    ["PER-11/PJ/2025", "Lampiran 1 Bagian A"],
  ],
]);

const form1770 = /(?<![0-9.,])1770(?![0-9])/iu;
const threshold =
  /(?:under|di bawah|inferiore a|below) ?(?:IDR|Rp)? ?60 ?(?:million|juta|milioni)|(?:IDR|Rp) ?60 ?(?:million|juta|milioni)? ?(?:\+|ke atas|or more|o più|atau lebih)/iu;
const threeForms =
  /(?:three|tiga|tre|trois|три) (?:personal )?(?:tax return )?(?:forms|formulir|moduli|formulaires|формы?)/iu;
const internalValidation = /PERLU VALIDASI/iu;
const translatedInternalValidation = /\[[^\]]*VALIDAZION[^\]]*\]/iu;

const thresholdPath = (file: string) =>
  file.startsWith("tax/") &&
  /(?:coretax|spt|annual-tax-return|freelanc|tax-guide|tax-treaties|tax-compliance)/iu.test(
    path.basename(file),
  );

const wrongHits = (file: string, raw: string) =>
  raw.split("\n").flatMap((line, index) => {
    const rules: string[] = [];
    if (form1770.test(line)) rules.push("R1 form 1770");
    if (thresholdPath(file) && threshold.test(line))
      rules.push("R2 form-selection threshold");
    if (file.includes("coretax-efiling-spt-guide") && threeForms.test(line))
      rules.push("R3 three personal forms");
    if (internalValidation.test(line))
      rules.push("R4 internal validation note");
    if (
      file === "tax/pph-final-umkm-profesi-khusus.it.mdx" &&
      translatedInternalValidation.test(line)
    )
      rules.push("R4 translated internal validation note");
    return rules.map((rule) => `${file}:${index + 1}:${rule}`);
  });

const walk = (dir: string): string[] =>
  fs
    .readdirSync(dir, { withFileTypes: true })
    .flatMap((entry) =>
      entry.isDirectory()
        ? walk(path.join(dir, entry.name))
        : entry.name.endsWith(".mdx")
          ? [path.join(dir, entry.name)]
          : [],
    );

const guiltySamples = [
  ["en R1", "Form 1770S is for income IDR 60+ million"],
  ["id R1", "Formulir 1770SS adalah untuk karyawan"],
  ["it R1", "Il modulo 1770S è per redditi superiori a 60 milioni"],
  ["fr R1", "Déclarez vos revenus sur le Formulaire 1770"],
  ["ru R1", "Подайте годовую декларацию по форме 1770"],
  ["en R3", "Indonesia offers three personal tax return forms"],
  ["id R3", "Indonesia menyediakan tiga formulir untuk orang pribadi"],
  ["it R3", "L'Indonesia offre tre moduli"],
  ["fr R3", "L'Indonésie propose trois formulaires"],
  ["ru R3", "Индонезия предлагает три формы"],
  ["id note", "[PERLU VALIDASI: konfirmasi sumber]"],
] as const;

const innocentSamples = [
  ["en", "Form 1771 (Corporate)"],
  ["id", "Lampiran 1 Bagian A"],
  ["it", "SPT Tahunan Pribadi"],
  ["fr", "Formulaire 1771 pour les sociétés"],
  ["ru", "Форма 1771 для компаний"],
  ["number", "IDR 1,770,000"],
  ["rule", "PER-11/PJ/2025"],
  ["withholding", "1721-A1"],
] as const;

describe("Coretax uses one SPT Tahunan form for individuals", () => {
  it.each(guiltySamples)("rejects %s: %s", (_label, sample) => {
    expect(
      wrongHits("tax/coretax-efiling-spt-guide.mdx", sample).length,
    ).toBeGreaterThan(0);
  });

  it.each(innocentSamples)("spares %s: %s", (_label, sample) => {
    expect(wrongHits("tax/coretax-efiling-spt-guide.mdx", sample)).toEqual([]);
  });

  it.each(targetFiles)("%s has no stale claim or internal note", (file) => {
    const full = path.join(articles, file);
    expect(fs.existsSync(full), `expected article missing: ${file}`).toBe(true);
    const raw = fs.readFileSync(full, "utf8");
    const issues = wrongHits(file, raw);
    for (const marker of requiredMarkers.get(file) ?? []) {
      if (!raw.includes(marker)) issues.push(`${file}:missing ${marker}`);
    }
    expect(issues).toEqual([]);
  });

  it("scans the entire article corpus in all five locales", () => {
    const files = walk(articles);
    const relative = files.map((file) => path.relative(articles, file));
    for (const locale of [".mdx", ".id.mdx", ".it.mdx", ".fr.mdx", ".ru.mdx"]) {
      expect(
        relative.some((file) => file.endsWith(locale)),
        locale,
      ).toBe(true);
    }
    const issues = files.flatMap((file) => {
      const relativePath = path.relative(articles, file);
      return wrongHits(relativePath, fs.readFileSync(file, "utf8"));
    });
    expect(issues).toEqual([]);
  });
});
