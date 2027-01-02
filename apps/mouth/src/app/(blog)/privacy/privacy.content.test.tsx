import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import Cookies from "../cookies/page";
import Terms from "../terms/page";
import Privacy from "./page";

const pageText = () =>
  (render(<Privacy />).container.textContent ?? "").replace(/\s+/g, " ");

describe("/privacy disclosures", () => {
  it("carries the registration, analytics, cookies and complaint clauses", () => {
    const text = pageText();
    expect(text).not.toContain("[Pending]");
    for (const clause of [
      "029817.01/DJAI.PSE/09/2026",
      "Google Analytics",
      "Cookie Policy",
      "Lodge a complaint",
      "Data Protection Officer",
    ]) {
      expect(text).toContain(clause);
    }
  });

  it("names the legal person that is the data controller", () => {
    expect(pageText()).toContain(
      "The Personal Data Controller is PT Bayu Bali Nol, trading as Bali Zero, Bali, Indonesia.",
    );
  });

  it("says of the portal's statistics what lib/analytics-consent.ts does: no grant, ever", () => {
    expect(pageText()).toContain("on our client portal they stay off");
    expect(
      render(<Cookies />).container.textContent?.replace(/\s+/g, " "),
    ).toContain(
      "On our client portal (my.balizero.com), Google Analytics cookies stay off.",
    );
  });

  it("says how a child's personal data is handled", () => {
    expect(pageText()).toContain(
      "Our services are intended for adults. Where we process personal data of a child (under 18) — for example for a dependent or family visa — we do so only with the consent of the child's parent or legal guardian.",
    );
  });

  it("keeps tax records for the 10 years of UU 28/2007 Art. 28(11), also after an erasure request", () => {
    const text = pageText();
    expect(text).toContain("Tax records10 years");
    expect(text).not.toContain("7 years");
    expect(text).toContain(
      "Data we must keep by law (for example tax records, kept for 10 years) is deleted when that period ends",
    );
    expect(text).toContain("within 72 hours (3 x 24 hours) of discovery");
  });

  it("names every company that receives data, and where", () => {
    render(<Privacy />);
    for (const [company, where] of [
      ["Fly.io", "Singapore"],
      ["Qdrant Cloud", "United States"],
      ["Anthropic (Claude), OpenAI (ChatGPT)", "United States"],
      ["Google", "Worldwide"],
      ["Vercel", "Worldwide"],
      ["Meta", "Worldwide"],
      ["Xendit", "Indonesia"],
    ]) {
      const row = screen.getByRole("rowheader", {
        name: company,
      }).parentElement;
      expect(row?.lastElementChild).toHaveTextContent(where);
    }
    expect(pageText()).toContain("Art. 56 of UU PDP");
  });

  it.each([
    [
      "the newsletter",
      /for a reminder or for our newsletter/,
      /Newsletter subscriptions, also after/,
    ],
    [
      "who applies for a job",
      /your answers to our tests/,
      /Job applications, test answers/,
    ],
    [
      "our partners",
      /the clients you send us and what we pay you/,
      /the data of our partners/,
    ],
    [
      "the client portal",
      /when you read our messages/,
      /Accounts of our client portal/,
    ],
  ])(
    "says what we collect about %s, and that it has no end date yet",
    (_, what, kept) => {
      expect(pageText()).toMatch(what);
      expect(pageText()).toMatch(kept);
    },
  );

  it("does not promise what the systems do not do", () => {
    // Each of these was on the page until January 2027 and had nothing behind it. Google Analytics
    // keeps data tied to a visitor for 14 months at most on a standard property.
    const text = pageText();
    for (const claim of [
      "column-level",
      "Immutable audit logging",
      "Regular security assessments",
      "standard contractual clauses",
      "26 months",
      "5-minute",
    ]) {
      expect(text).not.toContain(claim);
    }
  });

  it("lets a person ask about their data from the page itself", () => {
    const { container } = render(<Privacy />);
    expect(container.querySelector('a[href="#request"]')).not.toBeNull();
    expect(container.querySelector("#request form")).toContainElement(
      screen.getByRole("button", { name: "Send the request" }),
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
