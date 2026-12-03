import fs from "node:fs";
import path from "node:path";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  notFound: vi.fn(() => {
    throw new Error("NEXT_NOT_FOUND");
  }),
}));

import { ZeroVideoPlayer } from "@/components/video/ZeroVideoPlayer";
import { classifyTwoSegmentPath } from "@/lib/blog/two-segment-gate";
import {
  getAllVideoShorts,
  getVideoShortBySlug,
  resolveMediaUrl,
} from "@/lib/video-shorts";
import { generateMetadata, generateStaticParams } from "./page";

const EXPECTED_SLUGS = [
  "activity-code-trap",
  "coretax-residency-check",
  "remote-worker-kitas",
  "family-retirement-permit",
  "zoning-before-price",
  "permit-ending-exit",
];

describe("Wave 0 video shorts manifest and /v/[slug] metadata", () => {
  it("exposes all 6 canonical Wave 0 slugs in generateStaticParams", () => {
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

  it("resolves only allowed storage.googleapis.com or same-origin media bases", () => {
    expect(
      resolveMediaUrl(
        "shorts/wave0/P1.mp4",
        "https://storage.googleapis.com/bz-media/",
      ),
    ).toBe("https://storage.googleapis.com/bz-media/shorts/wave0/P1.mp4");
    expect(resolveMediaUrl("shorts/wave0/P1.mp4", "/media")).toBe(
      "/media/shorts/wave0/P1.mp4",
    );
    expect(
      resolveMediaUrl("shorts/wave0/P1.mp4", "https://evil.example.com"),
    ).toBeNull();
    expect(
      resolveMediaUrl("shorts/wave0/P1.mp4", "//evil.example.com"),
    ).toBeNull();
    expect(
      resolveMediaUrl("shorts/wave0/P1.mp4", "/\\evil.example.com"),
    ).toBeNull();
    expect(resolveMediaUrl("shorts/wave0/P1.mp4", "")).toBeNull();
  });

  it("keeps video-manifest.json free of staff personal names (Rakyat PII boundary)", () => {
    const manifestPath = path.resolve(
      __dirname,
      "../../../../data/video-manifest.json",
    );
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
    ]) {
      expect(raw).not.toContain(forbidden);
    }
    expect(getAllVideoShorts()).toHaveLength(6);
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
    expect(track?.getAttribute("src")).toContain(
      "P1_activity-code-trap.vtt",
    );
    expect(
      screen.getByText(/Lock your KBLI codes first, then the notary/i),
    ).toBeDefined();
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
    expect(container.querySelector("video")?.getAttribute("loading")).toBe(
      "lazy",
    );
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
    expect(
      screen.getByText("Check the colour before the contract."),
    ).toBeDefined();
    expect(
      screen.getByText(/Foreigners can't own freehold land in Bali/i),
    ).toBeDefined();
  });
});
