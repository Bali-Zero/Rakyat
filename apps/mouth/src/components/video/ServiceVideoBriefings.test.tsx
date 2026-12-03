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
    ]);
    expect(getVideoShortsForService("visa").map((s) => s.slug)).toEqual([
      "remote-worker-kitas",
      "family-retirement-permit",
      "permit-ending-exit",
    ]);
    expect(getVideoShortsForService("property").map((s) => s.slug)).toEqual([
      "zoning-before-price",
    ]);
    expect(getVideoShortsForService("unknown")).toEqual([]);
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

  it("renders a single-video briefing card with link to /v/[slug]", () => {
    render(<ServiceVideoBriefings serviceSlug="company" />);
    const link = screen.getByRole("link", {
      name: /open standalone briefing page/i,
    });
    expect(link.getAttribute("href")).toBe("/v/activity-code-trap");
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

  it("renders nothing when no briefings match", () => {
    const { container } = render(
      <ServiceVideoBriefings serviceSlug="nonexistent" />,
    );
    expect(container.firstChild).toBeNull();
  });
});
