import { isPublicSlug } from "@/lib/team-public-listing";
import { getAllTeamTrailers } from "@/lib/team-trailers";
import { buildVideoSitemapXml, getAllVideoShorts } from "@/lib/video-shorts";

export const dynamic = "force-static";

export function GET(): Response {
  const publicTeamTrailers = getAllTeamTrailers().filter((trailer) =>
    isPublicSlug(trailer.slug),
  );
  const xml = buildVideoSitemapXml(getAllVideoShorts(), "https://balizero.com", [
    {
      pagePath: "/team",
      videos: publicTeamTrailers,
    },
  ]);
  return new Response(xml, {
    status: 200,
    headers: {
      "Content-Type": "application/xml; charset=utf-8",
      "Cache-Control":
        "public, max-age=3600, s-maxage=3600, stale-while-revalidate=86400",
    },
  });
}
