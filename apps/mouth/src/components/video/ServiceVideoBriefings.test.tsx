import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ServiceVideoBriefings } from "./ServiceVideoBriefings";
import {
  getVideoShortsBySlugs,
  getVideoShortsForService,
} from "@/lib/video-shorts";

describe("ServiceVideoBriefings & service mapping", () => {
  it("maps every Wave 0 service slug to its exact briefings", () => {
    expect(getVideoShortsForService("company").map((s) => s.slug)).toEqual([
      "activity-code-trap",
    ]);
    expect(getVideoShortsForService("tax").map((s) => s.slug)).toEqual([
      "coretax-residency-check",
      "tax-penalty-relief-principal-psa",
    ]);
    expect(getVideoShortsForService("visa").map((s) => s.slug)).toEqual([
      "remote-worker-kitas",
      "family-retirement-permit",
      "permit-ending-exit",
    ]);
    expect(getVideoShortsForService("property").map((s) => s.slug)).toEqual([
      "zoning-before-price",
      "green-belt-rice-field-lease",
      "nominee-hak-milik-trap",
    ]);
    expect(getVideoShortsForService("unknown")).toEqual([]);
  });

  it("excludes Bahasa Indonesia (CK-ID-*) and B2B Co-Sell (B2B-*) entries from /services/[slug]", () => {
    const taxSlugs = getVideoShortsForService("tax").map((s) => s.slug);
    expect(taxSlugs).not.toContain("b2b-pph-final-10-vs-pph-26-20");
    expect(taxSlugs).not.toContain("coretax-spt-nihil-pt-id");

    const visaSlugs = getVideoShortsForService("visa").map((s) => s.slug);
    expect(visaSlugs).not.toContain("kitas-investor-e28a-vs-kerja-e23-id");
  });

  it("preserves explicit slug order and skips unknown slugs", () => {
    expect(
      getVideoShortsBySlugs([
        "zoning-before-price",
        "does-not-exist",
        "activity-code-trap",
      ]).map((s) => s.slug),
    ).toEqual(["zoning-before-price", "activity-code-trap"]);
  });

  it("renders a single-video briefing card with links to /v/[slug] and /v hub", () => {
    render(<ServiceVideoBriefings serviceSlug="company" />);
    const link = screen.getByRole("link", {
      name: /open standalone briefing page/i,
    });
    expect(link.getAttribute("href")).toBe("/v/activity-code-trap");
    expect(
      screen.getByRole("link", { name: /browse all video briefings/i }).getAttribute("href"),
    ).toBe("/v");
  });

  it("renders a 3-briefing grid for /services/visa", () => {
    render(<ServiceVideoBriefings serviceSlug="visa" />);
    const links = screen.getAllByRole("link", {
      name: /open full briefing/i,
    });
    expect(links.map((l) => l.getAttribute("href"))).toEqual([
      "/v/remote-worker-kitas",
      "/v/family-retirement-permit",
      "/v/permit-ending-exit",
    ]);
  });

  it("passes 16:9 aspectRatio through to ZeroVideoPlayer for wide funnel briefings", () => {
    const { container } = render(
      <ServiceVideoBriefings slugs={["boutique-villas-kbli-55204-pink-zone"]} />,
    );
    const video = container.querySelector("video");
    expect(video).not.toBeNull();
    expect(video?.getAttribute("width")).toBe("1920");
    expect(video?.getAttribute("height")).toBe("1080");
  });

  it("renders nothing when no briefings match", () => {
    const { container } = render(
      <ServiceVideoBriefings serviceSlug="nonexistent" />,
    );
    expect(container.firstChild).toBeNull();
  });
});
