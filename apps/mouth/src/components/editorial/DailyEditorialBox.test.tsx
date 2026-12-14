import { existsSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { DailyEditorialBox } from "./DailyEditorialBox";
import {
  DAILY_EDITORIAL_MOODS,
  getLatestDailyEditorial,
  getMoodTheme,
  type EditorialMood,
} from "@/lib/editorial/daily";
import { GET } from "@/app/api/editorial/daily/route";

vi.mock("next/link", () => ({
  default: ({
    children,
    href,
    className,
  }: {
    children: React.ReactNode;
    href: string;
    className?: string;
  }) => (
    <a href={href} className={className}>
      {children}
    </a>
  ),
}));

afterEach(cleanup);

describe("DailyEditorialBox across all 3 surfaces", () => {
  it("renders home, kita, and portal surfaces with Pulitzer cover and takeaways", () => {
    for (const surface of ["home", "kita", "portal"] as const) {
      const { container } = render(<DailyEditorialBox surface={surface} />);
      const section = screen.getByTestId(`daily-editorial-box-${surface}`);
      expect(section).toHaveAttribute("data-surface", surface);
      expect(section).toHaveAttribute("data-mood", "structural");
      const img = container.querySelector("img");
      expect(img).not.toBeNull();
      expect(img).toHaveAttribute("src", "/static/editorial/2026-12-14.jpg");
      expect(img).toHaveAttribute("loading", "lazy");
      cleanup();
    }
  });

  it("toggles inline quick-read brief cleanly", () => {
    render(<DailyEditorialBox surface="kita" />);
    const toggle = screen.getByRole("button", { name: /Quick read/i });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(/Start with the ground/i)).toBeInTheDocument();
  });

  it("pins 4 R19 mood palettes without color-mix or danger-red tokens", () => {
    const css = readFileSync(
      join(__dirname, "DailyEditorialBox.module.css"),
      "utf-8",
    );
    expect(css).not.toContain("color-mix(");
    expect(css).not.toContain("--state-danger");
    for (const mood of Object.keys(DAILY_EDITORIAL_MOODS) as EditorialMood[]) {
      const theme = getMoodTheme(mood);
      expect(theme.accentLight).toMatch(/^#[0-9A-Fa-f]{6}$/);
      expect(theme.accentDark).toMatch(/^#[0-9A-Fa-f]{6}$/);
      expect(theme.badgeInkLight).toMatch(/^#[0-9A-Fa-f]{6}$/);
      expect(theme.badgeInkDark).toMatch(/^#[0-9A-Fa-f]{6}$/);
    }
  });

  it("validates latest.json asset and GET /api/editorial/daily response", async () => {
    const latest = getLatestDailyEditorial();
    expect(latest.date).toBe("2026-12-14");
    expect(latest.paragraphs.length).toBeGreaterThanOrEqual(4);
    expect(latest.takeaways).toHaveLength(3);
    expect(latest.sources.length).toBe(4);
    const coverPath = join(process.cwd(), "public", latest.cover.src);
    expect(existsSync(coverPath)).toBe(true);
    expect(statSync(coverPath).size).toBeLessThanOrEqual(280 * 1024);

    const response = await GET();
    expect(response.status).toBe(200);
    const body = await response.json();
    expect(body.slug).toBe(latest.slug);
    expect(body.mood).toBe("structural");
  });
});
