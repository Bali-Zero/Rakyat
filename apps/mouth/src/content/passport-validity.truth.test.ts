import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Permenkumham 22/2023 art. 34(1)a sets a six-month passport minimum for a
// visa application. The class E extension/conversion claims are deliberately
// excluded below: their correction is held for the owner.
const projectRoot = path.resolve(
  process.env.PASSPORT_TEST_ROOT ?? process.cwd(),
);
const articlesDir = path.resolve(
  process.env.ARTICLES_TEST_DIR ??
    path.join(projectRoot, "src/content/articles"),
);

const locales = ["", ".id", ".it", ".fr", ".ru"] as const;
const fiveLocaleSlugs = [
  "business/foreign-company-incorporation-steps",
  "business/starting-a-business-in-indonesia-complete-guide",
  "immigration/e23-employee-kitas-guide",
  "immigration/e25b-director-kitas-guide",
  "immigration/e31-student-visa-indonesia",
  "immigration/e31b-spouse-dependent-kitas-guide",
  "immigration/e31e-child-dependent-kitas-guide",
  "immigration/family-reunification-indonesia",
  "immigration/immigration-fines-penalties-complete",
  "immigration/indonesia-visa-timeline-comparison",
  "immigration/kitas-for-digital-nomads-reality",
  "immigration/newborn-registration-foreign-parents",
  "immigration/retirement-visa-indonesia",
  "immigration/rptka-foreign-worker-plan-guide",
  "immigration/shareholder-kitas-requirements",
  "lifestyle/indonesian-schools-expat-children",
  "lifestyle/living-in-bali-honest-guide",
] as const;
const articleFiles = [
  ...fiveLocaleSlugs.flatMap((slug) =>
    locales.map((locale) => `${slug}${locale}.mdx`),
  ),
  ...["", ".id", ".it"].map(
    (locale) =>
      `immigration/indonesia-2026-what-every-traveler-must-know-before-entry${locale}.mdx`,
  ),
  ...[".id", ".it"].map(
    (locale) =>
      `tax-legal/bali-digital-nomad-visa-guide-2024-pumble${locale}.mdx`,
  ),
  "tax-legal/bali-digital-nomad-visa-how-to-apply-simify.it.mdx",
] as const;
const applicationFiles = [
  "src/app/(visa-oracle)/visa-oracle/page.tsx",
  "src/data/services_data.ts",
  "src/lib/seo/faq-data.ts",
] as const;

const passport =
  "(?:passport|paspor|passaporto|passeport|паспорт(?:а|у|ом|е)?)";
const validity =
  "(?:valid(?:ity|o|a|e|i)?|berlaku|masa berlaku|validità|validité|действител(?:ен|ьный|ьна|ьно)|срок действия)";
const month = "(?:months?|bulan|mesi|mois|месяц(?:а|ев|ы)?)";
const wrongNumber =
  "(?:12|18|24|twelve|eighteen|twenty[- ]four|dua belas|delapan belas|dua puluh empat|dodici|diciotto|ventiquattro|douze|dix[- ]huit|vingt[- ]quatre|двенадцат(?:ь|и)|восемнадцат(?:ь|и)|двадцат(?:ь|и) (?:четыре|четырёх))";
const wrongPassportValidity = new RegExp(
  [
    `${passport}[^\\n]{0,100}${validity}[^\\n]{0,45}${wrongNumber}\\+?\\s*${month}`,
    `${passport}[^\\n]{0,100}${wrongNumber}\\+?\\s*${month}[^\\n]{0,45}${validity}`,
    `${wrongNumber}\\+?\\s*${month}[^\\n]{0,45}${validity}[^\\n]{0,100}${passport}`,
    `${validity}[^\\n]{0,45}${wrongNumber}\\+?\\s*${month}[^\\n]{0,100}${passport}`,
  ].join("|"),
  "iu",
);
const unsupportedScanValidity = new RegExp(
  `(?:color scans|pindaian berwarna|scansioni a colori|scans couleur|цветные сканы)[^\\n]{0,60}${validity}[^\\n]{0,20}${wrongNumber}\\+?\\s*${month}`,
  "iu",
);
const implicitPassportValidity = new RegExp(
  `(?:ensure|pastikan|assicurati|assurez-vous|убедитесь)[^\\n]{0,100}${wrongNumber}\\+?\\s*${month}[^\\n]{0,50}${validity}|(?:ensure|pastikan|assicurati|assurez-vous|убедитесь)[^\\n]{0,50}${validity}[^\\n]{0,50}${wrongNumber}\\+?\\s*${month}`,
  "iu",
);

const heldClassE = new Map<string, string>([
  ["immigration/kitap-permanent-residence-guide", "held for the owner"],
  ["immigration/kitas-extension-renewal-guide", "held for the owner"],
  ["immigration/kitas-renewal-denied-common-reasons", "held for the owner"],
  ["immigration/kitas-transfer-change-sponsor", "held for the owner"],
  ["immigration/passport-renewal-active-kitas-guide", "held for the owner"],
]);
const outsideQ33 = new Set([
  "immigration/global-citizenship-indonesia",
  "immigration/golden-visa-2026-updates",
  "immigration/indonesias-golden-visa-the-350k-ticket-to-long-term-residency",
  "immigration/indonesia-tightens-passport-rules-originals-required-at-interview",
]);
const innocentLine =
  /(?:emergency|darurat|d['’]emergenza|d['’]urgence|экстренн)[^\n]{0,80}(?:passport|paspor|passaporto|passeport|паспорт)|(?:passport|paspor|passaporto|passeport|паспорт)[^\n]{0,80}(?:emergency|darurat|d['’]emergenza|d['’]urgence|экстренн)/iu;

const baseName = (file: string) =>
  file.replace(/\.(?:id|it|fr|ru)\.mdx$/u, "").replace(/\.mdx$/u, "");
const isCorpusException = (file: string, line: string) =>
  heldClassE.has(baseName(file)) ||
  outsideQ33.has(baseName(file)) ||
  innocentLine.test(line);
const guilty = (line: string, file = "") =>
  wrongPassportValidity.test(line) ||
  unsupportedScanValidity.test(line) ||
  (baseName(file) === "immigration/e31e-child-dependent-kitas-guide" &&
    implicitPassportValidity.test(line));
const badLines = (raw: string, file: string, applyExceptions = false) =>
  raw
    .split("\n")
    .map((line, index) => [index + 1, line] as const)
    .filter(
      ([, line]) =>
        guilty(line, file) &&
        !(applyExceptions && isCorpusException(file, line)),
    );

const walkMdx = (dir: string): string[] =>
  fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) return walkMdx(full);
    return entry.isFile() && entry.name.endsWith(".mdx") ? [full] : [];
  });

describe("passport validity: six months for a visa application, no invented longer minimum", () => {
  const samples = {
    en: {
      guilt: "Valid passport with eighteen months of validity remaining",
      innocence: "Valid passport (at least 6 months validity)",
    },
    id: {
      guilt: "Paspor harus memiliki masa berlaku delapan belas bulan",
      innocence: "Paspor berlaku paling singkat 6 bulan",
    },
    it: {
      guilt: "Passaporto valido per almeno diciotto mesi",
      innocence: "Passaporto valido per almeno 6 mesi",
    },
    fr: {
      guilt: "Passeport valide pendant au moins dix-huit mois",
      innocence: "Passeport valide au moins 6 mois",
    },
    ru: {
      guilt: "Паспорт действителен не менее восемнадцати месяцев",
      innocence: "Паспорт действителен не менее 6 месяцев",
    },
  } as const;

  it.each(Object.entries(samples))(
    "%s detector catches guilt and spares innocence",
    (_locale, sample) => {
      expect(guilty(sample.guilt)).toBe(true);
      expect(guilty(sample.innocence)).toBe(false);
    },
  );

  it.each(articleFiles)(
    "%s carries no 12/18/24-month passport rule",
    (file) => {
      const fullPath = path.join(articlesDir, file);
      const raw = fs.readFileSync(fullPath, "utf8");
      const bad = badLines(raw, file);
      expect(bad, `${file}: ${bad.map(([line]) => line).join(",")}`).toEqual(
        [],
      );
    },
  );

  it.each(applicationFiles)("%s carries no 18-month passport rule", (file) => {
    const raw = fs.readFileSync(path.join(projectRoot, file), "utf8");
    const bad = badLines(raw, file);
    expect(bad, `${file}: ${bad.map(([line]) => line).join(",")}`).toEqual([]);
  });

  it("scans the whole article corpus, with the held class E exception explicit", () => {
    expect([...heldClassE.values()]).toEqual([
      "held for the owner",
      "held for the owner",
      "held for the owner",
      "held for the owner",
      "held for the owner",
    ]);
    const bad = walkMdx(articlesDir).flatMap((fullPath) => {
      const file = path.relative(articlesDir, fullPath);
      return badLines(fs.readFileSync(fullPath, "utf8"), file, true).map(
        ([line, text]) => `${file}:${line}: ${text}`,
      );
    });
    expect(bad).toEqual([]);
  });
});
