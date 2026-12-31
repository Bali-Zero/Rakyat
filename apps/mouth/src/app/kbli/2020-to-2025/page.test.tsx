import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import KbliCrosswalkPage, { metadata } from "@/app/kbli/2020-to-2025/page";
import { buildKbliSitemapEntries } from "@/lib/seo/sitemap-data";

describe("/kbli/2020-to-2025 KBLI crosswalk hub", () => {
  it("emits canonical, absolute single-brand title, OG metadata, and inherits twitter:image:alt cleanly", () => {
    const titleObj = metadata.title as { absolute?: string } | undefined;
    expect(typeof titleObj?.absolute).toBe("string");
    expect(titleObj!.absolute!.length).toBeLessThanOrEqual(60);
    expect(titleObj!.absolute!.match(/Bali Zero/g)?.length).toBe(1);
    expect(String(metadata.description ?? "").length).toBeLessThanOrEqual(155);
    expect(metadata.alternates?.canonical).toBe("https://balizero.com/kbli/2020-to-2025");
    expect(metadata.twitter).not.toHaveProperty("images");
    expect(metadata.twitter?.site).toBe("@balizero");
    expect(metadata.openGraph?.images).toBeTruthy();
  });

  it("renders key 2020->2025 transitions (55193->55203, 70204->70202, 62019->62199) and verbatim Dataset/Breadcrumb/FAQPage JSON-LD", () => {
    const html = renderToStaticMarkup(<KbliCrosswalkPage />);
    expect(html).toContain("55193");
    expect(html).toContain("/kbli/55203");
    expect(html).toContain("70204");
    expect(html).toContain("/kbli/70202");
    expect(html).toContain("62019");
    expect(html).toContain("/kbli/62199");

    const ldMatches = [...html.matchAll(/<script\b[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/g)];
    const parsed = ldMatches.map((m) => JSON.parse(m[1]));
    expect(parsed.some((n) => n["@type"] === "Dataset")).toBe(true);
    expect(parsed.some((n) => n["@type"] === "BreadcrumbList")).toBe(true);
    const faq = parsed.find((n) => n["@type"] === "FAQPage");
    expect(faq?.mainEntity?.length).toBe(4);
    for (const q of faq.mainEntity) {
      expect(html).toContain(q.name);
      expect(html).toContain(q.acceptedAnswer.text);
    }
  });

  it("is included in sitemap-kbli.xml with truthful dataset lastModified", () => {
    const entry = buildKbliSitemapEntries().find((e) => e.url === "https://balizero.com/kbli/2020-to-2025");
    expect(entry).toBeDefined();
    expect(entry?.lastModified).toBeInstanceOf(Date);
  });
});
