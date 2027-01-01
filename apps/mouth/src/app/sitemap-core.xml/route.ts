import {
  buildCoreSitemapEntries,
  createSitemapXmlResponse,
  renderUrlsetXml,
} from "@/lib/seo/sitemap-data";

// Served on-demand with CDN caching (s-maxage=3600, stale-while-revalidate=86400)
// to keep static-generation heap bounded on CI and Vercel build containers.
export const dynamic = "force-dynamic";

export function GET() {
  return createSitemapXmlResponse(renderUrlsetXml(buildCoreSitemapEntries()));
}
