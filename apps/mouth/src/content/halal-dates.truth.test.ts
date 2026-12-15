import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

// Source of record: PP 40/2026 Pasal I, which amends PP 42/2024 arts.
// 160-161. The phase-in ends on 17 October 2028 for micro and small F&B
// businesses and the listed 2028 product classes; imported F&B starts on
// 18 October 2028. OTC medicines and class B medical devices end in 2029,
// while prescription medicines (excluding psychotropics) and class C medical
// devices end in 2034. PP 42/2024 art. 197 repealed PP 39/2021.
// ARTICLES_TEST_DIR points the same checks at a pre-fix corpus for RED proof.
const articles =
  process.env.ARTICLES_TEST_DIR ??
  path.join(process.cwd(), "src/content/articles");
const business = path.join(articles, "business");
const locales = ["", ".id", ".it", ".fr", ".ru"];
const bases = [
  "kbli-2025-automotive-food-textile-wholesale-bali",
  "kbli-2025-bali-investment-regulatory-framework",
  "kbli-2025-retail-sector-bali-investment-guide",
  "kbli-2025-fnb-personal-services-bali-2026",
  "kbli-2025-health-cosmetics-consumer-goods-bali",
  "kbli-2025-health-wellness-medical-tourism-bali-2026",
  "kbli-2025-wholesale-consumer-goods-pharma-cosmetics-bali",
  "kbli-2025-wholesale-consumer-goods-strategic-framework-bali",
  "halal-certificate-bpjph-guide",
  "kbli-2025-halal-certification-fnb",
  "kbli-2025-food-beverage-fnb",
  "kbli-2025-import-export-licenses",
  "kbli-2025-it-tech-software-cloud-bali-2026",
  "kbli-2025-agribusiness-aquaculture-bali-2026",
  "kbli-2025-sports-recreation-entertainment-bali-2026",
  "kbli-2025-license-permit-requirements",
  "restaurant-business-guide",
];

const months =
  "October|Oktober|ottobre|octobre|октября|октябре|октябрь|октябрю";
const entity = /halal|халял|BPJPH/iu;
const wrong2026Day = new RegExp(
  `(?<![\\d.])1[78]\\s+(?:${months})\\s+2026|(?:October|Oktober)\\s+1[78],?\\s+2026|2026-10-1[78]`,
  "iu",
);
const wrong2026Month = new RegExp(
  `(?<!\\d\\s)(?<!\\d{2}\\s)(?:(?:${months})|Oct\\.?)\\s+(?:de\\s+)?2026|2026\\s+(?:${months})|(?:deadline|batas waktu|scadenza|date limite|срок)\\s*:?\\s*2026`,
  "iu",
);
const wrong2024Day = new RegExp(
  `(?<![\\d.])24\\s+(?:${months})\\s+2024|(?:${months})\\s+24,?\\s+2024`,
  "iu",
);
const repealedRegulation =
  /(?:PP|Government Regulation|Peraturan Pemerintah)\s*(?:No\.?\s*)?39\s*(?:\/|of|tahun)\s*2021/iu;
const repealHistory =
  /replaced|repealed|menggantikan|dicabut|sostituit[oa]|abrogat[oa]|remplac[ée]|abrog[ée]|заменил|отмен[её]н/iu;
const promulgation = new RegExp(
  `14\\s+(?:${months})\\s+2026|October\\s+14,?\\s+2026`,
  "giu",
);
const from2024 = new RegExp(
  `(?:since|sejak|da|dal|depuis|с)[^\\n]{0,20}(?:17\\s+(?:${months})\\s+2024|(?:${months})(?:\\s+17,?)?\\s+2024)`,
  "iu",
);
const allBusinesses =
  /(?:^|[^\p{L}])(?:all|every|semua|seluruh|setiap|tutti|tutte|ogni|tous|toutes|все|всех)(?=$|[^\p{L}])/iu;
const mediumBusinesses = /medium|menengah|medie|moyennes|средн/iu;
const wrong2026Placeholder = /\(\s*2026\+\s*\)/u;
const wrong2026Table = /^\s*\|.*\|\s*(?:17\s+\p{L}+\s+)?2026\s*\|/iu;

export function halalDateViolation(
  text: string,
  targetArticle = false,
): boolean {
  const withoutPromulgation = text.replace(promulgation, "");
  const structuredTarget = targetArticle && /^\s*[#|]/u.test(text);
  const dateContext = entity.test(text) || structuredTarget;
  return (
    (dateContext && (wrong2026Day.test(text) || wrong2024Day.test(text))) ||
    (targetArticle &&
      ((wrong2026Month.test(withoutPromulgation) &&
        /(?:deadline|batas waktu|scadenza|date limite|срок)/iu.test(text)) ||
        (repealedRegulation.test(text) && !repealHistory.test(text)))) ||
    (structuredTarget &&
      (wrong2026Placeholder.test(text) || wrong2026Table.test(text))) ||
    (entity.test(text) &&
      (wrong2026Month.test(withoutPromulgation) ||
        (repealedRegulation.test(text) && !repealHistory.test(text)) ||
        (from2024.test(text) &&
          allBusinesses.test(text) &&
          !mediumBusinesses.test(text))))
  );
}

function strings(value: unknown): string[] {
  if (typeof value === "string") return [value];
  if (Array.isArray(value)) return value.flatMap(strings);
  if (value && typeof value === "object") {
    return Object.values(value as Record<string, unknown>).flatMap(strings);
  }
  return [];
}

function units(raw: string): string[] {
  const parsed = matter(raw);
  return [...strings(parsed.data), ...parsed.content.split("\n")];
}

function walk(dir: string): string[] {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const target = path.join(dir, entry.name);
    if (entry.isDirectory()) return walk(target);
    return entry.isFile() && entry.name.endsWith(".mdx") ? [target] : [];
  });
}

const articleCases = bases.flatMap((base) =>
  locales.map((locale) => [base, locale] as const),
);
const targetArticleNames = new Set(
  articleCases.map(([base, locale]) => `${base}${locale}.mdx`),
);
const needs2029 = new Set([
  "kbli-2025-bali-investment-regulatory-framework",
  "kbli-2025-retail-sector-bali-investment-guide",
  "kbli-2025-health-cosmetics-consumer-goods-bali",
  "kbli-2025-health-wellness-medical-tourism-bali-2026",
  "kbli-2025-wholesale-consumer-goods-pharma-cosmetics-bali",
  "kbli-2025-wholesale-consumer-goods-strategic-framework-bali",
  "halal-certificate-bpjph-guide",
]);
const needs2034 = new Set([
  "kbli-2025-health-wellness-medical-tourism-bali-2026",
  "kbli-2025-wholesale-consumer-goods-strategic-framework-bali",
  "halal-certificate-bpjph-guide",
]);
const removesUnsupportedHalalDate =
  "kbli-2025-it-tech-software-cloud-bali-2026";

describe("PP 40/2026 halal dates", () => {
  const languageSamples = [
    [
      "en",
      "Halal certification deadline: October 17, 2026",
      "Since October 17, 2024, medium and large food and beverage businesses must have halal certification",
    ],
    [
      "id",
      "Tenggat sertifikasi halal 17 Oktober 2026",
      "Sertifikasi halal paling lambat 17 Oktober 2028",
    ],
    [
      "it",
      "scadenza halal del 17 ottobre 2026",
      "certificazione halal entro il 17 ottobre 2028",
    ],
    [
      "fr",
      "date limite halal du 17 octobre 2026",
      "certification halal d'ici le 17 octobre 2028",
    ],
    [
      "ru",
      "крайний срок halal сертификации 17 октября 2026 года",
      "халяльная сертификация к 17 октября 2028 года",
    ],
  ] as const;

  it.each(languageSamples)(
    "%s recognises a guilty phrase and spares an innocent phrase",
    (_language, guilty, innocent) => {
      expect(halalDateViolation(guilty)).toBe(true);
      expect(halalDateViolation(innocent)).toBe(false);
    },
  );

  const dateContextSamples = [
    [
      "en",
      "Halal certification deadline: October 17, 2026",
      "On October 17, 2026, the Bali governor signed the new traffic rule",
    ],
    [
      "id",
      "Tenggat sertifikasi halal 17 Oktober 2026",
      "Pada 17 Oktober 2026 gubernur Bali menandatangani aturan lalu lintas",
    ],
    [
      "it",
      "Scadenza halal: 18 ottobre 2026",
      "L'evento si tiene il 18 ottobre 2026 a Ubud",
    ],
    [
      "fr",
      "Date limite halal : 17 octobre 2026",
      "Le gouverneur a signé la règle le 17 octobre 2026",
    ],
    [
      "ru",
      "Срок халяльной сертификации — 17 октября 2026 года",
      "Губернатор подписал правило 17 октября 2026 года",
    ],
  ] as const;

  it.each(dateContextSamples)(
    "%s scopes wrong-day detection to halal context",
    (_language, guilty, innocent) => {
      expect(halalDateViolation(guilty)).toBe(true);
      expect(halalDateViolation(innocent)).toBe(false);
    },
  );

  const allBusinessSamples = [
    [
      "en",
      "Since October 2024, every F&B product must have halal certification",
      "Since October 2024, medium and large F&B businesses must have halal certification",
    ],
    [
      "id",
      "Sejak Oktober 2024, setiap produk makanan wajib bersertifikat halal",
      "Sejak Oktober 2024, usaha menengah wajib bersertifikat halal",
    ],
    [
      "it",
      "Da ottobre 2024, ogni prodotto alimentare richiede la certificazione halal",
      "Da ottobre 2024, le imprese medie richiedono la certificazione halal",
    ],
    [
      "fr",
      "Depuis octobre 2024, tous les produits alimentaires exigent la certification halal",
      "Depuis octobre 2024, les moyennes entreprises exigent la certification halal",
    ],
    [
      "ru",
      "С октября 2024 года для всех продуктов нужна халяльная сертификация",
      "С октября 2024 года для средних предприятий нужна халяльная сертификация",
    ],
  ] as const;

  it.each(allBusinessSamples)(
    "%s rejects all-business 2024 claims and spares phased claims",
    (_language, guilty, innocent) => {
      expect(halalDateViolation(guilty)).toBe(true);
      expect(halalDateViolation(innocent)).toBe(false);
    },
  );

  const structuredSamples = [
    ["en", "### Cosmetics (2026+)", "### Cosmetics (by October 17, 2028)"],
    ["id", "### Kosmetik (2026+)", "### Kosmetik (17 Oktober 2028)"],
    ["it", "### Cosmetici (2026+)", "### Cosmetici (17 ottobre 2028)"],
    ["fr", "### Cosmétiques (2026+)", "### Cosmétiques (17 octobre 2028)"],
    ["ru", "### Косметика (2026+)", "### Косметика (17 октября 2028)"],
  ] as const;

  it.each(structuredSamples)(
    "%s checks 2026 placeholders only in target article structure",
    (_language, guilty, innocent) => {
      expect(halalDateViolation(guilty, true)).toBe(true);
      expect(halalDateViolation(innocent, true)).toBe(false);
      expect(halalDateViolation(guilty)).toBe(false);
    },
  );

  const tableSamples = [
    ["en", "| Cosmetics | 2026 |", "| Cosmetics | 2028 |"],
    ["id", "| Kosmetik | 2026 |", "| Kosmetik | 2028 |"],
    ["it", "| Cosmetici | 2026 |", "| Cosmetici | 2028 |"],
    ["fr", "| Cosmétiques | 2026 |", "| Cosmétiques | 2028 |"],
    ["ru", "| Косметика | 2026 |", "| Косметика | 2028 |"],
  ] as const;

  it.each(tableSamples)(
    "%s checks bare 2026 table cells only in target articles",
    (_language, guilty, innocent) => {
      expect(halalDateViolation(guilty, true)).toBe(true);
      expect(halalDateViolation(innocent, true)).toBe(false);
      expect(halalDateViolation(guilty)).toBe(false);
    },
  );

  it.each([
    "Cosmetics must be halal certified by October 2026",
    "| Halal deadline for traditional medicines + OTC | 17 October 2026 |",
    "enforced by BPJPH PP 39/2021",
    "Since October 17, 2024, all food and beverage businesses must have halal certification",
    "wajib halal sebelum Oktober 2026",
    "sesuai PP 39/2021 tentang jaminan produk halal",
    "la certificazione halal diventa obbligatoria a ottobre 2026",
    "dal 24 ottobre 2024 tutte le imprese devono ottenere la certificazione halal",
    "certification halal obligatoire d'ici octobre 2026",
    "халяльная сертификация к октябрю 2026 года",
  ])("rejects: %s", (sample) => {
    expect(halalDateViolation(sample)).toBe(true);
  });

  it.each([
    "by October 17, 2028",
    "from October 18, 2028",
    "17 ottobre 2029",
    "17 Oktober 2034",
    "до 17 октября 2028 года",
    "Halal Certification 2026",
    "Complete 2026 guide",
    "promulgated on 17 October 2014 (UU 33/2014)",
    "Terakhir diperbarui: 15 Oktober 2026",
    "the June 2026 KBLI transition window",
    "PP 42/2024 as amended by PP 40/2026",
    "Government Regulation 40/2026, promulgated on 14 October 2026",
    "On 17 October 2026 the Bali governor signed the new traffic rule",
    "L'evento si tiene il 18 ottobre 2026 a Ubud",
    "Il 24 ottobre 2024 è stato firmato il decreto",
    'publishedAt: "2026-10-17"',
    "PP 42/2024 replaced PP 39/2021 on halal product assurance",
    "BPJPH announced on 24 October 2026 the new halal phases",
  ])("spares: %s", (sample) => {
    expect(halalDateViolation(sample)).toBe(false);
  });

  it.each(articleCases)(
    "%s%s has no superseded halal date and carries its applicable new dates",
    (base, locale) => {
      const file = path.join(business, `${base}${locale}.mdx`);
      const raw = fs.readFileSync(file, "utf8");
      const values = units(raw);
      expect(values.filter((value) => halalDateViolation(value, true))).toEqual(
        [],
      );

      if (base !== removesUnsupportedHalalDate) {
        expect(
          values.some((value) => entity.test(value) && /2028/u.test(value)),
        ).toBe(true);
      }
      if (needs2029.has(base)) expect(raw).toMatch(/2029/u);
      if (needs2034.has(base)) expect(raw).toMatch(/2034/u);
    },
  );

  it("finds no superseded halal date anywhere in the article corpus", () => {
    const hits = walk(articles).flatMap((file) => {
      const raw = fs.readFileSync(file, "utf8");
      const targetArticle = targetArticleNames.has(path.basename(file));
      return units(raw)
        .filter((value) => halalDateViolation(value, targetArticle))
        .map((value) => `${path.relative(articles, file)}: ${value}`);
    });
    expect(hits, hits.slice(0, 25).join("\n")).toEqual([]);
  });
});
