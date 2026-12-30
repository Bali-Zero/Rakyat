import fs from "node:fs";
import path from "node:path";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const { mockNotFound } = vi.hoisted(() => ({
  mockNotFound: vi.fn(() => {
    throw new Error("NEXT_NOT_FOUND");
  }),
}));

vi.mock("next/navigation", () => ({
  notFound: mockNotFound,
}));

import { ZeroVideoPlayer } from "@/components/video/ZeroVideoPlayer";
import { classifyTwoSegmentPath } from "@/lib/blog/two-segment-gate";
import { serializeJsonLd } from "@/lib/seo/serialize-json-ld";
import {
  appendPartnerRef,
  buildPartnerWhatsAppGreeting,
  buildVideoBreadcrumbJsonLd,
  buildVideoJsonLd,
  formatTimestamp,
  getAllVideoShorts,
  getRelatedVideoShorts,
  getSeriesNavigation,
  getVideoShortBySlug,
  getVideoShortChannel,
  resolveEmbedUrl,
  resolveMediaUrl,
  sanitizePartnerRef,
} from "@/lib/video-shorts";
import VideoShortPage, { generateMetadata, generateStaticParams } from "./page";

const EXPECTED_SLUGS = [
  "activity-code-trap",
  "coretax-residency-check",
  "remote-worker-kitas",
  "family-retirement-permit",
  "zoning-before-price",
  "permit-ending-exit",
  "pt-pma-playbook-2026",
  "slhs-grand-opening-id",
  "yellow-vs-pink-zone-villa",
  "pph-final-sewa-10-bruto",
  "b2b-hgb-via-pma-vs-leasehold",
  "b2b-pbg-slf-check-before-deposit",
  "b2b-nominee-trap-void",
  "b2b-kbli-55203-vs-55204",
  "b2b-pph-final-10-vs-pph-26-20",
  "pbg-slf-vila-bali-id",
  "coretax-spt-nihil-pt-id",
  "slhs-alkohol-restoran-bar-id",
  "kitas-investor-e28a-vs-kerja-e23-id",
  "leasehold-cek-sertifikat-zonasi-id",
  "ck-lkpm-nihil-tetap-wajib-id",
  "ck-kbli-55203-56303-pma-id",
  "ck-batas-spt-op-vs-badan-id",
  "ck-bahaya-nominee-hak-milik-id",
  "ck-wajib-epo-erp-kitas-id",
  "ck-pajak-sewa-10-vs-20-id",
  "ck-bridging-visa-h3-id",
  "ck-bpjs-karyawan-pt-pma-id",
  "ck-hotel-bintang-6000m2-bali-id",
  "ck-zonasi-kuning-vs-pink-id",
  "b2b-brokers-zoning-before-deposit",
  "b2b-developers-pbg-slf-55204",
  "b2b-architects-kkpr-setbacks",
  "b2b-hotels-fb-slhs-alcohol",
  "b2b-relocation-entry-visa-match",
  "b2b-villa-managers-pbjt-tax",
  "b2b-family-offices-pma-hgb",
  "b2b-retreats-wellness-visas",
  "b2b-coworking-e33g-desk",
  "b2b-franchisors-trademark-bpom",
  "b2b-notaries-post-deed-handoff",
  "green-belt-rice-field-lease",
  "nominee-hak-milik-trap",
  "nightly-sublease-slf-trap",
  "mortgaged-land-bpn-skpt",
  "landlocked-villa-road-servitude",
  "villa-events-slf-deposit",
  "green-zone-villa-reality-check",
  "spouse-permit-work-approval",
  "c7a-music-performer-visa",
  "c2-business-visa-paid-retreat",
  "e28a-investor-kitas-villa-work",
  "e33g-remote-worker-local-invoice",
  "e31b-dependent-kitas-work-rules",
  "e23-working-kitas-sponsor-lock",
  "c7a-paid-dj-set-bali",
  "tax-penalty-relief-principal-psa",
  "the-bali-firm-ep01-part1-zero-sales",
  "the-bali-firm-ep01-part2-who-sent-the-money",
  "the-bali-firm-ep01-part3-the-checkmate",
];

const R2_TIER1_SLUGS = EXPECTED_SLUGS.slice(41, 57);

describe("Video briefings manifest and /v/[slug] metadata", () => {
  it("exposes all 60 canonical slugs (legacy + 19 R2 TIER 1) in generateStaticParams", () => {
    const slugs = generateStaticParams().map((p) => p.slug);
    expect(slugs).toEqual(EXPECTED_SLUGS);
    for (const slug of EXPECTED_SLUGS) {
      expect(classifyTwoSegmentPath(`/v/${slug}`)).toBe("pass");
    }
    expect(classifyTwoSegmentPath("/v/unknown-video-slug")).toBe("not-found");
  });

  it("keeps every title within 60 chars when composed with root template and avoids brand stutter", async () => {
    for (const slug of EXPECTED_SLUGS) {
      const meta = await generateMetadata({
        params: Promise.resolve({ slug }),
      });
      const rawTitle = String(meta.title ?? "");
      expect(rawTitle).not.toContain("Bali Zero");
      expect(`${rawTitle} | Bali Zero`.length).toBeLessThanOrEqual(60);

      const desc = String(meta.description ?? "");
      expect(desc.length).toBeGreaterThanOrEqual(50);
      expect(desc.length).toBeLessThanOrEqual(155);

      expect(meta.alternates?.canonical).toBe(`https://balizero.com/v/${slug}`);
    }
  });

  it("returns noindex metadata for unknown slugs", async () => {
    const meta = await generateMetadata({
      params: Promise.resolve({ slug: "does-not-exist" }),
    });
    expect(meta.robots).toEqual({ index: false, follow: false });
  });

  it("resolves only allowed storage.googleapis.com, media.balizero.com, or same-origin media bases", () => {
    expect(
      resolveMediaUrl(
        "shorts/wave0/P1.mp4",
        "https://storage.googleapis.com/bz-media/",
      ),
    ).toBe("https://storage.googleapis.com/bz-media/shorts/wave0/P1.mp4");
    expect(
      resolveMediaUrl(
        "https://media.balizero.com/series/real-estate/ep04/The_Best_Friend_Nominee_EP04_Postproduced_9x16_1080p.mp4",
        "",
      ),
    ).toBe(
      "https://media.balizero.com/series/real-estate/ep04/The_Best_Friend_Nominee_EP04_Postproduced_9x16_1080p.mp4",
    );
    expect(
      resolveMediaUrl(
        "series/real-estate/ep04/cover.jpg",
        "https://media.balizero.com/",
      ),
    ).toBe("https://media.balizero.com/series/real-estate/ep04/cover.jpg");
    expect(resolveMediaUrl("http://media.balizero.com/video.mp4", "")).toBeNull();
    expect(
      resolveMediaUrl("https://media.balizero.com/portal/PTL-01.mp4", ""),
    ).toBeNull();
    expect(
      resolveMediaUrl("https://media.balizero.com/%70ortal/PTL-01.mp4", ""),
    ).toBeNull();
    expect(
      resolveMediaUrl("https://media.balizero.com/%2570ortal/PTL-01.jpg", ""),
    ).toBeNull();
    expect(
      resolveMediaUrl("portal/PTL-01.mp4", "https://media.balizero.com/"),
    ).toBeNull();
    const withCredentials = new URL("https://media.balizero.com/public.mp4");
    withCredentials.username = "reader";
    for (const adversarial of [
      "https://media.balizero.com/%70ortal/PTL-01.mp4#%",
      "https://media.balizero.com/%70ortal/PTL-01.mp4?x=%",
      "https://media.balizero.com/%70ortal/PTL-01.mp4?x=%FF",
      "https://media.balizero.com/%2525252570ortal/PTL-01.mp4",
      "https://media.balizero.com/safe/../public.mp4",
      "https://media.balizero.com/safe/%2e%2e/public.mp4",
      "https://media.balizero.com/a%2fportal%2fb.mp4",
      "https://media.balizero.com/a%5cportal%5cb.mp4",
      "https://media.balizero.com/public.mp4?foo=bar",
      withCredentials.toString(),
      "https://media.balizero.com:8443/public.mp4",
      "https://media.balizero.com/public%ZZ.mp4",
      "/static/../portal/PTL-01.jpg",
      "/static/og-image.jpg#%",
    ]) {
      expect(resolveMediaUrl(adversarial, ""), adversarial).toBeNull();
    }
    expect(
      resolveMediaUrl("https://evil.example.com/video.mp4", "https://media.balizero.com"),
    ).toBeNull();
    expect(resolveMediaUrl("shorts/wave0/P1.mp4", "/media")).toBe(
      "/media/shorts/wave0/P1.mp4",
    );
    expect(resolveMediaUrl("shorts/wave0/P1.mp4", "https://evil.example.com")).toBeNull();
    expect(resolveMediaUrl("shorts/wave0/P1.mp4", "//evil.example.com")).toBeNull();
    expect(resolveMediaUrl("shorts/wave0/P1.mp4", "/\\evil.example.com")).toBeNull();
    expect(resolveMediaUrl("shorts/wave0/P1.mp4", "")).toBeNull();
  });

  it("allows only YouTube embed URLs and rejects unsafe or untrusted embed origins", () => {
    expect(resolveEmbedUrl("https://www.youtube-nocookie.com/embed/abc123")).toBe(
      "https://www.youtube-nocookie.com/embed/abc123",
    );
    expect(resolveEmbedUrl("https://www.youtube.com/watch?v=abc123")).toBeNull();
    expect(resolveEmbedUrl("javascript:alert(1)")).toBeNull();
    expect(resolveEmbedUrl("https://evil.example.com/embed/abc123")).toBeNull();
  });

  it("keeps video-manifest.json free of staff personal names and agency pricing", () => {
    const manifestPath = path.resolve(__dirname, "../../../../data/video-manifest.json");
    const raw = fs.readFileSync(manifestPath, "utf8").toLowerCase();
    for (const forbidden of [
      "adit",
      "surya",
      "krisna",
      "damar",
      "vino",
      "asya",
      "ruslana",
      "rina",
      "angel",
      "idr ",
      "usd ",
      "rp ",
    ]) {
      expect(raw).not.toContain(forbidden);
    }
    expect(getAllVideoShorts()).toHaveLength(60);

    for (const r2Slug of R2_TIER1_SLUGS) {
      const r2Entry = getVideoShortBySlug(r2Slug, "")!;
      expect(r2Entry).not.toBeNull();
      expect(r2Entry.videoUrl).toMatch(/^https:\/\/media\.balizero\.com\/.+\.mp4$/);
      expect(r2Entry.posterUrl).toMatch(/^https:\/\/media\.balizero\.com\/.+\.jpg$/);
      expect(r2Entry.captionsUrl).toMatch(/^https:\/\/media\.balizero\.com\/.+\.vtt$/);
      expect(r2Entry.uploadDate).toBe("2026-12-14T12:00:00+08:00");
    }

    const wiredB2b = getVideoShortBySlug(
      "b2b-hgb-via-pma-vs-leasehold",
      "https://storage.googleapis.com/balizero-public-media",
    )!;
    expect(wiredB2b.videoUrl).toBe(
      "https://storage.googleapis.com/balizero-public-media/shorts/lotto1/B2B-03_b2b-hgb-via-pma-vs-leasehold_Web_9x16_1080p.mp4",
    );
    expect(wiredB2b.posterUrl).toBe(
      "https://storage.googleapis.com/balizero-public-media/shorts/lotto1/B2B-03_b2b-hgb-via-pma-vs-leasehold_poster.webp",
    );
    expect(wiredB2b.captionsUrl).toBe(
      "https://storage.googleapis.com/balizero-public-media/shorts/lotto1/B2B-03_b2b-hgb-via-pma-vs-leasehold.vtt",
    );

    for (const [slug, code] of [
      ["ck-hotel-bintang-6000m2-bali-id", "CK-ID-16"],
      ["ck-zonasi-kuning-vs-pink-id", "CK-ID-17"],
    ] as const) {
      const wiredId = getVideoShortBySlug(
        slug,
        "https://storage.googleapis.com/balizero-public-media",
      )!;
      expect(wiredId.videoUrl).toBe(
        `https://storage.googleapis.com/balizero-public-media/shorts/lotto3/${code}_${slug}_Web_9x16_1080p.mp4`,
      );
      expect(wiredId.posterUrl).toBe(
        `https://storage.googleapis.com/balizero-public-media/shorts/lotto3/${code}_${slug}_poster.webp`,
      );
      expect(wiredId.captionsUrl).toBe(
        `https://storage.googleapis.com/balizero-public-media/shorts/lotto3/${code}_${slug}.vtt`,
      );
    }
  });

  it("isolates related desk briefings by channel (b2b, id, en) and limits card count", () => {
    const b2b = getVideoShortBySlug("b2b-hgb-via-pma-vs-leasehold")!;
    const b2bRelated = getRelatedVideoShorts(b2b);
    expect(b2bRelated.length).toBeGreaterThan(0);
    expect(b2bRelated.length).toBeLessThanOrEqual(8);
    expect(b2bRelated.every((item) => getVideoShortChannel(item) === "b2b")).toBe(true);
    expect(b2bRelated.some((item) => item.slug === b2b.slug)).toBe(false);

    const idShort = getVideoShortBySlug("ck-lkpm-nihil-tetap-wajib-id")!;
    const idRelated = getRelatedVideoShorts(idShort);
    expect(idRelated.length).toBeGreaterThan(0);
    expect(idRelated.length).toBeLessThanOrEqual(8);
    expect(idRelated.every((item) => getVideoShortChannel(item) === "id")).toBe(true);
  });
});

describe("Partner referral helpers and VideoObject JSON-LD", () => {
  it("sanitizes valid partner refs to uppercase and rejects scripts/whitespace/oversized input", () => {
    expect(sanitizePartnerRef("baliAgent_01")).toBe("BALIAGENT_01");
    expect(sanitizePartnerRef("  villa-desk-2  ")).toBe("VILLA-DESK-2");
    expect(sanitizePartnerRef(["agency_a", "ignored"])).toBe("AGENCY_A");

    for (const bad of [
      "",
      " ",
      "a",
      "x".repeat(33),
      "<script>alert(1)</script>",
      "foo bar",
      "ref&evil=1",
      "../secret",
      null,
      undefined,
    ]) {
      expect(sanitizePartnerRef(bad)).toBeNull();
    }
  });

  it("propagates ?ref= safely onto internal paths only and appends ref to WhatsApp greeting", () => {
    expect(appendPartnerRef("/property/eligibility", "baliagent")).toBe(
      "/property/eligibility?ref=BALIAGENT",
    );
    expect(appendPartnerRef("/property/eligibility?zone=pink", "baliagent")).toBe(
      "/property/eligibility?zone=pink&ref=BALIAGENT",
    );
    expect(appendPartnerRef("/property/eligibility", "<script>")).toBe(
      "/property/eligibility",
    );
    expect(appendPartnerRef("https://evil.example.com", "BALIAGENT")).toBe(
      "https://evil.example.com",
    );
    expect(appendPartnerRef("//evil.example.com", "BALIAGENT")).toBe(
      "//evil.example.com",
    );
    expect(buildPartnerWhatsAppGreeting("Hello", "baliagent")).toBe(
      "Hello [Partner Ref: BALIAGENT]",
    );
    expect(formatTimestamp(105)).toBe("1:45");
  });

  it("builds valid Schema.org VideoObject + Clip hasPart JSON-LD with XSS-safe serialization", () => {
    const pilot = getVideoShortBySlug(
      "pt-pma-playbook-2026",
      "https://storage.googleapis.com/bz-media",
    )!;
    expect(pilot.videoUrl).toBeNull();
    expect(pilot.captionsUrl).toBeNull();
    expect(pilot.posterUrl).toBe("/static/og-image.jpg");
    const jsonLd = buildVideoJsonLd(pilot);
    expect(jsonLd["@type"]).toBe("VideoObject");
    expect(jsonLd.inLanguage).toBe("en");
    expect(jsonLd.url).toBe("https://balizero.com/v/pt-pma-playbook-2026");
    expect(jsonLd.contentUrl).toBeUndefined();
    expect(jsonLd.thumbnailUrl).toEqual(["https://balizero.com/static/og-image.jpg"]);

    const clips = jsonLd.hasPart as Array<Record<string, unknown>>;
    expect(clips).toHaveLength(4);
    expect(clips[0]).toMatchObject({
      "@type": "Clip",
      startOffset: 0,
      endOffset: 105,
      url: "https://balizero.com/v/pt-pma-playbook-2026?t=0",
    });

    const idBriefing = getVideoShortBySlug("pph-final-sewa-10-bruto")!;
    expect(buildVideoJsonLd(idBriefing).inLanguage).toBe("id");

    const r2Briefing = getVideoShortBySlug("nominee-hak-milik-trap", "")!;
    const r2JsonLd = buildVideoJsonLd(r2Briefing);
    expect(r2JsonLd).toMatchObject({
      "@type": "VideoObject",
      uploadDate: "2026-12-14T12:00:00+08:00",
      encodingFormat: "video/mp4",
      width: 1080,
      height: 1920,
      isAccessibleForFree: true,
      mainEntityOfPage: {
        "@type": "WebPage",
        "@id": "https://balizero.com/v/nominee-hak-milik-trap",
      },
      publisher: {
        "@type": "Organization",
        "@id": "https://balizero.com/#organization",
        name: "Bali Zero",
        url: "https://balizero.com",
      },
      citation: ["UU 5/1960 (UUPA) Art. 26", "BPN HGB / Hak Pakai Registration"],
    });

    const breadcrumbLd = buildVideoBreadcrumbJsonLd(r2Briefing);
    expect(breadcrumbLd).toMatchObject({
      "@type": "BreadcrumbList",
      itemListElement: [
        { "@type": "ListItem", position: 1, name: "Home", item: "https://balizero.com" },
        { "@type": "ListItem", position: 2, name: "Video Briefings", item: "https://balizero.com/v" },
        {
          "@type": "ListItem",
          position: 3,
          name: r2Briefing.title,
          item: "https://balizero.com/v/nominee-hak-milik-trap",
        },
      ],
    });

    const xssPayload = serializeJsonLd({ ...jsonLd, name: "</script><img onerror=1>" });
    expect(xssPayload).not.toContain("</script>");
    expect(xssPayload).toContain("\\u003c/script\\u003e");
  });
});

describe("VideoShortPage render", () => {
  it("renders Partner Desk strip, chapters, statutory citations, and propagates ?ref= on /v/yellow-vs-pink-zone-villa", async () => {
    const ui = await VideoShortPage({
      params: Promise.resolve({ slug: "yellow-vs-pink-zone-villa" }),
      searchParams: Promise.resolve({ ref: "baliagent" }),
    });
    const { container } = render(ui);

    expect(
      screen.getByText(
        /Referral code attached: BALIAGENT — verify all payment details directly with Bali Zero\./i,
      ),
    ).toBeDefined();
    expect(screen.getByText("Perda Bali 4/2026")).toBeDefined();
    expect(screen.getByText("Yellow Zone (Residential) Limits")).toBeDefined();

    const eligibilityLink = screen.getByRole("link", { name: /Check Plot Eligibility/i });
    expect(eligibilityLink.getAttribute("href")).toBe("/property/eligibility?ref=BALIAGENT");

    const partnerLink = screen.getByRole("link", { name: /B2B Partner Co-Sell Program/i });
    expect(partnerLink.getAttribute("href")).toBe("/partner-program");

    const waLink = screen.getByRole("link", { name: /Ask Our Team on WhatsApp/i });
    expect(waLink.getAttribute("href")).toContain("Partner+Ref%3A+BALIAGENT");

    const ldScripts = Array.from(container.querySelectorAll('script[type="application/ld+json"]'));
    expect(ldScripts.some((s) => s.textContent?.includes('"@type":"Clip"'))).toBe(true);
    expect(ldScripts.some((s) => s.textContent?.includes('"@type":"BreadcrumbList"'))).toBe(true);
    expect(screen.getByRole("navigation", { name: /breadcrumb/i })).toBeDefined();
    expect(container.querySelector("details")?.hasAttribute("open")).toBe(true);
  });

  it("drops unsafe ?ref= values without rendering a partner banner", async () => {
    const ui = await VideoShortPage({
      params: Promise.resolve({ slug: "pt-pma-playbook-2026" }),
      searchParams: Promise.resolve({ ref: "<script>alert(1)</script>" }),
    });
    render(ui);

    expect(screen.queryByText(/Referral code attached:/i)).toBeNull();
    const eligibilityLink = screen.getByRole("link", { name: /Check Plot Eligibility/i });
    expect(eligibilityLink.getAttribute("href")).toBe("/property/eligibility");
  });

  it("renders channel-scoped More Desk Briefings headings for B2B and ID pages", async () => {
    const b2bUi = await VideoShortPage({
      params: Promise.resolve({ slug: "b2b-hgb-via-pma-vs-leasehold" }),
      searchParams: Promise.resolve({ ref: "TEST01" }),
    });
    render(b2bUi);
    expect(screen.getByText("More Partner Co-Sell Briefings")).toBeDefined();

    const idUi = await VideoShortPage({
      params: Promise.resolve({ slug: "ck-lkpm-nihil-tetap-wajib-id" }),
    });
    render(idUi);
    expect(screen.getByText("Ringkasan Regulasi Lainnya")).toBeDefined();
  });

  it("calls notFound() for unknown slugs", async () => {
    await expect(
      VideoShortPage({
        params: Promise.resolve({ slug: "does-not-exist" }),
      }),
    ).rejects.toThrow("NEXT_NOT_FOUND");
    expect(mockNotFound).toHaveBeenCalled();
  });
});

describe("ZeroVideoPlayer", () => {
  it("renders native video with explicit 9:16 dimensions, captions track, and transcript when CDN URL is set", () => {
    const short = getVideoShortBySlug(
      "activity-code-trap",
      "https://storage.googleapis.com/bz-media",
    )!;
    const { container } = render(
      <ZeroVideoPlayer
        priority
        title={short.title}
        tag={short.tag}
        headline={short.headline}
        actionCue={short.actionCue}
        durationSec={short.durationSec}
        videoUrl={short.videoUrl}
        posterUrl={short.posterUrl}
        captionsUrl={short.captionsUrl}
        transcript={short.transcript}
      />,
    );

    const video = container.querySelector("video");
    expect(video).not.toBeNull();
    expect(video?.getAttribute("width")).toBe("1080");
    expect(video?.getAttribute("height")).toBe("1920");
    expect(video?.getAttribute("loading")).toBeNull();

    const track = container.querySelector('track[kind="captions"]');
    expect(track?.getAttribute("src")).toContain("shorts/wave0_v3/P1_activity-code-trap.vtt");
    expect(
      screen.getByText(/Foreign venues operate full restaurants under 56101/i),
    ).toBeDefined();
  });

  it("renders 16:9 widescreen dimensions for mini-doc briefings", () => {
    const short = getVideoShortBySlug("pt-pma-playbook-2026")!;
    const { container } = render(
      <ZeroVideoPlayer
        priority
        title={short.title}
        tag={short.tag}
        headline={short.headline}
        actionCue={short.actionCue}
        durationSec={short.durationSec}
        videoUrl="https://storage.googleapis.com/bz-media/shorts/pilot/V1.mp4"
        posterUrl={short.posterUrl}
        captionsUrl={short.captionsUrl}
        transcript={short.transcript}
        aspectRatio={short.aspectRatio}
        inLanguage={short.inLanguage}
      />,
    );

    const video = container.querySelector("video");
    expect(video?.getAttribute("width")).toBe("1920");
    expect(video?.getAttribute("height")).toBe("1080");
    expect(container.querySelector(".aspect-video")).not.toBeNull();
  });

  it("sets loading=lazy on offscreen players when priority is false", () => {
    const withCdn = getVideoShortBySlug(
      "zoning-before-price",
      "https://storage.googleapis.com/bz-media",
    )!;
    const { container } = render(
      <ZeroVideoPlayer
        title={withCdn.title}
        tag={withCdn.tag}
        headline={withCdn.headline}
        actionCue={withCdn.actionCue}
        durationSec={withCdn.durationSec}
        videoUrl={withCdn.videoUrl}
        posterUrl={withCdn.posterUrl}
        captionsUrl={withCdn.captionsUrl}
        transcript={withCdn.transcript}
      />,
    );
    expect(container.querySelector("video")?.getAttribute("loading")).toBe("lazy");
  });

  it("renders the editorial fallback card and transcript when no CDN URL is configured", () => {
    const short = getVideoShortBySlug("zoning-before-price", "")!;
    const { container } = render(
      <ZeroVideoPlayer
        title={short.title}
        tag={short.tag}
        headline={short.headline}
        actionCue={short.actionCue}
        durationSec={short.durationSec}
        videoUrl={short.videoUrl}
        posterUrl={short.posterUrl}
        captionsUrl={short.captionsUrl}
        transcript={short.transcript}
      />,
    );

    expect(container.querySelector("video")).toBeNull();
    expect(screen.getByText("Check the colour before the contract.")).toBeDefined();
    expect(
      screen.getByText(/Commercial nightly villa accommodation requires Pink Tourism RDTR zoning/i),
    ).toBeDefined();
  });

  it("wires all 6 Wave 0 replacement slots (P1..P6) to immutable shorts/wave0_v3/ assets", () => {
    for (const [code, slug] of [
      ["P1", "activity-code-trap"],
      ["P2", "coretax-residency-check"],
      ["P3", "remote-worker-kitas"],
      ["P4", "family-retirement-permit"],
      ["P5", "zoning-before-price"],
      ["P6", "permit-ending-exit"],
    ] as const) {
      const entry = getVideoShortBySlug(
        slug,
        "https://storage.googleapis.com/balizero-public-media",
      )!;
      expect(entry.videoUrl).toBe(
        `https://storage.googleapis.com/balizero-public-media/shorts/wave0_v3/${code}_${slug}_Web_9x16_1080p.mp4`,
      );
      expect(entry.posterUrl).toBe(
        `https://storage.googleapis.com/balizero-public-media/shorts/wave0_v3/${code}_${slug}_poster.webp`,
      );
      expect(entry.captionsUrl).toBe(
        `https://storage.googleapis.com/balizero-public-media/shorts/wave0_v3/${code}_${slug}.vtt`,
      );
    }
  });

  it("links The Bali Firm trilogy with getSeriesNavigation, Prev/Next UI, and CreativeWorkSeries JSON-LD", async () => {
    const p1 = getVideoShortBySlug("the-bali-firm-ep01-part1-zero-sales")!;
    const p2 = getVideoShortBySlug("the-bali-firm-ep01-part2-who-sent-the-money")!;
    const p3 = getVideoShortBySlug("the-bali-firm-ep01-part3-the-checkmate")!;

    const nav1 = getSeriesNavigation(p1)!;
    expect(nav1.episodes.map((e) => e.slug)).toEqual([p1.slug, p2.slug, p3.slug]);
    expect(nav1.prev).toBeNull();
    expect(nav1.next?.slug).toBe(p2.slug);

    const nav2 = getSeriesNavigation(p2)!;
    expect(nav2.prev?.slug).toBe(p1.slug);
    expect(nav2.next?.slug).toBe(p3.slug);

    const nav3 = getSeriesNavigation(p3)!;
    expect(nav3.prev?.slug).toBe(p2.slug);
    expect(nav3.next).toBeNull();

    expect(p1.videoUrl).toMatch(/^https:\/\/media\.balizero\.com\/series\/the-bali-firm\//);
    expect(p1.uploadDate).toBe("2026-12-29T18:28:00+08:00");
    expect(p2.uploadDate).toBe("2026-12-30T12:00:00+08:00");
    expect(p3.uploadDate).toBe("2026-12-30T17:30:00+08:00");
    expect(p1.citations?.join(" ")).toContain("90% waived if 10% paid by 31 Dec 2026");
    expect(p1.citations?.join(" ")).toContain("75% if 25% paid by 30 Jun 2027");
    expect(p2.citations).toContain("PP No. 94/2010 Pasal 12 (4 cumulative interest-free shareholder loan conditions)");
    expect(p2.citations?.join(" ")).not.toMatch(/PP No\. 55\/2022/);
    expect(p2.embedUrl).toBe("https://www.youtube-nocookie.com/embed/VLb-VUMgL1c");
    expect(p3.citations).toContain("PMK 169/PMK.010/2015 (4:1 debt-to-equity ratio)");
    expect(p3.citations?.join(" ")).not.toMatch(/PMK\.03/);
    expect(p3.embedUrl).toBe("https://www.youtube-nocookie.com/embed/SlYRVf-MTWg");
    expect(p2.socialLinks?.youtube).toBe("https://www.youtube.com/watch?v=VLb-VUMgL1c");
    expect(p2.socialLinks?.instagram).toBe("https://www.instagram.com/reel/DhjvpxiMIKL/");
    expect(p3.socialLinks?.youtube).toBe("https://www.youtube.com/watch?v=SlYRVf-MTWg");
    expect(p3.socialLinks?.instagram).toBe("https://www.instagram.com/reel/DhkVcIYux9g/");
    const ld = buildVideoJsonLd(p1);
    expect(ld.episodeNumber).toBe(1);
    expect(ld.partOfSeries).toEqual({
      "@type": "CreativeWorkSeries",
      name: "The Bali Firm — Episode 01: The Ghost Company",
      url: "https://balizero.com/v#the-bali-firm",
    });
    expect(getRelatedVideoShorts(p1).slice(0, 2).map((e) => e.slug)).toEqual([
      p2.slug,
      p3.slug,
    ]);

    const el = await VideoShortPage({
      params: Promise.resolve({ slug: p2.slug }),
      searchParams: Promise.resolve({ ref: "PARTNER9" }),
    });
    render(el);
    expect(
      screen.getByRole("link", { name: /Previous Episode \(Part 1\)/i }).getAttribute("href"),
    ).toBe(`/v/${p1.slug}?ref=PARTNER9`);
    expect(
      screen.getByRole("link", { name: /Next Episode \(Part 3\)/i }).getAttribute("href"),
    ).toBe(`/v/${p3.slug}?ref=PARTNER9`);
  });
});
