import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  usePathname: () => "/v",
}));

import { R19Presentation } from "@/components/r19/R19Presentation";
import VideoBriefingsHubPage, { metadata } from "./page";

describe("/v Video Briefings Hub", () => {
  it("declares self-canonical metadata for https://balizero.com/v", () => {
    expect(metadata.alternates?.canonical).toBe("https://balizero.com/v");
    expect(metadata.openGraph?.url).toBe("https://balizero.com/v");
  });

  it("receives R19 CSS variables through R19Presentation without force", () => {
    const { container } = render(
      <R19Presentation>
        <VideoBriefingsHubPage />
      </R19Presentation>,
    );

    const presentationRoot = container.querySelector('[data-presentation="r19"]');
    expect(presentationRoot).not.toBeNull();
    const inlineStyle = presentationRoot?.getAttribute("style") ?? "";
    for (const token of [
      "--r19-paper",
      "--r19-ink",
      "--r19-muted",
      "--r19-copper",
      "--r19-line",
      "--r19-surface",
    ]) {
      expect(inlineStyle).toContain(token);
    }
  });

  it("renders all 60 briefing watch links including The Bali Firm trilogy, CollectionPage JSON-LD, and zero <video> tags", () => {
    const { container } = render(<VideoBriefingsHubPage />);

    const ldScript = container.querySelector('script[type="application/ld+json"]');
    expect(ldScript?.textContent).toContain('"@type":"CollectionPage"');
    expect(ldScript?.textContent).toContain('"@type":"ItemList"');
    expect(ldScript?.textContent).toContain('"numberOfItems":60');

    const watchLinks = screen
      .getAllByRole("link")
      .filter((link) => link.getAttribute("href")?.startsWith("/v/"));
    expect(watchLinks).toHaveLength(60);
    expect(screen.getByText("The Bali Firm — Episode 01 Trilogy")).toBeDefined();
    expect(
      watchLinks.some((link) => link.getAttribute("href") === "/v/the-bali-firm-ep01-part1-zero-sales"),
    ).toBe(true);

    // Hub stays poster-first for CWV/LCP — never embeds 60 <video> elements.
    expect(container.querySelectorAll("video")).toHaveLength(0);
  });
});
