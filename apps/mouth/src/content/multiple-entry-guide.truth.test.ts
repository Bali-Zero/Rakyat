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
const inventedProcessingRange =
  /\d+\s*[-–]\s*\d+\s*(?:working |business )?(?:days|hari|giorni|jours|дн)/iu;
const pricedMerp =
  /\bMERP\b[^\n.]{0,40}(?:costs?|costa|coûte|стоит|berharga)(?!\p{L})/iu;

const forbidden = [
  /\b(?:USD|EUR)\b/u,
  /\bIDR\s*500[.,]000\b/iu,
  /\bMERP\b[^\n]{0,120}(?:on request|su richiesta|sesuai permintaan|sur demande|по запросу)/iu,
  /(?:single ERP|ERP singolo|ERP tunggal|ERP unique|ERP по отдельности)/iu,
  /(?:60|sixty|enam puluh|sessanta|soixante|шестьдесят)\s*(?:days?|hari|giorni|jours|дн(?:ей|я))\s*(?:per entry|per ingresso|par entr|за въезд|setiap masuk)/iu,
  /\btelex\b/iu,
  inventedProcessingRange,
  pricedMerp,
];

const requiredByLocale: Record<(typeof locales)[number], string[]> = {
  "": [
    "IDR 750,000",
    "IDR 2,300,000",
    "re-entry is automatically included",
    "Investor IDR 55,000,000",
    "costs IDR 800,000, filed from inside Indonesia or from abroad",
    "up to 60 days from the entry stamp",
  ],
  ".id": [
    "IDR 750.000",
    "IDR 2.300.000",
    "masuk kembali otomatis termasuk",
    "Investor IDR 55.000.000",
    "Harganya IDR 800.000, baik diajukan dari dalam Indonesia maupun dari luar negeri",
    "paling lama 60 hari sejak tanda masuk",
  ],
  ".it": [
    "IDR 750.000",
    "IDR 2.300.000",
    "il rientro è incluso automaticamente",
    "Investor IDR 55.000.000",
    "Costa IDR 800.000, sia presentato dall'interno dell'Indonesia sia dall'estero",
    "al massimo 60 giorni dal timbro di ingresso",
  ],
  ".fr": [
    "IDR 750 000",
    "IDR 2 300 000",
    "la rentrée est automatiquement incluse",
    "Investor IDR 55 000 000",
    "coûte IDR 800 000, qu'il soit déposé depuis l'Indonésie ou depuis l'étranger",
    "60 jours au plus à compter du cachet d'entrée",
  ],
  ".ru": [
    "IDR 750 000",
    "IDR 2 300 000",
    "повторный въезд автоматически включен",
    "Investor IDR 55 000 000",
    "стоит IDR 800 000 при подаче как из Индонезии, так и из-за рубежа",
    "не более 60 дней со дня отметки о въезде",
  ],
};

const eightHundred =
  "(?:800(?:[., ]000|K)|eight hundred thousand|delapan ratus ribu|ottocentomila|huit cent mille|восемьсот тысяч)";
const erp =
  "(?:single ERP|ERP singolo|ERP tunggal|ERP unique|ERP по отдельности|ERP)";
// The EPO costs 800,000 too since 2027-01-01. So ERP counts as a word of its own
// (never the end of MERP), and a figure in a later table cell counts only after
// a cell that is the ERP's label, not one that explains it ("ERP: granted...").
const obsoleteErpPrice = new RegExp(
  `\\b${erp}[^\\n|]{0,120}${eightHundred}|${eightHundred}[^\\n|]{0,120}\\b${erp}|\\|[^\\n|:;]*\\b${erp}\\b[^\\n|:;]*\\|[^\\n]*${eightHundred}`,
  "iu",
);
const merpOnRequest =
  /\bMERP\b[^\n]{0,160}(?:on request|quote|su richiesta|sesuai permintaan|sur demande|по запросу)|(?:on request|quote|su richiesta|sesuai permintaan|sur demande|по запросу)[^\n]{0,160}\bMERP\b/iu;
const hasObsoletePricingModel = (text: string) =>
  obsoleteErpPrice.test(text) && merpOnRequest.test(text);

const expected = new Map<string, string>([
  ["A1 Visa-Free Tourism", "0 IDR"],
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
  ["D12 Business Investigation — Extension", "3.500.000 IDR"],
  ["EPO (Exit Permit Only)", "800.000 IDR"],
  ["TSP (Termination Stay Permit)", "800.000 IDR"],
  ["Investor KITAP + MERP", "55.000.000 IDR"],
  ["Dependent KITAP + MERP", "33.000.000 IDR"],
  ["Retirement KITAP + MERP", "45.000.000 IDR"],
]);
const digits = (value: string) => Number(value.replace(/\D/gu, ""));
const price = (name: string) => digits(expected.get(name) ?? "");
const amounts = (text: string) =>
  [...text.matchAll(/IDR\s*(\d{1,3}(?:[.,\s]\d{3})+|\d+)/gu)].map((m) =>
    digits(m[1]),
  );
const allowed = new Set([
  ...[...expected.values()].map(digits),
  3 * price("C1 Tourism"),
  2 * price("C2 Business"),
  8 * price("B1 Visa on Arrival (VOA)"),
]);
const grid: [RegExp, number[]][] = [
  [/^\| \*\*D1 /u, [6_000_000, 8_000_000, 12_900_000]],
  [/^\| \*\*D2 /u, [6_500_000, 9_000_000, 13_000_000]],
  [/^\| \*\*D12 /u, [7_500_000, 10_000_000]],
  [/^\s+- [^\n:]+: C1 IDR/u, [2_300_000, 2_000_000]],
];
// Pasal 81(4)-(5): the 60-day limit excepts pre-investment AND internships.
const sixtyDayRule = /Pasal 81\(3\)-\(5\)|Pasal 81\(5\)\)\s?;/u;
const internship = /internships?|pemagangan|tirocini|stages|стажиров/iu;
// Permenkumham 11/2024 rewrote Pasal 95: no limit of its own for a work trial.
const workTrial =
  /work trials?|uji coba|prove di lavoro|essais de travail|пробн\p{L}+ работ/iu;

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

      for (const pattern of forbidden) expect(raw).not.toMatch(pattern);
      for (const phrase of requiredByLocale[locale])
        expect(raw).toContain(phrase);

      const tableLines = parsed.content
        .split("\n")
        .filter((line) => line.startsWith("|"));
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
    for (const [name, price] of expected) expect(rows.get(name)).toBe(price);

    for (const locale of locales) {
      const raw = fs.readFileSync(
        path.join(immigration, `${slug}${locale}.mdx`),
        "utf8",
      );
      expect(amounts(raw).filter((amount) => !allowed.has(amount))).toEqual([]);
      const businessVisa = raw.slice(
        raw.search(/^3\. \*\*[^\n]*C2[^\n]*\*\*/mu),
      );
      expect(amounts(businessVisa)[0]).toBe(price("C2 Business"));
      for (const [row, prices] of grid) {
        const line = raw.split("\n").find((candidate) => row.test(candidate));
        expect(amounts(line ?? "")).toEqual(prices);
      }
    }
  });

  it.each(locales)(
    "%s names the internship exception beside the 60-day limit",
    (locale) => {
      const lines = fs
        .readFileSync(path.join(immigration, `${slug}${locale}.mdx`), "utf8")
        .split("\n")
        .filter(
          (line) => sixtyDayRule.test(line) && !line.includes("answerSnippet"),
        );
      expect(lines).toHaveLength(2);
      for (const line of lines) {
        const beforeLimit = line.split(
          /\(Pasal 81\(3\)-\(5\)|Pasal 81\(5\)/u,
        )[0];
        expect(beforeLimit).toMatch(internship);
        expect(line).not.toMatch(workTrial);
      }
    },
  );

  it("rejects the guilty mutations reported by PRICE-3", () => {
    expect(
      amounts("   - Price: C1 IDR 2,000,000; C6 IDR 2,300,000"),
    ).not.toEqual(grid[3][1]);
    expect(
      amounts(
        "| **D1 Tourism** | IDR 6,000,000 | IDR 8,000,000 | IDR 13,900,000 |",
      ),
    ).not.toEqual(grid[0][1]);
    expect(
      amounts(
        "| **D2 Бизнес** | IDR 1 000 000 | IDR 2 000 000 | IDR 13 000 000 |",
      ),
    ).not.toEqual(grid[1][1]);
    expect(
      pricedMerp.test(
        "A 1-year MERP costs IDR 2,000,000 and each re-entry permit must be bought before travel.",
      ),
    ).toBe(true);
    expect(
      inventedProcessingRange.test(
        "Processing takes 5-10 working days and an extension up to 12 months.",
      ),
    ).toBe(true);
  });

  it("scans the complete article corpus for unassigned copies of the obsolete model", () => {
    const unexpected = walk(articles)
      .filter((file) => hasObsoletePricingModel(fs.readFileSync(file, "utf8")))
      .map((file) => path.relative(articles, file));
    expect(unexpected).toEqual([]);
  });

  it.each([
    [
      "en",
      "Processing takes 5-10 working days.",
      "Immigration completes issuance within 4 working days.",
    ],
    [
      "id",
      "Proses memakan waktu 5-10 hari.",
      "Penerbitan selesai paling lama 4 hari kerja.",
    ],
    [
      "it",
      "Il rilascio richiede 5-10 giorni.",
      "Il rilascio avviene entro 4 giorni lavorativi.",
    ],
    [
      "fr",
      "Le traitement prend 5-10 jours.",
      "La délivrance prend 4 jours ouvrables au plus.",
    ],
    [
      "ru",
      "Оформление занимает 5-10 дней.",
      "Выдача занимает не более 4 рабочих дней.",
    ],
  ])(
    "detects a guilty and spares an innocent invented-duration %s sentence",
    (_language, guilty, innocent) => {
      expect(inventedProcessingRange.test(guilty)).toBe(true);
      expect(inventedProcessingRange.test(innocent)).toBe(false);
    },
  );

  it.each([
    [
      "en",
      "A 1-year MERP costs IDR 2,000,000.",
      "KITAP bundles include the MERP with no separate fee.",
    ],
    [
      "id",
      "MERP 1 tahun berharga IDR 2.000.000.",
      "Paket KITAP termasuk MERP tanpa biaya terpisah.",
    ],
    [
      "it",
      "Il MERP di 1 anno costa IDR 2.000.000.",
      "I pacchetti KITAP includono il MERP senza costo separato.",
    ],
    [
      "fr",
      "Le MERP d'un an coûte IDR 2 000 000.",
      "Les forfaits KITAP incluent le MERP sans frais séparés.",
    ],
    [
      "ru",
      "Годовой MERP стоит IDR 2 000 000.",
      "Пакеты KITAP включают MERP без отдельной платы.",
    ],
  ])(
    "detects a guilty and spares an innocent priced-MERP %s sentence",
    (_language, guilty, innocent) => {
      expect(pricedMerp.test(guilty)).toBe(true);
      expect(pricedMerp.test(innocent)).toBe(false);
    },
  );

  it("tells the ERP's own table row from the EPO price beside it", () => {
    const row = (cells: string) => `${cells}\nMERP: price on request`;
    for (const guilty of [
      "| ERP | Immigration office | IDR 800,000 |",
      "| **ERP (single)** | - | IDR 800K |",
      "| Service | Single ERP | IDR 800,000 |",
      "Fees: IDR 800,000 for EPO and IDR 800,000 for ERP",
    ])
      expect(hasObsoletePricingModel(row(guilty))).toBe(true);
    for (const innocent of [
      "| **Cost** | ERP: granted with the KITAS/KITAP; MERP: on request | IDR 800,000 |",
      "EPO IDR 800K for final departure, MERP price on request.",
    ])
      expect(hasObsoletePricingModel(row(innocent))).toBe(false);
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
