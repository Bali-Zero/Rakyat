import fs from "node:fs";
import path from "node:path";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { classifyTwoSegmentPath } from "@/lib/blog/two-segment-gate";
import { calculateIndonesiaTaxResidency } from "@/lib/seo/tax-residency-183";
import { extractJsonLdBlocks } from "@/lib/seo/ssr-html-contract";

vi.mock("@/components/lead/WhatsAppLeadButton", () => ({
  WhatsAppLeadButton: ({ source, children }: { source: string; children: React.ReactNode }) => (
    <a data-lead-source={source} href="https://wa.me/628213454721">{children}</a>
  ),
}));

import TaxResidency183Page, { metadata } from "./page";

const NO_DOMICILE = {
  holdsKitasOrKitap: false,
  hasPermanentHomeOrLongLease: false,
  hasIndonesiaWorkOrFamilyTies: false,
};

describe("calculateIndonesiaTaxResidency (UU PPh Pasal 2(3)(a) / PER-23/PJ/2025)", () => {
  it("treats exactly 183 days as below threshold (> 183 triggers SPDN)", () => {
    // 2026-01-01 to 2026-07-02 inclusive = 31+28+31+30+31+30+2 = 183 days
    const res = calculateIndonesiaTaxResidency(
      [{ id: "1", start: "2026-01-01", end: "2026-07-02" }],
      NO_DOMICILE,
    );
    expect(res.peakRolling12MonthDays).toBe(183);
    expect(res.triggeredByPresence).toBe(false);
    expect(res.daysRemainingBeforeTrigger).toBe(0);
    expect(res.status).toBe("spln-below-threshold");
  });

  it("triggers SPDN on day 184 inside a rolling 12-month window crossing two calendar years", () => {
    // 100 days in H2 2026 + 84 days in H1 2027 = 184 days within 12 months, <183 in each calendar year
    const res = calculateIndonesiaTaxResidency(
      [
        { id: "1", start: "2026-09-01", end: "2026-12-09" }, // 100 days
        { id: "2", start: "2027-01-10", end: "2027-04-03" }, // 84 days
      ],
      NO_DOMICILE,
    );
    expect(res.peakRolling12MonthDays).toBe(184);
    expect(res.triggeredByPresence).toBe(true);
    expect(res.status).toBe("spdn-presence");
  });

  it("deduplicates overlapping trips and flags domicile review when KITAS is held below 184 days", () => {
    const res = calculateIndonesiaTaxResidency(
      [
        { id: "1", start: "2026-01-01", end: "2026-01-20" },
        { id: "2", start: "2026-01-11", end: "2026-01-30" },
      ],
      { ...NO_DOMICILE, holdsKitasOrKitap: true },
    );
    expect(res.totalUniqueDays).toBe(30);
    expect(res.peakRolling12MonthDays).toBe(30);
    expect(res.triggeredByPresence).toBe(false);
    expect(res.domicileReviewRecommended).toBe(true);
    expect(res.status).toBe("spdn-domicile-review");
  });

  it("flags invalid or reversed date ranges as invalid-input instead of a false below-threshold green status", () => {
    const res = calculateIndonesiaTaxResidency(
      [
        { id: "bad1", start: "2026-05-10", end: "2026-05-01" },
        { id: "bad2", start: "2026-02-30", end: "2026-03-05" },
      ],
      NO_DOMICILE,
    );
    expect(res.validPeriodCount).toBe(0);
    expect(res.invalidPeriodCount).toBe(2);
    expect(res.status).toBe("invalid-input");
    expect(res.triggeredByPresence).toBe(false);
  });

  it("handles multi-year continuous stays (>3,660 days) as SPDN triggered without dropping them", () => {
    const res = calculateIndonesiaTaxResidency(
      [{ id: "long", start: "2014-01-01", end: "2026-12-31" }],
      NO_DOMICILE,
    );
    expect(res.validPeriodCount).toBe(1);
    expect(res.invalidPeriodCount).toBe(0);
    expect(res.peakRolling12MonthDays).toBeGreaterThanOrEqual(365);
    expect(res.triggeredByPresence).toBe(true);
    expect(res.status).toBe("spdn-presence");
  });
});

describe("/taxes/183-day-calculator SEO, JSON-LD, and routing contract", () => {
  it("passes the two-segment status gate", () => {
    expect(classifyTwoSegmentPath("/taxes/183-day-calculator")).toBe("pass");
  });

  it("exports canonical, OG, and @balizero Twitter Card with inherited alt", () => {
    expect(metadata.alternates?.canonical).toBe(
      "https://balizero.com/taxes/183-day-calculator",
    );
    expect(metadata.openGraph?.siteName).toBe("Bali Zero");
    expect(metadata.openGraph?.url).toBe(
      "https://balizero.com/taxes/183-day-calculator",
    );
    const tw = metadata.twitter as
      | { card?: string; site?: string; creator?: string; images?: unknown }
      | undefined;
    expect(tw?.card).toBe("summary_large_image");
    expect(tw?.site).toBe("@balizero");
    expect(tw?.creator).toBe("@balizero");
    expect(tw?.images).toBeUndefined();
  });

  it("emits WebApplication, BreadcrumbList, and verbatim-visible FAQPage JSON-LD with contextual tax links", () => {
    const html = renderToStaticMarkup(<TaxResidency183Page />);
    expect(html.match(/<h1\b/g)?.length).toBe(1);
    expect(html).toContain('scope="col"');
    expect(html).toContain('href="/services/tax"');
    expect(html).toContain(
      'href="/business/indonesias-183-day-tax-residency-rule-what-expats-get-wrong-in-2026"',
    );
    const blocks = extractJsonLdBlocks(html);
    const types = blocks.map((b) => (b as Record<string, unknown>)["@type"]);
    expect(types).toContain("WebApplication");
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
    expect(faq?.mainEntity?.length).toBeGreaterThanOrEqual(4);
    expect(html).toContain('data-lead-source="cta_handoff"');
    expect(html).toContain('role="status"');
    expect(html).toContain("Ari");
    expect(html).toContain("Zainal Abidin");
    expect(html).toContain("https://www.pajak.go.id/");
    const visibleHtml = html
      .replace(/<script\b[^>]*type="application\/ld\+json"[^>]*>[\s\S]*?<\/script>/g, "")
      .replace(/&#x27;/g, "'");
    for (const q of faq?.mainEntity ?? []) {
      expect(visibleHtml).toContain(q.name ?? "");
      expect(visibleHtml).toContain(q.acceptedAnswer?.text ?? "");
    }
  });

  it("uses R19 light-paper contrast tokens (forbids dark:text-*, --foreground-*, and dark-theme var(--border))", () => {
    for (const rel of ["page.tsx", "_components/TaxResidencyCalculator.tsx"]) {
      const src = fs.readFileSync(path.join(__dirname, rel), "utf8");
      expect(src).not.toMatch(/dark:text-/);
      expect(src).not.toContain("--foreground-muted");
      expect(src).not.toContain("--foreground-secondary");
      expect(src).not.toContain("var(--border)");
    }
  });
});
