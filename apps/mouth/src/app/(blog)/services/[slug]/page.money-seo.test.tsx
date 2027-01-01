import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { SERVICE_DOSSIERS } from "@/data/service-dossiers";
import { SERVICES_DATA } from "@/data/services_data";
import { getArticleBySlug } from "@/lib/blog/articles";
import { assertInitialSsrHtml } from "@/lib/seo/ssr-html-contract";
import ServiceDetailPage from "./page";

vi.mock("next/navigation", () => ({
  usePathname: () => "/services/visa",
  notFound: () => {
    throw new Error("NEXT_NOT_FOUND");
  },
}));
vi.mock("@/components/video/ServiceVideoBriefings", () => ({
  ServiceVideoBriefings: () => null,
}));
vi.mock("../../_components/GoogleReviewsBlock", () => ({
  GoogleReviewsBlock: () => null,
}));

describe("U2B: Money-page editorial dossiers (/services/[slug])", () => {
  it.each(["visa", "company", "tax", "property"] as const)(
    "/services/%s renders direct answer, process steps, comparison table, mistakes, dated official sources, responsible leads, and valid pillar links",
    async (slug) => {
      const element = await ServiceDetailPage({
        params: Promise.resolve({ slug }),
      });
      const html = renderToString(element);
      const doc = new DOMParser().parseFromString(html, "text/html");

      expect(SERVICES_DATA[slug]).toBeDefined();

      // Core dossier structure
      const directAnswer = doc.querySelector("[data-direct-answer]");
      expect(directAnswer).not.toBeNull();
      expect(directAnswer?.textContent?.trim().split(/\s+/).length).toBeLessThanOrEqual(75);
      expect(doc.querySelector("table")).not.toBeNull();
      expect(doc.querySelector("[data-official-sources]")).not.toBeNull();
      expect(doc.querySelector("[data-service-lead]")).not.toBeNull();

      // Initial SSR contract stays clean
      const fullDoc = `<!DOCTYPE html><html><head><link rel="canonical" href="https://balizero.com/services/${slug}" /><meta property="og:url" content="https://balizero.com/services/${slug}" /></head><body>${html}</body></html>`;
      expect(() =>
        assertInitialSsrHtml(fullDoc, slug, { requireExactOgUrl: true }),
      ).not.toThrow();

      // Regulatory accuracy checks
      if (slug === "visa") {
        const rows = SERVICE_DOSSIERS.visa.comparison.rows;
        const c1Row = rows.find((r) => r[0].startsWith("C1 "));
        const c2Row = rows.find((r) => r[0].startsWith("C2 "));
        const dRow = rows.find((r) => r[0].startsWith("D1 / D2"));
        const e33gRow = rows.find((r) => r[0].startsWith("E33G "));

        expect(c1Row?.[1]).toMatch(/C6 covers social visits/i);
        expect(c1Row?.[2]).toMatch(/no local guarantor/i);
        expect(c2Row?.[2]).toMatch(/no local guarantor/i);
        expect(c2Row?.[2]).toMatch(/invitation\/correspondence/i);
        expect(dRow?.[2]).toMatch(/no local guarantor/i);
        expect(e33gRow?.[2]).toMatch(/no local guarantor/i);
        expect(html).not.toContain("34/2021");
        expect(html).toContain("Law 27/2026");
        expect(html).toContain("E31C");
        expect(html).toContain("E31D");

        const visibleHtml = html
          .replace(/<script[\s\S]*?<\/script>/g, "")
          .replace(/&#x27;/g, "'")
          .replace(/&amp;/g, "&");
        const faqJsonText = [...html.matchAll(/<script[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/g)]
          .map((m) => m[1])
          .find((txt) => txt.includes('"FAQPage"'));
        expect(faqJsonText).toBeTruthy();
        for (const surface of [visibleHtml, faqJsonText!]) {
          expect(surface).not.toContain("34/2021");
          expect(surface).toContain("Law 27/2026");
          expect(surface).toContain("Law 27/2026 art. 63");
          expect(surface).toContain(
            "E31D status alone does not automatically confer art. 63",
          );
        }
      }

      if (slug === "company") {
        expect(html).toContain('href="/kbli/foreign-ownership-index"');
      }

      if (slug === "tax") {
        // PMK 112/2025 uses unified Form DGT (never legacy DGT-1 split)
        expect(html).not.toContain("DGT-1");
        expect(html).toContain("Form DGT");
        expect(html).toContain("PMK 112/2025");
        expect(html).toContain('href="/taxes/183-day-calculator"');
        expect(html).toContain('href="/taxes/gap"');
      }

      if (slug === "property") {
        expect(html).toContain('href="/property/property-due-diligence-bali"');
        expect(html).toContain('href="/property/due-diligence-checklist"');
      }

      // Every pillar guide link in SERVICE_DOSSIERS resolves to an indexable article or app route
      const dedicatedAppRoutes = new Set([
        "/business/pt-pma-cost-calculator",
        "/property/due-diligence-checklist",
        "/property/eligibility",
        "/taxes/183-day-calculator",
        "/taxes/gap",
      ]);
      const dossier = SERVICE_DOSSIERS[slug];
      for (const guide of dossier.pillarGuides) {
        const parts = guide.href.split("/").filter(Boolean);
        if (
          parts.length === 2 &&
          ["visas", "business", "taxes", "property"].includes(parts[0]) &&
          !dedicatedAppRoutes.has(guide.href)
        ) {
          const article = await getArticleBySlug(parts[0], parts[1]);
          expect(
            article,
            `missing pillar article for ${guide.href}`,
          ).not.toBeNull();
          expect(
            article?.noIndex,
            `pillar article ${guide.href} is noIndex`,
          ).not.toBe(true);
          expect(article?.category).toBe(parts[0]);
        }
      }
    },
  );
});
