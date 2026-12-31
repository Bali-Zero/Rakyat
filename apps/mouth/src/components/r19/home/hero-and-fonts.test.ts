import { existsSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const MOUTH = join(__dirname, "..", "..", "..", "..");
const ENTRY = readFileSync(join(__dirname, "Entry.tsx"), "utf-8");
const HOME_CSS = readFileSync(join(__dirname, "home.css"), "utf-8");
const PAGE = readFileSync(
  join(MOUTH, "src", "app", "(marketing)", "page.tsx"),
  "utf-8",
);

const AVIF_BUDGET_KB: Record<string, number> = {
  "/assets/r19/hero-sunset-future-640w.avif": 30,
  "/assets/r19/hero-sunset-future-828w.avif": 45,
  "/assets/r19/hero-sunset-future-1280w.avif": 90,
  "/assets/r19/hero-sunset-future.avif": 170,
};

const WEBP_BUDGET_KB: Record<string, number> = {
  "/assets/r19/hero-sunset-future-640w.webp": 45,
  "/assets/r19/hero-sunset-future-828w.webp": 70,
  "/assets/r19/hero-sunset-future-1280w.webp": 140,
  "/assets/r19/hero-sunset-future.webp": 260,
};

describe("hero image (LCP) ships responsive AVIF and WebP candidates", () => {
  const picture = ENTRY.match(/<picture>[\s\S]*?<\/picture>/s);
  const avifSource = picture?.[0].match(
    /<source[^>]*type="image\/avif"[^>]*>/s,
  );
  const hero = picture?.[0].match(/<img[^>]*fetchPriority="high"[^>]*>/s);

  it("wraps the hero img inside <picture> with an AVIF <source> whose every candidate exists on disk within budget", () => {
    expect(picture).not.toBeNull();
    expect(avifSource).not.toBeNull();
    const srcSet = avifSource![0].match(/srcSet="([^"]+)"/);
    expect(srcSet).not.toBeNull();
    expect(avifSource![0]).toMatch(/sizes="100vw"/);

    const candidates = srcSet![1].split(",").map((c) => c.trim().split(/\s+/));
    expect(candidates.length).toBeGreaterThanOrEqual(4);
    for (const [assetPath, descriptor] of candidates) {
      const fullPath = join(MOUTH, "public", assetPath);
      expect(existsSync(fullPath), assetPath).toBe(true);
      expect(descriptor).toMatch(/^\d+w$/);
      const maxKb = AVIF_BUDGET_KB[assetPath];
      expect(maxKb, `budget declared for ${assetPath}`).toBeDefined();
      const sizeKb = statSync(fullPath).size / 1024;
      expect(
        sizeKb,
        `${assetPath} (${sizeKb.toFixed(1)}KB) exceeds ${maxKb}KB budget`,
      ).toBeLessThanOrEqual(maxKb);
    }
  });

  it("keeps a WebP <img> fallback whose every candidate exists on disk within budget", () => {
    expect(hero).not.toBeNull();
    const srcSet = hero![0].match(/srcSet="([^"]+)"/);
    expect(srcSet).not.toBeNull();
    const candidates = srcSet![1].split(",").map((c) => c.trim().split(/\s+/));
    expect(candidates.length).toBeGreaterThanOrEqual(4);
    for (const [assetPath, descriptor] of candidates) {
      const fullPath = join(MOUTH, "public", assetPath);
      expect(existsSync(fullPath), assetPath).toBe(true);
      expect(descriptor).toMatch(/^\d+w$/);
      const maxKb = WEBP_BUDGET_KB[assetPath];
      expect(maxKb, `budget declared for ${assetPath}`).toBeDefined();
      const sizeKb = statSync(fullPath).size / 1024;
      expect(
        sizeKb,
        `${assetPath} (${sizeKb.toFixed(1)}KB) exceeds ${maxKb}KB budget`,
      ).toBeLessThanOrEqual(maxKb);
    }
  });

  it("declares intrinsic size and a sizes hint on the fallback <img>", () => {
    expect(hero![0]).toMatch(/width=\{\d+\}/);
    expect(hero![0]).toMatch(/height=\{\d+\}/);
    expect(hero![0]).toMatch(/sizes="100vw"/);
  });

  it("preloads the exact same responsive AVIF srcSet in (marketing)/page.tsx", () => {
    const entryAvifSrcSet = avifSource![0].match(/srcSet="([^"]+)"/)?.[1];
    expect(entryAvifSrcSet).toContain(
      "/assets/r19/hero-sunset-future-828w.avif 828w",
    );
    expect(entryAvifSrcSet).toContain(
      "/assets/r19/hero-sunset-future-1280w.avif 1280w",
    );
    const pageSrcSet = PAGE.match(
      /R19_HERO_AVIF_SRCSET\s*=\s*\n?\s*"([^"]+)"/,
    )?.[1];
    expect(pageSrcSet).toBe(entryAvifSrcSet);
    expect(PAGE).toMatch(
      /preload\(R19_HERO_AVIF_SRC,\s*\{[\s\S]*?as:\s*"image"[\s\S]*?type:\s*"image\/avif"[\s\S]*?imageSrcSet:\s*R19_HERO_AVIF_SRCSET[\s\S]*?fetchPriority:\s*"high"/,
    );
  });

  it("targets .(entry-)?hero > picture > img in home.css with display: contents on .hero > picture", () => {
    expect(HOME_CSS).not.toMatch(/\.(?:entry-)?hero\s*>\s*img\b/);
    expect(HOME_CSS).toMatch(/\.hero\s*>\s*picture\s*\{\s*display:\s*contents;/);
    const pictureImgRules = HOME_CSS.match(
      /\.(?:entry-)?hero\s*>\s*picture\s*>\s*img\b/g,
    );
    expect(pictureImgRules?.length).toBeGreaterThanOrEqual(14);
  });

  it("does not override twitter.images with a bare string so twitter:image:alt is inherited", () => {
    const twitterBlock = PAGE.match(/twitter:\s*\{[\s\S]*?\},/);
    expect(twitterBlock).not.toBeNull();
    expect(twitterBlock![0]).not.toMatch(/\bimages\s*:/);
  });
});

describe("R19 home fonts are preloaded, and only the ones home.css declares", () => {
  const declared = [
    ...HOME_CSS.matchAll(/@font-face\{[^}]*url\("([^"]+)"\)/g),
  ].map((m) => m[1]);
  const preloaded = [...PAGE.matchAll(/"(\/fonts\/[^"]+\.woff2)"/g)].map(
    (m) => m[1],
  );

  it("preloads exactly the declared faces", () => {
    expect(declared.length).toBeGreaterThan(0);
    expect([...preloaded].sort()).toEqual([...declared].sort());
  });

  it("every preloaded face exists on disk", () => {
    for (const href of preloaded) {
      expect(existsSync(join(MOUTH, "public", href)), href).toBe(true);
    }
  });
});
