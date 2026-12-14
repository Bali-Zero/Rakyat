import { describe, expect, it } from "vitest";
import {
  PUBLIC_EXCLUDED_SLUGS,
  isPublicSlug,
} from "@/lib/team-public-listing";
import { isAllowedPublicMediaUrl } from "@/lib/video-shorts";
import {
  buildTeamPageJsonLd,
  getAllTeamTrailers,
  getTeamTrailerBySlug,
  isValidTeamTrailer,
  type TeamTrailer,
} from "./team-trailers";

describe("team-trailers registry and E-E-A-T JSON-LD builder", () => {
  it("exposes the 11 certified public Indonesian trailers with valid R2 media URLs", () => {
    const trailers = getAllTeamTrailers();
    expect(trailers).toHaveLength(11);

    const expectedSlugs = [
      "adit",
      "angel",
      "ari",
      "asya",
      "candra",
      "damar",
      "dewaayu",
      "kadek",
      "krisna",
      "subhi",
      "surya",
    ];
    expect(trailers.map((t) => t.slug)).toEqual(expectedSlugs);

    for (const trailer of trailers) {
      expect(isValidTeamTrailer(trailer)).toBe(true);
      expect(isPublicSlug(trailer.slug)).toBe(true);
      expect(isAllowedPublicMediaUrl(trailer.videoUrl)).toBe(true);
      expect(isAllowedPublicMediaUrl(trailer.posterUrl)).toBe(true);
      expect(trailer.inLanguage).toBe("id");
      expect(trailer.width).toBe(1080);
      expect(trailer.height).toBe(1920);
      expect(trailer.durationSec).toBeGreaterThanOrEqual(19);
    }
  });

  it("never exposes held trailers, excluded slugs, or Object prototype keys", () => {
    for (const excluded of PUBLIC_EXCLUDED_SLUGS) {
      expect(getTeamTrailerBySlug(excluded)).toBeUndefined();
    }
    expect(getTeamTrailerBySlug("ruslana")).toBeUndefined();
    expect(getTeamTrailerBySlug("dea")).toBeUndefined();
    expect(getTeamTrailerBySlug("constructor")).toBeUndefined();
    expect(getTeamTrailerBySlug("__proto__")).toBeUndefined();
    expect(getTeamTrailerBySlug("ARI")).toEqual(getTeamTrailerBySlug("ari"));
  });

  it("rejects invalid, portal-private, or untrusted trailer URLs fail-closed", () => {
    const base = getTeamTrailerBySlug("ari")!;
    const badCases: TeamTrailer[] = [
      { ...base, uploadDate: "" },
      { ...base, durationSec: 0 },
      { ...base, videoUrl: "http://media.balizero.com/team/trailers/a.mp4" },
      { ...base, videoUrl: "https://media.balizero.com/portal/PTL-01.mp4" },
      { ...base, videoUrl: "https://media.balizero.com/%70ortal/PTL-01.mp4" },
      {
        ...base,
        videoUrl: "https://bucket.r2.cloudflarestorage.com/team/ari.mp4",
      },
      { ...base, posterUrl: "https://evil.example.com/poster.jpg" },
      { ...base, posterUrl: "https://media.balizero.com/safe/../poster.jpg" },
    ];

    for (const invalid of badCases) {
      expect(isValidTeamTrailer(invalid)).toBe(false);
    }
  });

  it("builds a linked ProfilePage, BreadcrumbList, Person, and VideoObject JSON-LD graph", () => {
    const ariTrailer = getTeamTrailerBySlug("ari")!;
    const invalidTrailer: TeamTrailer = {
      ...ariTrailer,
      slug: "bad-member",
      videoUrl: "https://media.balizero.com/portal/PTL-01.mp4",
    };

    const jsonLd = buildTeamPageJsonLd([
      {
        slug: "ari",
        name: "Ari",
        role: "Tax Responsible",
        photo: "/static/team/ari.jpg",
        trailer: ariTrailer,
      },
      {
        name: "Zero",
        role: "SOTA Marketing",
        photo: "/static/team/zero.jpg",
      },
      {
        slug: "bad-member",
        name: "Test Member",
        role: "Consultant",
        photo: "/static/../portal/secret.jpg",
        trailer: invalidTrailer,
      },
    ]);

    expect(jsonLd["@context"]).toBe("https://schema.org");
    const graph = jsonLd["@graph"] as Array<Record<string, unknown>>;
    expect(Array.isArray(graph)).toBe(true);

    const profilePage = graph.find((n) => n["@type"] === "ProfilePage");
    const breadcrumb = graph.find((n) => n["@type"] === "BreadcrumbList");
    const persons = graph.filter((n) => n["@type"] === "Person");
    const videos = graph.filter((n) => n["@type"] === "VideoObject");

    expect(profilePage?.["@id"]).toBe("https://balizero.com/team#webpage");
    expect((profilePage?.mainEntity as Record<string, unknown>)?.numberOfItems).toBe(3);
    expect(breadcrumb).toBeTruthy();
    expect(persons).toHaveLength(3);
    expect(videos).toHaveLength(1);

    const ariPerson = persons[0];
    expect(ariPerson["@id"]).toBe("https://balizero.com/team#ari");
    expect(ariPerson.image).toBe("https://balizero.com/static/team/ari.jpg");
    expect(ariPerson.subjectOf).toEqual({
      "@id": "https://balizero.com/team#trailer-ari",
    });

    const badPerson = persons[2];
    expect(badPerson.image).toBeUndefined();
    expect(badPerson.subjectOf).toBeUndefined();

    const video = videos[0];
    expect(video["@id"]).toBe("https://balizero.com/team#trailer-ari");
    expect(video.about).toEqual({ "@id": "https://balizero.com/team#ari" });
    expect(video.uploadDate).toBe("2026-12-14T02:39:00+08:00");
    expect(video.duration).toBe("PT21S");
    expect(video.inLanguage).toBe("id");
    expect(video.isAccessibleForFree).toBe(true);
    expect(video.publisher).toEqual({
      "@type": "Organization",
      "@id": "https://balizero.com/#organization",
      name: "Bali Zero",
      url: "https://balizero.com",
    });
  });
});
