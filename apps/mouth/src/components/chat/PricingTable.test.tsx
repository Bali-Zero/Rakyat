import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import { PricingTable } from "./PricingTable";

describe("PricingTable", () => {
  it("shows the official name of a renamed row, not its key", () => {
    render(
      <PricingTable
        data={{
          other_process: {
            "Process IMTA & RPTKA Only (12 Months)": {
              name: "Process RPTKA Only (12 Months)",
              price: "3.500.000 IDR",
            },
          },
        }}
      />,
    );
    expect(screen.getByText("Process RPTKA Only (12 Months)")).toBeDefined();
    expect(screen.queryByText(/IMTA/)).toBeNull();
    expect(screen.getByText("3.500.000 IDR")).toBeDefined();
  });

  it("shows the key when an older payload has no name", () => {
    render(
      <PricingTable
        data={{ results: { kitas_permits: { "An older row": { price: "1 IDR" } } } }}
      />,
    );
    expect(screen.getByText("An older row")).toBeDefined();
  });
});
