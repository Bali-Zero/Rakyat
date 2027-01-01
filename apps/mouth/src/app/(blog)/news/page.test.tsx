import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ArticleListItem } from "@/lib/blog/types";

const getAllArticles = vi.fn();
vi.mock("@/lib/blog/articles", () => ({
  getAllArticles: (...args: unknown[]) => getAllArticles(...args),
  resolveCategoryAlias: (name: string) =>
    ({ business: "business", visas: "visas", immigration: "visas" })[name] ??
    null,
}));
vi.mock("@/components/blog/NewsletterForm", () => ({
  NewsletterSidebar: () => null,
}));

import NewsRoute, { generateMetadata } from "./page";

const ARTICLES: ArticleListItem[] = Array.from({ length: 60 }, (_, i) => ({
  id: `id-${i}`,
  slug: `slug-${i}`,
  title: i === 55 ? "Needle in the archive" : `Article ${i}`,
  excerpt: `Excerpt ${i}`,
  coverImage: "",
  category: "business",
  author: { id: "a", name: "Team", avatar: "", role: "", isAI: false },
  publishedAt: new Date(Date.UTC(2026, 11, 30) - i * 86_400_000),
  readingTime: 3,
  viewCount: 0,
  featured: false,
  trending: false,
  aiGenerated: false,
}));

beforeEach(() => {
  getAllArticles.mockResolvedValue({ articles: ARTICLES, total: 60 });
});
afterEach(cleanup);

type Params = Record<string, string | string[]>;
const props = (params: Params) => ({ searchParams: Promise.resolve(params) });
const open = async (params: Params = {}) =>
  render(await NewsRoute(props(params)));

const articleHrefs = () =>
  screen
    .queryAllByRole("link")
    .map((a) => a.getAttribute("href"))
    .filter((href) => href?.startsWith("/business/slug-"));
const pageHref = (name: string) =>
  within(screen.getByRole("navigation", { name: "Pages" }))
    .getByRole("link", { name })
    .getAttribute("href");

const expectMissing = () => {
  expect(
    screen.getByRole("heading", { level: 1, name: "This page doesn't exist" }),
  ).toBeInTheDocument();
  expect(articleHrefs()).toEqual([]);
};

describe("browsing /news", () => {
  it("carries 24 of 60 articles, the newest first", async () => {
    await open();
    expect(articleHrefs()).toHaveLength(24);
    expect(
      screen.getByRole("heading", { level: 2, name: "Article 0" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
    expect(pageHref("Page 2")).toBe("/news?page=2");
  });

  it("marks All as the current page", async () => {
    await open();
    expect(screen.getByRole("link", { name: "All" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("shows the rest on later pages", async () => {
    await open({ page: "3" });
    expect(articleHrefs()).toHaveLength(12);
    expect(articleHrefs()[0]).toBe("/business/slug-48");
  });

  it("treats a whitespace query as browsing", async () => {
    await open({ q: "   " });
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
    expect(
      screen.getByRole("heading", { level: 2, name: "Article 0" }),
    ).toBeInTheDocument();
  });

  it.each(["1", "0", "02", "2x", "", "4", "999"])(
    "says page=%j does not exist",
    async (page) => {
      await open({ page });
      expectMissing();
    },
  );

  it("says a repeated page parameter does not exist", async () => {
    await open({ page: ["2", "3"] });
    expectMissing();
  });
});

describe("searching /news", () => {
  it("is a GET form that works without script", async () => {
    await open({ category: "immigration" });
    const input = screen.getByRole("searchbox", { name: "Search articles" });
    expect(input).toHaveAttribute("name", "q");
    const form = input.closest("form")!;
    expect(form).toHaveAttribute("action", "/news");
    expect(form.method).toBe("get");
    expect(new FormData(form).get("category")).toBe("visas");
    expect(
      within(form).getByRole("button", { name: "Search" }),
    ).toHaveAttribute("type", "submit");
  });

  it("finds an article that is not on page 1, without a lead", async () => {
    await open({ q: "  NEEDLE " });
    expect(articleHrefs()).toEqual(["/business/slug-55"]);
    expect(screen.getByRole("status")).toHaveTextContent(
      "1 result for “NEEDLE”",
    );
    expect(
      screen.getByRole("heading", { level: 3, name: /Needle/ }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Clear" })).toHaveAttribute(
      "href",
      "/news",
    );
  });

  it.each(["excerpt 55", "busin"])("matches %j", async (q) => {
    await open({ q });
    expect(articleHrefs().length).toBeGreaterThan(0);
  });

  it("says when nothing matches", async () => {
    await open({ q: "no-such-thing" });
    expect(screen.getByRole("status")).toHaveTextContent("0 results");
    expect(
      screen.getByRole("heading", {
        level: 2,
        name: "No articles match your search.",
      }),
    ).toBeInTheDocument();
    expect(articleHrefs()).toEqual([]);
  });

  it("follows the address without replacing the field", async () => {
    const { rerender } = await open({ q: "article" });
    const input = screen.getByRole("searchbox");
    fireEvent.change(input, { target: { value: "needle" } });
    rerender(await NewsRoute(props({ q: "needle" })));
    expect(screen.getByRole("searchbox")).toBe(input);
    expect(input).toHaveValue("needle");
    rerender(await NewsRoute(props({})));
    expect(screen.getByRole("searchbox")).toBe(input);
    expect(input).toHaveValue("");
  });

  it("caps the query at 100 characters", async () => {
    await open({ q: "x".repeat(300) });
    expect(screen.getByRole("searchbox")).toHaveValue("x".repeat(100));
  });

  it("keeps an encoded q and the category in page links", async () => {
    const q = "a&b #c";
    getAllArticles.mockResolvedValue({
      articles: ARTICLES.map((a) => ({ ...a, excerpt: q })),
      total: 60,
    });
    await open({ q, category: "immigration" });
    expect(getAllArticles).toHaveBeenLastCalledWith({
      category: "immigration",
    });
    expect(pageHref("Page 2")).toBe("/news?q=a%26b+%23c&category=visas&page=2");
    const nav = screen.getByRole("navigation", { name: "Article categories" });
    expect(nav.querySelector("[aria-current]")).toHaveAttribute(
      "href",
      "/visas",
    );
  });
});

describe("/news metadata", () => {
  it("is canonical at /news on page 1 and indexable", async () => {
    const meta = await generateMetadata(props({}));
    expect(meta.alternates?.canonical).toBe("https://balizero.com/news");
    expect(meta.robots).toBeUndefined();
  });

  it("names later pages", async () => {
    const meta = await generateMetadata(props({ page: "2" }));
    expect(meta.alternates?.canonical).toBe("https://balizero.com/news?page=2");
    expect(meta.title).toMatch(/– Page 2$/);
    expect(meta.robots).toBeUndefined();
  });

  it.each<Params>([{ q: "kitas" }, { category: "visas" }])(
    "keeps %j out of the index",
    async (params) => {
      const meta = await generateMetadata(props(params));
      expect(meta.robots).toEqual({ index: false, follow: true });
    },
  );

  it.each<Params>([{ q: "" }, { q: "  " }, { category: "" }])(
    "treats %j as plain /news",
    async (params) => {
      const meta = await generateMetadata(props(params));
      expect(meta.alternates?.canonical).toBe("https://balizero.com/news");
      expect(meta.robots).toBeUndefined();
    },
  );

  it.each<Params>([
    { page: "4" },
    { page: "999" },
    { page: "1" },
    { page: ["2", "3"] },
    { q: "needle", page: "2" },
  ])("names nothing for the missing page %j", async (params) => {
    expect(await generateMetadata(props(params))).toEqual({
      title: "Page not found",
      robots: { index: false, follow: false },
    });
  });
});
