import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const ROOT = resolve(__dirname, "../../../../..");

describe("editorial theme R19 paper unification & shell contrast", () => {
  it("replaces legacy navy ground in packages/core/tokens/themes/editorial.css with R19 paper tokens", () => {
    const css = readFileSync(
      resolve(ROOT, "packages/core/tokens/themes/editorial.css"),
      "utf-8",
    );
    expect(css).toContain("--surface-base: #f7f4ee;");
    expect(css).toContain("--text-primary: #1d2c3b;");
    expect(css).toContain("--footer-bg: #eee9e1;");
    expect(css).toContain("--footer-icon-color: #435464;");
    expect(css).toContain("--accent-zantara: #a44b36;");
    expect(css).toContain("--color-error: #a83a44;");
    expect(css).toContain("color-scheme: light;");
    expect(css).not.toMatch(/#(24406e|1e3863|1a3258|162d50)/i);
  });

  it("uses semantic tokens on MobileNav trigger, Footer icons, and .brand-tagline (no white-on-paper)", () => {
    const mobileNav = readFileSync(
      resolve(ROOT, "apps/mouth/src/components/site/MobileNav.tsx"),
      "utf-8",
    );
    expect(mobileNav).toContain("var(--text-primary)");
    expect(mobileNav).toContain("var(--surface-raised)");
    expect(mobileNav).not.toContain('lightTrigger ? "#1D2C3B" : "#ffffff"');

    const footer = readFileSync(
      resolve(ROOT, "apps/mouth/src/components/site/Footer.tsx"),
      "utf-8",
    );
    expect(footer).toContain("var(--footer-icon-color,var(--text-secondary))");
    expect(footer).not.toContain("rgba(255,255,255,0.72)");

    const globals = readFileSync(
      resolve(ROOT, "apps/mouth/src/app/globals.css"),
      "utf-8",
    );
    const taglineBlock = globals.match(/\.brand-tagline\s*\{[^}]*\}/)?.[0] ?? "";
    expect(taglineBlock).toContain("color: var(--text-primary);");
    expect(taglineBlock).not.toMatch(/color:\s*#fff/i);
  });

  it("gives /visa and /nuzantara shells paper ground and accessible semantic tokens", () => {
    for (const rel of [
      "apps/mouth/src/app/visa/layout.tsx",
      "apps/mouth/src/app/(nuzantara)/nuzantara/layout.tsx",
    ]) {
      const layout = readFileSync(resolve(ROOT, rel), "utf-8");
      expect(layout).toContain("var(--surface-base)");
      expect(layout).toContain("var(--text-primary)");
      expect(layout).toContain('colorScheme: "light"');
    }

    for (const rel of [
      "apps/mouth/src/app/visa/privacy/page.tsx",
      "apps/mouth/src/app/visa/terms/page.tsx",
    ]) {
      const page = readFileSync(resolve(ROOT, rel), "utf-8");
      expect(page).toContain("var(--text-primary)");
      expect(page).toContain("var(--accent-funnel-text)");
      expect(page).not.toContain("var(--tx-primary)");
      expect(page).not.toContain("var(--tx-secondary)");
      expect(page).not.toContain("var(--bz-accent)");
    }
  });
});
