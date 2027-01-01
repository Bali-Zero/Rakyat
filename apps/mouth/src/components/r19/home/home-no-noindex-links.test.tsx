import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render } from "@testing-library/react";
import { metadata as complianceMetadata } from "@/app/(blog)/services/compliance/page";
import { Hero } from "./Entry";
import { Services } from "./Services";
import { services } from "./serviceEntries";

vi.mock("@/components/lead/WhatsAppLeadButton", () => ({
  FALLBACK_WA_URL: "https://wa.me/628213454721",
  WhatsAppLeadButton: ({
    children,
    fallbackHref,
  }: {
    children: React.ReactNode;
    fallbackHref: string;
  }) => <a href={fallbackHref}>{children}</a>,
}));

afterEach(cleanup);

describe("R19 homepage does not link to unlisted noindex /services/compliance", () => {
  it("confirms /services/compliance stays noindex and is absent from Hero doors, Services cards, and serviceEntries", () => {
    expect(complianceMetadata.robots).toEqual({ index: false, follow: false });

    expect(services.map((entry) => entry.route)).toEqual([
      "/services/visa",
      "/services/company",
      "/services/tax",
      "/services/property",
    ]);

    const { container: heroContainer } = render(<Hero />);
    const heroHrefs = [
      ...heroContainer.querySelectorAll(".entry-categories a"),
    ].map((a) => a.getAttribute("href"));
    expect(heroHrefs).toEqual([
      "/services/visa",
      "/services/company",
      "/services/tax",
      "/services/property",
    ]);
    expect(
      heroContainer.querySelectorAll('a[href="/services/compliance"]'),
    ).toHaveLength(0);

    const { container: servicesContainer } = render(<Services />);
    const serviceHrefs = [
      ...servicesContainer.querySelectorAll("a.service-main-link"),
    ].map((a) => a.getAttribute("href"));
    expect(serviceHrefs).toEqual([
      "/services/visa",
      "/services/company",
      "/services/tax",
      "/services/property",
    ]);
    expect(
      servicesContainer.querySelectorAll('a[href="/services/compliance"]'),
    ).toHaveLength(0);
  });
});
