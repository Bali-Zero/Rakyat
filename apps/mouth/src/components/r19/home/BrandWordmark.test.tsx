import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";

vi.mock("@/components/site/NavWhatsAppCTA", () => ({
  NavWhatsAppCTA: () => null,
}));
vi.mock("@/components/lead/WhatsAppLeadButton", () => ({
  WhatsAppLeadButton: () => null,
}));
vi.mock("@/lib/whatsapp-utm", () => ({ buildWhatsAppLink: () => "#" }));

import { SiteHeader } from "./Entry";
import { Journal } from "./Journal";

window.matchMedia ??= (() =>
  ({
    matches: false,
    addEventListener: () => {},
    removeEventListener: () => {},
  }) as unknown as MediaQueryList) as typeof window.matchMedia;

afterEach(cleanup);

describe("BrandWordmark DOM extraction hygiene", () => {
  it("exposes 'My Bali Zero' without fractured 'ALIZER' text in SiteHeader", () => {
    const { container } = render(<SiteHeader />);
    const accountLink = screen.getByRole("link", { name: "My Bali Zero" });
    expect(accountLink.textContent).toContain("My Bali Zero");
    expect(container.textContent).not.toContain("ALIZER");
  });

  it("exposes 'The Bali Zero Journal' without fractured 'ALIZER' text in Journal", () => {
    const { container } = render(<Journal articles={[]} />);
    const heading = screen.getByRole("heading", {
      name: "The Bali Zero Journal",
    });
    expect(heading.textContent).toBe("The Bali Zero Journal");
    expect(container.textContent).not.toContain("ALIZER");
  });
});
