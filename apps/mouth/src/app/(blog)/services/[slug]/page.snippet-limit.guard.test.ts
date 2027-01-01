// Search results cut a title near 60 characters and a description near 155.
// The visa, tax and property titles ran to 71-74 and the property description
// to 175, so the served snippet lost its end. This guard holds every service
// with hand-written metadata to the limits, in the page, Open Graph and
// Twitter alike.
import { describe, expect, it, vi } from "vitest";

vi.mock("@/components/services/ServicePricing", () => ({
  default: () => null,
}));
vi.mock("@/components/seo", () => ({
  BreadcrumbJsonLd: () => null,
  FAQJsonLd: () => null,
}));

import { generateMetadata } from "./page";

const TITLE_LIMIT = 60;
const DESCRIPTION_LIMIT = 155;

// Every key of metaOverrides in page.tsx, with the title it serves.
const TITLES: Record<string, string> = {
  visa: "Bali Visa Agency 2026 | KITAS & Work Visas | Bali Zero",
  company: "PT PMA & Company Setup in Bali 2026 | Bali Zero",
  tax: "Indonesia Tax Compliance | NPWP, CoreTax & SPT | Bali Zero",
  property: "Bali Property Due Diligence & Leasehold | Bali Zero",
};

const metadataFor = (slug: string) =>
  generateMetadata({ params: Promise.resolve({ slug }) });

describe("service metadata fits the search snippet", () => {
  it.each(Object.entries(TITLES))(
    "/services/%s title and description",
    async (slug, title) => {
      const meta = await metadataFor(slug);
      const resolvedTitle =
        typeof meta.title === "object" &&
        meta.title !== null &&
        "absolute" in meta.title
          ? meta.title.absolute
          : meta.title;
      expect(resolvedTitle).toBe(title);
      if (slug === "property" || slug === "tax") {
        expect(meta.title).toEqual({ absolute: title });
      }
      expect(title.length).toBeLessThanOrEqual(TITLE_LIMIT);
      expect(meta.openGraph?.title).toBe(title);
      expect(meta.twitter?.title).toBe(title);

      const description = String(meta.description);
      expect(description.length).toBeGreaterThan(0);
      expect(description.length).toBeLessThanOrEqual(DESCRIPTION_LIMIT);
      expect(meta.openGraph?.description).toBe(description);
      expect(meta.twitter?.description).toBe(description);
    },
  );

  it("the property description is the new copy, with no figure", async () => {
    const { description } = await metadataFor("property");
    expect(description).toBe(
      "Bali property due diligence by a licensed Indonesian team: land certificate checks, foreign ownership structures and investment advice before you sign.",
    );
    expect(description).not.toMatch(/\d/);
  });

  it("the list above names every override of the page", async () => {
    const { readFileSync } = await import("node:fs");
    const source = readFileSync(
      "src/app/(blog)/services/[slug]/page.tsx",
      "utf8",
    );
    const block = source.slice(
      source.indexOf("> = {", source.indexOf("const metaOverrides")),
      source.indexOf("const override ="),
    );
    const keys = [...block.matchAll(/^ {4}["']?([\w-]+)["']?: \{$/gm)].map(
      (match) => match[1],
    );
    expect(keys.sort()).toEqual(Object.keys(TITLES).sort());
  });
});
