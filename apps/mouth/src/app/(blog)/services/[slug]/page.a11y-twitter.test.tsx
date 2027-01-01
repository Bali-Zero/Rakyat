import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";

vi.mock("@/components/services/ServicePricing", () => ({
  default: () => null,
}));
vi.mock("@/components/seo", () => ({
  BreadcrumbJsonLd: () => null,
  FAQJsonLd: () => null,
}));

import { metadata as servicesHubMetadata } from "../page";
import ServiceDetailPage, { generateMetadata } from "./page";

describe("/services and /services/[slug] Twitter & table accessibility guard", () => {
  it("/services hub emits summary_large_image Twitter card with @balizero and inherits OG image metadata", () => {
    const tw = servicesHubMetadata.twitter as Record<string, unknown> | undefined;
    expect(tw?.card).toBe("summary_large_image");
    expect(tw?.site).toBe("@balizero");
    expect(tw?.creator).toBe("@balizero");
    expect(tw?.images).toBeUndefined();
  });

  it.each(["visa", "company", "tax", "property"])(
    "/services/%s omits bare twitter.images to preserve OG image alt/dimensions and renders accessible scope=col/row table headers",
    async (slug) => {
      const meta = await generateMetadata({ params: Promise.resolve({ slug }) });
      const tw = meta.twitter as Record<string, unknown> | undefined;
      expect(tw?.card).toBe("summary_large_image");
      expect(tw?.site).toBe("@balizero");
      expect(tw?.images).toBeUndefined();

      const el = await ServiceDetailPage({ params: Promise.resolve({ slug }) });
      const html = renderToStaticMarkup(el);
      expect(html).toContain('<th scope="col"');
      expect(html).toContain('<th scope="row"');
    },
  );
});
