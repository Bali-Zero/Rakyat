import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { CalculatorRSC } from "./CalculatorRSC";

// The server calculator prints its default inputs and results in the owner's
// notation (2026-12-07): rupiah as "Rp 25.000.000", never "25,000,000 IDR".

function text(html: string): string {
  return html
    .replace(/<[^>]*>/g, " ")
    .replace(/\u00a0/g, " ")
    .replace(/\s+/g, " ");
}

describe("CalculatorRSC amounts", () => {
  it("writes a field with an IDR unit in full rupiah", () => {
    const flat = text(
      renderToStaticMarkup(
        <CalculatorRSC
          fields={[
            {
              id: "rent",
              label: "Monthly Rent",
              type: "number",
              defaultValue: 25000000,
              unit: "IDR",
            },
          ]}
        />,
      ),
    );
    expect(flat).toContain("Rp 25.000.000");
    expect(flat).not.toContain("25,000,000");
  });

  it("reads a legacy IDR suffix and a label that names IDR or Rp", () => {
    const flat = text(
      renderToStaticMarkup(
        <CalculatorRSC
          fields={[
            {
              id: "equipment",
              label: "Equipment",
              type: "number",
              defaultValue: 4000000000,
              suffix: "IDR",
            },
            {
              id: "villa",
              label: "Villa Price (IDR)",
              type: "number",
              defaultValue: 5000000000,
            },
            {
              id: "cash",
              label: "Paid-Up Cash Capital (Min Rp 2,5 miliar per company)",
              type: "number",
              defaultValue: 2500000000,
            },
          ]}
        />,
      ),
    );
    expect(flat).toContain("Rp 4.000.000.000");
    expect(flat).toContain("Rp 5.000.000.000");
    expect(flat).toContain("Rp 2.500.000.000");
    expect(flat).not.toMatch(/\d{1,3}(?:,\d{3}){2,}/);
  });

  it("keeps other numbers with their own unit", () => {
    const flat = text(
      renderToStaticMarkup(
        <CalculatorRSC
          fields={[
            {
              id: "occupancy",
              label: "Occupancy Rate (%)",
              type: "number",
              defaultValue: 80,
              unit: "%",
            },
            {
              id: "children",
              label: "Number of Children",
              type: "number",
              defaultValue: 2,
            },
            {
              id: "budget",
              label: "Budget",
              type: "number",
              defaultValue: 1500,
              unit: "USD",
            },
            {
              id: "stay",
              label: "Stay",
              type: "slider",
              defaultValue: 30,
              unit: "days",
            },
          ]}
        />,
      ),
    );
    expect(flat).toContain("80 %");
    expect(flat).toContain("1,500 USD");
    expect(flat).toContain("30 days");
    expect(flat).not.toContain("Rp");
  });

  it("prints an IDR result with formatIDR, rounded to the rupiah", () => {
    const flat = text(
      renderToStaticMarkup(
        <CalculatorRSC
          fields={[]}
          calculateResult={() => ({
            total: 1234567.6,
            currency: "IDR",
            breakdown: [{ label: "Tax", amount: 1234567.6 }],
          })}
        />,
      ),
    );
    expect(flat).toContain("Rp 1.234.568");
    expect(flat).not.toContain("1.234.567,6");
  });
  it("prints a figure the calculator wrote as text as it is, never RpNaN", () => {
    // property-tax-guide and rental-property-investment pass "0.10%" / "7.0%"
    // as the amount of an item in an IDR calculator.
    const flat = text(
      renderToStaticMarkup(
        <CalculatorRSC
          fields={[]}
          calculateResult={() => ({
            currency: "IDR",
            breakdown: [
              { label: "Gross yield", amount: "7.0%" as unknown as number },
              { label: "Rent", amount: 25000000 },
            ],
          })}
        />,
      ),
    );
    expect(flat).toContain("Gross yield 7.0%");
    expect(flat).not.toContain("NaN");
    expect(flat).not.toContain("Rp 7.0%");
    expect(flat).toContain("Rp 25.000.000");
  });
});
