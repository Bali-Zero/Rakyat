import {
  createSitemapXmlResponse,
  renderSitemapIndexXml,
} from "@/lib/seo/sitemap-data";

export const revalidate = 3600;

export function GET() {
  return createSitemapXmlResponse(renderSitemapIndexXml());
}
