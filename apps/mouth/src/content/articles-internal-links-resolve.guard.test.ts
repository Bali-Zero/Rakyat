import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// A link from an article to another article must name one that exists, in the section
// that serves it. The section page answers 200 with «page not found» for an unknown
// slug, so a wrong slug never shows up as an error.
// ARTICLES_TEST_DIR points a run at a copy of the articles (the RED check).
// Limits: Markdown links and href="" in article files; anchors, query strings and
// links to a section index are not checked.
const articlesDir = path.resolve(
  process.env.ARTICLES_TEST_DIR ??
    path.join(process.cwd(), "src/content/articles"),
);
const SECTION: Record<string, string> = {
  immigration: "visas",
  visas: "visas",
  tax: "taxes",
  "tax-legal": "taxes",
  taxes: "taxes",
  business: "business",
  business_regulations: "business",
  "digital-nomad": "living",
  lifestyle: "living",
  living: "living",
  emerging_trends: "trends",
  trends: "trends",
  property: "property",
  tech: "tech",
};
// Pages of the app that live under a section and are not articles.
const APP_PAGES = new Set(["property/eligibility", "taxes/gap"]);

const files = fs
  .readdirSync(articlesDir, { withFileTypes: true })
  .filter((entry) => entry.isDirectory())
  .flatMap((dir) =>
    fs
      .readdirSync(path.join(articlesDir, dir.name))
      .filter((name) => name.endsWith(".mdx"))
      .map((name) => `${dir.name}/${name}`),
  );
const served = new Set(
  files
    .filter((rel) => !/\.(?:id|it|fr|ru)\.mdx$/.test(rel))
    .map((rel) => {
      const [dir, name] = rel.split("/");
      return `${SECTION[dir] ?? dir}/${name.slice(0, -4)}`;
    }),
);

const LINK =
  /(?:\]\(|href=")(?:https:\/\/(?:www\.)?balizero\.com)?\/(?:(?:id|it|fr|ru)\/)?(?:(insights|news)\/)?([a-z_-]+)(?:\/([a-z0-9-]+))?\/?(?=[)"#?])/g;

const missing = (text: string) =>
  [...text.matchAll(LINK)].flatMap(([, prefix, section, slug]) => {
    if (!slug) {
      // /insights/<slug>, without a section, is served by no route.
      return prefix === "insights" && !(section in SECTION)
        ? [`insights/${section}`]
        : [];
    }
    if (!(section in SECTION)) return [];
    const target = `${SECTION[section]}/${slug}`;
    return served.has(target) || APP_PAGES.has(target)
      ? []
      : [`${section}/${slug}`];
  });

describe("links between articles resolve", () => {
  it("reads the articles and their links", () => {
    expect(files.length).toBeGreaterThan(500);
    expect(served.has("visas/kitas-extension-renewal-guide")).toBe(true);
    expect(served.has("taxes/corporate-income-tax")).toBe(true);
  });

  it.each([
    ["[x](/immigration/no-such-article)", "immigration/no-such-article"],
    ["[x](/insights/no-such-article)", "insights/no-such-article"],
    ["[x](/insights/business/no-such-article#faq)", "business/no-such-article"],
    ['<a href="/taxes/no-such-article">x</a>', "taxes/no-such-article"],
    // The slug exists, but in another section.
    [
      "[x](/business/kitas-extension-renewal-guide)",
      "business/kitas-extension-renewal-guide",
    ],
  ])("catches %s", (text, target) => {
    expect(missing(text)).toEqual([target]);
  });
  it.each([
    "[x](/immigration/kitas-extension-renewal-guide)",
    "[x](/visas/kitas-extension-renewal-guide#faq)",
    "[x](https://balizero.com/insights/immigration/kitas-extension-renewal-guide)",
    "[x](/property/eligibility)",
    "[x](/insights/business)",
    "[x](/services/visa)",
    "[x](https://www.pajak.go.id/taxes/anything)",
  ])("spares %s", (text) => {
    expect(missing(text)).toEqual([]);
  });

  it("no article links to a page that does not exist", () => {
    const offenders = files.flatMap((rel) =>
      fs
        .readFileSync(path.join(articlesDir, rel), "utf8")
        .split("\n")
        .flatMap((line, i) =>
          missing(line).map((target) => `${rel}:${i + 1} -> /${target}`),
        ),
    );
    expect(offenders).toEqual([]);
  });
});
