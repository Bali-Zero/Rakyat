import { describe, expect, it, vi } from "vitest";

vi.mock("@/lib/blog/articles", () => ({
  getArticlesByCategory: async () => ({ articles: [], total: 60 }),
}));
vi.mock("../../CategoryIndex", () => ({ default: () => null }));

import { generateMetadata } from "./page";

const meta = (category: string, page: string) =>
  generateMetadata({ params: Promise.resolve({ category, page }) });

describe("later category pages", () => {
  it("has its own canonical and title, never those of page 1", async () => {
    const result = await meta("business", "2");
    expect(result.alternates?.canonical).toBe(
      "https://balizero.com/business/page/2",
    );
    expect(result.openGraph?.url).toBe(result.alternates?.canonical);
    expect(result.title).toMatch(/ – Page 2$/);
    expect(result.robots).toBeUndefined();
  });

  it.each([
    ["business", "1"],
    ["business", "02"],
    ["business", "4"],
    ["nope", "2"],
    ["property", "2"], // a landing page, not an index
    ["constructor", "2"],
  ])("does not index /%s/page/%s", async (category, page) => {
    expect(await meta(category, page)).toEqual({
      title: "Page not found",
      robots: { index: false, follow: false },
    });
  });
});
