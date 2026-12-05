import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { buildEngineOutcome } from "../_lib/engine-adapter";
import { CATEGORY_KEYS, type OracleFacts } from "../_lib/tree";
import { makeVisaOracleResponse } from "../_lib/visa-oracle-test-fixture";
import { ConfirmationCard } from "./ConfirmationCard";
import { D12VisitOption } from "./D12VisitOption";
import { OutcomeSheet } from "./OutcomeSheet";

const source = "https://www.imigrasi.go.id/wna/daftar-visa-indonesia/D12";
const facts = { category: "business", stay_days: "101" };

describe("D12 pre-investment visit option", () => {
  it.each(CATEGORY_KEYS)(
    "applies the purpose rule for %s at 101 days",
    (category) => {
      render(<D12VisitOption facts={{ ...facts, category }} language="en" />);
      const link = screen.queryByRole("link", { name: /D12/ });
      if (category === "tourism") expect(link).toBeNull();
      else expect(link?.getAttribute("href")).toBe(source);
    },
  );

  it.each<OracleFacts>([
    { ...facts, stay_days: "100" },
    { ...facts, stay_days: "100.5" },
    { ...facts, stay_days: "36501" },
    { ...facts, stay_days: "unsure" },
    { category: "business" },
    { stay_days: "120" },
    { ...facts, category: "unsure" },
  ])("skips short, unknown or invalid answers (%o)", (answers) => {
    render(<D12VisitOption facts={answers} language="en" />);
    expect(screen.queryByRole("complementary")).toBeNull();
  });

  it("keeps the educational alternative above 360 days but says D12 cannot cover that stay", () => {
    render(
      <D12VisitOption
        facts={{ category: "study", stay_days: "361" }}
        language="en"
      />,
    );
    expect(screen.getByRole("link", { name: /D12/ }).getAttribute("href")).toBe(
      source,
    );
    expect(
      screen.getByText(/cannot cover your full requested duration/i),
    ).toBeVisible();
  });

  it("explains the continuous-stay limit for long business visits too", () => {
    render(
      <D12VisitOption
        facts={{ category: "business", stay_days: "361" }}
        language="en"
      />,
    );
    expect(
      screen.getByText(/cannot cover your full requested duration/i),
    ).toBeVisible();
  });

  it.each([180, 181, 360])(
    "offers D12 for an eligible non-tourism visit of %i days",
    (stay_days) => {
      render(
        <D12VisitOption
          facts={{ ...facts, stay_days: String(stay_days) }}
          language="en"
        />,
      );
      expect(
        screen.getByRole("link", { name: /D12/ }).getAttribute("href"),
      ).toBe(source);
    },
  );

  it("links the Indonesian confirmation to the official requirements", () => {
    render(
      <ConfirmationCard
        facts={facts}
        language="id"
        assumptions={[]}
        interviewBranchesRemaining={1}
        onBack={vi.fn()}
        onEdit={vi.fn()}
        onConfirm={vi.fn()}
      />,
    );
    expect(
      screen
        .getByRole("link", { name: /Lihat persyaratan D12/ })
        .getAttribute("href"),
    ).toBe(source);
  });

  it("keeps the alternative outside assessed candidates and omits it when D12 is already assessed", () => {
    const response = makeVisaOracleResponse("SUPPORTED_CANDIDATES");
    const selectCategory = vi.fn();
    const { rerender } = render(
      <OutcomeSheet
        language="en"
        facts={facts}
        outcome={buildEngineOutcome(response)}
        onSelectCategory={selectCategory}
      />,
    );
    const option = screen.getByRole("link", {
      name: /Check the D12 requirements/,
    });
    expect(option.closest(".oracle-candidate-list")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Reassess my trip/ }));
    expect(selectCategory).toHaveBeenCalledWith("business");
    response.decision.candidates[0].product_code = "D12";
    response.display.candidates[0].product_code = "D12";
    rerender(
      <OutcomeSheet
        language="en"
        facts={facts}
        outcome={buildEngineOutcome(response)}
      />,
    );
    expect(
      screen.queryByRole("link", { name: /Check the D12 requirements/ }),
    ).toBeNull();
  });

  it.each([
    "HUMAN_REVIEW_REQUIRED",
    "NEEDS_INPUT",
    "NO_SUPPORTED_PATH",
  ] as const)("preserves the %s verdict", (state) => {
    render(
      <OutcomeSheet
        language="en"
        facts={facts}
        outcome={buildEngineOutcome(makeVisaOracleResponse(state))}
      />,
    );
    expect(
      screen.queryByRole("link", { name: /Check the D12 requirements/ }),
    ).toBeNull();
  });
});
