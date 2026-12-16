import { describe, expect, it } from "vitest";
import { nextStep } from "./Measurement";
import type { Measure } from "./impact-types";

function passports(observed: number): Measure {
  return {
    key: "passports",
    unit: "",
    steps: [
      [1, 250000],
      [2, 500000],
    ],
    target: [0, 7000, 9000],
    observed,
  } as unknown as Measure;
}

describe("the next step of a measure with two goals", () => {
  it("points at the first goal, then at the second, then stops", () => {
    expect(nextStep(passports(0))).toBe("Reach 70%");
    expect(nextStep(passports(1))).toBe("Reach 90%");
    expect(nextStep(passports(2))).toBe("Highest step reached");
  });
});
