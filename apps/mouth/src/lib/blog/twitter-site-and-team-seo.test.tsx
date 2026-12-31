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

function flattenJsonLdNodes(blocks: unknown[]): Record<string, unknown>[] {
  const out: Record<string, unknown>[] = [];
  for (const b of blocks) {
    if (!b || typeof b !== "object") continue;
    const rec = b as Record<string, unknown>;
    if (Array.isArray(rec["@graph"])) {
      for (const node of rec["@graph"]) {
        if (node && typeof node === "object") {
          out.push(node as Record<string, unknown>);
        }
      }
    } else {
      out.push(rec);
    }
  }
  return out;
}

describe("Twitter @balizero attribution on articles, category hubs & /team", () => {
  it("emits twitter.site=@balizero while preserving Open Graph image inheritance on category hubs and insights", () => {
    const art = generateArticleMetadata(SAMPLE_ARTICLE, "en", ["en"]);
    expect((art.twitter as { site?: string } | undefined)?.site).toBe("@balizero");

    for (const cat of ["visas", "business", "taxes", "property", "living", "trends"]) {
      const catMeta = generateCategoryMetadata(cat);
      const tw = catMeta.twitter as
        | { site?: string; creator?: string; images?: unknown }
        | undefined;
      expect(tw?.site).toBe("@balizero");
      expect(tw?.creator).toBe("@balizero");
      // Omitting twitter.images allows Next.js to inherit full openGraph.images (incl. alt/width/height)
      expect(tw?.images).toBeUndefined();
      expect(catMeta.openGraph?.images).toBeDefined();
    }

    const ins = generateInsightsMetadata();
    const insTw = ins.twitter as
      | { site?: string; images?: unknown }
      | undefined;
    expect(insTw?.site).toBe("@balizero");
    expect(insTw?.images).toBeUndefined();
  });

  it("/team exports twitter.site=@balizero, preserves OG image inheritance, and emits exactly one BreadcrumbList across @graph", () => {
    const tw = teamMeta.twitter as
      | { site?: string; creator?: string; images?: unknown }
      | undefined;
    expect(tw?.site).toBe("@balizero");
    expect(tw?.creator).toBe("@balizero");
    expect(tw?.images).toBeUndefined();
    expect(teamMeta.openGraph?.images).toBeDefined();

    const html = renderToStaticMarkup(<TeamPage />);
    const nodes = flattenJsonLdNodes(extractJsonLdBlocks(html));
    const breadcrumbs = nodes.filter((n) => n["@type"] === "BreadcrumbList");
    expect(breadcrumbs).toHaveLength(1);
    const items = breadcrumbs[0]?.itemListElement as
      | Array<{ item?: string }>
      | undefined;
    expect(items?.map((i) => i.item)).toEqual([
      "https://balizero.com",
      "https://balizero.com/team",
    ]);
  });
});
