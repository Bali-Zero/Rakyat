import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { buildEngineOutcome } from "../_lib/engine-adapter";
import { mapOracleFactsToApplicantFacts } from "../_lib/fact-mapper";
import { translate } from "../_lib/i18n";
import { makeVisaOracleResponse } from "../_lib/visa-oracle-test-fixture";
import type { OracleFacts } from "../_lib/tree";
import { getStudyPresentation } from "./EducationDocumentReview";
import { OutcomeSheet } from "./OutcomeSheet";

const ordinary = {
  category: "study",
  study_level: "UNDERGRADUATE",
  study_admission_confirmed: "yes",
  study_sponsor_confirmed: "yes",
};
function supported(facts: OracleFacts, code = "E30B") {
  const response = makeVisaOracleResponse("SUPPORTED_CANDIDATES");
  response.decision.candidates[0].product_code = code;
  response.display.candidates[0].product_code = code;
  return buildEngineOutcome(response, { facts });
}

describe.each(["en", "id"] as const)(
  "programme document review in %s",
  (language) => {
    it.each([
      ["yes", "no", true, false],
      ["no", "yes", false, true],
      ["yes", "yes", true, true],
      ["no", "no", false, false],
      ["unknown", "yes", true, true],
      ["unknown", "no", true, false],
      ["yes", "unknown", true, true],
      ["no", "unknown", false, true],
      ["unknown", "unknown", true, true],
    ] as const)(
      "campus %s and exchange %s",
      async (campus, exchange, kek, swap) => {
        const facts = {
          ...ordinary,
          study_kek_campus: campus,
          study_formal_exchange: exchange,
        };
        const outcome = supported(facts);
        render(
          <OutcomeSheet language={language} outcome={outcome} facts={facts} />,
        );
        expect(Boolean(screen.queryByRole("heading", { name: /E30E/ }))).toBe(
          kek,
        );
        expect(Boolean(screen.queryByRole("heading", { name: /E30F/ }))).toBe(
          swap,
        );
        expect(Boolean(screen.queryByRole("heading", { level: 1 }))).toBe(
          kek || swap,
        );
        expect(
          Boolean(
            screen.queryByRole("heading", {
              name: translate(language, "outcome.supported_paths"),
            }),
          ),
        ).toBe(!kek && !swap);
        if (kek) {
          const panel = within(screen.getByRole("region", { name: /E30E/ }));
          expect(
            panel
              .getByRole("link", {
                name: translate(language, "education.kek_rule"),
              })
              .getAttribute("href"),
          ).toContain("bn959-2021.pdf#page=15");
          expect(
            Boolean(
              panel.queryByText(translate(language, "education.e30e.unknown")),
            ),
          ).toBe(campus === "unknown");
        }
        if (swap) {
          const panel = within(screen.getByRole("region", { name: /E30F/ }));
          expect(
            panel
              .getByRole("link", {
                name: translate(language, "education.classification"),
              })
              .getAttribute("href"),
          ).toContain("#page=60");
          expect(
            Boolean(
              panel.queryByText(translate(language, "education.e30f.unknown")),
            ),
          ).toBe(exchange === "unknown");
        }
        const copy = vi.mocked(navigator.clipboard.writeText);
        copy.mockClear();
        fireEvent.click(
          screen.getByRole("button", {
            name: translate(language, "outcome.copy_cta"),
          }),
        );
        await waitFor(() => expect(copy).toHaveBeenCalledTimes(1));
        const summary = copy.mock.calls[0][0];
        expect(summary.includes("E30E")).toBe(kek);
        expect(summary.includes("E30F")).toBe(swap);
        expect(summary.includes("E30B")).toBe(!kek && !swap);
        const options = {
          assessmentId: "synthetic-study",
          collectedAt: new Date("2026-12-04T00:00:00Z"),
        };
        expect(mapOracleFactsToApplicantFacts(facts, options)).toEqual(
          mapOracleFactsToApplicantFacts(ordinary, options),
        );
      },
    );

    it.each([
      "HUMAN_REVIEW_REQUIRED",
      "NO_SUPPORTED_PATH",
      "NEEDS_INPUT",
      "TEMPORARILY_UNAVAILABLE",
    ] as const)("preserves the engine's %s screen", (state) => {
      const facts = { ...ordinary, study_formal_exchange: "yes" };
      const outcome = buildEngineOutcome(makeVisaOracleResponse(state), {
        facts,
      });
      expect(getStudyPresentation(outcome, facts).primary).toBe(false);
      render(
        <OutcomeSheet language={language} outcome={outcome} facts={facts} />,
      );
      expect(screen.getByRole("heading", { name: /E30F/ })).toBeTruthy();
      expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
      expect(
        screen.getByRole("heading", {
          name: translate(language, "outcome.next_steps_title"),
        }),
      ).toBeTruthy();
    });
  },
);

it.each(["E30", "E30A", "E30B"])(
  "does not quote %s for a specialised programme",
  (code) => {
    const facts = { ...ordinary, study_kek_campus: "yes" };
    expect(getStudyPresentation(supported(facts, code), facts).primary).toBe(
      true,
    );
  },
);

it("keeps an independently supported candidate visible in a mixed result", () => {
  const facts = { ...ordinary, study_kek_campus: "yes" };
  const outcome = supported(facts);
  if (outcome.state !== "SUPPORTED_CANDIDATES")
    throw Error("Fixture must be a supported result");
  const other = { ...outcome.candidates[0], id: "independent", code: "B1" };
  const mixed = {
    ...outcome,
    candidates: [outcome.candidates[0], other] as const,
  };
  render(<OutcomeSheet language="en" outcome={mixed} facts={facts} />);
  expect(screen.getByText("B1", { exact: true })).toBeTruthy();
  expect(screen.queryByText("E30B", { exact: true })).toBeNull();
  expect(screen.getByRole("heading", { name: /E30E/ })).toBeTruthy();
});

it("ignores stale answers after a category change", () => {
  const facts = {
    category: "tourism",
    study_kek_campus: "yes",
    study_formal_exchange: "yes",
  };
  const outcome = supported(facts, "B1");
  render(<OutcomeSheet language="en" outcome={outcome} facts={facts} />);
  expect(screen.queryByRole("region", { name: /E30E|E30F/ })).toBeNull();
});
