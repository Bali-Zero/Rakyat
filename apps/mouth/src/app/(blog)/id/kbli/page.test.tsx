import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { isR19Route } from "@/components/r19/routePolicy";
import { classifyTwoSegmentPath } from "@/lib/blog/two-segment-gate";
import { extractJsonLdBlocks } from "@/lib/seo/ssr-html-contract";
import { generateMetadata as generateEnIndexMeta } from "@/app/kbli/foreign-ownership-index/page";
import { buildKbliSitemapEntries } from "@/lib/seo/sitemap-data";
import { getSections } from "@/lib/kbli-data";
import IndonesianKbliHubPage, { metadata } from "./page";

describe("/id/kbli native Indonesian KBLI 2025 & PT PMA hub", () => {
  it("passes the two-segment status gate and resolves as an R19 editorial route", () => {
    expect(classifyTwoSegmentPath("/id/kbli")).toBe("pass");
    expect(isR19Route("/id/kbli")).toBe(true);
  });

  it("exports canonical, reciprocal hreflang with /kbli/foreign-ownership-index, id_ID OG, and @balizero Twitter Card", async () => {
    const enIndexMeta = await generateEnIndexMeta();
    expect(metadata.alternates?.canonical).toBe("https://balizero.com/id/kbli");
    expect(metadata.alternates?.languages).toEqual({
      en: "https://balizero.com/kbli/foreign-ownership-index",
      id: "https://balizero.com/id/kbli",
      it: "https://balizero.com/it/kbli",
      ru: "https://balizero.com/ru/kbli",
      fr: "https://balizero.com/fr/kbli",
      "x-default": "https://balizero.com/kbli/foreign-ownership-index",
    });
    expect(enIndexMeta.alternates?.languages).toEqual({
      en: "https://balizero.com/kbli/foreign-ownership-index",
      id: "https://balizero.com/id/kbli",
      it: "https://balizero.com/it/kbli",
      ru: "https://balizero.com/ru/kbli",
      fr: "https://balizero.com/fr/kbli",
      "x-default": "https://balizero.com/kbli/foreign-ownership-index",
    });
    expect(metadata.openGraph?.siteName).toBe("Bali Zero");
    expect(metadata.openGraph?.locale).toBe("id_ID");
    const tw = metadata.twitter as
      | { card?: string; site?: string; creator?: string; images?: unknown }
      | undefined;
    expect(tw?.card).toBe("summary_large_image");
    expect(tw?.site).toBe("@balizero");
    expect(tw?.creator).toBe("@balizero");
    expect(tw?.images).toBeUndefined();
  });

  it("renders native Indonesian table with hotel scope qualifier, dynamic active sectors, and verbatim visible FAQPage JSON-LD", () => {
    const html = renderToStaticMarkup(<IndonesianKbliHubPage />);
    const activeSectionCount = getSections().filter((s) => s.codeCount > 0).length;
    expect(html.match(/<h1\b/g)?.length).toBe(1);
    expect(html).toContain('lang="id"');
    expect(html).toContain('scope="col"');
    expect(html).toContain('scope="row"');
    expect(html).toContain('href="/kbli/55203"');
    expect(html).toContain('href="/kbli/56101"');
    expect(html).toContain('href="/kbli/foreign-ownership-index"');
    expect(html).toContain('href="/id/services/company"');
    expect(html).not.toContain("Tertutup L4 Bali");
    expect(html).toContain("Pembatasan Provinsi Bali");
    expect(html).toContain('href="/kbli/sectors/I"');
    expect(html).toContain(`Jelajahi ${activeSectionCount} Sektor Ekonomi KBLI 2025`);
    expect(html).not.toContain("Tertutup / 0% PMA di Bali");
    expect(html).toContain("luas bangunan di bawah 6.000 m²");
    expect(html).not.toContain("(Not verified)");
    expect(buildKbliSitemapEntries().some((e) => e.url === "https://balizero.com/id/kbli")).toBe(true);

    const blocks = extractJsonLdBlocks(html);
    const types = blocks.map((b) => (b as Record<string, unknown>)["@type"]);
    expect(types).toContain("Dataset");
    expect(types).toContain("BreadcrumbList");
    const faq = blocks.find(
      (b) => (b as Record<string, unknown>)["@type"] === "FAQPage",
    ) as
      | {
          mainEntity?: Array<{
            name?: string;
            acceptedAnswer?: { text?: string };
          }>;
        }
      | undefined;
    expect(faq?.mainEntity?.length).toBe(4);
    const visibleHtml = html
      .replace(/<script\b[^>]*type="application\/ld\+json"[^>]*>[\s\S]*?<\/script>/g, "")
      .replace(/&#x27;/g, "'");
    for (const q of faq?.mainEntity ?? []) {
      expect(visibleHtml).toContain(q.name ?? "");
      expect(visibleHtml).toContain(q.acceptedAnswer?.text ?? "");
    }
  });
});
