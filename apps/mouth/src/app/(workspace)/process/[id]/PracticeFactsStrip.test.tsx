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

describe("PracticeFactsStrip with Allowed and Not allowed", () => {
  const withTexts = () =>
    facts({
      allowed: {
        main: "Tourism, participating in events, on-site business talks",
        detail: "Medical activities, cruises, personal development.",
      },
      not_allowed: {
        main: "Selling goods or services; appearing as a speaker",
        detail: null,
      },
    });
  const cssText = () =>
    readFileSync(
      "src/app/(workspace)/process/[id]/PracticeFactsStrip.module.css",
      "utf8",
    );

  it("draws four cells in order with their texts and the new source line", () => {
    render(<PracticeFactsStrip facts={withTexts()} />);
    const card = screen.getByTestId("practice-facts-strip");
    const cells = [...card.querySelectorAll("[data-fact]")];
    expect(cells.map((cell) => cell.getAttribute("data-fact"))).toEqual([
      "stay",
      "allowed",
      "not_allowed",
      "usual_time",
    ]);
    expect(cells[1]).toHaveTextContent("Allowed");
    expect(cells[1].querySelector("b")).toHaveTextContent(
      "Tourism, participating in events, on-site business talks",
    );
    expect(cells[1].querySelector("p")).toHaveTextContent(
      "Medical activities, cruises, personal development.",
    );
    expect(cells[2]).toHaveTextContent("Not allowed");
    expect(cells[2].querySelector("b")).toHaveTextContent(
      "Selling goods or services; appearing as a speaker",
    );
    expect(cells[2].querySelector("p")).toBeNull();
    expect(card).toHaveTextContent(
      "Source: visa card C1, verified. Allowed and Not allowed are Bali Zero's English summary of the official texts on the card, not their wording.",
    );
    expect(card).not.toHaveTextContent("only place these facts are written");
  });

  it("draws Stay, Allowed and Not allowed on an extension", () => {
    render(
      <PracticeFactsStrip facts={{ ...withTexts(), stage: "extension" }} />,
    );
    expect(
      [
        ...screen
          .getByTestId("practice-facts-strip")
          .querySelectorAll("[data-fact]"),
      ].map((cell) => cell.getAttribute("data-fact")),
    ).toEqual(["stay", "allowed", "not_allowed"]);
  });

  it("flows in two columns from 640px to 959px, only for strips of three or more cells", () => {
    const css = cssText();
    const block = css.match(
      /@media\s*\(min-width:\s*640px\)\s*and\s*\(max-width:\s*959px\)\s*\{([\s\S]*?)\n\}/,
    );
    expect(block).not.toBeNull();
    const inside = block ? block[1] : "";
    expect(inside).toMatch(/\.strip:has\(>\s*div:nth-child\(3\)\)/);
    expect(inside).toMatch(/grid-template-columns:\s*repeat\(2,\s*1fr\)/);
    // No unscoped two-column rule on .strip: a card of one or two cells is as today.
    const unscoped = inside
      .split("}")
      .filter((rule) => /grid-template-columns/.test(rule))
      .filter((rule) => !/:has\(/.test(rule.split("{")[0]));
    expect(unscoped).toHaveLength(0);
  });

  it("declares no font size under 11px in the module", () => {
    const sizes = [...cssText().matchAll(/font-size:\s*(\d+)px/g)].map((m) =>
      Number(m[1]),
    );
    expect(Math.min(...sizes)).toBeGreaterThanOrEqual(11);
  });
});
