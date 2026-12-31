import {
  buildArticleSitemapEntriesForLocale,
  createSitemapXmlResponse,
  renderUrlsetXml,
} from "@/lib/seo/sitemap-data";

export const revalidate = 3600;

export async function GET() {
  const entries = await buildArticleSitemapEntriesForLocale("ru");
  return createSitemapXmlResponse(renderUrlsetXml(entries));
}
