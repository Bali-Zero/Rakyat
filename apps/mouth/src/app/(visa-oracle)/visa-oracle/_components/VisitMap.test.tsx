import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import { buildEngineOutcome } from "../_lib/engine-adapter";
import {
  makeVisaOracleResponse,
  TEST_NOW,
} from "../_lib/visa-oracle-test-fixture";
import { VisitMap } from "./VisitMap";
const at = Date.parse(TEST_NOW);
const facts = {
  stay_days: "21",
  category: "tourism",
  entry_pattern: "SINGLE",
  trip_scope: "single",
};
function outcome(days = 21) {
  const r = makeVisaOracleResponse();
  const c = r.display.candidates[0];
  Object.assign(c, {
    product_code: "B1",
    name: { en: "Visitor (B1)", id: "Pengunjung (B1)" },
    stay_policy: {
      stay: { kind: "FIXED_DAYS", minimum_days: 30, maximum_days: 30 },
      extension: {
        status: "VERIFIED",
        allowed: true,
        maximum_extensions: 1,
        days_per_extension: 30,
      },
    },
  });
  r.decision.candidates[0].product_code = "B1";
  return buildEngineOutcome(r, {
    facts: { ...facts, stay_days: String(days) },
  });
}
const props = {
  facts,
  outcome: outcome(),
  language: "en" as const,
  edit: vi.fn(),
  now: at,
};
describe("editable visit map", () => {
  for (const language of ["en", "id"] as const) {
    it.each([
      "NEEDS_INPUT",
      "HUMAN_REVIEW_REQUIRED",
      "TEMPORARILY_UNAVAILABLE",
    ] as const)(
      `hides a stale rule update when the new result is %s in ${language}`,
      (state) => {
        const current = buildEngineOutcome(makeVisaOracleResponse(state), {
          facts,
        });
        expect(current.state).toBe(state);
        const el = render(
          <VisitMap
            {...props}
            language={language}
            packChanged={true}
            outcome={current}
          />,
        );
        expect(el.container).toBeEmptyDOMElement();
        el.rerender(
          <VisitMap
            {...props}
            language={language}
            packChanged={true}
            previous={{ outcome: current, facts }}
          />,
        );
        expect(screen.queryByRole("status")).toBeNull();
      },
    );
  }

  it.each(["en", "id"] as const)(
    "retires a no-path pack notice at its own boundary (%s)",
    (language) => {
      const denied = buildEngineOutcome(
        makeVisaOracleResponse("NO_SUPPORTED_PATH"),
        { facts },
      );
      if (denied.state !== "NO_SUPPORTED_PATH" || !denied.assessment)
        throw Error("fixture");
      denied.assessment.displayUntilMs = at + 1;
      const input = { ...props, language, packChanged: true, outcome: denied };
      const el = render(<VisitMap {...input} />);
      expect(screen.getByRole("status")).toBeVisible();
      el.rerender(<VisitMap {...input} now={at + 1} />);
      expect(el.container).toBeEmptyDOMElement();
      el.rerender(
        <VisitMap
          {...input}
          outcome={props.outcome}
          previous={{ outcome: denied, facts }}
          now={at + 1}
        />,
      );
      expect(screen.queryByRole("status")).toBeNull();
    },
  );

  it.each([
    ["en", false],
    ["en", true],
    ["id", false],
    ["id", true],
  ] as const)(
    "withdraws every previous reference at the boundary (%s, renewal %s)",
    (language, renewal) => {
      const earlier = outcome();
      if (!earlier.assessment?.ruleset) throw Error("fixture");
      earlier.assessment.displayUntilMs = at + 1;
      if (renewal) earlier.assessment.ruleset.version = "vPrevious";
      render(
        <VisitMap
          {...props}
          now={at + 1}
          language={language}
          previous={{ ...props, outcome: earlier }}
          outcome={outcome(45)}
          facts={{ ...facts, stay_days: "45" }}
        />,
      );
      expect(screen.queryByRole("table")).toBeNull();
      expect(screen.queryByRole("status")).toBeNull();
      expect(
        screen.getByText(
          language === "en"
            ? /B1 needs an extension/i
            : /B1 perlu diperpanjang/i,
        ),
      ).toBeVisible();
    },
  );
  it.each([
    { trip_scope: "unsure" },
    { trip_scope: "multiple" },
    { entry_pattern: "MULTIPLE" },
    { entry_pattern: "unsure" },
  ])("never prices an entire itinerary using one stay for %j", (other) => {
    render(<VisitMap {...props} facts={{ ...facts, ...other }} />);
    expect(screen.queryByRole("region")).toBeNull();
  });
  it("uses a singular day and starts each control name with its visible words", () => {
    render(
      <VisitMap
        {...props}
        outcome={outcome(1)}
        facts={{ ...facts, stay_days: "1" }}
      />,
    );
    expect(screen.getByRole("heading", { name: "1 day" })).toBeVisible();
    for (const button of screen.getAllByRole("button")) {
      const label = button.textContent?.trim() ?? "";
      expect(label).toBeTruthy();
      expect(
        (button.getAttribute("aria-label") ?? label).startsWith(label),
      ).toBe(true);
    }
  });
  it.each(["en", "id"] as const)(
    "names the blocker in %s even without an earlier trial",
    (language) => {
      render(
        <VisitMap
          {...props}
          language={language}
          outcome={outcome(45)}
          facts={{ ...facts, stay_days: "45" }}
        />,
      );
      expect(
        screen.getByText(
          language === "en"
            ? /B1 needs an extension/i
            : /B1 perlu diperpanjang/i,
        ),
      ).toBeVisible();
    },
  );
  it("ties the length to the question, consequence and official evidence", () => {
    render(<VisitMap {...props} />);
    const region = screen.getByRole("region", { name: "Your visit" });
    expect(
      within(region).getByText(/initial stay up to 30 days/i),
    ).toBeVisible();
    expect(within(region).getByRole("list")).toBeInTheDocument();
    expect(within(region).getByText("Option 1 · Visitor")).toBeVisible();
    expect(region).not.toHaveTextContent("Visitor (B1)");
    fireEvent.click(within(region).getByRole("button", { name: /Edit stay/i }));
    expect(props.edit).toHaveBeenCalledWith("stay_days");
    fireEvent.click(within(region).getByText(/Sources/));
    expect(within(region).getByRole("link")).toHaveAttribute(
      "href",
      "https://www.imigrasi.go.id/regulation",
    );
  });
  it.each(["en", "id"] as const)(
    "shows two labelled columns and only the changed approval when there is no quote in %s",
    (language) => {
      render(
        <VisitMap
          {...props}
          language={language}
          facts={{ ...facts, stay_days: "45" }}
          outcome={outcome(45)}
          previous={props}
        />,
      );
      const table = screen.getByRole("table");
      expect(
        within(table).getByRole("columnheader", {
          name: language === "en" ? /Before.*21/ : /Sebelum.*21/,
        }),
      ).toBeVisible();
      expect(
        within(table).getByRole("columnheader", {
          name: language === "en" ? /Now.*45/ : /Sekarang.*45/,
        }),
      ).toBeVisible();
      expect(
        within(table).getByText(
          language === "en" ? /requires approval/ : /memerlukan persetujuan/,
        ),
      ).toBeVisible();
      expect(within(table).queryByText(/Documents|Dokumen/)).toBeNull();
    },
  );
  it("does not compare after a rule update", () => {
    const changed = outcome(45);
    if (!changed.assessment?.ruleset) throw Error("fixture");
    changed.assessment.ruleset.version = "vNext";
    render(
      <VisitMap
        {...props}
        previous={props}
        outcome={changed}
        facts={{ ...facts, stay_days: "45" }}
      />,
    );
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.getByText(/different rule packs/i)).toBeVisible();
    expect(screen.queryByText(/rules changed/i)).toBeNull();
  });
  it("omits a map without a fresh, supported engine outcome", () => {
    const el = render(<VisitMap {...props} now={at + 1800000} />);
    expect(el.container).toBeEmptyDOMElement();
    el.rerender(
      <VisitMap
        {...props}
        outcome={buildEngineOutcome(makeVisaOracleResponse("NEEDS_INPUT"))}
      />,
    );
    expect(el.container).toBeEmptyDOMElement();
  });
});
