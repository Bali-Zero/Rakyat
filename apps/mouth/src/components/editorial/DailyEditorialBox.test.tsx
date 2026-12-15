import { existsSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { DailyEditorialBox } from "./DailyEditorialBox";
import {
  DAILY_EDITORIAL_MOODS,
  formatEditorialAlt,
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
    const latest = getLatestDailyEditorial();
    for (const surface of ["home", "kita", "portal"] as const) {
      const { container } = render(<DailyEditorialBox surface={surface} />);
      const section = screen.getByTestId(`daily-editorial-box-${surface}`);
      expect(section).toHaveAttribute("data-surface", surface);
      expect(section).toHaveAttribute("data-mood", latest.mood);
      const img = container.querySelector("img");
      expect(img).not.toBeNull();
      expect(img).toHaveAttribute("src", latest.cover.src);
      expect(img).toHaveAttribute("loading", "lazy");
      const alt = img?.getAttribute("alt") ?? "";
      expect(alt.length).toBeGreaterThan(0);
      expect(alt.length).toBeLessThanOrEqual(110);
      cleanup();
    }
  });

  it("toggles inline quick-read brief cleanly", () => {
    const latest = getLatestDailyEditorial();
    render(<DailyEditorialBox surface="kita" />);
    const toggle = screen.getByRole("button", { name: /Quick read/i });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(latest.paragraphs[0].length).toBeGreaterThan(0);
    expect(screen.getByText(latest.paragraphs[0])).toBeInTheDocument();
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
    expect(latest.date).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(latest.paragraphs.length).toBeGreaterThanOrEqual(4);
    expect(latest.takeaways).toHaveLength(3);
    expect(latest.sources.length).toBeGreaterThanOrEqual(2);
    const coverPath = join(process.cwd(), "public", latest.cover.src);
    expect(existsSync(coverPath)).toBe(true);
    expect(statSync(coverPath).size).toBeLessThanOrEqual(280 * 1024);
    expect(formatEditorialAlt(latest.cover.alt).length).toBeLessThanOrEqual(110);
    const overlong =
      "Twilight architectural street scene in Bali showing timber-and-glass commercial offices glowing warmly against wet basalt stone under slate-blue dusk skies.";
    const clamped = formatEditorialAlt(overlong);
    expect(clamped.length).toBeLessThanOrEqual(110);
    expect(clamped.endsWith(".")).toBe(true);
    expect(formatEditorialAlt("abc", 1)).toBe("a");
    expect(formatEditorialAlt("abc", 0)).toBe("");
    expect(formatEditorialAlt(".....", 3).length).toBeLessThanOrEqual(3);

    const response = await GET();
    expect(response.status).toBe(200);
    const body = await response.json();
    expect(body.slug).toBe(latest.slug);
    expect(body.mood).toBe(latest.mood);
  });
});

function relLuminance(hex: string): number {
  const clean = hex.replace("#", "");
  const channels = [0, 2, 4].map((i) => {
    const v = parseInt(clean.slice(i, i + 2), 16) / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
}

function contrastRatio(fg: string, bg: string): number {
  const l1 = relLuminance(fg);
  const l2 = relLuminance(bg);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}

describe("DailyEditorialBox computed WCAG contrast across all 4 moods (light & dark)", () => {
  it("meets >= 4.5:1 AA contrast for primary CTA, pills, and eyebrows", () => {
    for (const mood of Object.keys(DAILY_EDITORIAL_MOODS) as EditorialMood[]) {
      const t = getMoodTheme(mood);
      expect(
        contrastRatio(t.primaryInkLight, t.accentLight),
        `${mood} light CTA`,
      ).toBeGreaterThanOrEqual(4.5);
      expect(
        contrastRatio(t.primaryInkDark, t.accentDark),
        `${mood} dark CTA`,
      ).toBeGreaterThanOrEqual(4.5);
      expect(
        contrastRatio(t.badgeInkLight, t.badgeBgLight),
        `${mood} light pill`,
      ).toBeGreaterThanOrEqual(4.5);
      expect(
        contrastRatio(t.badgeInkDark, t.badgeBgDark),
        `${mood} dark pill`,
      ).toBeGreaterThanOrEqual(4.5);
      expect(
        contrastRatio(t.accentLight, t.surfaceTintLight),
        `${mood} light eyebrow`,
      ).toBeGreaterThanOrEqual(4.5);
      expect(
        contrastRatio(t.accentDark, t.surfaceTintDark),
        `${mood} dark eyebrow`,
      ).toBeGreaterThanOrEqual(4.5);
    }
  });
});
