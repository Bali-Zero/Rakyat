import { describe, expect, it } from "vitest";
import {
  PUBLIC_EXCLUDED_NAME_ALIASES,
  PUBLIC_EXCLUDED_SLUGS,
} from "@/lib/team-public-listing";
import {
  buildVideoSitemapXml,
  getAllVideoShorts,
  type ResolvedVideoShort,
} from "@/lib/video-shorts";
import { GET } from "./route";

describe("/video-sitemap.xml route & builder", () => {
  it("returns valid Google Video Sitemap XML with all 16 certified R2 TIER 1 videos", async () => {
    const res = GET();
    expect(res.status).toBe(200);
    expect(res.headers.get("Content-Type")).toBe(
      "application/xml; charset=utf-8",
    );

    const xml = await res.text();
    expect(xml).toContain('xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"');
    expect(xml).toContain(
      'xmlns:video="http://www.google.com/schemas/sitemap-video/1.1"',
    );
    expect(xml).toContain(
      "<loc>https://balizero.com/v/nominee-hak-milik-trap</loc>",
    );
    expect(xml).toContain(
      "<video:content_loc>https://media.balizero.com/series/real-estate/ep04/The_Best_Friend_Nominee_EP04_Postproduced_9x16_1080p.mp4</video:content_loc>",
    );
    expect(xml).toContain(
      "<video:publication_date>2026-12-14T12:00:00+08:00</video:publication_date>",
    );
    expect(xml).toContain("<loc>https://balizero.com/v/cold-truth-kbli-55203-closed</loc>");
    expect(xml).toContain("<loc>https://balizero.com/v/pbg-slf-commercial-sequence</loc>");
    expect(xml).toContain(
      "<loc>https://balizero.com/v/bali-sublease-yellow-zone-pbjt-traps</loc>",
    );
    expect(xml).toContain("<loc>https://balizero.com/v/e33g-remote-worker-frozen-wave</loc>");

    const urlCount = (xml.match(/<url>/g) ?? []).length;
    expect(urlCount).toBeGreaterThanOrEqual(17);
    expect(xml).toContain("<loc>https://balizero.com/team</loc>");
    const teamTrlMatches =
      xml.match(
        /<video:content_loc>https:\/\/media\.balizero\.com\/team\/trailers\/TRL-[^<]+<\/video:content_loc>/g,
      ) ?? [];
    expect(teamTrlMatches).toHaveLength(9);
    expect(xml).not.toContain("TRL-ADIT-01");
    expect(xml).not.toContain("TRL-ANGEL-01");
    const lowerXml = xml.toLowerCase();
    for (const excluded of [
      ...PUBLIC_EXCLUDED_SLUGS,
      ...PUBLIC_EXCLUDED_NAME_ALIASES,
    ]) {
      expect(lowerXml).not.toContain(excluded.toLowerCase());
    }
    expect(xml).not.toContain("/portal/");
    expect(xml).not.toContain("r2.cloudflarestorage.com");
  });

  it("includes GCS briefings when NEXT_PUBLIC_SHORTS_CDN_BASE is set and skips empty-video entries", () => {
    const shorts = getAllVideoShorts(
      "https://storage.googleapis.com/balizero-public-media",
    );
    const xml = buildVideoSitemapXml(shorts, "https://balizero.com");
    const urlCount = (xml.match(/<url>/g) ?? []).length;
    expect(urlCount).toBe(53);
    expect(xml).not.toContain("<loc>https://balizero.com/v/pt-pma-playbook-2026</loc>");
    expect(xml).not.toContain(
      "<loc>https://balizero.com/v/b2b-brokers-zoning-before-deposit</loc>",
    );
  });

  it("fails closed on adversarial extraPages paths and invalid trailer URLs", () => {
    const validVideo = {
      title: "Team Intro <One>",
      description: "Desc & more",
      videoUrl:
        "https://media.balizero.com/team/trailers/TRL-ARI-01_the-bridge_Social_1080x1920.mp4",
      posterUrl:
        "https://media.balizero.com/team/trailers/covers/TRL-ARI-01_cover_4x5.jpg",
      durationSec: 21,
      uploadDate: "2026-12-14T02:39:00+08:00",
      tags: ["team", "id"],
    };

    const xml = buildVideoSitemapXml([], "https://balizero.com", [
      { pagePath: "/team", videos: [validVideo] },
      { pagePath: "/portal/secret", videos: [validVideo] },
      { pagePath: "/%70ortal/secret", videos: [validVideo] },
      { pagePath: "/safe/../team", videos: [validVideo] },
      { pagePath: "/team?x=1", videos: [validVideo] },
      { pagePath: "/team#frag", videos: [validVideo] },
      { pagePath: "https://evil.example/team", videos: [validVideo] },
      { pagePath: "//evil.example/team", videos: [validVideo] },
      {
        pagePath: "/about",
        videos: [
          {
            ...validVideo,
            videoUrl: "https://media.balizero.com/portal/PTL-01.mp4",
          },
          {
            ...validVideo,
            posterUrl: "https://evil.example/poster.jpg",
          },
          {
            ...validVideo,
            uploadDate: null,
          },
        ],
      },
    ]);

    expect(xml.match(/<url>/g)).toHaveLength(1);
    expect(xml).toContain("<loc>https://balizero.com/team</loc>");
    expect(xml).toContain("<video:title>Team Intro &lt;One&gt;</video:title>");
    expect(xml).not.toContain("/about");
    expect(xml).not.toContain("/portal/");
    expect(xml).not.toContain("evil.example");
  });

  it("excludes non-HTTPS, missing uploadDate, or portal-private entries and escapes XML entities", () => {
    const base: ResolvedVideoShort = {
      code: "TEST",
      slug: "test-brief",
      deskRef: "desk-1",
      tag: "TEST",
      title: 'Title with <tag> & "quotes"',
      headline: "Headline",
      description: "Description with <script> & 'apostrophe'",
      actionCue: "Act now",
      durationSec: 30,
      funnel: "visa",
      serviceHref: "/services/visa",
      serviceLabel: "Visa",
      secondaryHref: "/visa/clock",
      secondaryLabel: "Clock",
      whatsappGreeting: "Hi",
      videoPath: "https://media.balizero.com/test.mp4",
      posterPath: "https://media.balizero.com/test.jpg",
      captionsPath: "https://media.balizero.com/test.vtt",
      transcript: ["Line 1"],
      aspectRatio: "9:16",
      inLanguage: "en",
      videoUrl: "https://media.balizero.com/test.mp4",
      posterUrl: "https://media.balizero.com/test.jpg",
      captionsUrl: "https://media.balizero.com/test.vtt",
      embedUrl: null,
      uploadDate: "2026-12-14T12:00:00+08:00",
      series: null,
      featuredOnService: false,
      citations: [],
      chapters: [],
    };

    const xml = buildVideoSitemapXml([
      base,
      { ...base, slug: "no-date", uploadDate: null },
      { ...base, slug: "http-only", videoUrl: "http://media.balizero.com/a.mp4" },
      {
        ...base,
        slug: "portal-leak",
        videoUrl: "https://media.balizero.com/portal/PTL-01.mp4",
      },
      {
        ...base,
        slug: "portal-encoded",
        videoUrl: "https://media.balizero.com/%70ortal/PTL-01.mp4",
      },
      {
        ...base,
        slug: "portal-poster",
        posterUrl: "https://media.balizero.com/portal/PTL-01.jpg",
      },
      {
        ...base,
        slug: "http-poster",
        posterUrl: "http://media.balizero.com/test.jpg",
      },
      {
        ...base,
        slug: "r2-raw-poster",
        posterUrl: "https://bucket.r2.cloudflarestorage.com/PTL-01.jpg",
      },
      {
        ...base,
        slug: "untrusted-https-video",
        videoUrl: "https://evil.example.com/video.mp4",
      },
      {
        ...base,
        slug: "untrusted-https-poster",
        posterUrl: "https://evil.example.com/poster.jpg",
      },
      {
        ...base,
        slug: "r2-raw",
        videoUrl: "https://bucket.r2.cloudflarestorage.com/PTL-01.mp4",
      },
      ...[
        "https://media.balizero.com/%70ortal/PTL-01.mp4#%",
        "https://media.balizero.com/%70ortal/PTL-01.mp4?x=%",
        "https://media.balizero.com/%70ortal/PTL-01.mp4?x=%FF",
        "https://media.balizero.com/%2525252570ortal/PTL-01.mp4",
        "https://media.balizero.com/safe/../public.mp4",
        "https://media.balizero.com/safe/%2e%2e/public.mp4",
        "https://media.balizero.com/a%2fportal%2fb.mp4",
        "https://media.balizero.com/a%5cportal%5cb.mp4",
        "https://media.balizero.com/public.mp4?foo=bar",
        (() => {
          const u = new URL("https://media.balizero.com/public.mp4");
          u.username = "reader";
          return u.toString();
        })(),
        "https://media.balizero.com:8443/public.mp4",
        "https://media.balizero.com/public%ZZ.mp4",
      ].flatMap((badUrl, idx) => [
        { ...base, slug: `bad-vid-${idx}`, videoUrl: badUrl },
        { ...base, slug: `bad-pos-${idx}`, posterUrl: badUrl },
      ]),
      {
        ...base,
        slug: "bad-static-pos-1",
        posterUrl: "/static/../portal/PTL-01.jpg",
      },
      {
        ...base,
        slug: "bad-static-pos-2",
        posterUrl: "/static/og-image.jpg#%",
      },
    ]);

    expect(xml.match(/<url>/g)).toHaveLength(1);
    expect(xml).toContain(
      "<video:title>Title with &lt;tag&gt; &amp; &quot;quotes&quot;</video:title>",
    );
    expect(xml).toContain(
      "<video:description>Description with &lt;script&gt; &amp; &apos;apostrophe&apos;</video:description>",
    );
  });
});
