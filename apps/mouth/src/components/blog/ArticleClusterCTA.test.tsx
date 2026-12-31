import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { getAllClusters } from "@/data/clusters";
import { getArticleBySlug } from "@/lib/blog/articles";
import { ArticleClusterCTA } from "./ArticleClusterCTA";

describe("ArticleClusterCTA (hydration determinism & canonical route links)", () => {
  const clusters = getAllClusters();

  it("renders identical SSR markup across repeated invocations (no Math.random hydration mismatch)", () => {
    for (const cluster of clusters) {
      const targetSlug = cluster.spokes[0]?.slug ?? cluster.pillar.slug;
      const first = renderToStaticMarkup(<ArticleClusterCTA slug={targetSlug} />);
      for (let i = 0; i < 10; i++) {
        expect(renderToStaticMarkup(<ArticleClusterCTA slug={targetSlug} />)).toBe(
          first,
        );
      }
    }
  });

  it("emits canonical /taxes/ and /visas/ routes (zero /tax/ or /immigration/ 308 redirects) and never links a spoke to itself", () => {
    for (const cluster of clusters) {
      for (const ref of [cluster.pillar, ...cluster.spokes]) {
        const html = renderToStaticMarkup(<ArticleClusterCTA slug={ref.slug} />);
        expect(html).not.toContain('href="/tax/');
        expect(html).not.toContain('href="/immigration/');
        expect(html).not.toContain('href="/insights/');

        // Spoke list items must never include the current article's own slug
        const ulMatch = html.match(/<ul>([\s\S]*?)<\/ul>/);
        expect(ulMatch).not.toBeNull();
        expect(ulMatch?.[1]).not.toContain(`/${ref.slug}"`);
      }
    }
  });

  it("resolves every emitted cluster href to an actual indexable article", async () => {
    const seen = new Set<string>();
    for (const cluster of clusters) {
      const html = renderToStaticMarkup(
        <ArticleClusterCTA slug={cluster.pillar.slug} />,
      );
      const matches = [...html.matchAll(/href="\/([^/"]+)\/([^/"]+)"/g)];
      expect(matches.length).toBeGreaterThanOrEqual(2);
      for (const [, category, slug] of matches) {
        const key = `${category}/${slug}`;
        if (seen.has(key)) continue;
        seen.add(key);
        const article = await getArticleBySlug(category, slug);
        expect(article, `missing article for /${key}`).not.toBeNull();
        expect(article?.noIndex, `noIndex article for /${key}`).not.toBe(true);
      }
    }
  });
});
