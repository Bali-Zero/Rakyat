import { render, screen } from "@testing-library/react";
import { DuxCommandDeckPanel } from "./DuxCommandDeckPanel";
import type {
  DuxCommandDeckOut,
  DuxScorecardOut,
} from "@/lib/api/assistants/assistants.api";

function deck(scorecard: Partial<DuxScorecardOut>): DuxCommandDeckOut {
  return {
    generated_at: "2026-12-09T00:34:40Z",
    latest_brief: null,
    cards: [],
    legge5_notice: "notice",
    scorecard: {
      total_cards: 1,
      rated_cards: 1,
      useful_cards: 1,
      noise_cards: 0,
      unrated_cards: 0,
      useful_ratio: 1,
      threshold: 0.7,
      observed_days: 1,
      min_days: 7,
      min_rated_cards: 10,
      threshold_met: false,
      ...scorecard,
    },
  };
}

function bar(d: DuxCommandDeckOut) {
  render(
    <DuxCommandDeckPanel
      deck={d}
      isLoading={false}
      error={null}
      filter="all"
      ratingCardIds={new Set()}
      onFilterChange={() => {}}
      onRateCard={() => {}}
    />,
  );
  return screen.getByLabelText("Usefulness progress bar")
    .firstElementChild as HTMLElement;
}

describe("DuxCommandDeckPanel gate bar follows the server", () => {
  it("is not green while the server says the gate is not met, even at 100%", () => {
    const el = bar(deck({ useful_ratio: 1, threshold_met: false }));
    expect(el.style.backgroundColor).toBe("var(--state-info)");
    expect(screen.getByText("Shadow Advisor (Calibrating)")).toBeTruthy();
  });

  it("is not green when the ratio only rounds up to the threshold", () => {
    const el = bar(deck({ useful_ratio: 0.696, threshold_met: false }));
    expect(screen.getByText("70%")).toBeTruthy();
    expect(el.style.backgroundColor).toBe("var(--state-info)");
  });

  it("is green when the server says the gate is met", () => {
    const el = bar(
      deck({ useful_ratio: 0.8, threshold_met: true, observed_days: 8 }),
    );
    expect(el.style.backgroundColor).toBe("var(--state-success)");
    expect(screen.getByText("Fase 2 Gate Met")).toBeTruthy();
  });

  it("keeps the width as the rounded ratio", () => {
    const el = bar(deck({ useful_ratio: 0.5, threshold_met: false }));
    expect(el.style.width).toBe("50%");
  });
});
