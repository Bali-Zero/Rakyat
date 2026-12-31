/**
 * R19 group-B / surface-2 guard (R19 restyle, 2026-09-28): renders every
 * ArticleCard variant and the category index, then fails if any element's
 * className carries a pre-R19 literal-color / gradient / hardcoded-dark
 * utility.
 *
 * NewsletterSidebar (`components/blog/NewsletterForm.tsx`) has its own guard
 * file and is stubbed out here.
 */
import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/i18n", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));
vi.mock("@/components/blog/NewsletterForm", async () => {
  const actual = await vi.importActual<
    typeof import("@/components/blog/NewsletterForm")
  >("@/components/blog/NewsletterForm");
  return { ...actual, NewsletterSidebar: () => null };
});

import { ArticleCard } from "./ArticleCard";
import CategoryIndex from "@/app/(blog)/[category]/CategoryIndex";
import type { ArticleCategory, ArticleListItem } from "@/lib/blog/types";

const FORBIDDEN = [
  // literal hex color in a className (a var() fallback lives in inline
  // style, never in a class string, so any hex here is a real offender)
  /#[0-9a-fA-F]{3,8}/,
  /bg-gradient-/,
  /linear-gradient/,
  /(^|\s)(bg|text|border|from|via|to)-(sky|blue|cyan|teal|emerald|green|lime|amber|orange|red|rose|pink|fuchsia|purple|violet|indigo)-\d+/,
  /(^|\s)text-white(\/\d+)?(\s|$)/,
  /(^|\s)bg-black(\/\d+)?(\s|$)/,
  /(^|\s)border-white(\/\d*)?(\s|$)/,
  /(^|\s)bg-white(\/\d+)?(\s|$)/,
  /font-black/,
  /font-extrabold/,
];

function forbiddenHitsIn(container: HTMLElement): string[] {
  const hits: string[] = [];
  container.querySelectorAll("[class]").forEach((el) => {
    const cls = el.getAttribute("class") || "";
    for (const re of FORBIDDEN) {
      if (re.test(cls)) hits.push(`${el.tagName}.${cls} -> ${re}`);
    }
  });
  return hits;
}

function article(
  n: number,
  overrides: Partial<ArticleListItem> = {},
): ArticleListItem {
  return {
    id: `id-${n}`,
    slug: `slug-${n}`,
    title: `Article ${n}`,
    excerpt: "excerpt",
    coverImage: "/c.jpg",
    category: "visas" as ArticleCategory,
    author: { id: "a", name: "Team", role: "Editorial" },
    publishedAt: new Date("2026-01-04T00:00:00Z"),
    readingTime: 3,
    viewCount: 1200 + n,
    featured: n === 1,
    trending: n === 2,
    aiGenerated: n === 3,
    ...overrides,
  } as unknown as ArticleListItem;
}

describe("R19 group-B surface-2 guard: no pre-R19 classes", () => {
  it.each(["default", "featured", "compact", "horizontal"] as const)(
    "ArticleCard %s (featured, trending, ai-generated)",
    (variant) => {
      const { container } = render(
        <>
          {[1, 2, 3].map((n) => (
            <ArticleCard key={n} article={article(n)} variant={variant} />
          ))}
        </>,
      );
      expect(container.querySelectorAll("article")).toHaveLength(3);
      expect(forbiddenHitsIn(container)).toEqual([]);
    },
  );

  it("CategoryIndex", () => {
    const { container } = render(
      <CategoryIndex
        category="visas"
        articles={[article(1), article(2), article(3), article(4)]}
        page={1}
        totalPages={3}
        total={60}
      />,
    );
    expect(container.querySelectorAll("li")).toHaveLength(3);
    expect(forbiddenHitsIn(container)).toEqual([]);
  });
});
