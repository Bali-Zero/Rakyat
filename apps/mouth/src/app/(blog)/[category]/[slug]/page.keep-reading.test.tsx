import { renderToString } from "react-dom/server";
import { expect, it, vi } from "vitest";
import { getArticleByLocale } from "@/lib/blog/articles";
import { getRelatedArticles } from "@/lib/blog/related-articles";
import ArticlePage from "./page";

// The section this page had before was in the code and never on the page, so
// this renders the page itself. The list is a build file the tests do not have.
vi.mock("@/lib/blog/related-articles", () => ({ getRelatedArticles: vi.fn() }));
vi.mock("@/lib/api", () => ({ api: { blog: { getArticle: vi.fn() } } }));

async function sections(lang: string) {
  const page = await ArticlePage({
    params: Promise.resolve({
      category: "business",
      slug: "company-domicile-guide",
    }),
    searchParams: Promise.resolve({ lang }),
  });
  const html = new DOMParser().parseFromString(
    renderToString(page),
    "text/html",
  );
  return html.querySelectorAll('[aria-labelledby="keep-reading"]');
}

it("ends the article with the ones to read next, in its language", async () => {
  const next = await getArticleByLocale(
    "visas",
    "kitas-extension-renewal-guide",
    "it",
  );
  vi.mocked(getRelatedArticles).mockResolvedValue([
    { ...next!, publishedAt: new Date("2026-01-01") },
  ]);

  const found = await sections("it");
  expect(getRelatedArticles).toHaveBeenCalledWith(
    "business",
    "company-domicile-guide",
    "it",
  );
  expect(found).toHaveLength(1);
  expect(found[0].querySelector("h2")?.textContent).toBe("Continua a leggere");
  expect(found[0].querySelector("a")?.getAttribute("href")).toBe(
    "/it/visas/kitas-extension-renewal-guide",
  );
});

it("has no empty section when there is nothing to suggest", async () => {
  vi.mocked(getRelatedArticles).mockResolvedValue([]);
  expect(await sections("en")).toHaveLength(0);
});
