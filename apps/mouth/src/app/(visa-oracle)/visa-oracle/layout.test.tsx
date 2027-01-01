/**
 * Pins the exported `metadata` object of `/visa-oracle/layout.tsx`.
 *
 * History: #4591 (2026-08-23) held `/visa-oracle` at `noindex, nofollow` while
 * the engine ran in SHADOW and DPIA §8 awaited ratification. On 2027-01-01
 * (Decision #5), with DPIA v2 §8 signed (2026-08-23), ENFORCE live in
 * production (2026-09-06), and signed RulePack seq-39 active, Zero explicitly
 * ratified public indexation of `/visa-oracle`. Child routes
 * `/visa-oracle/privacy` and `/visa-oracle/unlock` keep their own explicit
 * `noindex, nofollow` guards in their own layouts and tests.
 *
 * The served <head> is asserted separately in e2e/visa-oracle-v2.spec.ts.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import VisaOracleLayout, { metadata } from "./layout";

describe("visa-oracle layout metadata: ratified public route is indexable", () => {
  it("guilt: robots directive explicitly permits both index and follow with rich snippet previews", () => {
    expect(metadata.robots).toEqual({
      index: true,
      follow: true,
      googleBot: {
        index: true,
        follow: true,
        "max-video-preview": -1,
        "max-image-preview": "large",
        "max-snippet": -1,
      },
    });
  });

  it("innocence: title and description are untouched", () => {
    expect(metadata.title).toBe("Visa Oracle");
    expect(metadata.description).toBe(
      "Bilingual decision support for Indonesian visa pathways, backed by deterministic evaluation and dated sources.",
    );
  });

  it("innocence: children still render through the layout", () => {
    render(<VisaOracleLayout>oracle child</VisaOracleLayout>);
    expect(screen.getByText("oracle child")).toBeInTheDocument();
  });
});

describe("Visa Oracle installation", () => {
  it("uses its own manifest and launch title inside this route", () => {
    expect(metadata.manifest).toBe("/static/visa-oracle/manifest.webmanifest");
    expect(metadata.appleWebApp).toMatchObject({
      capable: true,
      title: "Visa Oracle",
    });
  });
});
