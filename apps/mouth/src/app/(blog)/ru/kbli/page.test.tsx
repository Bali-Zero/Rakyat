import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { buildKbliSitemapEntries } from "@/lib/seo/sitemap-data";
import { isR19Route } from "@/components/r19/routePolicy";
import { classifyTwoSegmentPath } from "@/lib/blog/two-segment-gate";
import { generateMetadata as generateEnIndexMetadata } from "@/app/kbli/foreign-ownership-index/page";
import RussianKbliHubPage, { metadata } from "./page";

vi.mock("@/i18n/ContentLangSync", () => ({ ContentLangSync: () => null }));

describe("/ru/kbli native Russian KBLI 2025 hub", () => {
  it("exports an absolute title <= 60 chars with single Bali Zero suffix, description <= 155 chars, and reciprocal hreflang", async () => {
    const enIndexMetadata = await generateEnIndexMetadata();
    const titleObj = metadata.title as { absolute?: string };
    expect(titleObj.absolute).toBeTruthy();
    expect(titleObj.absolute!.length).toBeLessThanOrEqual(60);
    expect(titleObj.absolute!.match(/Bali Zero/g)?.length).toBe(1);
    expect((metadata.description as string).length).toBeLessThanOrEqual(155);
    expect(metadata.alternates?.canonical).toBe("https://balizero.com/ru/kbli");
    expect(metadata.alternates?.languages).toEqual({
      en: "https://balizero.com/kbli/foreign-ownership-index",
      id: "https://balizero.com/id/kbli",
      it: "https://balizero.com/it/kbli",
      ru: "https://balizero.com/ru/kbli",
      fr: "https://balizero.com/fr/kbli",
      "x-default": "https://balizero.com/kbli/foreign-ownership-index",
    });
    expect(enIndexMetadata.alternates?.languages).toEqual({
      en: "https://balizero.com/kbli/foreign-ownership-index",
      id: "https://balizero.com/id/kbli",
      it: "https://balizero.com/it/kbli",
      ru: "https://balizero.com/ru/kbli",
      fr: "https://balizero.com/fr/kbli",
      "x-default": "https://balizero.com/kbli/foreign-ownership-index",
    });
  });

  it("renders SSR HTML with 55193->55203 villa bridge, 56101 restaurant, Bali 6 000 m² hotel scope, 21 active sectors, and visible verbatim FAQs", () => {
    const html = renderToStaticMarkup(<RussianKbliHubPage />);
    expect(html).toContain('lang="ru"');
    expect(html).toContain("55193");
    expect(html).toContain("55203");
    expect(html).toContain("56101");
    expect(html).toContain("площадь застройки менее 6 000 м²");
    expect(html).toContain("Обзор 21 экономических секторов KBLI 2025");
    expect(html).toContain('href="/ru/services/company"');
    expect(html).not.toContain('href="/services/company"');
    expect(html).not.toContain("без исключений");
    expect(html).not.toContain("в перечне закрытых для PMA");
    expect(html).not.toContain("NOT_VERIFIED (0%");

    const scripts = [
      ...html.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g),
    ].map((m) => JSON.parse(m[1]));
    const faqJson = scripts.find((s) => s["@type"] === "FAQPage") as {
      mainEntity: Array<{ name: string; acceptedAnswer: { text: string } }>;
    };
    expect(faqJson.mainEntity.length).toBe(4);
    const visibleHtml = html
      .replace(/<script[\s\S]*?<\/script>/g, "")
      .replace(/&#x27;/g, "'")
      .replace(/&amp;/g, "&");
    for (const item of faqJson.mainEntity) {
      expect(visibleHtml).toContain(item.name);
      expect(visibleHtml).toContain(item.acceptedAnswer.text);
    }
  });

  it("registers /ru/kbli in sitemap-kbli, R19 routePolicy, and two-segment-gate", () => {
    const kbliUrls = buildKbliSitemapEntries().map((e) => e.url);
    expect(kbliUrls).toContain("https://balizero.com/ru/kbli");
    expect(isR19Route("/ru/kbli")).toBe(true);
    expect(classifyTwoSegmentPath("/ru/kbli")).toBe("pass");
  });
});
