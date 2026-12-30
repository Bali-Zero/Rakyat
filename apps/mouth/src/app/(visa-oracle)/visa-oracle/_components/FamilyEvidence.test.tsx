import { cleanup, render, screen } from "@testing-library/react";
import { describe, expect, it, afterEach } from "vitest";
import { makeVisaOracleResponse } from "../_lib/visa-oracle-test-fixture";
import { pendingEligibilityPolicy } from "../_lib/outcome-fallbacks";
import { translate } from "../_lib/i18n";
import { STAY_PERMIT_CODES } from "../_lib/tree";
import { OutcomeSheet } from "./OutcomeSheet";

afterEach(cleanup);

function assessment(code: string, sequence = 39) {
  const r = makeVisaOracleResponse("SUPPORTED_CANDIDATES");
  if (!r.decision.rule_pack) throw Error("pack fixture");
  r.decision.rule_pack.sequence = sequence;
  r.decision.candidates[0].product_code = code;
  return r;
}

const family = {
  family_sponsor_status_code: "E31A",
  family_sponsor_permit_basis: "FAMILY_REUNIFICATION",
};

describe.each(["E31B", "E31J"])("family sponsor evidence for %s", (code) => {
  it.each([34, 39, 40])(
    "holds the response without substituting a decision on sequence %i",
    (sequence) => {
      const r = assessment(code, sequence);
      const original = JSON.stringify(r);
      for (const permit of STAY_PERMIT_CODES.filter((id) =>
        id.startsWith("E31"),
      )) {
        for (const basis of ["FAMILY_REUNIFICATION", "unsure", "EXPERT"]) {
          const hold = pendingEligibilityPolicy(r, [], {
            family_sponsor_status_code: permit,
            family_sponsor_permit_basis: basis,
          });
          expect(hold).toMatchObject({
            state: "TEMPORARILY_UNAVAILABLE",
            provenance: "CLIENT_GUARD",
            candidates: [],
            assessment: null,
            pathsRemaining: 0,
            sources: [],
            outage: { code: "ELIGIBILITY_POLICY_UPDATE" },
          });
        }
      }
      expect(
        pendingEligibilityPolicy(r, [], {
          family_sponsor_permit_basis: "FAMILY_REUNIFICATION",
        }),
      ).not.toBeNull();
      expect(JSON.stringify(r)).toBe(original);
    },
  );
  it("keeps other sponsor questions and an independent path outside this hold", () => {
    const r = assessment(code);
    for (const permit of ["E23", "E28B", "E33", "unsure", "E31unknown"]) {
      expect(
        pendingEligibilityPolicy(r, [], {
          family_sponsor_status_code: permit,
          family_sponsor_permit_basis: "EXPERT",
        }),
      ).toBeNull();
    }
    expect(pendingEligibilityPolicy(assessment("C1"), [], family)).toBeNull();
    expect(
      pendingEligibilityPolicy(
        makeVisaOracleResponse("HUMAN_REVIEW_REQUIRED"),
        [],
        family,
      ),
    ).toBeNull();
    r.mode = "CURATED";
    expect(pendingEligibilityPolicy(r, [], family)).toBeNull();
  });
  it.each(["E31E", "E31H", "E33G"])(
    "keeps the sponsor check ahead of the generic update for %s",
    (other) => {
      const r = assessment(other);
      r.decision.candidates.push(assessment(code).decision.candidates[0]);
      const hold = pendingEligibilityPolicy(r, [], family);
      expect(hold?.outage.message).toEqual(
        pendingEligibilityPolicy(assessment(code), [], family)?.outage.message,
      );
      expect(hold?.outage.retryable).toBe(false);
      expect(hold?.candidates).toEqual([]);
    },
  );
  it.each(["en", "id"] as const)(
    "holds the entire mixed decision and offers a check in %s",
    (language) => {
      const r = assessment("C1");
      r.decision.candidates.push(assessment(code).decision.candidates[0]);
      const hold = pendingEligibilityPolicy(r, [], family);
      if (!hold) throw Error("Expected policy hold");
      render(
        <OutcomeSheet language={language} outcome={hold} facts={family} />,
      );
      expect(screen.getByText(hold.outage.message[language])).toBeVisible();
      expect(hold.outage.message[language]).toMatch(
        language === "en"
          ? /sponsor.s (?:stay )?permit/i
          : /izin tinggal penjamin/i,
      );
      expect(hold.outage.retryable).toBe(false);
      expect(hold.nextSteps.map((s) => s.id)).not.toContain("try-again-soon");
      expect(document.body).toHaveTextContent("E31A");
      expect(document.body).not.toHaveTextContent(
        /E31[BJ]|\bC1\b|\bIDR\b|try again in a few minutes|coba lagi dalam beberapa menit|a person will review|akan ditinjau|no evaluation was submitted|tidak ada evaluasi yang dikirim/i,
      );
      expect(
        translate(language, "verdict.provenance_description.CLIENT_GUARD"),
      ).not.toMatch(/no decision was made|belum ada keputusan/i);
      expect(translate("id", "outcome.provenance.CLIENT_GUARD.body")).toMatch(
        /belum dapat menampilkan/i,
      );
      expect(r.decision.candidates.map((item) => item.product_code)).toEqual([
        "C1",
        code,
      ]);
    },
  );
});
