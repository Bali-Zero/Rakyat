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

  it("lets a person ask about their data from the page itself", () => {
    const { container, getByRole } = render(<Privacy />);
    const form = container.querySelector("#request form");
    expect(form).not.toBeNull();
    expect(form).toContainElement(
      getByRole("button", { name: "Send the request" }),
    );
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

  it("keeps tax records for the 10 years of UU 28/2007 Art. 28(11), also after an erasure request", () => {
    const text = (render(<Privacy />).container.textContent ?? "").replace(
      /\s+/g,
      " ",
    );
    expect(text).toContain("Tax records: 10 years");
    expect(text).not.toContain("7 years");
    expect(text).toContain(
      "Erasure: Request deletion of your data (within 72 hours). Data we must keep by law (for example tax records, kept for 10 years) is deleted when that legal retention period ends.",
    );
    expect(text).toContain("within 72 hours (3 x 24 hours) of discovery");
  });

  it("places each storage provider in the country its list entry names", () => {
    const text = (render(<Privacy />).container.textContent ?? "").replace(
      /\s+/g,
      " ",
    );
    expect(text).toContain(
      "Your data is stored on servers in Singapore (Fly.io) and the United States (Qdrant Cloud), and processed by:",
    );
    expect(text).toContain("Qdrant Cloud (US)");
    expect(text).toContain("in compliance with Art. 56 of UU PDP");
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
