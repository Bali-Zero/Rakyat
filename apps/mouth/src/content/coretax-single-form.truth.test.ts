import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Sources of record (read 15 December 2026):
// - DJP, Formulir SPT Tahunan PPh Wajib Pajak Orang Pribadi, Petunjuk Umum
//   points 1 and 5: one form for tax year 2025 and later, with a main form and
//   attachments; Lampiran 1 Bagian A and Bagian C are mandatory for everyone.
// - DJP Coretaxpedia, "Lapor SPT tahunan orang pribadi" (27 February 2026):
//   choose PPh Orang Pribadi and SPT Tahunan, then create and post the draft.
// - DJP press release SP-81 (24 October 2025): annual returns for tax year
//   2025 are filed through Coretax DJP, whose access does not require an e-FIN.
// - DJP Coretaxpedia, "Lapor SPT tahunan badan" (27 November 2025): the
//   responsible person selects the company's NPWP and creates the PPh Badan draft.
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

const targetFileSet = new Set<string>(targetFiles);
const b1Files = new Set<string>([
  "tax/annual-tax-return-guide.mdx",
  "tax/annual-tax-return-guide.id.mdx",
  "tax/annual-tax-return-guide.it.mdx",
  "tax/indonesia-tax-guide-for-foreigners.mdx",
  "tax/indonesia-tax-guide-for-foreigners.id.mdx",
  "tax/indonesia-tax-guide-for-foreigners.it.mdx",
]);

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

const form1770Target = /(?<![0-9.,])1770(?![0-9])/iu;
const form1770Corpus =
  /(?:form|formulir|modul[oi]|formulaire|форм\p{L}*|SPT|annuale?|tahunan|annual)\W{0,12}1770(?![0-9])|(?<![0-9.,])1770 ?S{1,2}(?![a-z])/iu;
// This is a historical comparison, not a current form-selection instruction.
const historicalFormContext =
  /until tax year 2024 individuals chose between form 1770 and 1770s/iu;
const threshold =
  /(?:under|di bawah|inferiore a|below) ?(?:IDR|Rp)? ?60 ?(?:million|juta|milioni)|(?:IDR|Rp) ?60 ?(?:million|juta|milioni)? ?(?:\+|ke atas|or more|o più|atau lebih)/iu;
const threeForms =
  /(?:three|\b3|tiga|\btre|trois|три)\s+(?:\p{L}+\s+){0,3}(?:forms?|formulir|modul[oi]|formulaires?|форм[ыа]?)(?!\p{L})/iu;
const internalValidation = /\[\s*(?:PERLU VALIDASI|NECESSARIA VALIDAZIONE)/u;
const legacyAccess = /djp ?online|djponline|e-?fin\b/iu;
const allowedLegacyAccess =
  /does not require an e-FIN|No e-FIN is needed|no EFIN needed|tidak memerlukan e-FIN|non richiede l'e-FIN/giu;

const wrongHits = (file: string, raw: string) =>
  raw.split("\n").flatMap((line, index) => {
    const rules: string[] = [];
    const staleForm = targetFileSet.has(file)
      ? form1770Target.test(line)
      : form1770Corpus.test(line) && !historicalFormContext.test(line);
    if (staleForm) rules.push("R1 form 1770");
    if (file.includes("coretax-efiling-spt-guide") && threshold.test(line))
      rules.push("R2 form-selection threshold");
    if (
      (file.includes("coretax-efiling-spt-guide") ||
        file.includes("annual-tax-return-guide")) &&
      threeForms.test(line)
    )
      rules.push("R3 three personal forms");
    if (internalValidation.test(line))
      rules.push("R4 internal validation note");
    const legacyAccessRemainder = line.replace(allowedLegacyAccess, "");
    if (b1Files.has(file) && legacyAccess.test(legacyAccessRemainder))
      rules.push("R5 legacy filing access");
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
  [
    "en R1",
    "tax/coretax-efiling-spt-guide.mdx",
    "Form 1770S is for income IDR 60+ million",
  ],
  [
    "id R1",
    "tax/coretax-efiling-spt-guide.id.mdx",
    "Formulir 1770SS adalah untuk karyawan",
  ],
  [
    "it R1",
    "tax/coretax-efiling-spt-guide.it.mdx",
    "Il modulo 1770S è per redditi superiori a 60 milioni",
  ],
  [
    "en R2",
    "tax/coretax-efiling-spt-guide.mdx",
    "Income under IDR 60 million uses the smallest personal form",
  ],
  [
    "id R2",
    "tax/coretax-efiling-spt-guide.id.mdx",
    "Penghasilan di bawah Rp 60 juta memakai formulir terkecil",
  ],
  [
    "it R2",
    "tax/coretax-efiling-spt-guide.it.mdx",
    "Il reddito inferiore a IDR 60 milioni usa il modulo più piccolo",
  ],
  [
    "en R3",
    "tax/annual-tax-return-guide.mdx",
    "There are three SPT forms for individuals",
  ],
  [
    "id R3",
    "tax/annual-tax-return-guide.id.mdx",
    "Ada tiga jenis formulir untuk orang pribadi",
  ],
  [
    "it R3",
    "tax/annual-tax-return-guide.it.mdx",
    "Esistono tre tipi di modulo per le persone fisiche",
  ],
  [
    "id R4",
    "tax/coretax-spt-tahunan-2025-panduan-bali-zero.id.mdx",
    "[PERLU VALIDASI: konfirmasi sumber]",
  ],
  [
    "it R4",
    "tax/coretax-spt-tahunan-2025-panduan-bali-zero.it.mdx",
    "[NECESSARIA VALIDAZIONE: confermare la fonte]",
  ],
  [
    "en R5",
    "tax/annual-tax-return-guide.mdx",
    "Access DJP Online to file the annual return",
  ],
  [
    "id R5",
    "tax/annual-tax-return-guide.id.mdx",
    "Gunakan e-FIN untuk melaporkan SPT Tahunan",
  ],
  [
    "it R5",
    "tax/annual-tax-return-guide.it.mdx",
    "Accedi a DJP Online per presentare la dichiarazione",
  ],
] as const;

const innocentSamples = [
  ["en R1", "history/temple.mdx", "The temple was rebuilt in 1770"],
  [
    "en R1 history",
    "tax/coretax-vs-djp-online-what-changed.mdx",
    "Until tax year 2024 individuals chose between Form 1770 and 1770S",
  ],
  ["id R1", "tax/example.id.mdx", "Formulir 1771 untuk badan"],
  ["it R1", "tax/example.it.mdx", "Modulo 1771 per le società"],
  [
    "en R2 PPh 21",
    "tax/freelancer-tax-guide.mdx",
    "Income under IDR 60 million is taxed at 5%",
  ],
  [
    "id R2 PPh 21",
    "tax/freelancer-tax-guide.id.mdx",
    "Penghasilan di bawah Rp 60 juta dikenai tarif 5%",
  ],
  [
    "it R2 PPh 21",
    "tax/freelancer-tax-guide.it.mdx",
    "Il reddito inferiore a IDR 60 milioni è tassato al 5%",
  ],
  [
    "en R3",
    "tax/annual-tax-return-guide.mdx",
    "There are three annual filing deadlines",
  ],
  [
    "id R3",
    "tax/annual-tax-return-guide.id.mdx",
    "Ada tiga tenggat pelaporan tahunan",
  ],
  [
    "it R3",
    "tax/annual-tax-return-guide.it.mdx",
    "Ci sono tre scadenze annuali",
  ],
  ["id R4", "property/example.id.mdx", "SSPD BPHTB perlu validasi Bapenda"],
  ["it R4", "tax/example.it.mdx", "La validazione del documento è completa"],
  [
    "en R5",
    "tax/annual-tax-return-guide.mdx",
    "Access does not require an e-FIN",
  ],
  [
    "id R5",
    "tax/annual-tax-return-guide.id.mdx",
    "Aksesnya tidak memerlukan e-FIN",
  ],
  [
    "it R5",
    "tax/annual-tax-return-guide.it.mdx",
    "L'accesso non richiede l'e-FIN",
  ],
  ["number", "tax/example.mdx", "IDR 1,770,000"],
  ["rule", "tax/example.mdx", "PER-11/PJ/2025"],
  ["withholding", "tax/example.mdx", "1721-A1"],
] as const;

describe("Coretax uses one SPT Tahunan form for individuals", () => {
  it.each(guiltySamples)("rejects %s in %s", (_label, file, sample) => {
    expect(wrongHits(file, sample).length).toBeGreaterThan(0);
  });

  it.each(innocentSamples)("spares %s in %s", (_label, file, sample) => {
    expect(wrongHits(file, sample)).toEqual([]);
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
