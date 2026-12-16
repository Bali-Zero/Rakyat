/**
 * Licence prices owner-ruled 2026-10-17 (Zero). Articles quoted figures that
 * Bali Zero does not sell at that price, in five languages:
 *   - alcohol licence (NPBBKC): IDR 4M (Golongan A only), 10M (B + C only),
 *     12M (A + B + C); the old A+B+C figure was 15M;
 *   - SLHS: ruled at IDR 10,000,000 on 2026-11-27 (old 9M and stale "on request" fail);
 *   - halal certification and PIRT: no Bali Zero price, "on request";
 *   - standalone MERP: not a priced item (KITAP + MERP bundles are, and stay);
 *   - the re-entry permit: Bali Zero quotes it on request only, so a cost list
 *     gives it no amount (the state's own fee, labelled as such, stays a fact).
 *
 * Line-based on purpose: each rule reads one article line, the way a client
 * reads it, so a stale figure in any locale names its own file:line.
 */
import { describe, it, expect } from "vitest";
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, "..", "..");
const ARTICLES = path.join(ROOT, "src", "content", "articles");

function walk(dir: string): string[] {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = path.join(dir, e.name);
    return e.isDirectory() ? walk(p) : p.endsWith(".mdx") ? [p] : [];
  });
}

// "4,000,000" / "4.000.000" / "4 000 000" (nbsp, narrow nbsp or space)
const FULL = /(?<![\d.,])\d{1,3}(?:[.,   ]\d{3}){2,}(?!\d)/g;
// "15M" / "800K-1M" / "10-15 million" / "5 juta" / "5 млн"
const SHORT =
  /(?<![\d.,])\d+(?:[.,]\d+)?(?:\s?[–-]\s?\d+(?:[.,]\d+)?)?\s?(?:K|M|rb|jt|juta|million|millions|milioni|miliun|млн|тыс\.?|миллион\w*)(?![A-Za-z])/g;

const digitsOf = (s: string) => Number(s.replace(/\D/g, ""));
const fullAmounts = (line: string) =>
  [...line.matchAll(FULL)].map((m) => digitsOf(m[0]));
const hasAmount = (line: string) =>
  fullAmounts(line).length > 0 || [...line.matchAll(SHORT)].length > 0;

const ALCOHOL_OK = new Set([4_000_000, 10_000_000, 12_000_000]);
const ALCOHOL_LABEL =
  /alcohol|alkohol|minuman beralkohol|golongan|NPBBKC|SKPL|алкогол|alcool|alcolici/i;
// The retired A+B+C price, in full ("15,000,000", "15 000 000") or short ("15 million").
const RETIRED_ALCOHOL =
  /(?<![\d.,])15(?:[.,\u00a0\u202f ]000){2}(?!\d)|(?<![\d.,])15\s+(?:million|juta|млн)(?![A-Za-z])/i;

/**
 * Two independent rules, either one is a violation:
 *  1. on an NPBBKC line every amount must be one of {4M, 10M, 12M}; a short
 *     "15M"-style amount is never allowed there (it cannot be checked);
 *  2. any alcohol-licence line (label in any locale, NPBBKC or not) carrying
 *     the retired 15M figure.
 * Rule 2 alone dropped "any other amount is wrong" (5M on an NPBBKC row).
 */
export function alcoholViolation(line: string): boolean {
  if (/NPBBKC/.test(line)) {
    if ([...line.matchAll(SHORT)].length > 0) return true;
    if (fullAmounts(line).some((n) => !ALCOHOL_OK.has(n))) return true;
  }
  // A licence label without the literal "NPBBKC" ("Licenza alcolici (Golongan
  // A) | 5.000.000") is held to the same three prices.
  if (
    ALCOHOL_LICENCE.test(line) &&
    fullAmounts(line).some((n) => !ALCOHOL_OK.has(n))
  )
    return true;
  return ALCOHOL_LABEL.test(line) && RETIRED_ALCOHOL.test(line);
}
const ALCOHOL_LICENCE =
  /golongan|(?:licen[cs]e|licence|licenza|izin|permit|лицензи\w*)[^|\n]{0,30}(?:alcohol|alkohol|alcool|alcol\w*|алкогол\w*)|(?:alcohol|alkohol|alcool|alcol\w*|алкогол\w*)[^|\n]{0,20}(?:licen[cs]e|licence|licenza|izin|permit|лицензи\w*)/i;

/**
 * A line that labels its amount as the state's fee, or as a third-party market
 * range, states a fact, not a Bali Zero price ("Government PIRT filing fee:
 * IDR 100,000"). It is the owner ruling's own carve-out.
 */
const FACT_AMOUNT =
  /\b(?:government(?:al)?|PNBP|pemerintah|governativ[aoie]|gouvernement(?:al\w*)?|third[- ]party|market (?:range|rate)s?|pihak ketiga|terze parti|tiers)\b|государствен\w*|сторонн\w*/i;
export const isFactAmount = (line: string) => FACT_AMOUNT.test(line);

/** PIRT carries no Bali Zero price at all. */
export function onRequestViolation(line: string): boolean {
  return /\bPIRT\b/.test(line) && hasAmount(line) && !isFactAmount(line);
}

const SLHS_OK = new Set([10_000_000]);
const STALE_SLHS_ON_REQUEST =
  /on request|atas permintaan|berdasarkan permintaan|sesuai permintaan|su richiesta|sur demande|по запросу/i;
const WRONG_SLHS_ACRONYM =
  /Sertifikat Laik Sehat\s*\(\s*SLHS\s*\)|\bSLHS\s*(?:=|—|-)\s*Sertifikat Laik Sehat\b/i;
// Only an independently stated government/PNBP fee (never a Bali Zero quote or a
// pass-through exclusion note) is exempt from the 10M SLHS rule.
const GOV_SLHS_FACT =
  /\b(?:government(?:al)?|PNBP|pemerintah|governativ[aoie]|gouvernement(?:al\w*)?)\b|государствен\w*/i;
const isGovSlhsFact = (s: string) =>
  GOV_SLHS_FACT.test(s) &&
  !/Bali Zero|pass-through|biaya riil|costi vivi|factur[ée]es au r[ée]el|по факту/i.test(
    s,
  );

function invalidSlhsAmount(s: string): boolean {
  return (
    [...s.matchAll(SHORT)].length > 0 ||
    fullAmounts(s).some((n) => !SLHS_OK.has(n))
  );
}

/** SLHS was ruled at IDR 10,000,000 on 2026-11-27; catches wrong amounts, wrong acronym expansion, and stale on-request (same or next line). */
export function slhsViolation(line: string, nextNonEmpty = ""): boolean {
  if (WRONG_SLHS_ACRONYM.test(line)) return true;
  if (!/\bSLHS\b/.test(line)) return false;
  if (!/\b(?:Halal|PIRT)\b/i.test(line) && STALE_SLHS_ON_REQUEST.test(line))
    return true;
  if (isGovSlhsFact(line)) return false;
  if (hasAmount(line) && invalidSlhsAmount(line)) return true;
  if (nextNonEmpty.trimStart().startsWith("|")) return false;
  if (
    !/\b(?:Halal|PIRT|MERP|re-?entry|keluar-masuk|rientro|rentr[ée]e|въезд)\b/i.test(
      nextNonEmpty,
    ) &&
    STALE_SLHS_ON_REQUEST.test(nextNonEmpty)
  )
    return true;
  return (
    hasAmount(nextNonEmpty) &&
    !isGovSlhsFact(nextNonEmpty) &&
    invalidSlhsAmount(nextNonEmpty)
  );
}

/** Halal figures that were Bali Zero / unattributed quotes and are retired. */
const RETIRED_HALAL =
  /5[.,   ]000[.,   ]000\s*[-–]\s*8[.,   ]000[.,   ]000|(?<![\d.,])5\s?[-–]\s?8\s?(?:M\b|juta\b|million\b)|(?<![\d.,])0\s?[-–]\s?50\s?(?:M\b|juta\b|million\b|milioni\b|миллион\w*)|(?<![\d.,])5\s?[-–]\s?25\s?(?:M\b|juta\b|million\b|milioni\b|миллион\w*)|1\s?[-–]\s?8M\b/;
export function halalViolation(line: string, file = ""): boolean {
  // The "Cost:" / "costs (IDR 0-50M)" lines of a halal article do not repeat
  // the word "halal", so inside a halal-named file every line is in scope.
  const inScope = !file || /halal/i.test(file) || /halal|халял/i.test(line);
  return inScope && RETIRED_HALAL.test(line);
}

/** A KITAP + MERP bundle (or a "+ MERP" add-on) prices the KITAP, which stays. */
const MERP_BUNDLE = /\+\s*MERP/i;

/**
 * MERP price lines: rows, cost lines and renewal lines, never the KITAP bundle.
 * Two rules, either one is a violation:
 *  1. the original line rules (table row whose FIRST cell names MERP/STM with an
 *     amount; "Cost:" lines; MERP renewal lines; USD budget lines are exempt);
 *  2. a MERP label followed, on the same line, by a colon or pipe and an
 *     amount: "- MERP (Multiple Re-entry): IDR 1,000,000",
 *     "MERP 1 Anno: IDR 4.000.000", "1x MERP (1 tahun): Rp 4.000.000".
 */
export function merpViolation(line: string): boolean {
  return merpLineRule(line) || merpLabelRule(line) || merpClauseRule(line);
}

/**
 * A MERP price written inside a sentence, with no colon or table:
 *  - an amount in parentheses right after MERP: "MERP (IDR 4-5M)",
 *    "MERP (Rp 4 juta)";
 *  - MERP followed in the same clause (no sentence break, at most 4 words, a
 *    dash counts as one) by a currency amount: "MERP \u2014 IDR 1,000,000",
 *    "MERP costs IDR 4,000,000", "MERP 4.000.000 IDR".
 * Innocent: KITAP + MERP bundles, and a comparison sentence whose amount is
 * what individual ERPs would cost ("Compare the MERP quote with the IDR
 * 4,800,000+ that individual ERPs would cost").
 */
const COMPARISON = /\b(?:compare|comparez|confronta|bandingkan)\b|Сравните/i;
const CUR_AMOUNT =
  "(?:(?:IDR|Rp|USD)\\s?\\d|\\d[\\d.,\\u00a0\\u202f ]*\\s?(?:IDR|Rp|USD)\\b)";
const MERP_PAREN = /\bMERP\s*\(\s*([^)]*)\)/g;
const MERP_CLAUSE = new RegExp(
  `\\bMERP\\b(?:[\\s,]+[^\\s.!?;:|()]+){0,4}?[\\s,]*${CUR_AMOUNT}`,
);
// "No Sponsor, No MERP, USD 2.5M Minimum": the amount is the investment
// threshold and MERP is the thing the visa spares you, not a priced item.
const NEGATED_MERP =
  /\b(?:no|without|tanpa|senza|sans|zonder)\s+(?:the\s+|le\s+|il\s+)?MERP\b|без\s+MERP/gi;
function merpClauseRule(rawLine: string): boolean {
  const line = rawLine.replace(NEGATED_MERP, "");
  if (MERP_BUNDLE.test(line) || /KITAP/.test(line) || COMPARISON.test(line))
    return false;
  if (line.trimStart().startsWith("|")) return false; // table rows: label rule
  for (const m of line.matchAll(MERP_PAREN)) if (hasAmount(m[1])) return true;
  return MERP_CLAUSE.test(line);
}

function merpLineRule(line: string): boolean {
  if (/KITAP/.test(line) || !/MERP|STM/.test(line) || !hasAmount(line))
    return false;
  // "(includes MERP)" prices the KITAP bundle, which stays.
  if (
    /(?:includes?|termasuk|inclut|incluso|включа\w*)\s+(?:the\s+|il\s+)?MERP|MERP\s+(?:included|inclus)/i.test(
      line,
    )
  )
    return false;
  if (line.trimStart().startsWith("|")) {
    const first = line.split("|")[1] ?? "";
    return /MERP|STM/.test(first);
  }
  if (!/IDR|Rp/.test(line)) return false; // USD budget lines are not a MERP fee
  return (
    /\b(?:Cost|Costo|Coût|Biaya|Стоимость)\b\s*:/.test(line) ||
    /MERP renewal|Perpanjangan MERP|Renouvellement du MERP|Продление MERP/.test(
      line,
    )
  );
}

function merpLabelRule(line: string): boolean {
  if (MERP_BUNDLE.test(line) || /KITAP/.test(line)) return false;
  if (line.trimStart().startsWith("|")) {
    // Table row: a SHORT cell that is a MERP label (any column, not only the
    // first) followed by a priced cell. A long cell is a sentence ("Compare
    // single ERP total with MERP quote"), not a price label.
    const cells = line.split("|").slice(1, -1);
    return cells.some(
      (cell, i) =>
        cell.trim().length <= 30 &&
        /\bMERP\b/.test(cell) &&
        cells
          .slice(i + 1)
          .some((c) => /\b(?:IDR|Rp)\b/.test(c) && hasAmount(c)),
    );
  }
  const m = /\bMERP\b[^:|\n]{0,40}:/.exec(line);
  if (!m) return false;
  return (
    /\b(?:IDR|Rp)\b/.test(line) && hasAmount(line.slice(m.index + m[0].length))
  );
}

/**
 * The ONE exemption from the MERP rules. exit-reentry-permits keeps a row with
 * the government's own MERP fee range (`| MERP | IDR 800K-1M | On request | On
 * request |`: fee column = the state's PNBP range, the Bali Zero service and
 * total columns = on request). Both MERP rules fire on that row by design (first
 * cell is MERP, it carries an amount), so without this exemption the restored
 * government-fee fact could not stay. It is exact: the range is the only figure
 * allowed, and every other column must say "on request".
 */
export function governmentMerpFact(line: string): boolean {
  return (
    /^\|\s*MERP\s*\|/.test(line) &&
    /(?:IDR\s*800K-1M|800K-1M\s*IDR|800\s*тыс\.\s*-\s*1\s*млн\s*IDR)/.test(
      line,
    ) &&
    /(?:On request|Atas permintaan|Su richiesta|Sur demande|По запросу)/.test(
      line,
    )
  );
}

/** exit-reentry-permits: MERP cost cards / rows / FAQ must not carry an amount. */
export function exitPermitViolation(line: string): boolean {
  if (!hasAmount(line)) return false;
  if (/^\s*Cost: "/.test(line)) return /MERP/.test(line) || /1/.test(line);
  return false;
}

/**
 * The re-entry permit in a Bali Zero cost list is quoted ON REQUEST, never with
 * an amount (owner ruling 2026-10-17). A violation is a re-entry permit label
 * with an IDR/Rp amount, in one of three shapes:
 *  1. a list line: label, up to 40 characters ("renewal", "(if traveling)"),
 *     a colon and an amount: "- **Re-entry permit:** IDR 500,000-1,000,000",
 *     "- Re-entry permit renewal (if traveling): IDR 500,000";
 *  2. a table row whose first cell is the label and a later cell is an amount;
 *  3. a "Cost:" sub-bullet that sits under a numbered re-entry permit step
 *     ("2. **Re-entry permit (if traveling)**" ... "- Cost: ~IDR 500,000").
 * Innocent: "on request" lines, a government / PNBP / immigration fee, and the
 * MERP / ERP acronym lines, which the MERP rules above already own.
 */
const REENTRY_LABEL =
  /(?:re-?entry permits?|permess[oi] di rientro|permis de r[ée]?entr[ée]e|izin masuk kembali|izin keluar-masuk|разрешени[а-яё]* на повторный въезд)/i;
const COST_LABEL =
  /^\s*[-*]\s*\**\s*(?:Cost|Costo|Coût|Biaya|Стоимость)\**\s*:/i;
const NUMBERED_REENTRY = new RegExp(
  `^\\s*\\d+\\.\\s*\\**\\s*${REENTRY_LABEL.source}`,
  "i",
);
const REENTRY_CLAUSE = new RegExp(
  `${REENTRY_LABEL.source}[^:|\\n]{0,40}\\s?:`,
  "i",
);
// "IDR 500,000" / "Rp 500.000" / "500 000 IDR": one amount is enough here
const hasMoney = (s: string) =>
  /(?:\b(?:IDR|Rp)\s?~?\d|\d\s?(?:IDR|Rp)\b)/i.test(s);
const ON_REQUEST_ONLY =
  /on request|atas permintaan|su richiesta|sur demande|по запросу/i;
// A single-trip ERP / SERP has a stated standard fee ("Single Exit Re-Entry
// Permit (ERP): IDR 800,000 per trip"); like the MERP rules above, this rule
// leaves those lines to the article. Scoped to the acronym itself: every real
// ERP line in the corpus carries it, and an unrelated "single" ("(single use)")
// must not hide a Bali Zero price.
const SINGLE_TRIP = /\bS?ERP\b/;
// The state's own fee, named as such: "Immigration re-entry permit fee: ...
// (paid to Imigrasi)", "biaya negara", and their it / fr / ru forms.
const GOV_FEE =
  /\b(?:immigration|imigrasi|immigrazione)\b[^:|\n]{0,40}\b(?:fees?|biaya|tariffa|tassa|frais|taxe)\b|biaya negara|paid to (?:the )?(?:immigration|imigrasi)|pagat[oae] (?:all'|a )?(?:immigrazione|imigrasi)|pay[ée]e? (?:à|a) l'(?:immigration|imigrasi)|иммиграционн[а-яё]* сбор/i;
export function reentryViolation(line: string, prev = ""): boolean {
  if (isFactAmount(line) || ON_REQUEST_ONLY.test(line)) return false;
  if (SINGLE_TRIP.test(line) || GOV_FEE.test(line)) return false;
  if (line.trimStart().startsWith("|")) {
    // with or without the closing pipe
    const cells = line.trim().split("|").slice(1);
    if (cells.length && cells[cells.length - 1].trim() === "") cells.pop();
    return (
      REENTRY_LABEL.test(cells[0] ?? "") &&
      cells.slice(1).some((c) => hasMoney(c))
    );
  }
  const m = REENTRY_CLAUSE.exec(line);
  if (m) return hasMoney(line.slice(m.index + m[0].length));
  return (
    COST_LABEL.test(line) &&
    hasMoney(line) &&
    prev.split("\n").some((p) => NUMBERED_REENTRY.test(p))
  );
}

const files = walk(ARTICLES);
const lines = files.flatMap((f) =>
  fs
    .readFileSync(f, "utf8")
    .split("\n")
    .map((text, i) => ({ at: `${path.relative(ARTICLES, f)}:${i + 1}`, text })),
);

/**
 * One line, with what the line checks need around it: the next non-empty line
 * (an SLHS label keeps its price on the line after) and a scope name (a halal
 * article file, or the URL of the llms section the line sits in).
 */
type Unit = {
  at: string;
  text: string;
  next: string;
  prev: string; // the three previous non-empty lines, newline-joined
  scope: string;
};

function unitsOf(
  fileLines: string[],
  at: (i: number) => string,
  scopeOf: (i: number) => string,
): Unit[] {
  const out: Unit[] = new Array(fileLines.length);
  let next = "";
  for (let i = fileLines.length - 1; i >= 0; i--) {
    out[i] = {
      at: at(i),
      text: fileLines[i],
      next,
      prev: "",
      scope: scopeOf(i),
    };
    if (fileLines[i].trim()) next = fileLines[i];
  }
  const recent: string[] = [];
  for (let i = 0; i < fileLines.length; i++) {
    out[i].prev = recent.join("\n");
    if (fileLines[i].trim()) {
      recent.push(fileLines[i]);
      if (recent.length > 3) recent.shift();
    }
  }
  return out;
}

const articleUnits = files.flatMap((f) => {
  const rel = path.relative(ARTICLES, f);
  return unitsOf(
    fs.readFileSync(f, "utf8").split("\n"),
    (i) => `${rel}:${i + 1}`,
    () => rel,
  );
});

// What LLM crawlers read: the committed exports of every article. Each line
// is scoped by the URL of its section, so a halal section's "Cost:" lines are
// in scope for the halal rule.
const PUBLIC = path.join(ROOT, "public");
const LLMS_EXPORTS = ["llms-full.txt", "llms-id.txt"];
const llmsUnits = LLMS_EXPORTS.flatMap((name) => {
  const all = fs.readFileSync(path.join(PUBLIC, name), "utf8").split("\n");
  const scopes: string[] = new Array(all.length);
  let url = "";
  all.forEach((text, i) => {
    if (text.startsWith("URL: ")) url = text.slice(5);
    scopes[i] = url;
  });
  return unitsOf(
    all,
    (i) => `public/${name}:${i + 1}`,
    (i) => scopes[i],
  );
});

const everyUnit = [...articleUnits, ...llmsUnits];

describe("guards are not vacuous (guilt: the retired lines fail)", () => {
  it("old alcohol, SLHS, PIRT, halal and MERP lines are caught", () => {
    expect(
      alcoholViolation(
        "Bali Zero provides this alcohol licence for IDR 15,000,000.",
      ),
    ).toBe(true);
    expect(alcoholViolation("| Izin Alkohol (A+B+C) | 15.000.000 |")).toBe(
      true,
    );
    expect(alcoholViolation("licence alcool pour **15 000 000 IDR**")).toBe(
      true,
    );
    // the original NPBBKC fixtures, kept verbatim
    expect(
      alcoholViolation(
        "Bali Zero provides this service for IDR 15,000,000. NPBBKC",
      ),
    ).toBe(true);
    expect(
      alcoholViolation(
        "| NPBBKC Alcohol License (A+B+C) | 15.000.000 | confermato in preventivo |",
      ),
    ).toBe(true);
    expect(alcoholViolation("licence NPBBKC pour **15 000 000 IDR**")).toBe(
      true,
    );
    // any other amount on an NPBBKC line is wrong, not only the retired 15M
    expect(alcoholViolation("| NPBBKC (Golongan A) | IDR 5,000,000 |")).toBe(
      true,
    );
    expect(alcoholViolation("NPBBKC Golongan A + B + C: IDR 15M")).toBe(true);
    // no literal "NPBBKC" on the line: still held to 4M / 10M / 12M
    expect(
      alcoholViolation("| Licenza alcolici (Golongan A) | 5.000.000 |"),
    ).toBe(true);
    expect(slhsViolation("SLHS", "IDR 9–25 million")).toBe(true);
    expect(slhsViolation("assistance for **IDR 9,000,000**, SLHS")).toBe(true);
    expect(
      slhsViolation("| SLHS | Hygiene Sanitation Certificate | On request |"),
    ).toBe(true);
    expect(
      slhsViolation(
        "- Core License: Sertifikat Laik Sehat (SLHS) — Hygiene Certificate",
      ),
    ).toBe(true);
    expect(
      slhsViolation(
        "- Core License: Sertifikat Laik Higiene Sanitasi (SLHS)",
        "- Cost/Time: Price on request — contact Bali Zero; 3–4 weeks processing",
      ),
    ).toBe(true);
    // Pass-through / third-party lab exclusions on a Bali Zero quote must NOT exempt wrong prices or on-request
    expect(
      slhsViolation(
        "Bali Zero provides SLHS certification assistance for **IDR 9,000,000** (third-party lab testing and staff training pass-through), which includes pre-inspection preparation.",
      ),
    ).toBe(true);
    expect(
      slhsViolation(
        "Bali Zero provides SLHS certification assistance (**price on request**; third-party lab testing and staff training pass-through).",
      ),
    ).toBe(true);
    expect(
      slhsViolation(
        "Bali Zero menyediakan bantuan sertifikasi SLHS seharga **IDR 9.000.000** (uji lab pihak ketiga dan pelatihan staf dibayarkan sesuai biaya riil).",
      ),
    ).toBe(true);
    expect(
      slhsViolation(
        "- Core License: Sertifikat Laik Higiene Sanitasi (SLHS) — Hygiene and Sanitation Certificate",
        "- Cost/Time: IDR 9,000,000 (third-party lab testing and staff training pass-through); 3–4 weeks processing",
      ),
    ).toBe(true);
    expect(
      onRequestViolation(
        "| PIRT (Home Industry Food) | 500,000 - 1,000,000 | 2-4 weeks |",
      ),
    ).toBe(true);
    expect(
      halalViolation(
        "the complete halal certification service costs IDR 5,000,000 - 8,000,000.",
      ),
    ).toBe(true);
    expect(
      halalViolation(
        "4. **Cost:** IDR 0-50 million (small businesses often subsidized)",
        "business/kbli-2025-halal-certification-fnb.mdx",
      ),
    ).toBe(true);
    expect(
      halalViolation(
        "costs (IDR 0-50M), and the Bali restaurant implications",
        "business/kbli-2025-halal-certification-fnb.fr.mdx",
      ),
    ).toBe(true);
    expect(
      halalViolation(
        "- Halal Certification: IDR 5–25 million depending on menu complexity",
      ),
    ).toBe(true);
    expect(merpViolation("- MERP (Multiple Re-entry): IDR 1,000,000")).toBe(
      true,
    );
    // the three original MERP guilt fixtures, kept verbatim
    expect(
      merpViolation(
        "| MERP/STM          | IDR 1,000,000 | Immigration | Re-entry permit |",
      ),
    ).toBe(true);
    expect(merpViolation("- Cost: IDR 1,000,000 for new MERP")).toBe(true);
    expect(
      merpViolation(
        "**MERP renewal**: Every 5 years, approximately IDR 10,000,000 - 15,000,000",
      ),
    ).toBe(true);
    // label forms found in the llms exports
    expect(merpViolation("MERP 1 Anno: IDR 4.000.000")).toBe(true);
    expect(
      merpViolation(
        "| **5+ trips**               | 1-Year MERP                | IDR 4,000K (flat)                |",
      ),
    ).toBe(true);
    expect(merpViolation("- MERP d'1 An : IDR 4 000 000")).toBe(true);
    expect(merpViolation("- 1x MERP (1 tahun): Rp 4.000.000")).toBe(true);
    expect(
      merpViolation("- MERP (Multiple Re-entry): IDR 4,000,000-5,000,000"),
    ).toBe(true);
    // the llms-full.txt line the first review found: a price in parentheses
    expect(
      merpViolation(
        "KITAS holders need exit permits to leave Indonesia. EPO (IDR 700K) cancels your KITAS. ERP (IDR 800K) allows one return trip. MERP (IDR 4-5M) allows unlimited travel for 1-2 years.",
      ),
    ).toBe(true);
    expect(merpViolation("MERP (IDR 4-5M) allows unlimited travel")).toBe(true);
    expect(merpViolation("MERP (Rp 4 juta) untuk 1-2 tahun")).toBe(true);
    expect(merpViolation("MERP costs IDR 4,000,000 for one year")).toBe(true);
    expect(merpViolation("- MERP \u2014 IDR 1,000,000")).toBe(true);
    expect(merpViolation("Le MERP coûte 4 000 000 IDR")).toBe(true);
    expect(exitPermitViolation('        Cost: "IDR 1-1.5M",')).toBe(true);
    expect(halalViolation("IDR 5-8M")).toBe(true);
    expect(halalViolation("5–8 juta")).toBe(true);
    // the re-entry permit lines removed on 2026-10-17, verbatim, in each locale form
    for (const line of [
      "- **Re-entry permit:** IDR 500,000-1,000,000 (if needed)",
      "- **Re-entry permit:** IDR 500,000-1,000,000 (if child travels)",
      "- **Permesso di rientro:** IDR 500.000-1.000.000 (se necessario)",
      "- **Permis de rentrée :** IDR 500,000-1,000,000 (si nécessaire)",
      "- **Permis de rentrée:** IDR 500,000-1,000,000 (si l'enfant voyage)",
      "- **Izin keluar-masuk:** IDR 500.000-1.000.000 (jika diperlukan)",
      "- **Разрешение на повторный въезд:** 500 000-1 000 000 IDR (если требуется)",
      "- **Разрешение на повторный въезд:** IDR 500,000-1,000,000 (если ребенок путешествует)",
      "- Re-entry permit renewal (if traveling): IDR 500,000",
      "- Renouvellement du permis de réentrée (si voyage) : IDR 500 000",
      "- Продление разрешения на повторный въезд (при путешествиях): IDR 500,000",
      "- Re-entry permit: IDR 1,000,000",
      "| Re-entry permit | IDR 500,000 | 1 week |",
      "| Re-entry permit | IDR 750,000",
      "- Re-entry permit: idr 500.000",
      "- Re-entry permit (single use): IDR 500,000",
    ])
      expect(reentryViolation(line)).toBe(true);
    // the "Cost:" sub-bullet under a numbered re-entry permit step (e25b)
    const step =
      "2. **Re-entry permit (if traveling)**\n   - **Multiple re-entry:** Valid for duration of KITAS\n   - Apply online via **ALKI** app";
    expect(reentryViolation("   - Cost: ~IDR 500,000-1,000,000", step)).toBe(
      true,
    );
    expect(
      reentryViolation(
        "   - Coût : ~IDR 500,000-1,000,000",
        "2. **Permis de rentrée (si vous voyagez)**\n   - **Multiples entrées :** Valide",
      ),
    ).toBe(true);
  });

  it("the ruled prices, on-request wording and KITAP bundles pass", () => {
    expect(
      alcoholViolation(
        "| NPBBKC (Golongan A only) | 4,000,000 | confirmed in the quote |",
      ),
    ).toBe(false);
    expect(
      alcoholViolation("NPBBKC Golongan A + B + C **IDR 12,000,000**"),
    ).toBe(false);
    expect(
      alcoholViolation("| Licenza alcolici (Golongan A) | 4.000.000 |"),
    ).toBe(false);
    expect(
      alcoholViolation(
        "licence NPBBKC : 4 000 000 IDR ; 10 000 000 IDR ; 12 000 000 IDR",
      ),
    ).toBe(false);
    expect(
      slhsViolation("| SLHS | Hygiene Sanitation Certificate |", "10,000,000"),
    ).toBe(false);
    expect(
      slhsViolation("| SLHS | Hygiene Sanitation Certificate | 10,000,000 |"),
    ).toBe(false);
    expect(
      slhsViolation("SLHS certification assistance for **10 000 000 IDR**"),
    ).toBe(false);
    expect(
      slhsViolation(
        "Bali Zero provides SLHS certification assistance for **IDR 10,000,000** (third-party lab testing and staff training pass-through), which includes pre-inspection preparation.",
      ),
    ).toBe(false);
    expect(
      slhsViolation(
        "- Core License: Sertifikat Laik Higiene Sanitasi (SLHS) — Hygiene and Sanitation Certificate",
        "- Cost/Time: IDR 10,000,000 (third-party lab testing and staff training pass-through); 3–4 weeks processing",
      ),
    ).toBe(false);
    expect(
      alcoholViolation(
        "| NPBBKC Golongan B + C | IDR 10,000,000 | confirmed in the quote |",
      ),
    ).toBe(false);
    // a government fee, or a third-party market range, is a fact, not a Bali Zero price
    expect(onRequestViolation("Government PIRT filing fee: IDR 100,000.")).toBe(
      false,
    );
    expect(
      onRequestViolation("Biaya PNBP pemerintah untuk PIRT: Rp 100.000"),
    ).toBe(false);
    expect(
      onRequestViolation(
        "Third-party agents charge IDR 500,000-1,000,000 for PIRT registration (market range)",
      ),
    ).toBe(false);
    expect(slhsViolation("Government SLHS fee (PNBP)", "IDR 100,000")).toBe(
      false,
    );
    expect(halalViolation("Processing takes 5-8 months.")).toBe(false);
    expect(halalViolation("SIHALAL registration | Free")).toBe(false);
    expect(
      halalViolation(
        "| Large business  | > 50 billion       | 15 - 50 million+ |",
        "business/kbli-2025-halal-certification-fnb.mdx",
      ),
    ).toBe(false);
    expect(
      merpViolation("**Cost:** IDR 33,000,000 per dependent (includes MERP)."),
    ).toBe(false);
    expect(
      merpViolation("| **KITAP + MERP** (after 5 years) | IDR 45,000,000 |"),
    ).toBe(false);
    expect(merpViolation("| KITAP + MERP | IDR 33,000,000 |")).toBe(false);
    expect(merpViolation("KITAP + MERP 1 Anno: IDR 33.000.000")).toBe(false);
    // a comparison sentence in a table cell is not a MERP price label
    expect(
      merpViolation(
        "| **3-4 trips**              | Compare single ERP total with MERP quote | IDR 2,400K - 3,200K (single ERPs) |",
      ),
    ).toBe(false);
    expect(merpViolation("SERP: IDR 300,000")).toBe(false);
    // "No MERP, USD 2.5M Minimum": the amount is the investment threshold
    expect(
      merpViolation(
        "Indonesia Golden Visa 2025: No Sponsor, No MERP, USD 2.5M Minimum",
      ),
    ).toBe(false);
    expect(
      merpViolation("Golden Visa: Senza Sponsor, Senza MERP, USD 2,5M"),
    ).toBe(false);
    // the article's comparison sentences price the individual ERPs, not the MERP
    for (const line of [
      "- Compare the MERP quote with the IDR 4,800,000+ that individual ERPs would cost",
      "- Compare the MERP quote with IDR 32,000,000 for individual ERPs",
      "- Comparez le devis MERP avec les plus de IDR 4 800 000 des ERP individuels",
      "- Comparez le devis MERP avec les IDR 32 000 000 des ERP individuels",
      "- Bandingkan penawaran MERP dengan IDR 4.800.000+ yang ERPs individu akan biarkan",
      "- Confronta la quotazione del MERP con IDR 32.000.000 per gli ERP individuali",
      "- Сравните предложение по MERP с 4 800 000+ IDR за отдельные ERP",
    ])
      expect(merpViolation(line)).toBe(false);
    expect(
      merpViolation("MERP (price on request) allows unlimited travel"),
    ).toBe(false);
    expect(
      merpViolation("Get 1-year MERP (price on request) after the KITAS"),
    ).toBe(false);
    expect(merpViolation("KITAP + MERP (IDR 33,000,000 all-in)")).toBe(false);
    // the government-fee row is the only exempt MERP row, and only as-is
    expect(
      merpViolation("| MERP | IDR 800K-1M | On request | On request |"),
    ).toBe(true);
    expect(
      governmentMerpFact("| MERP | IDR 800K-1M | On request | On request |"),
    ).toBe(true);
    expect(
      governmentMerpFact("| MERP | IDR 1,000,000 | On request | On request |"),
    ).toBe(false);
    expect(governmentMerpFact("| MERP | IDR 800K-1M | IDR 4,000,000 |")).toBe(
      false,
    );
    expect(merpViolation("| STM/MERP (re-entry permit) | On request |")).toBe(
      false,
    );
    expect(
      merpViolation(
        "Single ERP costs IDR 800,000 per trip. The MERP price is quoted on request.",
      ),
    ).toBe(false);
    // re-entry permit: on request, government fee rows, MERP description lines
    for (const line of [
      "- Re-entry permit: On request",
      "- **Total: ~IDR 54,200,000 (USD 3,388), plus re-entry permit on request**",
      "- Permesso di rientro: Su richiesta",
      "- Разрешение на повторный въезд: По запросу",
      "- Government re-entry permit fee: IDR 500,000",
      "Immigration re-entry permit fee: IDR 1,000,000 (paid to Imigrasi)",
      "- Biaya negara izin masuk kembali: Rp 500.000",
      "- Разрешение на однократный выезд и повторный въезд (ERP): 800 000 IDR за поездку",
      "- ERP (Rientro Singolo): IDR 800.000 standard, IDR 1.300.000 urgente",
      "- Single Exit Re-Entry Permit (ERP): IDR 800.000 per perjalanan",
      "- Biaya PNBP pemerintah izin masuk kembali: Rp 500.000",
      "| MERP | IDR 800K-1M | On request | On request |",
      "- Multiple re-entry permit (MERP)",
      "- **Multiple re-entry permit (MERP):** Allows unlimited international travel",
      "| STM/MERP (re-entry permit) | On request |",
      "- **Single Exit Re-Entry Permit (ERP):** IDR 800,000 per trip",
      "- ERP (Single Re-entry): IDR 800,000 standard, IDR 1,300,000 urgent",
      "## MERP (Multiple Exit Re-Entry Permit)",
      "- ✅ **Post-approval support:** SKTT, re-entry permits, extensions",
    ])
      expect(reentryViolation(line)).toBe(false);
    // a Cost line that is not under a re-entry permit step is not this rule's business
    expect(
      reentryViolation(
        "   - Cost: ~IDR 500,000-1,000,000",
        "3. **Annual reporting**\n   - Report to immigration",
      ),
    ).toBe(false);
  });
});

describe("licence prices follow the 2026-10-17 owner ruling", () => {
  it("scans the corpus and both llms exports", () => {
    expect(files.length).toBeGreaterThan(100);
    for (const name of LLMS_EXPORTS)
      expect(
        llmsUnits.filter((u) => u.at.startsWith(`public/${name}:`)).length,
      ).toBeGreaterThan(1000);
  });

  it("NPBBKC lines quote only 4M / 10M / 12M (A / B+C / A+B+C), never 15M", () => {
    const hits = everyUnit
      .filter((u) => alcoholViolation(u.text))
      .map((u) => u.at);
    expect(hits).toEqual([]);
  });

  it("SLHS quotes only 10M (never 9M or stale on-request), and PIRT carries no Bali Zero price", () => {
    const hits = everyUnit
      .filter(
        (u) => onRequestViolation(u.text) || slhsViolation(u.text, u.next),
      )
      .map((u) => u.at);
    expect(hits).toEqual([]);
  });

  it("the retired halal quotes (5-8M, 0-50M, 5-25M, 1-8M) are gone", () => {
    const hits = everyUnit
      .filter((u) => halalViolation(u.text, u.scope))
      .map((u) => u.at);
    expect(hits).toEqual([]);
  });

  it("no standalone MERP price carries an amount", () => {
    const hits = everyUnit
      .filter((u) => merpViolation(u.text) && !governmentMerpFact(u.text))
      .map((u) => u.at);
    expect(hits).toEqual([]);
  });

  it("no cost list gives the re-entry permit an amount (on request only)", () => {
    const hits = everyUnit
      .filter((u) => reentryViolation(u.text, u.prev))
      .map((u) => u.at);
    expect(hits).toEqual([]);
  });

  it("exit-reentry-permits cost cards, cost row and FAQ carry no MERP amount", () => {
    const hits = lines
      .filter((l) =>
        /^immigration\/exit-reentry-permits(\.\w\w)?\.mdx/.test(l.at),
      )
      .filter(
        (l) =>
          exitPermitViolation(l.text) ||
          (/^\|\s*(Cost|Biaya|Costo|Coût|Стоимость)\s*\|/.test(l.text) &&
            hasAmount(l.text)) ||
          (/^\|\s*MERP\s*\|/.test(l.text) &&
            hasAmount(l.text) &&
            !governmentMerpFact(l.text)) ||
          (/MERP/.test(l.text) &&
            /(?:biaya|costo|prezzo|harga)/i.test(l.text) &&
            !/\bERP\b.*\d/.test(l.text) &&
            hasAmount(l.text)),
      )
      .map((l) => l.at);
    expect(hits).toEqual([]);
  });
});
