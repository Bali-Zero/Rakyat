import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Permenkumham 22/2023 (art. 19 visit visa, as amended by 11/2024; arts. 34-65
// limited-stay visas) sets a six-month passport minimum for the visa
// APPLICATION. Extension and conversion (arts. 115, 129, 168, 176) set no
// minimum: those sentences are excluded below, held for the owner.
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
  "immigration/work-permit-timeline",
  "lifestyle/indonesian-schools-expat-children",
  "lifestyle/living-in-bali-honest-guide",
  "lifestyle/university-indonesia-foreigners",
] as const;
const articleFiles = [
  ...fiveLocaleSlugs.flatMap((slug) =>
    locales.map((locale) => `${slug}${locale}.mdx`),
  ),
  ...["", ".id", ".it"].map(
    (locale) =>
      `immigration/indonesia-2026-what-every-traveler-must-know-before-entry${locale}.mdx`,
  ),
  ...["", ".id", ".it"].map(
    (locale) => `immigration/global-citizenship-indonesia${locale}.mdx`,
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
  "(?:passports?|paspor|passaport[oi]|passeports?|паспорт(?:а|у|ом|е|ы|ов|ами)?)";
const month = "(?:months?|bulan|mesi|mois|месяц(?:а|ев|ы)?|мес\\.)";
const year = "(?:years?|tahun|ann[oi]|ans?|год(?:а|ов)?|лет)";
const monthWord =
  "twelve|eighteen|twenty[- ]four|dua belas|delapan belas|dua puluh empat|dodici|diciotto|ventiquattro|douze|dix[- ]huit|vingt[- ]quatre|двенадцат[ьи]|восемнадцат[ьи]|двадцат[ьи] четыр(?:е|[её]х)";
const start = "(?<![\\p{L}\\d.,])";
const longMonths = `${start}(?:12|18|24|36|60|${monthWord})(?:\\s*[-–]\\s*\\d{1,2}|\\s+(?:to|hingga|a|à|до)\\s+\\d{1,2})?\\+?[- ]?\\s*${month}(?!\\p{L})`;
const years = `${start}(?:1[.,]5|[1-9]|one|two|satu|dua|uno?|due|deux|полтора|дв[ау]х?)\\+?[- ]?\\s*${year}(?!\\p{L})`;
const tooLong = `(?:${longMonths}|${years})`;
// Between the passport and the figure no other document may start.
const otherDocument =
  "(?:KITAS|KITAP|ITAS|visas?|visto|виз\\p{L}*|insurance|asuransi|assicurazion\\p{L}*|assurance|страхов\\p{L}*|proof|bukti|prova|preuve|income|penghasilan|reddito|revenus?|доход\\p{L}*|statements?|permit|permesso|permis|izin|разрешен\\p{L}*|photos?|foto\\p{L}*|фото\\p{L}*)";
const span = `(?:(?!${otherDocument})[^\\n.;|])`;
const tableCell = "[^|\\n]{0,45}\\|\\s*[^|\\n]{0,60}?";
const brackets = "[^(\\n.;|]{0,30}\\([^)\\n]{0,80}?";
const wrongPassportValidity = new RegExp(
  [
    `${passport}(?:${span}{0,60}?|${tableCell}|${brackets})${tooLong}`,
    `${tooLong}${span}{0,40}?${passport}`,
    `${longMonths}\\s+(?:of validity|validity remaining|di validità|de validité)`,
  ].join("|"),
  "iu",
);
const unsupportedScanValidity = new RegExp(
  `(?:color scans|pindaian berwarna|scansioni a colori|scans couleur|цветные сканы)[^\\n]{0,40}${tooLong}`,
  "iu",
);
const implicitPassportValidity = new RegExp(
  `(?:ensure|pastikan|assicurati|assurez-vous|убедитесь)[^\\n]{0,60}(?:${tooLong}[^\\n]{0,40}(?:valid|berlaku|срок)|(?:valid|berlaku|срок)[^\\n]{0,40}${tooLong})`,
  "iu",
);
const passportField = new RegExp(
  `^\\s*(?:name|label|title):\\s*["'].*${passport}`,
  "iu",
);
const tooLongPeriod = new RegExp(tooLong, "iu");
// Emergency and temporary passports follow another line of art. 19; a sentence
// that denies the rule does not state it.
const spared =
  /(?:emergency|temporary|darurat|sementara|emergenza|temporane|urgence|provisoire|экстренн|временн)\p{L}*|other than a passport|no (?:law|rule)|there is no|tidak ada|nessuna (?:regola|norma|legge)|aucune (?:règle|loi)|нет (?:правила|нормы)/iu;

const held = "held for the owner: extension, conversion or KITAP, no minimum";
const heldClassE = new Map<string, string>([
  ["immigration/kitap-permanent-residence-guide", held],
  ["immigration/kitas-extension-renewal-guide", held],
  ["immigration/kitas-renewal-denied-common-reasons", held],
  ["immigration/kitas-transfer-change-sponsor", held],
  ["immigration/passport-renewal-active-kitas-guide", held],
]);
// Extension and KITAP lines inside the corrected articles, held as well.
const heldLines = new Map<string, readonly string[]>([
  [
    "immigration/e25b-director-kitas-guide.mdx",
    ["- Current passport (valid 12+ months)"],
  ],
  [
    "immigration/e25b-director-kitas-guide.id.mdx",
    ["- Paspor saat ini (berlaku 12+ bulan)"],
  ],
  [
    "immigration/e25b-director-kitas-guide.it.mdx",
    ["- Passaporto attuale (valido per oltre 12 mesi)"],
  ],
  [
    "immigration/e25b-director-kitas-guide.fr.mdx",
    ["- Passeport actuel (valide pendant plus de 12 mois)"],
  ],
  [
    "immigration/e25b-director-kitas-guide.ru.mdx",
    ["- Действующий паспорт (срок действия 12+ месяцев)"],
  ],
  [
    "immigration/e31b-spouse-dependent-kitas-guide.mdx",
    ["- Passport (valid 12+ months)", "- Passport (valid 24+ months)"],
  ],
  [
    "immigration/e31b-spouse-dependent-kitas-guide.id.mdx",
    ["- Paspor (berlaku 12+ bulan)", "- Paspor (berlaku 24+ bulan)"],
  ],
  [
    "immigration/e31b-spouse-dependent-kitas-guide.it.mdx",
    [
      "- Passaporto, valido per almeno 12 mesi",
      "- Passaporto, valido per almeno 24 mesi",
    ],
  ],
  [
    "immigration/e31b-spouse-dependent-kitas-guide.fr.mdx",
    [
      "- Passeport (valide 12 mois et plus)",
      "- Passeport (valide 24 mois et plus)",
    ],
  ],
  [
    "immigration/e31b-spouse-dependent-kitas-guide.ru.mdx",
    [
      "- Паспорт (действителен 12+ месяцев)",
      "- Паспорт (действителен 24+ месяцев)",
    ],
  ],
  [
    "immigration/e31e-child-dependent-kitas-guide.mdx",
    ["- Child's current passport (valid 12+ months)"],
  ],
  [
    "immigration/e31e-child-dependent-kitas-guide.id.mdx",
    ["- Paspor anak saat ini (berlaku 12+ bulan)"],
  ],
  [
    "immigration/e31e-child-dependent-kitas-guide.it.mdx",
    ["- Passaporto attuale del figlio (valido per oltre 12 mesi)"],
  ],
  [
    "immigration/e31e-child-dependent-kitas-guide.fr.mdx",
    ["- Passeport actuel de l'enfant (valide 12+ mois)"],
  ],
  [
    "immigration/e31e-child-dependent-kitas-guide.ru.mdx",
    ["- Действующий паспорт ребенка (срок действия 12+ месяцев)"],
  ],
  [
    "immigration/indonesia-visa-timeline-comparison.mdx",
    ["- Passport (valid 60+ months)"],
  ],
  [
    "immigration/indonesia-visa-timeline-comparison.id.mdx",
    ["- Paspor (berlaku 60+ bulan)"],
  ],
  [
    "immigration/indonesia-visa-timeline-comparison.it.mdx",
    ["- Passaporto (validità residua di almeno 60 mesi)"],
  ],
  [
    "immigration/indonesia-visa-timeline-comparison.fr.mdx",
    ["- Passeport (valide pendant plus de 60 mois)"],
  ],
  [
    "immigration/indonesia-visa-timeline-comparison.ru.mdx",
    ["- Паспорт (срок действия не менее 60 месяцев)"],
  ],
]);
const anotherRule = new Map<string, string>([
  [
    "immigration/indonesia-tightens-passport-rules-originals-required-at-interview",
    "passports of Indonesian directors, not a visa application",
  ],
  [
    "immigration/stm-exit-reentry-permit-guide",
    "re-entry permit, not a visa application: declared residue",
  ],
]);

const baseName = (file: string) =>
  file.replace(/\.(?:id|it|fr|ru)\.mdx$/u, "").replace(/\.mdx$/u, "");
// Cheap filter first: the corpus scan reads every line of every article.
const candidate =
  /passport|paspor|passaport|passeport|паспорт|scan|pindai|скан|validit|ensure|pastikan|assicurati|assurez|убедитесь/iu;
const guilty = (lines: readonly string[], index: number, file = "") => {
  const line = lines[index];
  if (!candidate.test(line)) return false;
  if (spared.test(line) || heldLines.get(file)?.includes(line)) return false;
  if (wrongPassportValidity.test(line) || unsupportedScanValidity.test(line))
    return true;
  if (
    baseName(file) === "immigration/e31e-child-dependent-kitas-guide" &&
    implicitPassportValidity.test(line)
  )
    return true;
  if (!passportField.test(line)) return false;
  for (const next of lines.slice(index + 1, index + 4)) {
    if (/^\s*\},?\s*$/u.test(next)) return false;
    if (tooLongPeriod.test(next)) return true;
  }
  return false;
};
const badLines = (raw: string, file: string) => {
  const lines = raw.split("\n");
  return lines.flatMap((line, index) =>
    guilty(lines, index, file) ? [[index + 1, line] as const] : [],
  );
};

const walkMdx = (dir: string): string[] =>
  fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) return walkMdx(full);
    return entry.isFile() && entry.name.endsWith(".mdx") ? [full] : [];
  });

describe("passport validity: six months for a visa application, no invented longer minimum", () => {
  const samples = {
    en: {
      guilt: [
        "Valid passport with eighteen months of validity remaining",
        "Passport (18+ months)",
        "| **Passport** | Valid min 6 years |",
        "18+ months passport validity",
      ],
      innocence: [
        "Valid passport (at least 6 months validity)",
        "Passport copy, health insurance valid for 12 months",
        "The KITAS is valid for 12 months; bring your passport",
        "There is no 18-month passport rule",
      ],
    },
    id: {
      guilt: [
        "Paspor harus memiliki masa berlaku delapan belas bulan",
        "| Paspor | Berlaku minimal 2 tahun |",
      ],
      innocence: [
        "Paspor berlaku paling singkat 6 bulan",
        "Paspor dan KITAS berlaku 12 bulan",
      ],
    },
    it: {
      guilt: [
        "Passaporto valido per almeno diciotto mesi",
        "Passaporto con almeno 18 mesi residui",
      ],
      innocence: [
        "Passaporto valido per almeno 6 mesi",
        "Passaporto valido, visto di 12 mesi",
      ],
    },
    fr: {
      guilt: [
        "Passeport valide pendant au moins dix-huit mois",
        "Passeport valable 18 mois",
      ],
      innocence: [
        "Passeport valide au moins 6 mois",
        "Passeport valide et assurance de 12 mois",
      ],
    },
    ru: {
      guilt: [
        "Паспорт действителен не менее восемнадцати месяцев",
        "Паспорт со сроком действия 18 месяцев",
      ],
      innocence: [
        "Паспорт действителен не менее 6 месяцев",
        "Паспорт действителен, KITAS выдаётся на 12 месяцев",
      ],
    },
  } as const;

  it.each(Object.entries(samples))(
    "%s detector catches guilt and spares innocence",
    (_locale, sample) => {
      for (const text of sample.guilt)
        expect(guilty([text], 0), text).toBe(true);
      for (const text of sample.innocence)
        expect(guilty([text], 0), text).toBe(false);
    },
  );

  it("reads a field whose figure is on the next line", () => {
    const row = (figure: string) => [
      '      name: "Passport validity",',
      "      values: {",
      `        Problem: "Less than ${figure} remaining",`,
    ];
    expect(guilty(row("24 months"), 0)).toBe(true);
    expect(guilty(row("6 months"), 0)).toBe(false);
  });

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

  it("scans the whole article corpus outside the named exceptions", () => {
    const bad = walkMdx(articlesDir).flatMap((fullPath) => {
      const file = path.relative(articlesDir, fullPath);
      if (heldClassE.has(baseName(file)) || anotherRule.has(baseName(file)))
        return [];
      return badLines(fs.readFileSync(fullPath, "utf8"), file).map(
        ([line, text]) => `${file}:${line}: ${text}`,
      );
    });
    expect(bad).toEqual([]);
  });

  it("keeps no exception that is no longer needed", () => {
    for (const base of [...heldClassE.keys(), ...anotherRule.keys()]) {
      const file = `${base}.mdx`;
      const raw = fs.readFileSync(path.join(articlesDir, file), "utf8");
      expect(badLines(raw, file).length, file).toBeGreaterThan(0);
    }
    for (const [file, lines] of heldLines) {
      const raw = fs.readFileSync(path.join(articlesDir, file), "utf8");
      for (const line of lines) expect(raw.split("\n"), file).toContain(line);
    }
  });
});
