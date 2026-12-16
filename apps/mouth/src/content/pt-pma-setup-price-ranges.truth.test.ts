import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: apps/backend-rag/backend/data/bali_zero_official_prices_2026.json,
// services.company_services."New Company (PT PMA)".price = "25.000.000 IDR"
// (notarial deed + BKPM/OSS registration + tax ID). The setup price is ONE flat
// number; articles that quoted a range (15-30M, 25-50M, 30-50M, 18-50M, 18M) or
// the USD 3,500-5,000 figure contradicted it. The border-runs Investor KITAS
// total is the sum of its rows, so it follows the row (IDR 25M is about USD 1,600 at the 15,400 IDR/USD the site states in
// visa-overstay-penalties-indonesia-guide, so the USD is only approximate).
const articles = path.join(process.cwd(), "src/content/articles");

const wrong: Record<string, RegExp> = {
  // BKPM registration line of the tech-founder checklist
  bkpmRange: /BKPM[^\n]{0,40}?(?:25M-50M|25-50 juta|18-50 млн)/,
  // Russian "creation cost ~18 млн"
  ruStale: /создания:?\s*~?18 млн/,
  // future-proofing: new-PT-PMA bullet
  newPtPmaRange: /PT PMA[^\n]{0,24}Rp 30M\s*-\s*Rp 50M/,
  // establishment cost bullets of the immigration guides
  estRange:
    /PT PMA[^\n]{0,40}15\s?(?:-|–|à)\s?30\s+(?:million|milioni|juta|миллионов)/i,
  // border-runs row and its derived total
  usdRow: /PT PMA[^|\n]*\|\s*(?:\$\s?)?3[ ,.]?500\b/,
  usdTotal: /\b6[ ,.]000\b[^\n]{0,8}\b8[ ,.]800\b/,
};

const spec: { file: string; right: RegExp[] }[] = [
  {
    file: "business/kbli-2025-it-tech-software-cloud-bali-2026.mdx",
    right: [/BKPM registration — IDR 25M total setup cost/],
  },
  {
    file: "business/kbli-2025-it-tech-software-cloud-bali-2026.id.mdx",
    right: [/pendaftaran BKPM — biaya setup total Rp 25 juta/],
  },
  {
    file: "business/kbli-2025-it-tech-software-cloud-bali-2026.it.mdx",
    right: [/registrazione BKPM — costo totale setup IDR 25M\b(?!\s*-)/],
  },
  {
    file: "business/kbli-2025-it-tech-software-cloud-bali-2026.ru.mdx",
    right: [
      /Стоимость создания: ~25 млн IDR\./,
      /Стоимость создания ~25 млн IDR,/,
      /регистрация BKPM — общая стоимость создания 25 млн IDR/,
    ],
  },
  {
    file: "business/kbli-2025-future-proofing-flexibility.mdx",
    right: [/New PT PMA setup: Rp 25M \(/],
  },
  {
    file: "business/kbli-2025-future-proofing-flexibility.id.mdx",
    right: [/Pendirian PT PMA baru: Rp 25 juta \(/],
  },
  {
    file: "business/kbli-2025-future-proofing-flexibility.it.mdx",
    right: [/nuova PT PMA: Rp 25M \(/],
  },
  {
    file: "business/kbli-2025-future-proofing-flexibility.ru.mdx",
    right: [/новой PT PMA: Rp 25M \(/],
  },
  {
    file: "immigration/kitas-side-business-freelance.mdx",
    right: [/PT PMA establishment \(IDR 25 million\)/],
  },
  {
    file: "immigration/kitas-side-business-freelance.it.mdx",
    right: [/Costituzione PT PMA \(IDR 25 milioni\)/],
  },
  {
    file: "immigration/kitas-side-business-freelance.fr.mdx",
    right: [/Création d'une PT PMA \(25 millions IDR\)/],
  },
  {
    file: "immigration/spouse-dependent-work-rights.mdx",
    right: [/PT PMA establishment \(if new\): IDR 25 million/],
  },
  {
    file: "immigration/spouse-dependent-work-rights.id.mdx",
    right: [/Pendirian PT PMA \(jika baru\): IDR 25 juta/],
  },
  {
    file: "immigration/spouse-dependent-work-rights.it.mdx",
    right: [/PT PMA \(se nuova\): IDR 25 milioni/],
  },
  {
    file: "immigration/spouse-dependent-work-rights.fr.mdx",
    right: [/PT PMA \(si nouvelle\) : 25 millions IDR/],
  },
  {
    file: "immigration/spouse-dependent-work-rights.ru.mdx",
    right: [/PT PMA \(если новая\): IDR 25 миллионов/],
  },
  // the IDR list price is the authoritative figure of the border-runs row;
  // the USD beside it and the totals are approximations (~)
  ...(
    [
      ["", /PT PMA company\s*\|\s*IDR 25M \(~\$1,600\)/],
      [".id", /PT PMA\s*\|\s*IDR 25 juta \(~\$1,600\)/],
      [".it", /PT PMA\s*\|\s*IDR 25 milioni \(~\$1,600\)/],
      [".fr", /PT PMA\s*\|\s*25 millions IDR \(~1 600 \$\)/],
      [".ru", /PT PMA\s*\|\s*25 млн IDR \(~\$1,600\)/],
    ] as [string, RegExp][]
  ).map(([l, row]) => ({
    file: `immigration/border-runs-indonesia-reality-check-2026${l}.mdx`,
    right: [row, /~\s?\$?\s?4[ ,.]100\b[^\n]{0,8}\b5[ ,.]400\b/],
  })),
];

describe("PT PMA setup price guards", () => {
  it.each([
    [
      "bkpmRange",
      "5. Indonesian corporate notary + BKPM registration — IDR 25M-50M total setup cost",
    ],
    [
      "bkpmRange",
      "5. Notaris korporasi + pendaftaran BKPM — biaya setup total Rp 25-50 juta",
    ],
    ["ruStale", "Стоимость создания: ~18 млн IDR."],
    [
      "newPtPmaRange",
      "- New PT PMA setup: Rp 30M - Rp 50M (but you get a clean slate)",
    ],
    ["estRange", "- PT PMA establishment (if new): IDR 15-30 million"],
    [
      "estRange",
      "**Coût :** Création d'une PT PMA (15 à 30 millions IDR) plus",
    ],
    ["usdRow", "| Set up PT PMA company    | $3,500 - $5,000     |"],
    ["usdRow", "| Créer une société PT PMA    | 3 500 $ - 5 000 $     |"],
    ["usdTotal", "| **TOTAL for 12+ months** | **$6,000 - $8,800** |"],
    ["usdTotal", "Coût total de 6 000 à 8 800 $ pour la première année"],
  ])("%s rejects: %s", (key, sample) =>
    expect(wrong[key].test(sample)).toBe(true),
  );

  it.each([
    ["bkpmRange", "BKPM registration — IDR 25M total setup cost"],
    ["bkpmRange", "Indonesian corporate notary + BKPM registration — IDR 25M"],
    ["ruStale", "Стоимость создания: ~25 млн IDR."],
    ["newPtPmaRange", "OJK license (Rp 50M+ capital), ongoing compliance"],
    ["newPtPmaRange", "New PT PMA setup: Rp 25M (but you get a clean slate)"],
    ["estRange", "- Agent service fees: IDR 15-25 million"],
    ["estRange", "- KITAS application fees: IDR 2-5 million"],
    ["estRange", "- PT PMA establishment (if new): IDR 25 million"],
    ["usdRow", "| Investor KITAS (1 year)  | $2,000 - $3,000     |"],
    ["usdRow", "| Set up PT PMA company    | IDR 25M (~$1,600)   |"],
    [
      "usdTotal",
      "- **Proof of funds requests** - bank statements showing $3,000-5,000",
    ],
    ["usdTotal", "| **TOTAL for 12+ months** | **~$4,100 - $5,400** |"],
  ])("%s spares: %s", (key, sample) =>
    expect(wrong[key].test(sample)).toBe(false),
  );

  it.each(spec.map((s) => [s.file, s] as const))(
    "%s carries the catalogue price",
    (_name, s) => {
      const raw = fs.readFileSync(path.join(articles, s.file), "utf8");
      for (const [key, re] of Object.entries(wrong)) {
        expect(re.test(raw), `wrong claim ${key}`).toBe(false);
      }
      for (const re of s.right) {
        expect(re.test(raw), `missing ${re}`).toBe(true);
      }
    },
  );
});
