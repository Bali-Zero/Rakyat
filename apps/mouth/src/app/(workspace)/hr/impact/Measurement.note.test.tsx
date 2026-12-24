import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Measurement } from "./Measurement";
import type { Measure } from "./impact-types";

const NOTE =
  "The earlier period now counts 1 of 102 (0.98%); the agreed baseline of 0.97% stays fixed.";

function item(state: string): Measure {
  return {
    key: "invitations",
    unit: "",
    steps: [[1, 250000]],
    target: [97, 5000],
    observed: 1,
    state,
    actions: [],
    reading: {
      origin: "Invitations",
      token: "t",
      detail: "Ready.",
      baseline_note: NOTE,
      status: "ready",
      observed_at: null,
      through: null,
      counted: 3,
      expected: 3,
      period: ["2026-12-01", "2027-01-01"],
      comparison: null,
    },
  } as unknown as Measure;
}

describe("the recount note of a fixed baseline", () => {
  it.each(["observed", "changed", "verified"])(
    "stays visible next to the state message when the state is %s",
    (state) => {
      render(<Measurement item={item(state)} signed={false} />);
      expect(screen.getByText(NOTE)).toBeTruthy();
    },
  );
});
