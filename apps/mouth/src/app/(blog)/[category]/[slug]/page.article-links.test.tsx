import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { getArticleByLocale } from "@/lib/blog/articles";
import { renderMDXBody } from "@/components/blog/MDXContentRSC";
import ArticlePage from "./page";

vi.mock("@/lib/blog/articles", async (original) => {
  const mod = await original<typeof import("@/lib/blog/articles")>();
  return { ...mod, getArticleByLocale: vi.fn(mod.getArticleByLocale) };
});
vi.mock("@/components/blog/MDXContentRSC", async (original) => {
  const mod =
    await original<typeof import("@/components/blog/MDXContentRSC")>();
  return { ...mod, renderMDXBody: vi.fn(mod.renderMDXBody) };
});
// Load the browser-only Markdown fallback eagerly so we can inspect its HTML.
vi.mock("next/dynamic", async () => {
  const Markdown = (await import("react-markdown")).default;
  return { default: () => Markdown };
});
vi.mock("@/components/blog", () => ({
  CategoryBadge: () => null,
  TableOfContents: () => null,
  FloatingToc: () => null,
  ReadingProgress: () => null,
  ArticleCard: () => null,
  NewsletterSidebar: () => null,
  ArticleEngagement: () => null,
}));
vi.mock("@/components/lead/WhatsAppLeadButton", () => ({
  WhatsAppLeadButton: () => null,
}));
vi.mock("@/lib/api", () => ({ api: { blog: { getArticle: vi.fn() } } }));

const params = { category: "business", slug: "company-domicile-guide" };
const target = "/business/foreign-company-incorporation-steps";

async function bodyLinks(lang: string, mode = "server") {
  const page = await ArticlePage({
    params: Promise.resolve(params),
    searchParams: Promise.resolve({ lang }),
  });
  const doc = new DOMParser().parseFromString(
    renderToString(page),
    "text/html",
  );
  expect(Boolean(doc.querySelector("article .mdx-content"))).toBe(
    mode === "server",
  );
  return Array.from(doc.querySelectorAll("article a"), (a) =>
    a.getAttribute("href"),
  );
}

describe("links inside translated articles", () => {
  it.each(["it", "id"])(
    "keeps %s on the related PT PMA guide",
    async (lang) => {
      const links = await bodyLinks(lang);
      expect(links).toContain(target + "?lang=" + lang);
    },
  );

  it("uses the served language after an English fallback", async () => {
    const article = await getArticleByLocale(
      params.category,
      params.slug,
      "it",
    );
    vi.mocked(getArticleByLocale).mockResolvedValueOnce({
      ...article!,
      locale: "en",
      content: "[English](" + target + ")",
    });
    expect(await bodyLinks("it")).toContain(target);
  });

  it.each(["server", "fallback"])(
    "localizes only qualifying links in %s rendering",
    async (mode) => {
      const article = await getArticleByLocale(
        params.category,
        params.slug,
        "it",
      );
      const untouched = [
        target + "?lang=fr#old",
        target + "?src=a&lang=en",
        target + "?%6Cang=fr",
        "/business/no-such-target",
        "/living/living-in-bali-honest-guide",
        "/news/foreign-company-incorporation-steps",
        "/services/company",
        "/contact",
        "/kbli/56101",
        "//example.org" + target,
        "https://example.org" + target,
        "#here",
      ];
      vi.mocked(getArticleByLocale).mockResolvedValueOnce({
        ...article!,
        content: [
          "[direct](" + target + "?ref=a%20b#cost)",
          "[legacy](/insights" + target + ")",
          "[absolute](https://balizero.com" + target + ")",
          "[alias](/insights/immigration/airport-procedures#entry)",
          ...untouched.map((href) => "[other](" + href + ")"),
        ].join("\n\n"),
      });
      if (mode === "fallback")
        vi.mocked(renderMDXBody).mockRejectedValueOnce(
          new Error("MDX failure"),
        );
      const links = await bodyLinks("it", mode);
      expect(links).toContain(target + "?lang=it");
      expect(links).toContain(target + "?ref=a%20b&lang=it#cost");
      expect(links).toContain("https://balizero.com" + target + "?lang=it");
      expect(links).toContain("/visas/airport-procedures?lang=it#entry");
      expect(links).toEqual(expect.arrayContaining(untouched));
    },
  );
});

import { extractHeadings } from "@/components/blog/TableOfContents";

describe("section and guide navigation", () => {
  it.each(["server", "fallback"])(
    "keeps distinct local targets in %s",
    async (mode) => {
      const article = await getArticleByLocale(
        params.category,
        params.slug,
        "ru",
      );
      const content = [
        "## Выбор **формы**",
        "### Документы для ВНЖ",
        "#### Документы для ВНЖ",
        "## Таможня",
        "## Tarifs & coûts",
        "~~~",
        "## Ignore this code example",
        "~~~",
        "[КИТАС](/immigration/kitas-application-2026)",
        "[КИТАП](/immigration/kitas-vs-kitap-everything-you-need-to-know)",
        "[Карта](/guides/kpp-locations)",
        "[Сайт](https://example.org/visa/kitas)",
      ].join("\n\n");
      vi.mocked(getArticleByLocale).mockResolvedValueOnce({
        ...article!,
        locale: "ru",
        content,
      });
      if (mode === "fallback")
        vi.mocked(renderMDXBody).mockRejectedValueOnce(new Error("fallback"));
      const page = await ArticlePage({
        params: Promise.resolve(params),
        searchParams: Promise.resolve({ lang: "ru" }),
      });
      const doc = new DOMParser().parseFromString(
        renderToString(page),
        "text/html",
      );
      const ids = extractHeadings(content).map((x) => x.id);
      expect(ids).toEqual([
        "выбор-формы",
        "документы-для-внж",
        "документы-для-внж-2",
        "таможня",
        "tarifs-cots",
      ]);
      for (const id of ids)
        expect(doc.querySelectorAll('[id="' + id + '"]')).toHaveLength(1);
      const links = Array.from(doc.querySelectorAll("article a"), (x) =>
        x.getAttribute("href"),
      );
      expect(links).toEqual(
        expect.arrayContaining([
          "https://example.org/visa/kitas",
          "https://www.google.com/maps/search/?api=1&query=KPP%20Pratama%20Bali",
        ]),
      );
      expect(
        links.some((x) =>
          x?.startsWith("/visas/from-visitor-to-resident-bali-visas-vskitas"),
        ),
      ).toBe(true);
      expect(
        links.some((x) =>
          x?.startsWith("/visas/kitap-permanent-residence-guide"),
        ),
      ).toBe(true);
    },
  );
  it.each(["en", "id", "it", "fr", "ru"])(
    "routes company and customs readers to the intended local section in %s",
    async (lang) => {
      for (const [category, slug, oldPath] of [
        [
          "business",
          "starting-a-business-in-indonesia-complete-guide",
          "/insights/business/pt-pma-vs-pt-pmdn-comparison",
        ],
        [
          "visas",
          "airport-procedures",
          "/insights/immigration/customs-declaration",
        ],
      ]) {
        const page = await ArticlePage({
          params: Promise.resolve({ category, slug }),
          searchParams: Promise.resolve({ lang }),
        });
        const doc = new DOMParser().parseFromString(
          renderToString(page),
          "text/html",
        );
        const hrefs = Array.from(
          doc.querySelectorAll("article a"),
          (x) => x.getAttribute("href") || "",
        );
        expect(hrefs).not.toContain(oldPath);
        const anchors = hrefs
          .filter((t) => t.startsWith("#"))
          .map((t) => doc.getElementById(decodeURIComponent(t.slice(1))));
        expect(
          anchors.some(
            (t) =>
              t?.tagName === "H2" &&
              /Customs|Douanes|Dogana|Bea Cukai|Таможня|Company Types|tipi di società|types d.entreprises|Jenis-Jenis Perusahaan|типов индонезийских/i.test(
                t.textContent || "",
              ),
          ),
        ).toBe(true);
      }
    },
    15000,
  );
});
