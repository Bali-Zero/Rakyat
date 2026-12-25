import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";
import {
  BROWSER_ZONES,
  asBrowserIn,
} from "@/app/(workspace)/clients/[id]/components/browserTimeZone.testutil";
import { FactBoxes } from "./FactBoxes";
import { KeyNumbersColumn } from "./KeyNumbersColumn";

// The first of January is the day that shows it: the day before is another year.
describe.each(BROWSER_ZONES)("the year of an amendment in %s", (tz) => {
  const deed = {
    capital: "10000000000",
    aktaPerubahanNo: "7",
    aktaPerubahanDate: "2027-01-01",
  };

  it("is right in the boxes", () => {
    const { container } = asBrowserIn(tz, () =>
      render(<FactBoxes {...deed} documentCount={0} />),
    );
    expect(container).toHaveTextContent("Post-Akta #7, 2027");
  });

  it("is right beside the capital", () => {
    const { container } = asBrowserIn(tz, () =>
      render(
        <KeyNumbersColumn {...deed} sharesCount={100} formatDate={(d) => d} />,
      ),
    );
    expect(container).toHaveTextContent("Increased via Akta #7 \u00B7 2027");
  });
});
