import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import VideoBriefingsHubPage, { metadata } from "./page";

describe("/v Video Briefings Hub", () => {
  it("declares self-canonical metadata for https://balizero.com/v", () => {
    expect(metadata.alternates?.canonical).toBe("https://balizero.com/v");
    expect(metadata.openGraph?.url).toBe("https://balizero.com/v");
  });

  it("renders all 57 briefing watch links, CollectionPage JSON-LD, and zero <video> tags", () => {
    const { container } = render(<VideoBriefingsHubPage />);

    const ldScript = container.querySelector('script[type="application/ld+json"]');
    expect(ldScript?.textContent).toContain('"@type":"CollectionPage"');
    expect(ldScript?.textContent).toContain('"@type":"ItemList"');
    expect(ldScript?.textContent).toContain('"numberOfItems":57');

    const watchLinks = screen
      .getAllByRole("link")
      .filter((link) => link.getAttribute("href")?.startsWith("/v/"));
    expect(watchLinks).toHaveLength(57);

    // Hub stays poster-first for CWV/LCP — never embeds 57 <video> elements.
    expect(container.querySelectorAll("video")).toHaveLength(0);
  });
});
