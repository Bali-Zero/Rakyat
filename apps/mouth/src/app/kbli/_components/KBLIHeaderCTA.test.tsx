import React from "react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";

/**
 * One filled red CTA per page. /kbli/[code] showed two: the header
 * "Get Started" (kbli/layout.tsx) and the page's KBLIConsultationCTA
 * (measured in the built kbli/01111.html: 2 `var(--accent-funnel)` fills;
 * builder and decoder: 2 each). The header now steps down to an outline
 * on pages that carry their own red CTA.
 */

const { mockPathname } = vi.hoisted(() => ({ mockPathname: vi.fn() }));
vi.mock("next/navigation", () => ({ usePathname: () => mockPathname() }));
import { KBLIHeaderCTA, pageHasOwnPrimaryCTA } from "./KBLIHeaderCTA";

const fill = () =>
  (screen.getByRole("link", { name: /WhatsApp/i }) as HTMLElement).style
    .background;

beforeEach(() => mockPathname.mockReset());

describe("KBLI header CTA", () => {
  it("is an outline on /kbli/[code], which has its own red CTA", () => {
    mockPathname.mockReturnValue("/kbli/01111");
    render(<KBLIHeaderCTA />);
    expect(fill()).not.toContain("--accent-funnel");
  });

  it("positive control: stays the filled red CTA on /kbli", () => {
    mockPathname.mockReturnValue("/kbli");
    render(<KBLIHeaderCTA />);
    expect(fill()).toContain("var(--accent-funnel)");
  });

  it("knows which pages carry their own red CTA", () => {
    expect(pageHasOwnPrimaryCTA("/kbli/62019")).toBe(true);
    expect(pageHasOwnPrimaryCTA("/kbli/builder")).toBe(true);
    expect(pageHasOwnPrimaryCTA("/kbli/decoder")).toBe(true);
    expect(pageHasOwnPrimaryCTA("/kbli")).toBe(false);
    expect(pageHasOwnPrimaryCTA("/kbli/sectors")).toBe(false);
    expect(pageHasOwnPrimaryCTA(null)).toBe(false);
  });

  it("keeps leading zeroes, and drops stale references on navigation", () => {
    mockPathname.mockReturnValue("/kbli/01111/");
    const { rerender } = render(<KBLIHeaderCTA />);
    const link = screen.getByRole("link", { name: /01111/ });
    const message = () =>
      new URL(link.getAttribute("href")!).searchParams.get("text");
    expect(message()).toContain("KBLI 01111");
    for (const path of [
      "/kbli/sectors/01111",
      "/kbli/01111/more",
      "/kbli/011111",
      "/kbli/0111x",
      "/kbli/decoder",
      null,
    ]) {
      mockPathname.mockReturnValue(path);
      rerender(<KBLIHeaderCTA />);
      expect(message()).not.toContain("0111");
      expect(link).not.toHaveTextContent("0111");
    }
  });

  it("the layout no longer hardcodes a filled red header CTA", () => {
    const layout = readFileSync(join(__dirname, "..", "layout.tsx"), "utf8");
    expect(layout).toMatch(/<KBLIHeaderCTA \/>/);
    expect(layout).not.toMatch(/background:\s*"var\(--accent-funnel\)"/);
  });
});
