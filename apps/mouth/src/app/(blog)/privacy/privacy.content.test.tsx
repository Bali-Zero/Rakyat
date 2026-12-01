import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import Terms from "../terms/page";
import Privacy from "./page";

describe("/privacy disclosures", () => {
  it("carries the TD-PSE number, analytics, Vercel, cookies and complaint clauses", () => {
    const text = render(<Privacy />).container.textContent ?? "";
    expect(text).not.toContain("[Pending]");
    expect(text).toContain("029817.01/DJAI.PSE/09/2026");
    for (const clause of [
      "Google Analytics",
      "Vercel",
      "26 months",
      "Cookie Policy",
      "Lodge a complaint",
    ]) {
      expect(text).toContain(clause);
    }
  });

  it("names the legal person that is the data controller", () => {
    const text = render(<Privacy />).container.textContent ?? "";
    expect(text).toContain(
      "The Personal Data Controller is PT Bayu Bali Nol, trading as Bali Zero, Bali, Indonesia.",
    );
  });

  it("says how a child's personal data is handled", () => {
    const text = render(<Privacy />).container.textContent ?? "";
    expect(text).toContain(
      "Our services are intended for adults. Where we process personal data of a child (under 18) — for example for a dependent or family visa — we do so only with the consent of the child's parent or legal guardian.",
    );
  });
});

describe("/terms", () => {
  it("names the same legal person as the privacy policy", () => {
    const text = render(<Terms />).container.textContent ?? "";
    expect(text).toContain(
      "PT Bayu Bali Nol, trading as Bali Zero, Bali, Indonesia",
    );
  });
});
