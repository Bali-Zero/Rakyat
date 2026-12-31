import type { MetadataRoute } from "next";
import { buildAllSitemapEntries } from "@/lib/seo/sitemap-data";

// Explicit ISR cadence so build-phase corpus memoization in `sitemap-data.ts`
// never lets `/sitemap.xml` fall back to `revalidate: false` when another
// sitemap route in the same build worker invokes `listAllArticles` first.
export const revalidate = 60;

/**
 * Dynamic Sitemap Generator
 *
 * Delegates to shared sitemap builders in `@/lib/seo/sitemap-data` which also
 * power the split sitemap index (`/sitemap-index.xml`) and per-type/language
 * child sitemaps (`/sitemap-core.xml`, `/sitemap-kbli.xml`,
 * `/sitemap-articles-{en,id,it,ru,fr}.xml`).
 *
 * Signal discipline (GSC clean-window investigation 2026-07-03):
 * - `priority` and `changeFrequency` are omitted everywhere — Google ignores
 *   both, and inaccurate hints erode sitemap trust.
 * - `lastModified` is emitted ONLY where we know the real modification event
 *   (article updatedAt/publishedAt, KBLI dataset version sidecar).
 */
export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  return buildAllSitemapEntries();
}
