import { expect, it } from "vitest";
import { buildEngineOutcome } from "./engine-adapter";
import { getStudyPresentation } from "./study-presentation";
import { makeVisaOracleResponse } from "./visa-oracle-test-fixture";

// Test the shared data alone. The React tests separately cover the UI.
it.each(["E30", "E30A", "E30B"])(
  "keeps %s in the original decision but out of a specialised programme quote",
  (code) => {
    const response = makeVisaOracleResponse("SUPPORTED_CANDIDATES");
    response.decision.candidates[0].product_code = code;
    response.display.candidates[0].product_code = code;
    const facts = {
      category: "study",
      study_kek_campus: "yes",
      study_formal_exchange: "unknown",
    };
    const outcome = buildEngineOutcome(response, { facts });
    const copy = JSON.stringify(outcome);
    const check = getStudyPresentation(outcome, facts);
    expect(check.primary).toBe(true);
    expect(check.candidates).toEqual([]);
    expect(check.items.map((item) => item.needsClarification)).toEqual([
      false,
      true,
    ]);
    const ordinary = getStudyPresentation(outcome, { category: "study" });
    expect(ordinary.primary).toBe(false);
    expect(ordinary.candidates.map((candidate) => candidate.code)).toEqual([
      code,
    ]);
    expect(JSON.stringify(outcome)).toBe(copy);
  },
);
