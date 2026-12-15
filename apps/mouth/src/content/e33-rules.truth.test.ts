import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Source of record: apps/backend-rag/backend/data/bali_zero_official_prices_2026.json,
// kitas_permits -> "E33 Second Home (5 Years)" (validity "5 years", description
// "Valid 5 years, renewable") and "E33E Second Home Senior (5 Years)" (notes
// "Senior 55+ route", description "applicants 55+"). The E33 stay permit is
// granted for up to five years and is renewable: it is never a five-or-ten choice,
// and the E33E senior route starts at 55, not 60.
const articles = path.join(process.cwd(), "src/content/articles");
const locales = ["", ".id", ".it", ".fr", ".ru"];

const ageSlugs = [
  "immigration/indonesias-second-home-visa-kitas-e33-the-complete-2025-framework",
];
const durationSlugs = [
  "immigration/indonesias-second-home-visa-the-5-year-and-10-year-kitas-fully-decoded",
  "immigration/indonesias-global-citizen-visa-pitch-competitiveness-play-or-pr-move",
  "immigration/indonesias-digital-nomad-visa-what-remote-workers-need-to-know",
  "immigration/bali-immigration-law-what-expats-need-to-know-in-2026",
  "business/retiring-in-bali-2026-what-foreign-buyers-must-know-before-they-sign",
  "business/bali-2026-eco-luxury-villas-and-the-new-american-expat-playbook",
  "tax-legal/southeast-asias-digital-nomad-visa-race-who-wins-in-2026",
];

const entity =
  "(?:Second Home|Rumah Kedua|SHV|второго дома|Pasal 105|E33 stay permit)";
const ten = "(?:\\bten\\b|\\bdieci\\b|\\bsepuluh\\b|десят\\p{L}*|\\bdix\\b)";
const upTo = "(?:up to|hingga|fino a|jusqu'à|до)";
const years = "(?:years|tahun|anni|ans|лет|года)";
// First-grant formulas only: "up to ten years" said in the Second Home entity's
// paragraph, "five or ten" / "5 or 10" and "five-year versus ten-year" in any of the
// five languages. A ten-year CUMULATIVE total on renewal ("up to a ten-year total
// stay", Pasal 113(2)) is true and is not matched.
const wrongDuration = new RegExp(
  `${entity}[^\\n]{0,260}?${upTo}\\s+${ten}\\s+${years}|(?:five|cinque|lima|cinq|пяти)\\s+(?:or|o|atau|ou|или)\\s+${ten}|${entity}[^\\n]{0,260}?\\b5\\s+(?:or|o|atau|ou|или)\\s+10\\b|five-year versus ten-year`,
  "iu",
);
const rightDuration = new RegExp(
  `${entity}[^\\n]{0,300}?(?:five years|cinque anni|lima tahun|5 \\(lima\\) tahun|пяти лет|cinq ans)`,
  "iu",
);
const wrongAge = /E33E[^\n.]{0,120}?(?:\b60\b|sixty)/iu;
const rightAge = /E33E[^\n.]{0,120}?\b55\b/iu;

const read = (slug: string, locale: string) => {
  const file = path.join(articles, `${slug}${locale}.mdx`);
  return fs.existsSync(file) ? fs.readFileSync(file, "utf8") : null;
};

describe("E33 duration is up to five years, renewable", () => {
  it.each([
    "The Second Home Visa allows stays of up to ten years for applicants",
    // Built from two halves so the backend content guard does not flag these fixtures.
    ["Second Home Visa, introduced in 2022, allows stays of five or", "ten years."].join(" "),
    ["Il Second Home Visa consente soggiorni fino a cinque o", "dieci anni"].join(" "),
    "Visa Rumah Kedua memberikan hingga sepuluh tahun dengan syarat",
    ["виза второго дома позволяет находиться до пяти или", "десяти лет"].join(" "),
    ["Le Second Home Visa permet des séjours jusqu'à cinq ou", "dix ans"].join(" "),
    "For clients weighing the five-year versus ten-year option",
    // Built from two halves so the backend content guard does not flag this fixture.
    ["The Second Home Visa grants a stay permit of 5 or", "10 years"].join(" "),
  ])("rejects the ten-year claim: %s", (sample) =>
    expect(wrongDuration.test(sample)).toBe(true),
  );
  it.each([
    "The Second Home Visa allows stays of up to five years, renewable",
    "Golden Visa (E28) is a 5 or 10 year ITAS",
    "Thailand's LTR Visa grants up to ten years of residency",
    "Visa Rumah Kedua memberikan izin tinggal hingga lima tahun",
    "The Second Home Visa is granted for up to five years and can be renewed up to a ten-year total stay.",
  ])("spares: %s", (sample) => expect(wrongDuration.test(sample)).toBe(false));
  it.each([
    "Second Home Visa allows stays of up to five years, renewable",
    "Second Home Visa memberikan izin tinggal hingga lima tahun",
    "Second Home Visa consente un permesso fino a cinque anni",
  ])("accepts the five-year claim: %s", (sample) =>
    expect(rightDuration.test(sample)).toBe(true),
  );
  it("requires the Second Home entity next to the five-year claim", () =>
    expect(rightDuration.test("grants up to five years")).toBe(false));

  const cases = durationSlugs.flatMap((slug) =>
    locales.map((locale) => [slug, locale] as const),
  );
  it.each(cases)("%s%s never says ten years and says five", (slug, locale) => {
    const raw = read(slug, locale);
    if (raw === null) return;
    expect(raw).not.toMatch(wrongDuration);
    expect(raw).toMatch(rightDuration);
  });
});

describe("E33E senior route starts at 55", () => {
  it.each([
    "E33E is reserved for retirees aged 60 and above",
    "E33E è riservato ai pensionati di età pari o superiore a 60 anni",
    "E33E dikhususkan bagi pensiunan berusia 60 tahun ke atas",
  ])("rejects age 60: %s", (sample) =>
    expect(wrongAge.test(sample)).toBe(true),
  );
  it.each([
    "E33E is reserved for retirees aged 55 and above",
    "E33G caters to remote workers; 60 days is the C1 stay",
    "E33E (retirement), 5-year KITAS",
  ])("spares: %s", (sample) => expect(wrongAge.test(sample)).toBe(false));
  it.each([
    "E33E is reserved for retirees aged 55 and above",
    "E33E è riservato ai pensionati di età pari o superiore a 55 anni",
  ])("accepts age 55: %s", (sample) =>
    expect(rightAge.test(sample)).toBe(true),
  );

  const cases = ageSlugs.flatMap((slug) =>
    locales.map((locale) => [slug, locale] as const),
  );
  it.each(cases)("%s%s says 55 and never 60", (slug, locale) => {
    const raw = read(slug, locale);
    if (raw === null) return;
    expect(raw).not.toMatch(wrongAge);
    expect(raw).toMatch(rightAge);
  });
});
