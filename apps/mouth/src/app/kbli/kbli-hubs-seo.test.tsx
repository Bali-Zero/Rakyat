import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { extractJsonLdBlocks } from "@/lib/seo/ssr-html-contract";

vi.mock("@/components/living/LivingLoop", () => ({
  LivingLoop: () => null,
}));

import SectorsPage, { metadata as sectorsMeta } from "./sectors/page";
import SectorDetailPage, {
  generateMetadata as generateSectorMeta,
} from "./sectors/[id]/page";
import { metadata as decoderMeta } from "./decoder/page";
import { metadata as builderMeta } from "./builder/page";

function extractImageUrls(images: unknown): string[] {
  const list = Array.isArray(images) ? images : images ? [images] : [];
  return list.map((img) =>
    typeof img === "string"
      ? img
      : img instanceof URL
        ? img.toString()
        : (img as { url: string | URL }).url.toString(),
  );
}

describe("KBLI hub pages OG/Twitter metadata and CollectionPage JSON-LD", () => {
  it.each([
    [
      "/kbli/sectors",
      sectorsMeta,
      "https://balizero.com/kbli/sectors",
      "KBLI 2025 Sectors",
    ],
    [
      "/kbli/decoder",
      decoderMeta,
      "https://balizero.com/kbli/decoder",
      "KBLI Decoder",
    ],
    [
      "/kbli/builder",
      builderMeta,
      "https://balizero.com/kbli/builder",
      "KBLI Builder",
    ],
  ])(
    "%s exports page-specific OG and Twitter Card metadata",
    (_route, meta, url, titlePart) => {
      expect(meta.alternates?.canonical).toBe(url);
      expect(meta.openGraph?.url).toBe(url);
      expect(meta.openGraph?.siteName).toBe("Bali Zero");
      expect(String(meta.openGraph?.title ?? "")).toContain(titlePart);
      expect(
        extractImageUrls(meta.openGraph?.images).some((u) =>
          u.endsWith("/static/og-image.jpg"),
        ),
      ).toBe(true);
      const tw = meta.twitter as
        | { card?: string; site?: string; title?: string; images?: unknown }
        | undefined;
      expect(tw?.card).toBe("summary_large_image");
      expect(tw?.site).toBe("@balizero");
      expect(String(tw?.title ?? "")).toContain(titlePart);
      expect(
        extractImageUrls(tw?.images).some((u) =>
          u.endsWith("/static/og-image.jpg"),
        ),
      ).toBe(true);
    },
  );

  it("/kbli/sectors/[id] exports page-specific OG/Twitter and CollectionPage + ItemList JSON-LD", async () => {
    const meta = await generateSectorMeta({
      params: Promise.resolve({ id: "i" }),
    });
    expect(meta.alternates?.canonical).toBe(
      "https://balizero.com/kbli/sectors/I",
    );
    expect(meta.openGraph?.url).toBe("https://balizero.com/kbli/sectors/I");
    expect(meta.openGraph?.siteName).toBe("Bali Zero");
    expect(
      extractImageUrls(meta.openGraph?.images).some((u) =>
        u.endsWith("/static/og-image.jpg"),
      ),
    ).toBe(true);
    const tw = meta.twitter as
      | { card?: string; site?: string; title?: string; images?: unknown }
      | undefined;
    expect(tw?.card).toBe("summary_large_image");
    expect(tw?.site).toBe("@balizero");
    expect(String(tw?.title ?? "")).toContain("Section I");

    const el = await SectorDetailPage({ params: Promise.resolve({ id: "I" }) });
    const html = renderToStaticMarkup(el);
    expect(html).toContain('href="/kbli/foreign-ownership-index"');
    expect(html).toContain('href="/services/company"');
    const blocks = extractJsonLdBlocks(html);
    const cp = blocks.find(
      (b) => (b as Record<string, unknown>)["@type"] === "CollectionPage",
    ) as
      | { url?: string; mainEntity?: { "@type"?: string; numberOfItems?: number; itemListElement?: unknown[] } }
      | undefined;
    expect(cp?.url).toBe("https://balizero.com/kbli/sectors/I");
    expect(cp?.mainEntity?.["@type"]).toBe("ItemList");
    expect(cp?.mainEntity?.numberOfItems).toBeGreaterThan(10);
    expect(cp?.mainEntity?.itemListElement?.length).toBeGreaterThan(10);
  });

  it("/kbli/sectors emits CollectionPage + ItemList JSON-LD and hub links", () => {
    const html = renderToStaticMarkup(<SectorsPage />);
    expect(html).toContain('href="/kbli/foreign-ownership-index"');
    expect(html).toContain('href="/services/company"');
    const blocks = extractJsonLdBlocks(html);
    const cp = blocks.find(
      (b) => (b as Record<string, unknown>)["@type"] === "CollectionPage",
    ) as
      | { url?: string; mainEntity?: { numberOfItems?: number } }
      | undefined;
    expect(cp?.url).toBe("https://balizero.com/kbli/sectors");
    expect(cp?.mainEntity?.numberOfItems).toBeGreaterThanOrEqual(18);
  });
});
