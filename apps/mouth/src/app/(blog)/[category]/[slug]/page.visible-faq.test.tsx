import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import ArticlePage from "./page";

vi.mock("@/lib/blog/related-articles", () => ({
  getRelatedArticles: vi.fn().mockResolvedValue([]),
}));
vi.mock("@/lib/api", () => ({ api: { blog: { getArticle: vi.fn() } } }));

function extractJsonLdTypes(html: string): string[] {
  const matches = [
    ...html.matchAll(
      /<script[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/g,
    ),
  ];
  const types: string[] = [];
  const pushType = (val: unknown) => {
    if (typeof val === "string") types.push(val);
    else if (Array.isArray(val)) {
      for (const t of val) {
        if (typeof t === "string") types.push(t);
      }
    }
  };
  for (const m of matches) {
    try {
      const parsed = JSON.parse(m[1]);
      if (Array.isArray(parsed["@graph"])) {
        for (const node of parsed["@graph"]) {
          if (node) pushType(node["@type"]);
        }
      } else {
        pushType(parsed["@type"]);
      }
    } catch {
      // ignore non-JSON scripts
    }
  }
  return types;
}

describe("ArticlePage SSR FAQPage JSON-LD visibility (BZ-013)", () => {
  it("emits FAQPage JSON-LD when the article renders its frontmatter FAQs visibly", async () => {
    const page = await ArticlePage({
      params: Promise.resolve({
        category: "visas",
        slug: "kitas-extension-renewal-guide",
      }),
      searchParams: Promise.resolve({}),
    });
    const html = renderToString(page);
    const types = extractJsonLdTypes(html);
    expect(types).toContain("FAQPage");
    expect(types).toContain("Article");
  });

  it("omits FAQPage JSON-LD and keeps Article JSON-LD when frontmatter FAQs are hidden from the visible body", async () => {
    const page = await ArticlePage({
      params: Promise.resolve({
        category: "visas",
        slug: "global-citizenship-indonesia",
      }),
      searchParams: Promise.resolve({ lang: "id" }),
    });
    const html = renderToString(page);
    const types = extractJsonLdTypes(html);
    expect(types).not.toContain("FAQPage");
    expect(types).toContain("Article");
  });
});
