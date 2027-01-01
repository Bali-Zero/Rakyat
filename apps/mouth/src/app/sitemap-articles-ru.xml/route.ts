import {
  buildArticleSitemapEntriesForLocale,
  createSitemapXmlResponse,
  renderUrlsetXml,
} from "@/lib/seo/sitemap-data";

// Rendered on demand and cached for 1h at Vercel CDN via createSitemapXmlResponse
// (s-maxage=3600, stale-while-revalidate=86400) so 5 locale sitemaps do not
// stampede build-time static-gen workers on the 8 GB build container.
export const dynamic = "force-dynamic";

export async function GET() {
  const entries = await buildArticleSitemapEntriesForLocale("ru");
  return createSitemapXmlResponse(renderUrlsetXml(entries));
}
