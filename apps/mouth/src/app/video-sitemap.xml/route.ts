import { buildVideoSitemapXml, getAllVideoShorts } from "@/lib/video-shorts";

export const dynamic = "force-static";

export function GET(): Response {
  const xml = buildVideoSitemapXml(getAllVideoShorts(), "https://balizero.com");
  return new Response(xml, {
    status: 200,
    headers: {
      "Content-Type": "application/xml; charset=utf-8",
      "Cache-Control":
        "public, max-age=3600, s-maxage=3600, stale-while-revalidate=86400",
    },
  });
}
