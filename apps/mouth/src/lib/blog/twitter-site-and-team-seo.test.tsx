import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { extractJsonLdBlocks } from "@/lib/seo/ssr-html-contract";
import {
  generateArticleMetadata,
  generateCategoryMetadata,
  generateInsightsMetadata,
} from "./metadata";
import type { Article } from "./types";

vi.mock("next/image", () => ({
  default: (props: Record<string, unknown>) => <img alt={String(props.alt ?? "")} />,
}));
vi.mock("@/components/team/TeamTrailerModal", () => ({
  TeamTrailerModal: () => null,
}));
vi.mock("@/app/(blog)/_components/GoogleReviewsBlock", () => ({
  GoogleReviewsBlock: () => null,
}));

import { metadata as teamMeta } from "@/app/(blog)/team/layout";
import TeamPage from "@/app/(blog)/team/page";

const SAMPLE_ARTICLE = {
  id: "sample",
  slug: "sample-guide",
  title: "Sample Indonesia Visa Guide",
  description: "Sample description for testing metadata attribution.",
  excerpt: "Sample excerpt.",
  category: "visas",
  tags: ["visa", "kitas"],
  publishedAt: "2026-12-01",
  updatedAt: "2026-12-31",
  author: { id: "team", name: "Bali Zero Editorial" },
  coverImage: "/static/og-image.jpg",
  readingTime: 5,
  content: "Sample body",
} as unknown as Article;

describe("Sitewide Twitter @balizero attribution & /team BreadcrumbList", () => {
  it("emits twitter.site=@balizero on articles, category hubs, and insights metadata", () => {
    const art = generateArticleMetadata(SAMPLE_ARTICLE, "en", ["en"]);
    expect((art.twitter as { site?: string } | undefined)?.site).toBe("@balizero");

    for (const cat of ["visas", "business", "taxes", "property", "living", "trends"]) {
      const catMeta = generateCategoryMetadata(cat);
      const tw = catMeta.twitter as
        | { site?: string; creator?: string; images?: string[] }
        | undefined;
      expect(tw?.site).toBe("@balizero");
      expect(tw?.creator).toBe("@balizero");
      expect(tw?.images?.[0]).toContain("/static/og-image.jpg");
    }

    const ins = generateInsightsMetadata();
    const insTw = ins.twitter as
      | { site?: string; images?: string[] }
      | undefined;
    expect(insTw?.site).toBe("@balizero");
    expect(insTw?.images?.[0]).toContain("/static/og-image.jpg");
  });

  it("/team exports twitter.site=@balizero, twitter.images, and BreadcrumbList JSON-LD", () => {
    const tw = teamMeta.twitter as
      | { site?: string; creator?: string; images?: string[] }
      | undefined;
    expect(tw?.site).toBe("@balizero");
    expect(tw?.creator).toBe("@balizero");
    expect(tw?.images?.[0]).toContain("/static/og-image.jpg");

    const html = renderToStaticMarkup(<TeamPage />);
    const blocks = extractJsonLdBlocks(html);
    const bc = blocks.find(
      (b) => (b as Record<string, unknown>)["@type"] === "BreadcrumbList",
    ) as { itemListElement?: Array<{ item?: string }> } | undefined;
    expect(bc).toBeDefined();
    expect(bc?.itemListElement?.map((i) => i.item)).toEqual([
      "https://balizero.com",
      "https://balizero.com/team",
    ]);
  });
});
