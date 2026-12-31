import {
  buildKbliSitemapEntries,
  createSitemapXmlResponse,
  renderUrlsetXml,
} from "@/lib/seo/sitemap-data";

// Served on-demand with CDN caching (s-maxage=3600, stale-while-revalidate=86400)
// so 1,584 KBLI sitemap entries do not run inside build-time static-gen workers.
export const dynamic = "force-dynamic";

export function GET() {
  return createSitemapXmlResponse(renderUrlsetXml(buildKbliSitemapEntries()));
}
