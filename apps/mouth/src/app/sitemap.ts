import type { MetadataRoute } from "next";
import { buildAllSitemapEntries } from "@/lib/seo/sitemap-data";

// Rendered on demand so `/sitemap.xml` does not scan all 5,300+ MDX files
// inside Next.js build-time static-gen workers (alongside 1,559 KBLI pages),
// which caused intermittent 8 GB Vercel build OOMs (exit 137, e.g. dpl_7FyQkQjdUnHBAwCFmVLkSS6q5Jy3).
// Search engines also read `/sitemap-index.xml` and the 8 split child sitemaps (CDN s-maxage=3600).
export const dynamic = "force-dynamic";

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
