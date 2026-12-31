import { beforeEach, describe, expect, it, vi } from "vitest";

const getArticlesByCategory = vi.hoisted(() => vi.fn());
vi.mock("./articles", () => ({ getArticlesByCategory }));

import {
  CATEGORY_PAGE_SIZE,
  categoryPageHref,
  getCategoryPage,
  pageLinks,
  parseCategoryPage,
} from "./category-page";

/** A corpus of `n` articles behind the real limit/offset contract. */
function corpus(n: number): void {
  const all = Array.from({ length: n }, (_, i) => ({ id: `a${i}` }));
  getArticlesByCategory.mockImplementation(
    async (_category: string, limit: number, offset: number) => ({
      articles: all.slice(offset, offset + limit),
      total: n,
    }),
  );
}

beforeEach(() => getArticlesByCategory.mockReset());

describe("parseCategoryPage", () => {
  it.each([
    ["2", 2],
    ["20", 20],
    ["999", 999],
  ])("reads %s", (segment, page) => {
    expect(parseCategoryPage(segment)).toBe(page);
  });

  it.each(["1", "0", "-2", "02", "2x", "1e3", "2.0", " 2", "1000", "", "page"])(
    "refuses %j",
    (segment) => {
      expect(parseCategoryPage(segment)).toBeNull();
    },
  );
});

describe("getCategoryPage", () => {
  it("reaches every listed article once, past the 500 the old page stopped at", async () => {
    corpus(612);
    const first = await getCategoryPage("business", 1);
    const seen: string[] = [];
    for (let page = 1; page <= first!.totalPages; page++) {
      if (page > 1) expect(parseCategoryPage(String(page))).toBe(page);
      const index = await getCategoryPage("business", page);
      expect(index!.articles.length).toBeLessThanOrEqual(CATEGORY_PAGE_SIZE);
      seen.push(...index!.articles.map((a) => a.id));
    }
    expect(seen).toHaveLength(612);
    expect(new Set(seen).size).toBe(612);
  });

  it("has no page after the last one", async () => {
    corpus(CATEGORY_PAGE_SIZE * 2);
    expect((await getCategoryPage("visas", 2))!.totalPages).toBe(2);
    expect(await getCategoryPage("visas", 3)).toBeNull();
  });

  it("keeps page 1 for a category with no articles", async () => {
    corpus(0);
    expect(await getCategoryPage("trends", 1)).toMatchObject({
      articles: [],
      totalPages: 1,
      total: 0,
    });
  });
});

describe("page addresses", () => {
  it("gives page 1 the category URL", () => {
    expect(categoryPageHref("taxes", 1)).toBe("/taxes");
    expect(categoryPageHref("taxes", 2)).toBe("/taxes/page/2");
  });

  it.each([
    [1, 1, [1]],
    [1, 2, [1, 2]],
    [1, 20, [1, 2, null, 20]],
    [3, 20, [1, 2, 3, 4, null, 20]],
    [4, 20, [1, 2, 3, 4, 5, null, 20]],
    [10, 20, [1, null, 9, 10, 11, null, 20]],
    [18, 20, [1, null, 17, 18, 19, 20]],
    [20, 20, [1, null, 19, 20]],
  ])("links page %i of %i", (current, total, expected) => {
    expect(pageLinks(current, total)).toEqual(expected);
  });
});
