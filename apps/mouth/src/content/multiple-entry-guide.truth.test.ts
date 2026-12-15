import fs from "node:fs";
import path from "node:path";
import matter from "gray-matter";
import { describe, expect, it } from "vitest";

// Source of record: apps/backend-rag/backend/data/bali_zero_official_prices_2026.json
// (version 2026.1, effective 2026-01-01) and the primary-law references carried
// by the article. ARTICLES_TEST_DIR points these checks at a pre-fix corpus for
// the required RED proof; by default the live article corpus is scanned.
const articles = process.env.ARTICLES_TEST_DIR
  ? path.resolve(process.env.ARTICLES_TEST_DIR)
  : path.join(process.cwd(), "src/content/articles");
const immigration = path.join(articles, "immigration");
const slug = "multiple-entry-vs-single-entry-visa-indonesia";
const locales = ["", ".id", ".it", ".fr", ".ru"] as const;

const forbidden = [
  /\b(?:USD|EUR)\b/u,
  /\bIDR\s*500[.,]000\b/iu,
  /\bMERP\b[^\n]{0,120}(?:on request|su richiesta|sesuai permintaan|sur demande|по запросу)/iu,
  /(?:single ERP|ERP singolo|ERP tunggal|ERP unique|ERP по отдельности)/iu,
  /(?:60|sixty|enam puluh|sessanta|soixante|шестьдесят)\s*(?:days?|hari|giorni|jours|дн(?:ей|я))\s*(?:per entry|per ingresso|par entr|за въезд|setiap masuk)/iu,
  /\btelex\b/iu,
];

const requiredByLocale: Record<(typeof locales)[number], string[]> = {
  "": [
    "IDR 750,000",
    "IDR 2,300,000",
    "re-entry is automatically included",
    "Investor IDR 55,000,000",
    "costs IDR 700,000",
    "costs IDR 800,000",
    "up to 60 days from the entry stamp",
  ],
  ".id": [
    "IDR 750.000",
    "IDR 2.300.000",
    "masuk kembali otomatis termasuk",
    "Investor IDR 55.000.000",
    "berharga IDR 700.000",
    "berharga IDR 800.000",
    "paling lama 60 hari sejak tanda masuk",
  ],
  ".it": [
    "IDR 750.000",
    "IDR 2.300.000",
    "il rientro è incluso automaticamente",
    "Investor IDR 55.000.000",
    "costa IDR 700.000",
    "costa IDR 800.000",
    "al massimo 60 giorni dal timbro di ingresso",
  ],
  ".fr": [
    "IDR 750 000",
    "IDR 2 300 000",
    "la rentrée est automatiquement incluse",
    "Investor IDR 55 000 000",
    "coûte IDR 700 000",
    "coûte IDR 800 000",
    "60 jours au plus à compter du cachet d'entrée",
  ],
  ".ru": [
    "IDR 750 000",
    "IDR 2 300 000",
    "повторный въезд автоматически включен",
    "Investor IDR 55 000 000",
    "стоит IDR 700 000",
    "стоит IDR 800 000",
    "не более 60 дней со дня отметки о въезде",
  ],
};

const eightHundred =
  "(?:800(?:[., ]000|K)|eight hundred thousand|delapan ratus ribu|ottocentomila|huit cent mille|восемьсот тысяч)";
const erp =
  "(?:single ERP|ERP singolo|ERP tunggal|ERP unique|ERP по отдельности|ERP)";
const obsoleteErpPrice = new RegExp(
  `${erp}[^\\n]{0,120}${eightHundred}|${eightHundred}[^\\n]{0,120}${erp}`,
  "iu",
);
const merpOnRequest =
  /\bMERP\b[^\n]{0,160}(?:on request|quote|su richiesta|sesuai permintaan|sur demande|по запросу)|(?:on request|quote|su richiesta|sesuai permintaan|sur demande|по запросу)[^\n]{0,160}\bMERP\b/iu;
const hasObsoletePricingModel = (text: string) =>
  obsoleteErpPrice.test(text) && merpOnRequest.test(text);

function walk(dir: string): string[] {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const target = path.join(dir, entry.name);
    if (entry.isDirectory()) return walk(target);
    return entry.isFile() && entry.name.endsWith(".mdx") ? [target] : [];
  });
}

function objects(value: unknown): Record<string, unknown>[] {
  if (Array.isArray(value)) return value.flatMap(objects);
  if (!value || typeof value !== "object") return [];
  const object = value as Record<string, unknown>;
  return [object, ...Object.values(object).flatMap(objects)];
}

describe("multiple-entry guide follows the 2026 price list", () => {
  for (const locale of locales) {
    it(`${locale || ".en"} removes the old pricing model and carries the sourced replacement`, () => {
      const raw = fs.readFileSync(
        path.join(immigration, `${slug}${locale}.mdx`),
        "utf8",
      );
      const parsed = matter(raw);

      expect(parsed.data.updatedAt).toBe("2026-12-15");
      for (const pattern of forbidden) expect(raw).not.toMatch(pattern);
      for (const phrase of requiredByLocale[locale])
        expect(raw).toContain(phrase);

      const tableLines = parsed.content
        .split("\n")
        .filter((line) => line.startsWith("|"));
      expect(tableLines).toHaveLength(10);
      for (const line of tableLines) {
        expect(line.split("|").slice(1, -1)).toHaveLength(4);
      }
    });
  }

  it("binds every published price to the 2026 price-list rows", () => {
    const priceList = JSON.parse(
      fs.readFileSync(
        path.join(
          __dirname,
          "../../../backend-rag/backend/data/bali_zero_official_prices_2026.json",
        ),
        "utf8",
      ),
    ) as unknown;
    const rows = new Map(
      objects(priceList)
        .filter(
          (row): row is Record<string, string> =>
            typeof row.name === "string" && typeof row.price === "string",
        )
        .map((row) => [row.name, row.price]),
    );
    const expected = new Map([
      ["B1 Visa on Arrival (VOA)", "750.000 IDR"],
      ["B1 Visa on Arrival — Extension (+30 days)", "850.000 IDR"],
      ["C1 Tourism", "2.300.000 IDR"],
      ["C1 Tourism — Extension (+60 days)", "1.700.000 IDR"],
      ["C6 Social Activity", "2.000.000 IDR"],
      ["C2 Business", "3.600.000 IDR"],
      ["D1 Tourism (1 Year)", "6.000.000 IDR"],
      ["D1 Tourism (2 Years)", "8.000.000 IDR"],
      ["D1 Tourism (5 Years)", "12.900.000 IDR"],
      ["D2 Business (1 Year)", "6.500.000 IDR"],
      ["D2 Business (2 Years)", "9.000.000 IDR"],
      ["D2 Business (5 Years)", "13.000.000 IDR"],
      ["D12 Business Investigation (1 Year)", "7.500.000 IDR"],
      ["D12 Business Investigation (2 Years)", "10.000.000 IDR"],
      ["D12 Business Investigation — Extension", "3.750.000 IDR"],
      ["EPO (Exit Permit Only)", "700.000 IDR"],
      ["TSP (Termination Stay Permit)", "800.000 IDR"],
    ]);
    for (const [name, price] of expected) expect(rows.get(name)).toBe(price);
  });

  it("scans the complete article corpus for unassigned copies of the obsolete model", () => {
    const namedLeads =
      /(?:^|\/)(?:exit-reentry-permits|stm-exit-reentry-permit-guide)(?:\.(?:id|it|fr|ru))?\.mdx$/u;
    const unexpected = walk(articles)
      .filter((file) => !namedLeads.test(file))
      .filter((file) => hasObsoletePricingModel(fs.readFileSync(file, "utf8")))
      .map((file) => path.relative(articles, file));
    expect(unexpected).toEqual([]);
  });

  it.each([
    [
      "en",
      "A single ERP costs eight hundred thousand rupiah per exit; MERP price on request.",
      "The offshore exit permit only costs IDR 800,000; re-entry is automatically included.",
    ],
    [
      "id",
      "ERP tunggal berharga delapan ratus ribu rupiah per keluar; harga MERP sesuai permintaan.",
      "Exit permit only dari luar negeri berharga IDR 800.000; masuk kembali otomatis termasuk.",
    ],
    [
      "it",
      "L'ERP singolo costa ottocentomila rupie per uscita; MERP su richiesta.",
      "L'exit permit only dall'estero costa IDR 800.000; il rientro è incluso automaticamente.",
    ],
    [
      "fr",
      "L'ERP unique coûte huit cent mille roupies par sortie ; MERP sur demande.",
      "L'exit permit only depuis l'étranger coûte IDR 800 000 ; la rentrée est automatiquement incluse.",
    ],
    [
      "ru",
      "ERP по отдельности стоит восемьсот тысяч рупий за выезд; MERP по запросу.",
      "Exit permit only из-за рубежа стоит IDR 800 000; повторный въезд автоматически включен.",
    ],
  ])(
    "detects a guilty and spares an innocent %s sentence",
    (_language, guilty, innocent) => {
      expect(hasObsoletePricingModel(guilty)).toBe(true);
      expect(hasObsoletePricingModel(innocent)).toBe(false);
    },
  );
});
