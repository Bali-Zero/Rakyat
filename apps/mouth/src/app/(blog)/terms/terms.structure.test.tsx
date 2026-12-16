import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import Terms from "./page";

// DAI-250: guards the structure of the cancellation (3.1) and authority
// refusal (3.2) clauses, not their wording.
describe("/terms cancellation and refusal clauses", () => {
  it("renders without error", () => {
    expect(() => render(<Terms />)).not.toThrow();
  });

  it("has a heading that starts with 3.1", () => {
    render(<Terms />);
    const headings = screen.getAllByRole("heading");
    expect(
      headings.filter((h) => /^\s*3\.1\b/.test(h.textContent ?? "")),
    ).toHaveLength(1);
  });

  it("has a heading that starts with 3.2", () => {
    render(<Terms />);
    const headings = screen.getAllByRole("heading");
    expect(
      headings.filter((h) => /^\s*3\.2\b/.test(h.textContent ?? "")),
    ).toHaveLength(1);
  });

  it('never says "service fee"', () => {
    const text = render(<Terms />).container.textContent ?? "";
    expect(text.match(/service\s+fee/gi) ?? []).toHaveLength(0);
  });

  it('says "except government fees" exactly once (control)', () => {
    const text = render(<Terms />).container.textContent ?? "";
    expect(text.match(/except\s+government\s+fees/gi) ?? []).toHaveLength(1);
  });
});
