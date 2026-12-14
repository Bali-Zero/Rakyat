import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Fourteen short news articles written by an older news pipeline ended their
// facts paragraph in the middle of a word or sentence just before the
// AskZantara block, and cut the TL;DR bold line the same way. The base body and
// every translation must end on a complete sentence. Source of record for the
// completions: the pipeline run record (executive brief / the facts field).
const root = path.join(process.cwd(), "src/content/articles");
const locales = ["", ".id", ".it", ".fr", ".ru"];

const broken: [string, string][] = [
  [ "immigration", "indonesia-eyes-visa-overhaul-to-boost-intl-student-numbers" ],
  [ "immigration", "obtaining-a-work-permit-in-indonesia" ],
  [ "immigration", "bali-immigration-issues-more-emergency-stay-permits-as-middle-east-travel-disruptions-continue-the-bali-sun" ],
  [ "immigration", "february-2026-global-immigration-recap-apac-work-visas" ],
  [ "emerging_trends", "microsoft-to-invest-17-billion-in-indonesia-for-ai-cloud" ],
  [ "emerging_trends", "thailand-ai-regulations-2026-what-businesses-need-now" ],
  [ "lifestyle", "coco-la-tua-guida-per-bali" ],
  [ "tax-legal", "asian-countries-offering-digital-nomad-visas-in-2026" ],
  [ "tax-legal", "bali-digital-nomad-visa-how-to-apply-simify" ],
  [ "tax-legal", "dubai-updates-digital-nomad-remote-work-visa-lower-fees-faster-online-approval" ],
  [ "immigration", "indonesia-builds-legal-defense-as-us-trade-probe-escalates" ],
  [ "business_regulations", "ojk-tightens-foreign-worker-rules-in-indonesian-banks" ],
  [ "business_regulations", "bank-indonesia-tightens-fx-rules-in-april-to-defend-rupiah" ],
  [ "immigration", "crypto-vs-forex-in-indonesia-which-is-better-for-expats" ]
];

const END_BODY = /[.!?»”"]\s*(\*\*)?\s*$/;
const END_TLDR = /[.!?»”"]\s*\*\*\s*$/;

// The TL;DR bold line and the last prose line of the section that follows it
// (the facts paragraph), which is where the cut happened.
function readEnds(raw: string): { tldr: string; last: string } {
  const lines = raw.replace(/\r\n/g, "\n").split("\n");
  const ti = lines.findIndex((l) => l.startsWith("**"));
  if (ti < 0) throw new Error("no TL;DR bold line");
  const j = lines.findIndex((l, i) => i > ti && l.trim() === "---");
  const e = lines.findIndex((l, i) => i > j && l.trim() === "---");
  const prose = lines
    .slice(j + 1, e)
    .filter((l) => l.trim() !== "" && !l.startsWith("#"));
  return { tldr: lines[ti], last: prose[prose.length - 1] };
}

describe("readEnds and the end patterns", () => {
  it("flags a cut line and accepts finished ones", () => {
    expect(END_BODY.test("the process involves the Ministry of Manpower (Kemnaker) an")).toBe(false);
    expect(END_BODY.test("ends well.")).toBe(true);
    expect(END_BODY.test("Question?")).toBe(true);
    expect(END_BODY.test("ferme la phrase »")).toBe(true);
    expect(END_BODY.test("ends in bold **done.**")).toBe(true);
    expect(END_TLDR.test("**Cut in the middle of a wo**")).toBe(false);
    expect(END_TLDR.test("**A whole sentence.**")).toBe(true);
    expect(END_TLDR.test("**A whole sentence. **")).toBe(true);
  });
  it("reads the facts paragraph and not the checklist after it", () => {
    const raw = "---\ntitle: x\n---\n\n## TL;DR\n\n**Done.**\n\n---\n\n## Facts\n\nFirst line.\nLast prose line.\n\n---\n\n<Checklist\n  title=\"t\"\n/>\n\n---\n\n<AskZantara />\n";
    const r = readEnds(raw);
    expect(r.last).toBe("Last prose line.");
    expect(r.tldr).toBe("**Done.**");
  });
});

describe("cut-short news bases end on a complete sentence in every locale", () => {
  for (const [category, slug] of broken) {
    for (const loc of locales) {
      const file = path.join(root, category, slug + loc + ".mdx");
      if (!fs.existsSync(file)) continue;
      const { tldr, last } = readEnds(fs.readFileSync(file, "utf8"));
      it(`${slug}${loc} facts paragraph ends with sentence punctuation`, () => {
        expect(last, last.slice(-80)).toMatch(END_BODY);
        expect(last.endsWith("...")).toBe(false);
      });
      it(`${slug}${loc} TL;DR ends with sentence punctuation`, () => {
        expect(tldr, tldr.slice(-80)).toMatch(END_TLDR);
        expect(tldr.endsWith("...**")).toBe(false);
      });
    }
  }

  it("covers all fourteen bases", () => {
    expect(broken).toHaveLength(14);
    for (const [category, slug] of broken) {
      expect(fs.existsSync(path.join(root, category, slug + ".mdx"))).toBe(true);
    }
  });

  it("the crypto article does not state the unverified tax rates", () => {
    for (const loc of locales) {
      const file = path.join(
        root,
        "immigration",
        "crypto-vs-forex-in-indonesia-which-is-better-for-expats" + loc + ".mdx",
      );
      const raw = fs.readFileSync(file, "utf8");
      expect(raw).not.toMatch(/0[.,]1\s?%/);
    }
  });
});

describe("innocence samples: finished articles pass the same patterns", () => {
  const samples: [string, string][] = [
    ["immigration", "bali-immigration-issues-more-emergency-stay-permits-as-middle-east-travel-disruptions-continue-the-bali-sun"],
  ];
  it("a translation that was already whole still reads as whole", () => {
    // These two ended correctly before the fix and must keep doing so.
    const a = readEnds(
      fs.readFileSync(
        path.join(root, "tax-legal", "bali-digital-nomad-visa-how-to-apply-simify.ru.mdx"),
        "utf8",
      ),
    );
    expect(a.last).toMatch(END_BODY);
    const b = readEnds(
      fs.readFileSync(
        path.join(root, "emerging_trends", "thailand-ai-regulations-2026-what-businesses-need-now.it.mdx"),
        "utf8",
      ),
    );
    expect(b.tldr).toMatch(END_TLDR);
    expect(samples.length).toBeGreaterThan(0);
  });
});
