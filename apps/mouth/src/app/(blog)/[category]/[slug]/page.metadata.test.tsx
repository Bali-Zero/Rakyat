import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderToString } from "react-dom/server";
import {
  getArticleByLocale,
  getArticleBySlug,
  getIndexableArticleLocales,
} from "@/lib/blog/articles";
import { CATEGORY_MAP } from "@/lib/blog/categories";
import { generateArticleMetadata } from "@/lib/blog/metadata";
import type { Article, ArticleCategory } from "@/lib/blog/types";
import ArticlePage, { generateMetadata } from "./page";
import { generateMetadata as categoryMetadata } from "../layout";
import * as french from "../../fr/[category]/[slug]/page";
import * as indonesian from "../../id/[category]/[slug]/page";
import * as italian from "../../it/[category]/[slug]/page";
import * as russian from "../../ru/[category]/[slug]/page";

vi.mock("@/lib/blog/articles", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/blog/articles")>()),
  getArticleBySlug: vi.fn(),
  getArticleByLocale: vi.fn(),
  getIndexableArticleLocales: vi.fn(),
}));
vi.mock("./ArticleClient", () => ({
  ArticleClient: ({ languageLinks }: { languageLinks?: unknown }) =>
    languageLinks ?? null,
}));
vi.mock("@/components/blog/MDXContentRSC", () => ({ renderMDXBody: vi.fn() }));
vi.mock("next/navigation", async (importOriginal) =>
  importOriginal<typeof import("next/navigation")>(),
);

const article: Article = {
  id: "synthetic-article",
  slug: "bali-digital-nomad-complete-guide",
  title: "Synthetic article title",
  excerpt: "Synthetic article description.",
  content: "Synthetic article body.",
  coverImage: "/static/og-image.jpg",
  coverImageAlt: "Synthetic cover",
  category: "living",
  tags: [],
  author: {
    id: "synthetic-author",
    name: "Test author",
    avatar: "",
    role: "Test",
    isAI: false,
  },
  createdAt: new Date("2026-01-01T00:00:00Z"),
  updatedAt: new Date("2026-01-01T00:00:00Z"),
  status: "published",
  featured: false,
  trending: false,
  readingTime: 1,
  viewCount: 0,
  shareCount: 0,
  likeCount: 0,
  commentCount: 0,
  aiGenerated: false,
  relatedArticleIds: [],
  locale: "en",
};

const metadata = (category: string, lang?: string, slug = article.slug) =>
  generateMetadata({
    params: Promise.resolve({ category, slug }),
    searchParams: Promise.resolve(lang ? { lang } : {}),
  });

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(getArticleBySlug).mockResolvedValue(article);
  vi.mocked(getArticleByLocale).mockResolvedValue(article);
  // Keep synthetic-slug tests isolated from the real Magazine corpus. The
  // metadata fixture exercises one English URL unless a test opts into a
  // translated inventory explicitly.
  vi.mocked(getIndexableArticleLocales).mockReturnValue(["en"]);
});

describe("article metadata category validation", () => {
  it("uses actual bare and subfolder language hrefs for a translated canonical page", async () => {
    const translated = { ...article, locale: "id" as const };
    vi.mocked(getArticleByLocale).mockResolvedValue(translated);
    vi.mocked(getIndexableArticleLocales).mockReturnValue(["en", "id"]);

    const result = await metadata("living", "id");
    expect(result.alternates).toEqual({
      canonical:
        "https://balizero.com/id/living/bali-digital-nomad-complete-guide",
      languages: {
        en: "https://balizero.com/living/bali-digital-nomad-complete-guide",
        id: "https://balizero.com/id/living/bali-digital-nomad-complete-guide",
        "x-default":
          "https://balizero.com/living/bali-digital-nomad-complete-guide",
      },
    });
  });

  it("server-renders the production language switcher and omits it for the English fallback", async () => {
    const translated = { ...article, locale: "id" as const };
    vi.mocked(getArticleByLocale).mockResolvedValue(translated);
    vi.mocked(getIndexableArticleLocales).mockReturnValue(["en", "id"]);
    const translatedPage = await ArticlePage({
      params: Promise.resolve({ category: "living", slug: article.slug }),
      searchParams: Promise.resolve({ lang: "id" }),
    });
    const translatedHtml = renderToString(translatedPage);
    expect(translatedHtml).toContain(
      'href="https://balizero.com/living/bali-digital-nomad-complete-guide"',
    );
    expect(translatedHtml).toContain(
      'href="https://balizero.com/id/living/bali-digital-nomad-complete-guide"',
    );

    vi.mocked(getArticleBySlug).mockResolvedValue(article);
    vi.mocked(getIndexableArticleLocales).mockReturnValue(["en"]);
    const fallbackPage = await ArticlePage({
      params: Promise.resolve({ category: "living", slug: article.slug }),
      searchParams: Promise.resolve({}),
    });
    expect(renderToString(fallbackPage)).not.toContain("Article languages");
  });

  describe.each([
    ["fr", french],
    ["id", indonesian],
    ["it", italian],
    ["ru", russian],
  ] as const)("/%s/[category]/[slug]", (lang, route) => {
    const props = {
      params: Promise.resolve({ category: "living", slug: article.slug }),
    };

    it("renders the requested translation with its own canonical URL", async () => {
      vi.mocked(getArticleByLocale).mockResolvedValue({
        ...article,
        locale: lang,
      });
      vi.mocked(getIndexableArticleLocales).mockReturnValue(["en", lang]);

      const canonical = `https://balizero.com/${lang}/living/${article.slug}`;
      const meta = await route.generateMetadata(props);
      expect(meta.alternates?.canonical).toBe(canonical);
      expect(renderToString(await route.default(props))).toContain(
        `href="${canonical}"`,
      );
      expect(getArticleByLocale).toHaveBeenCalledWith(
        "living",
        article.slug,
        lang,
      );
      expect(getArticleBySlug).not.toHaveBeenCalled();
    });

    it("marks the English fallback noindex and redirects permanently", async () => {
      const meta = await route.generateMetadata(props);
      expect(meta.robots).toEqual({ index: false, follow: true });
      expect(meta.alternates?.canonical).toBe(
        `https://balizero.com/living/${article.slug}`,
      );
      await expect(route.default(props)).rejects.toMatchObject({
        digest: `NEXT_REDIRECT;replace;/living/${article.slug};308;`,
      });
    });

    it("rejects unknown categories before looking up translations", async () => {
      const meta = await route.generateMetadata({
        params: Promise.resolve({
          category: "not-a-category",
          slug: article.slug,
        }),
      });
      expect(meta.robots).toEqual({ index: false, follow: false });
      expect(getArticleByLocale).not.toHaveBeenCalled();
    });
  });

  // /blog/<real living slug> reproduced the defect: the parent renders its
  // not-found boundary, while the child's fallback lookup finds a real article
  // and overrides the parent's noindex metadata with index + googlebot.
  for (const lang of [undefined, "fr"]) {
    it.each([
      "blog",
      "not-a-category",
      "constructor",
      "toString",
      "hasOwnProperty",
      "valueOf",
      "__proto__",
    ])(
      `rejects /%s/<existing slug> before lookup (lang=${lang ?? "en"})`,
      async (category) => {
        const result = await metadata(category, lang);
        const parent = await categoryMetadata({
          params: Promise.resolve({ category }),
        });
        expect(result).toEqual({ title: parent.title, robots: parent.robots });
        expect(getArticleBySlug).not.toHaveBeenCalled();
        expect(getArticleByLocale).not.toHaveBeenCalled();
      },
    );
  }

  for (const lang of [undefined, "fr"]) {
    it.each<ArticleCategory>([
      "visas",
      "business",
      "taxes",
      "property",
      "living",
      "trends",
    ])(
      `preserves canonical /%s article metadata (lang=${lang ?? "en"})`,
      async (category) => {
        const current = { ...article, category };
        vi.mocked(getArticleBySlug).mockResolvedValue(current);
        vi.mocked(getArticleByLocale).mockResolvedValue(current);
        expect(await metadata(category, lang)).toEqual(
          generateArticleMetadata(current),
        );
        if (lang) {
          expect(getArticleByLocale).toHaveBeenCalledWith(
            category,
            article.slug,
            lang,
          );
          expect(getArticleBySlug).not.toHaveBeenCalled();
        } else {
          expect(getArticleBySlug).toHaveBeenCalledWith(category, article.slug);
          expect(getArticleByLocale).not.toHaveBeenCalled();
        }
      },
    );

    it.each(
      Object.entries(CATEGORY_MAP).filter(
        ([alias, target]) => alias !== target,
      ),
    )(
      `rejects declared alias /%s -> /%s before lookup (lang=${lang ?? "en"})`,
      async (alias) => {
        const result = await metadata(alias, lang);
        const parent = await categoryMetadata({
          params: Promise.resolve({ category: alias }),
        });
        expect(result).toEqual({
          title: "Page not found",
          robots: { index: false, follow: false },
        });
        expect(result).toEqual({ title: parent.title, robots: parent.robots });
        expect(getArticleBySlug).not.toHaveBeenCalled();
        expect(getArticleByLocale).not.toHaveBeenCalled();
      },
    );
  }

  it.each([undefined, "fr"])(
    "preserves article.noIndex (lang=%s)",
    async (lang) => {
      const archived = { ...article, noIndex: true };
      vi.mocked(getArticleBySlug).mockResolvedValue(archived);
      vi.mocked(getArticleByLocale).mockResolvedValue(archived);
      const result = await metadata("living", lang);
      expect(result).toEqual(generateArticleMetadata(archived));
      expect(result.robots).toEqual({ index: false, follow: false });
      if (lang) {
        expect(getArticleByLocale).toHaveBeenCalledWith(
          "living",
          article.slug,
          lang,
        );
        expect(getArticleBySlug).not.toHaveBeenCalled();
      }
    },
  );

  it("retains notFound for a missing article in a canonical category", async () => {
    vi.mocked(getArticleBySlug).mockResolvedValue(null);
    await expect(metadata("living")).rejects.toThrow(
      "NEXT_HTTP_ERROR_FALLBACK;404",
    );
  });

  it("retains the existing static-file rejection before lookup", async () => {
    expect(await metadata("living", undefined, "cover.jpg")).toEqual({
      title: "Not Found",
    });
    expect(getArticleBySlug).not.toHaveBeenCalled();
    expect(getArticleByLocale).not.toHaveBeenCalled();
  });
});
