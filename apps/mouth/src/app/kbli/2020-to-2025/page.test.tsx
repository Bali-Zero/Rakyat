import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { buildKbliSitemapEntries } from "@/lib/seo/sitemap-data";
import {
  buildAllForeignOwnershipEntries,
  TOP_50_FOREIGN_KBLI_CODES,
} from "@/lib/kbli-foreign-index";
import {
  filterCrosswalkRows,
  type KbliCrosswalkRow,
} from "@/components/kbli/KbliCrosswalkFinder";
import KbliCrosswalkPage, { metadata } from "./page";

function loadRealRows(): { allRows: KbliCrosswalkRow[]; featuredRows: KbliCrosswalkRow[] } {
  const topSet = new Set<string>(TOP_50_FOREIGN_KBLI_CODES);
  const allRows: KbliCrosswalkRow[] = buildAllForeignOwnershipEntries().map((e) => ({
    code2025: e.code,
    codes2020: e.kbli2020Ancestors,
    isChanged: e.kbli2020Ancestors.some((old) => old !== e.code),
    titleEn: e.titleEn,
    titleId: e.titleId,
    pmaStatus: `${e.pmaDisplayStatus} (${e.pmaMaxForeignDisplay})`,
    baliPosture: e.baliPosture,
  }));
  const featuredRows = allRows.filter((r) => r.isChanged && topSet.has(r.code2025));
  return { allRows, featuredRows };
}

describe("/kbli/2020-to-2025 BPS 7/2025 crosswalk page", () => {
  it("exports an absolute title <= 60 chars with single Bali Zero, description <= 155 chars, and canonical", () => {
    const titleObj = metadata.title as { absolute?: string };
    expect(titleObj.absolute).toBeTruthy();
    expect(titleObj.absolute!.length).toBeLessThanOrEqual(60);
    expect(titleObj.absolute!.match(/Bali Zero/g)?.length).toBe(1);
    expect((metadata.description as string).length).toBeLessThanOrEqual(155);
    expect(metadata.alternates?.canonical).toBe("https://balizero.com/kbli/2020-to-2025");
  });

  it("renders SSR crosswalk rows (curated investor codes only, no agricultural fillers) and visible verbatim FAQs", () => {
    const html = renderToStaticMarkup(<KbliCrosswalkPage />);
    expect(html).toContain("<h1");
    expect(html).toContain("55193");
    expect(html).toContain("55203");
    expect(html).toContain("70204");
    expect(html).toContain("70202");
    expect(html).toContain("62019");
    expect(html).toContain("62199");
    expect(html).not.toContain("/kbli/01118");

    const scripts = [
      ...html.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g),
    ].map((m) => JSON.parse(m[1]));
    expect(scripts.some((s) => s["@type"] === "Dataset")).toBe(true);
    expect(scripts.some((s) => s["@type"] === "BreadcrumbList")).toBe(true);
    const faq = scripts.find((s) => s["@type"] === "FAQPage") as {
      mainEntity: Array<{ name: string; acceptedAnswer: { text: string } }>;
    };
    expect(faq.mainEntity.length).toBe(4);
    const visibleHtml = html
      .replace(/<script[\s\S]*?<\/script>/g, "")
      .replace(/&#x27;/g, "'")
      .replace(/&amp;/g, "&");
    for (const item of faq.mainEntity) {
      expect(visibleHtml).toContain(item.name);
      expect(visibleHtml).toContain(item.acceptedAnswer.text);
    }
  });

  it("searches ALL 1,559 codes including split (10216 -> 10216 & 10218) and unchanged (70201), and filters Hospitality & F&B strictly to Div 55-56", () => {
    const { allRows, featuredRows } = loadRealRows();
    expect(allRows.length).toBeGreaterThan(1500);
    expect(featuredRows.every((r) => TOP_50_FOREIGN_KBLI_CODES.includes(r.code2025 as never))).toBe(true);

    const splitMatches = filterCrosswalkRows(allRows, featuredRows, "10216", "all", false);
    const splitCodes = splitMatches.map((r) => r.code2025);
    expect(splitCodes).toContain("10216");
    expect(splitCodes).toContain("10218");

    const unchangedMatches = filterCrosswalkRows(allRows, featuredRows, "70201", "all", false);
    expect(unchangedMatches.map((r) => r.code2025)).toContain("70201");
    expect(unchangedMatches.find((r) => r.code2025 === "70201")?.isChanged).toBe(false);

    const hospFb = filterCrosswalkRows(allRows, featuredRows, "", "hospitality_fb", false);
    const hospCodes = hospFb.map((r) => r.code2025);
    expect(hospCodes).toContain("55203");
    expect(hospCodes).toContain("56101");
    expect(hospCodes).not.toContain("23954");
    expect(hospCodes).not.toContain("03110");
    expect(
      hospFb.every(
        (r) =>
          r.code2025.startsWith("55") ||
          r.code2025.startsWith("56") ||
          r.codes2020.some((c) => c.startsWith("55") || c.startsWith("56")),
      ),
    ).toBe(true);

    const empty = filterCrosswalkRows(allRows, featuredRows, "99999-missing", "all", false);
    expect(empty).toEqual([]);
  });

  it("registers /kbli/2020-to-2025 in /sitemap-kbli.xml", () => {
    const urls = buildKbliSitemapEntries().map((e) => e.url);
    expect(urls).toContain("https://balizero.com/kbli/2020-to-2025");
  });
});
