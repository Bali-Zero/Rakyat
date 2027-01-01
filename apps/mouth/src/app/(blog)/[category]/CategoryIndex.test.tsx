import { render, screen, within } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/i18n", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));
vi.mock("@/components/blog/NewsletterForm", () => ({
  NewsletterSidebar: () => null,
}));

import CategoryIndex from "./CategoryIndex";
import {
  ARTICLE_CATEGORIES,
  INDEXED_CATEGORIES,
  type IndexedCategory,
} from "@/lib/blog/category-page";
import type { ArticleListItem } from "@/lib/blog/types";

function item(n: number, publishedAt: string): ArticleListItem {
  return {
    id: `id-${n}`,
    slug: `slug-${n}`,
    title: `Article ${n}`,
    excerpt: `Excerpt ${n}`,
    coverImage: "/c.jpg",
    category: "business",
    author: { id: "a", name: "Team", avatar: "", role: "", isAI: false },
    publishedAt: new Date(publishedAt),
    readingTime: 3,
    viewCount: 0,
    featured: n === 3,
    trending: false,
    aiGenerated: false,
  };
}

const ARTICLES = [
  item(1, "2026-12-30T00:00:00Z"),
  item(2, "2026-12-02T00:00:00Z"),
  item(3, "2026-11-30T20:00:00Z"),
  item(4, "2026-11-10T00:00:00Z"),
];

function index(page = 1, category: IndexedCategory = "business") {
  return (
    <CategoryIndex
      category={category}
      articles={ARTICLES}
      page={page}
      totalPages={19}
      total={444}
    />
  );
}

const hrefs = (el: HTMLElement) =>
  within(el)
    .getAllByRole("link")
    .map((a) => a.getAttribute("href"));

describe("category menu", () => {
  // Regression: the menu was made of buttons that sent the reader to
  // /news/<category>, a 404 on production from every category page.
  it.each(INDEXED_CATEGORIES)("on /%s links pages that exist", (category) => {
    render(index(1, category));
    const nav = screen.getByRole("navigation", { name: "Article categories" });
    expect(hrefs(nav)).toEqual([
      "/news",
      ...ARTICLE_CATEGORIES.map((c) => `/${c}`),
    ]);
    const current = nav.querySelector("[aria-current]");
    expect(current).toHaveAttribute("href", `/${category}`);
    expect(current).toHaveAttribute("aria-current", "page");
  });

  it("does not call page 1 the current page from page 2", () => {
    render(index(2));
    const nav = screen.getByRole("navigation", { name: "Article categories" });
    expect(nav.querySelector("[aria-current]")).toHaveAttribute(
      "aria-current",
      "true",
    );
  });
});

describe("article list", () => {
  it("links every article once, at its canonical URL", () => {
    render(index());
    const links = screen
      .getAllByRole("link")
      .map((a) => a.getAttribute("href"))
      .filter((h) => h?.includes("/slug-"));
    expect(links).toEqual([1, 2, 3, 4].map((n) => `/business/slug-${n}`));
  });

  it("leads with the newest article on page 1 only", () => {
    const { unmount } = render(index(1));
    expect(
      screen.getByRole("heading", { level: 2, name: "Article 1" }),
    ).toBeInTheDocument();
    unmount();
    render(index(2));
    expect(
      screen.getByRole("heading", { level: 3, name: "Article 1" }),
    ).toBeInTheDocument();
  });

  it("groups by the month in Bali", () => {
    render(index());
    const december = screen.getByRole("region", { name: "December 2026" });
    // Article 3 went out on 30 November 20:00 UTC: 1 December in Bali.
    expect(hrefs(december)).toEqual(["/business/slug-2", "/business/slug-3"]);
  });

  it("is readable before any script runs", () => {
    const html = renderToStaticMarkup(index());
    expect(html).toContain("Article 4");
    expect(html).not.toMatch(/opacity:\s*0/);
  });

  it("prints no view counts: the site does not measure them", () => {
    const { container } = render(index());
    expect(container.textContent).not.toMatch(/views|popular/i);
  });
});

describe("pages", () => {
  it("links the neighbours and marks the current page", () => {
    render(index(2));
    const nav = screen.getByRole("navigation", { name: "Pages" });
    expect(within(nav).getByText("Newer").closest("a")).toHaveAttribute(
      "href",
      "/business",
    );
    expect(within(nav).getByText("Older").closest("a")).toHaveAttribute(
      "href",
      "/business/page/3",
    );
    expect(within(nav).getByRole("link", { name: "Page 2" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("is absent when one page holds everything", () => {
    render(
      <CategoryIndex
        category="trends"
        articles={ARTICLES}
        page={1}
        totalPages={1}
        total={4}
      />,
    );
    expect(screen.queryByRole("navigation", { name: "Pages" })).toBeNull();
  });
});
