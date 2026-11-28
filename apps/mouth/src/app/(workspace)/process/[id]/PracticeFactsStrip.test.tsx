import { readFileSync } from "node:fs";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { PracticeFacts } from "@/lib/types/practice-summary";
import { PracticeFactsStrip } from "./PracticeFactsStrip";

function facts(overrides: Partial<PracticeFacts> = {}): PracticeFacts {
  return {
    code: "C1",
    stage: "new",
    stay: {
      initial_days: 60,
      options: [],
      extendable: true,
      max_total_days: 180,
      max_total_months: null,
    },
    entry: "single",
    sponsor: "conditional",
    usual_time: "6-8 business days",
    ...overrides,
  };
}

describe("PracticeFactsStrip", () => {
  it.each([
    ["new", "This visa, from the C1 card"],
    ["extension", "The visa being extended, from the C1 card"],
    ["conversion", "This visa, from the C1 card"],
  ] as const)("renders the %s eyebrow", (stage, eyebrow) => {
    render(<PracticeFactsStrip facts={facts({ stage })} />);
    expect(screen.getByTestId("practice-facts-strip")).toHaveTextContent(
      eyebrow,
    );
  });

  it("lays out the named cells and source line", () => {
    render(<PracticeFactsStrip facts={facts()} />);
    expect(screen.getByTestId("practice-facts-strip")).toHaveTextContent(
      "Source: visa card C1, verified. The card is the only place these facts are written.",
    );
    expect(
      screen
        .getByTestId("practice-facts-strip")
        .querySelectorAll("[data-fact]"),
    ).toHaveLength(2);
    expect(
      screen
        .getByTestId("practice-facts-strip")
        .querySelector('[data-fact="stay"]'),
    ).toBeInTheDocument();
    expect(
      screen
        .getByTestId("practice-facts-strip")
        .querySelector('[data-fact="usual_time"]'),
    ).toBeInTheDocument();
  });

  it("shows only Stay on an extension", () => {
    render(<PracticeFactsStrip facts={facts({ stage: "extension" })} />);
    expect(
      screen
        .getByTestId("practice-facts-strip")
        .querySelector('[data-fact="stay"]'),
    ).toBeInTheDocument();
    expect(
      screen
        .getByTestId("practice-facts-strip")
        .querySelector('[data-fact="usual_time"]'),
    ).not.toBeInTheDocument();
    expect(
      screen
        .getByTestId("practice-facts-strip")
        .querySelector('[data-fact="sponsor"]'),
    ).not.toBeInTheDocument();
  });

  it.each([null, undefined])("renders nothing for %s facts", (value) => {
    render(<PracticeFactsStrip facts={value} />);
    expect(
      screen.queryByTestId("practice-facts-strip"),
    ).not.toBeInTheDocument();
  });

  it("renders nothing when the facts make no cell", () => {
    render(
      <PracticeFactsStrip
        facts={facts({
          usual_time: null,
          sponsor: null,
          stay: { ...facts().stay, initial_days: null, options: [] },
        })}
      />,
    );
    expect(
      screen.queryByTestId("practice-facts-strip"),
    ).not.toBeInTheDocument();
  });

  it("keeps every declared font size at or above 11px", () => {
    const css = readFileSync(
      "src/app/(workspace)/process/[id]/PracticeFactsStrip.module.css",
      "utf8",
    );
    const sizes = [...css.matchAll(/font-size:\s*(\d+)px/g)].map((match) =>
      Number(match[1]),
    );
    expect(sizes).not.toHaveLength(0);
    expect(Math.min(...sizes)).toBeGreaterThanOrEqual(11);
  });
});
