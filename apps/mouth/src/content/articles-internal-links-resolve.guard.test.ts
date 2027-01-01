import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// A link from an article to another article must name one that exists, in the section
// that serves it. The section page answers 200 with «page not found» for an unknown
// slug, so a wrong slug never shows up as an error.
// ARTICLES_TEST_DIR points a run at a copy of the articles (the RED check).
// Read: Markdown links and href="" in article files, with a full address, a path or a
// name relative to the section of the page. Not read: a bare «#», links to a section
// index, anchors inside the page, links to the app and the service pages (/visa/… and
// /guides/… too), http:// addresses, href={…}, reference links, a link broken over two
// lines, and the relatedArticles list of the frontmatter.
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
const APP_PAGES = new Set([
  "business/pt-pma-cost-calculator",
  "property/eligibility",
  "taxes/183-day-calculator",
  "taxes/gap",
]);
// article-route.tsx turns these two addresses, written exactly so, into the section of
// the same guide, in the language served (page.article-links.test.tsx checks the result).
const OWN_SECTION: Record<string, string> = {
  "business/starting-a-business-in-indonesia-complete-guide":
    "](/insights/business/pt-pma-vs-pt-pmdn-comparison)",
  "immigration/airport-procedures":
    "](/insights/immigration/customs-declaration)",
};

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
  /\]\(\s*([^)\s]+)(?:\s+["'][^)]*)?\)|href=(?:"([^"]+)"|'([^']+)')/g;

// dir: the folder of the article that carries the link.
const missing = (text: string, dir = "business") =>
  [...text.matchAll(LINK)].flatMap(([, markdown, double, single]) => {
    const target = (markdown ?? double ?? single)
      .replace(/^https:\/\/(?:www\.)?balizero\.com(?=\/)/, "")
      .replace(/[?#].*$/, "");
    if (!target || /^[a-z][a-z+.-]*:/i.test(target)) return [];
    const parts = path.posix
      .join("/", SECTION[dir] ?? dir, "/")
      .concat(target)
      .split("/");
    const route = target.startsWith("/")
      ? target.split("/").filter(Boolean)
      : path.posix.normalize(parts.join("/")).split("/").filter(Boolean);
    if (/^(?:id|it|fr|ru)$/.test(route[0] ?? "")) route.shift();
    const prefix = /^(?:insights|news|articles)$/.test(route[0] ?? "")
      ? route.shift()
      : undefined;
    const [section, slug] = route;
    if (!section) return [];
    if (!slug) {
      // /insights/<slug>, /news/<slug> and /articles/<slug> name no section: no page.
      return prefix && !(section in SECTION) ? [`${prefix}/${section}`] : [];
    }
    if (!(section in SECTION)) return [];
    const page = `${SECTION[section]}/${slug}`;
    return served.has(page) || APP_PAGES.has(page)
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
    ["[x](/insights/no-such-article-2026)", "insights/no-such-article-2026"],
    ["[x](/articles/no-such-article)", "articles/no-such-article"],
    // A name without a path is read in the section of the page.
    ["[x](no-such-article)", "business/no-such-article"],
    ["[x](original-url)", "business/original-url"],
    ['[x](/taxes/no-such-article "a title")', "taxes/no-such-article"],
    ["<a href='/taxes/no-such-article'>x</a>", "taxes/no-such-article"],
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
    "[x](kbli-2025-construction-building)",
    "[x](#)",
    "[x](mailto:someone@example.com)",
    "[x](/property/eligibility)",
    "[x](/insights/business)",
    "[x](/services/visa)",
    "[x](https://www.pajak.go.id/taxes/anything)",
  ])("spares %s", (text) => {
    expect(missing(text)).toEqual([]);
  });

  it("no article links to a page that does not exist", () => {
    const offenders = files.flatMap((rel) => {
      const own = OWN_SECTION[rel.replace(/(?:\.(?:id|it|fr|ru))?\.mdx$/, "")];
      const text = fs.readFileSync(path.join(articlesDir, rel), "utf8");
      return (own ? text.split(own).join("](#)") : text)
        .split("\n")
        .flatMap((line, i) =>
          missing(line, rel.split("/")[0]).map(
            (target) => `${rel}:${i + 1} -> /${target}`,
          ),
        );
    });
    expect(offenders).toEqual([]);
  });
});
