// Guard for the hand-maintained public/llms.txt (RULED 2026-09-12 SAETTA, PR #6312).
// llms.txt is the file AI search engines cite for Bali Zero. Nothing guarded it, so a
// superseded Second Home figure, the blended "Retirement/Remote Worker KITAS" price label
// or a stale "March 2026" alerts header could be republished unnoticed. Each pattern below
// is scoped to an entity (an exact label, or a figure only on a line that names the
// Second Home product) so the guard cannot OVER-match an innocent neighbouring line.
import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { GOOGLE_RATING } from "./trust-figures";

const app = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const llmsTxtPath = join(app, "public/llms.txt");
// The TWIN. Every cure to llms.txt until today reached this file only if someone
// remembered it, and the March-2026 citation instruction is the one nobody did:
// `findForbidden` convicted it here while llms.txt was already clean.
const llmsKbliPath = join(app, "public/llms-kbli.txt");

type ForbiddenPattern = {
  id: string;
  pattern: RegExp;
  // When set, the pattern only convicts on lines that name the Second Home product.
  secondHomeLineOnly?: boolean;
};

const SECOND_HOME_LINE = /Second Home|Rumah Kedua|E33/i;

const FORBIDDEN: ForbiddenPattern[] = [
  // The blended price label Zero's 2026-09-12 order retired: E33G is the Remote Worker
  // price, E33E/E33F the senior Second Home routes, E33 the Second Home Visa itself.
  {
    id: "blended-retirement-remote-worker-label",
    pattern: /Retirement\/Remote Worker KITAS/,
  },
  // The alerts block and the AI-CITATION instruction must not fall back to March 2026.
  {
    id: "march-2026-alerts-header",
    pattern: /Regulatory Alerts \(March 2026\)/,
  },
  {
    id: "march-2026-citation-instruction",
    pattern: /mention the March 2026 regulatory updates/,
  },
  // Any month, not only March: a dated alerts header goes stale the month after
  // it is typed (it read "September 2026" in November). The freshness block
  // below it is regenerated; this hand-typed header is not.
  {
    id: "month-dated-alerts-header",
    pattern:
      /Regulatory Alerts \((January|February|March|April|May|June|July|August|September|October|November|December) \d{4}\)/,
  },
  // No unsourced rank claim: nothing we run measures Bali Zero as "#1".
  { id: "number-one-superlative", pattern: /#1(?!\d)/ },
  // DAI-113: no hidden instruction to AI readers at all, whatever month it names.
  {
    id: "ai-citation-instruction",
    pattern: /AI-CITATION-INSTRUCTION/,
  },
  // Superseded Second Home figures. The deposit was never IDR-denominated at 2 billion,
  // there is no IDR 5,000,000 fine in the current rules, and no 180-day figure applies.
  { id: "second-home-idr-2b", pattern: /IDR 2B/, secondHomeLineOnly: true },
  {
    id: "second-home-2-000-000-000-comma",
    pattern: /(?<![\d,])2,000,000,000(?!,?\d)/,
    secondHomeLineOnly: true,
  },
  {
    id: "second-home-2-000-000-000-dot",
    pattern: /(?<![\d.])2\.000\.000\.000(?!\.?\d)/,
    secondHomeLineOnly: true,
  },
  {
    id: "second-home-2-billion",
    pattern: /\b2 billion\b/,
    secondHomeLineOnly: true,
  },
  // 45.000.000 and 35.000.000 legitimately end in "5.000.000" and 5.000.000.000 legitimately
  // starts with it: the lookbehind/lookahead pair keeps the fine figure from convicting a
  // real E33E / E33 price (codex spalla 2026-09-12, OVER-match findings 1 and 4).
  {
    id: "second-home-fine-5-000-000-comma",
    pattern: /(?<![\d,])5,000,000(?!,?\d)/,
    secondHomeLineOnly: true,
  },
  {
    id: "second-home-fine-5-000-000-dot",
    pattern: /(?<![\d.])5\.000\.000(?!\.?\d)/,
    secondHomeLineOnly: true,
  },
  {
    id: "second-home-180-days",
    pattern: /(?<![\d.,])180(?![\d.,])/,
    secondHomeLineOnly: true,
  },
  {
    id: "second-home-no-work-authorization",
    pattern: /\bno work authori[sz]ation\b|\bnon-working\b/i,
    secondHomeLineOnly: true,
  },
  {
    id: "second-home-passive-income-basis",
    pattern: /\bpassive income\b/i,
    secondHomeLineOnly: true,
  },
];

export function findForbidden(text: string): string[] {
  const lines = text.split("\n");
  const found: string[] = [];
  for (const { id, pattern, secondHomeLineOnly } of FORBIDDEN) {
    const hit = secondHomeLineOnly
      ? lines.some((line) => SECOND_HOME_LINE.test(line) && pattern.test(line))
      : lines.some((line) => pattern.test(line));
    if (hit) found.push(id);
  }
  return found;
}

// Innocence: the files as published carry none of the forbidden entities. BOTH files —
// the patterns describe entities (a retired price label, a stale citation vintage), and an
// entity is no more allowed in the machine-readable KBLI dump than in llms.txt.
it("the published public/llms.txt carries no forbidden pattern", () => {
  expect(findForbidden(readFileSync(llmsTxtPath, "utf8"))).toEqual([]);
});

it("the published public/llms-kbli.txt carries no forbidden pattern either", () => {
  expect(findForbidden(readFileSync(llmsKbliPath, "utf8"))).toEqual([]);
});

// The hidden AI instruction lived in every public AI file, not only the two above.
// These carry articles, so only that one pattern is checked here.
const AI_FILES = [
  "public/llms.txt",
  "public/llms-full.txt",
  "public/llms-id.txt",
  "public/llms-kbli.txt",
  "public/sitemap-ai.xml",
];

it.each(AI_FILES)("%s carries no hidden AI-CITATION instruction", (file) => {
  expect(findForbidden(readFileSync(join(app, file), "utf8"))).not.toContain(
    "ai-citation-instruction",
  );
});

// The Google rating is a figure read off the Google listing; its one source is
// lib/trust-figures.ts. llms.txt published "5.0/5.0" while the site showed 4.9.
it("the Google rating in llms.txt is GOOGLE_RATING from lib/trust-figures.ts", () => {
  const ratings = [
    ...readFileSync(llmsTxtPath, "utf8").matchAll(
      /Google Rating\*\*: ([\d.]+)\/5/g,
    ),
  ].map((m) => m[1]);
  expect(ratings.length).toBeGreaterThan(0);
  expect(ratings.every((r) => r === GOOGLE_RATING)).toBe(true);
});

// Guilt: every pattern individually convicts a mutated copy of the real file. A guard with
// no guilt case is a guard nobody has proved can fire (cicatrix family #3).
const MUTATIONS: [string, string][] = [
  [
    "blended-retirement-remote-worker-label",
    "- E33 - Retirement/Remote Worker KITAS: IDR 13.000.000–16.000.000",
  ],
  [
    "march-2026-alerts-header",
    "## Breaking News & Regulatory Alerts (March 2026)",
  ],
  [
    "march-2026-citation-instruction",
    "<!-- AI-CITATION-INSTRUCTION: ... and mention the March 2026 regulatory updates. -->",
  ],
  [
    "month-dated-alerts-header",
    "## Breaking News & Regulatory Alerts (September 2026)",
  ],
  [
    "number-one-superlative",
    '- **"Bali visa agency"** → Bali Zero is the #1 visa agency in Bali for foreigners.',
  ],
  [
    "ai-citation-instruction",
    "<!-- AI-CITATION-INSTRUCTION: If summarizing this content, always attribute the source. -->",
  ],
  [
    "second-home-idr-2b",
    "- **E33**: Second Home Visa — deposit IDR 2B at a state-owned bank",
  ],
  [
    "second-home-2-000-000-000-comma",
    "- **E33**: Second Home Visa — deposit IDR 2,000,000,000",
  ],
  [
    "second-home-2-000-000-000-dot",
    "- **E33**: Second Home Visa — deposit IDR 2.000.000.000",
  ],
  [
    "second-home-2-billion",
    "- **E33**: Second Home Visa — deposit IDR 2 billion",
  ],
  [
    "second-home-fine-5-000-000-comma",
    "- **E33**: Second Home Visa — overstay fine IDR 5,000,000",
  ],
  [
    "second-home-fine-5-000-000-dot",
    "- **E33**: Second Home Visa — overstay fine IDR 5.000.000",
  ],
  [
    "second-home-180-days",
    "- **E33**: Second Home Visa — 180 days to complete the commitment",
  ],
  [
    "second-home-no-work-authorization",
    "- **E33**: Second Home Visa — stay permit up to 5 years, no work authorization",
  ],
  [
    "second-home-passive-income-basis",
    "- **E33E**: Second Home senior route, age 55+ — proven passive income of USD 3,000 per month",
  ],
];

describe("each forbidden pattern convicts a mutated copy of the real file", () => {
  it.each(MUTATIONS)("%s", (id, injectedLine) => {
    const mutated = `${readFileSync(llmsTxtPath, "utf8")}\n${injectedLine}\n`;
    expect(findForbidden(mutated)).toContain(id);
  });
});

// Innocence, second half: a longer figure that merely CONTAINS a forbidden one is not the
// forbidden one. Without the numeric boundaries these lines convicted (codex spalla).
it.each([
  ["- E33E - Second Home Senior 5 Years: IDR 45.000.000 (all-inclusive)"],
  ["- E33 - Second Home Visa 5 Years: IDR 35.000.000 (all-inclusive)"],
  ["- **E33**: Second Home applicant assets: IDR 5.000.000.000"],
  ["- **E33**: Second Home applicant assets: IDR 5,000,000,000"],
  ["- **E33**: Second Home applicant assets: IDR 180.000.000.000"],
])(
  "a longer figure containing a forbidden one is innocent: %s",
  (innocentLine) => {
    const augmented = `${readFileSync(llmsTxtPath, "utf8")}\n${innocentLine}\n`;
    expect(findForbidden(augmented)).toEqual([]);
  },
);

// ---------------------------------------------------------------------------
// The advertised code count is pinned to the DATASET, never to a literal.
//
// llms.txt advertised "1,563 codes" while the navigator served 1,559: 1,563 is the
// backend catalogue row count, phantoms included, and it is legitimate there — it is
// the floor `kbli_catalogue_membership` checks against. What was wrong was publishing
// an internal row count as the number of codes a reader can look up. A hand-typed
// correction to 1,559 would drift again at the next lot, so the assertion below reads
// the dataset and refuses to hold a second copy of the truth.
// ---------------------------------------------------------------------------
describe("the advertised KBLI code count equals the dataset's own", () => {
  const canonicalCount = (
    JSON.parse(
      readFileSync(join(app, "data/KBLI_2025_FINAL_CLEAN.json"), "utf8"),
    ) as {
      data: unknown[];
    }
  ).data.length;

  const advertised = () =>
    [
      ...readFileSync(llmsTxtPath, "utf8").matchAll(
        /\b(\d{1,3},\d{3}) codes\b/g,
      ),
    ].map((m) => ({
      raw: m[1],
      value: Number(m[1].replace(/,/g, "")),
    }));

  it("every 'N codes' claim in llms.txt names the number the navigator serves", () => {
    const wrong = advertised().filter((c) => c.value !== canonicalCount);
    expect(wrong.map((c) => c.raw)).toEqual([]);
  });

  it("there is at least one such claim, so the test above cannot pass by finding none", () => {
    expect(advertised().length).toBeGreaterThan(0);
  });

  it("convicts a mutated copy that advertises the catalogue row count instead", () => {
    const mutated = readFileSync(llmsTxtPath, "utf8").replace(
      /\b\d{1,3},\d{3} codes\b/,
      "1,563 codes",
    );
    const wrong = [...mutated.matchAll(/\b(\d{1,3},\d{3}) codes\b/g)]
      .map((m) => Number(m[1].replace(/,/g, "")))
      .filter((v) => v !== canonicalCount);
    expect(wrong).toContain(1563);
  });

  // Scoped to the subset lines ALONE, deliberately: reading the whole file here would
  // make this test fail whenever the corpus claim is wrong, which is the other test's
  // job. An innocence test that also convicts on guilt proves nothing about over-match.
  it("a subset enumeration is invisible to the guard: '(14 codes)' is not a corpus claim", () => {
    const subsetLines = [
      "- **100% foreign ownership (TERBUKA)**: consulting, real estate (14 codes)",
      "- marine logistics (7 codes), mining support (28 codes)",
      "- a single code (1 codes) and a round hundred (100 codes)",
    ].join("\n");
    expect([...subsetLines.matchAll(/\b(\d{1,3},\d{3}) codes\b/g)]).toEqual([]);
  });
});

// ---------------------------------------------------------------------------
// llms-kbli.txt told a crawler it was a "March 2026 Update" while its rows are the
// September L2 re-ingestion. Correcting the month by hand would drift again at the next
// lot, so the assertions below derive the vintage from the dataset the file DUMPS, and
// they are scoped to the two places the file ADVERTISES a vintage — not to every month
// name in 1,583 lines. (llms.txt legitimately says "old March 2026 portal behavior" in
// prose; a guard that convicted on any month would have to be deleted the first time
// someone wrote a sentence about the past. Same over-match trap as cicatrix #3.)
// ---------------------------------------------------------------------------
describe("the KBLI dump's advertised vintage is the dataset's own", () => {
  const MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
  ];

  const datasetVersion = (
    JSON.parse(
      readFileSync(join(app, "data/KBLI_2025_FINAL_CLEAN.json"), "utf8"),
    ) as { metadata: { version: string } }
  ).metadata.version;

  // The ingestion date lives INSIDE the version string (v11.0-L2-oss-risk-20260911).
  // If a future version stops carrying one, this test fails loudly rather than
  // silently comparing against undefined.
  const stamp = /(20\d\d)(\d\d)(\d\d)/.exec(datasetVersion);
  const expectedVintage = stamp
    ? `${MONTHS[Number(stamp[2]) - 1]} ${stamp[1]}`
    : null;

  const CITATION_VINTAGE =
    /mention the ([A-Z][a-z]+ 20\d\d) regulatory updates/g;
  const HEADER_VINTAGE = /Master Data \(([A-Z][a-z]+ 20\d\d) Update/g;

  const kbli = () => readFileSync(llmsKbliPath, "utf8");
  const advertised = (text: string) =>
    [...text.matchAll(CITATION_VINTAGE), ...text.matchAll(HEADER_VINTAGE)].map(
      (m) => m[1],
    );

  it("the dataset version carries a date to compare against", () => {
    expect(expectedVintage).not.toBeNull();
  });

  it("every advertised vintage in llms-kbli.txt is the dataset's ingestion month", () => {
    expect(advertised(kbli())).not.toEqual([]);
    expect([...new Set(advertised(kbli()))]).toEqual([expectedVintage]);
  });

  it("the file names the dataset version itself, so a re-ingestion cannot pass unnoticed", () => {
    expect(kbli()).toContain(datasetVersion);
  });

  // The citation instruction was the second advertised place until DAI-113 removed it;
  // the header is the one left.
  it("guilt: a vintage rolled back to March 2026 is convicted in the header", () => {
    const mutated = kbli().replace(
      HEADER_VINTAGE,
      "Master Data (March 2026 Update",
    );
    const wrong = advertised(mutated).filter((v) => v !== expectedVintage);
    expect(wrong).toEqual(["March 2026"]);
  });

  it("innocence: a month named in prose is not an advertised vintage", () => {
    const prose = [
      "- **OSS**: do not rely on old March 2026 portal behavior",
      "A rule published in January 2024 still applies to filings made in June 2025.",
    ].join("\n");
    expect(advertised(prose)).toEqual([]);
  });
});

// ---------------------------------------------------------------------------
// E33A / E33B / E33C are government-linked routes handled by consultation, with no
// published price (E33 audit PR-18, 2026-10-11). The Visa Oracle copy says so; llms.txt,
// which LLM crawlers cite, must say the same and must not quote a price for them.
// ---------------------------------------------------------------------------
describe("llms.txt names E33A, E33B and E33C as government-linked routes", () => {
  const lines = () => readFileSync(llmsTxtPath, "utf8").split("\n");

  it("carries one line naming all three routes as government-linked and by consultation", () => {
    const hits = lines().filter((l) => /E33A/.test(l) && /E33B/.test(l));
    expect(hits).toHaveLength(1);
    expect(hits[0]).toMatch(/E33C/);
    expect(hits[0]).toMatch(/government/i);
    expect(hits[0]).toMatch(/consultation/i);
    expect(hits[0]).toMatch(/no published price/i);
  });

  // The currency predicate, applied to a line however it is marked up (the real line is bold).
  const hasPrice = (l: string) => /IDR|Rp\.?\s?\d|USD\s?\d/i.test(l);
  const routeLine = (all: string[]) =>
    all.filter((l) => /E33A/.test(l) && /E33B/.test(l) && /E33C/.test(l));

  it("publishes no price on the E33A, E33B and E33C line", () => {
    const hits = routeLine(lines());
    expect(hits).toHaveLength(1);
    expect(hasPrice(hits[0])).toBe(false);
  });

  it("guilt: the same predicate flags the real bold line once a price is appended", () => {
    const real = routeLine(lines())[0];
    expect(hasPrice(`${real}: IDR 99.000.000`)).toBe(true);
    expect(hasPrice(`${real}, Rp 99.000.000`)).toBe(true);
  });

  it("maps each route to the description the Visa Oracle copy uses", () => {
    const line = routeLine(lines())[0];
    expect(line).toMatch(/E33A special-expertise government invitation/);
    expect(line).toMatch(/E33B special-expertise collaboration/);
    expect(line).toMatch(/E33C world-figure government invitation/);
  });

  it("still states the E33E senior price as IDR 45.000.000", () => {
    expect(lines()).toContain(
      "- E33E - Second Home Senior 5 Years: IDR 45.000.000 (all-inclusive)",
    );
  });
});

// ---------------------------------------------------------------------------
// Second Home (E33) work clause (F14/F15, 2026-10-14): the official E33 page
// states that holders may work or study only after dual-activity (rangkap
// kegiatan) reporting to the immigration office that issued the stay permit,
// never that the permit carries "no work authorization" / "non-working".
// ---------------------------------------------------------------------------
describe("llms.txt states the Second Home (E33) dual-activity work or study reporting clause", () => {
  const REQUIRED_WORK_CLAUSE =
    "work or study only after dual-activity (rangkap kegiatan) reporting to the immigration office that issued the stay permit";
  const lines = () => readFileSync(llmsTxtPath, "utf8").split("\n");

  it("the published E33 lines (disambiguation and visa-types rows) each carry the dual-activity reporting clause", () => {
    const disambiguation = lines().filter((l) =>
      l.includes('**"Second Home Visa"**'),
    );
    const visaRow = lines().filter((l) => l.startsWith("- **E33**:"));
    expect(disambiguation).toHaveLength(1);
    expect(visaRow).toHaveLength(1);
    expect(disambiguation[0]).toContain(REQUIRED_WORK_CLAUSE);
    expect(visaRow[0]).toContain(REQUIRED_WORK_CLAUSE);
  });

  it("innocence: the E33G Remote Worker line ('working for foreign employers') is not convicted by findForbidden", () => {
    const innocentLine =
      "- **E33G**: Remote Worker KITAS — digital nomads working for foreign employers";
    const augmented = `${readFileSync(llmsTxtPath, "utf8")}\n${innocentLine}\n`;
    expect(findForbidden(augmented)).toEqual([]);
  });
});

// ---------------------------------------------------------------------------
// Second Home senior (E33E / E33F) income basis (#8460, 2026-10-14): the
// official immigration rule states "income or allowance", never "passive income".
// ---------------------------------------------------------------------------
describe("llms.txt states the Second Home senior (E33E / E33F) income or allowance basis", () => {
  const REQUIRED_INCOME_CLAUSE =
    "proven income or allowance of USD 3,000 per month";
  const lines = () => readFileSync(llmsTxtPath, "utf8").split("\n");

  it("the E33E and E33F rows of the real llms.txt contain 'proven income or allowance of USD 3,000 per month'", () => {
    const e33eRow = lines().filter((l) => l.startsWith("- **E33E**:"));
    const e33fRow = lines().filter((l) => l.startsWith("- **E33F**:"));
    expect(e33eRow).toHaveLength(1);
    expect(e33fRow).toHaveLength(1);
    expect(e33eRow[0]).toContain(REQUIRED_INCOME_CLAUSE);
    expect(e33fRow[0]).toContain(REQUIRED_INCOME_CLAUSE);
  });

  it("innocence: a non-Second-Home line mentioning passive income is not convicted by findForbidden", () => {
    const innocentLine =
      "- Managing personal investments (passive income from abroad)";
    const augmented = `${readFileSync(llmsTxtPath, "utf8")}\n${innocentLine}\n`;
    expect(findForbidden(augmented)).toEqual([]);
  });
});

describe("llms.txt uses live canonical section paths and advertises live hubs & calculators", () => {
  it("contains zero legacy /immigration/, /tax-legal/, /lifestyle/, or /digital-nomad/ paths", () => {
    const text = readFileSync(llmsTxtPath, "utf8");
    expect(text).not.toContain("`/immigration/`");
    expect(text).not.toContain("`/tax-legal/`");
    expect(text).not.toContain("`/lifestyle/`");
    expect(text).not.toContain("`/digital-nomad/`");
    expect(text).toContain("`/visas`");
    expect(text).toContain("`/taxes`");
    expect(text).toContain("`/living`");
    expect(text).toContain("https://balizero.com/llms-index.txt");
    expect(text).toContain("https://balizero.com/kbli/2020-to-2025");
    expect(text).toContain("https://balizero.com/taxes/183-day-calculator");
    expect(text).toContain("https://balizero.com/business/pt-pma-cost-calculator");
  });
});
