import { cleanup, render, screen, fireEvent } from "@testing-library/react";
import { describe, it, expect, afterEach, vi } from "vitest";
import { translate } from "../_lib/i18n";
import { pendingEligibilityPolicy } from "../_lib/outcome-fallbacks";
import { makeVisaOracleResponse } from "../_lib/visa-oracle-test-fixture";
import {
  buildEngineOutcome,
  SUPPORT_REASON_COPY,
} from "../_lib/engine-adapter";
import { OutcomeSheet } from "./OutcomeSheet";

afterEach(cleanup);
const base = {
  birth_date: "2015-03-16",
  stay_days: "121",
  family_sponsor_golden_visa_confirmed: "no",
  family_sponsor_status_code: "E23",
};
function candidate(code: string) {
  const r = makeVisaOracleResponse("SUPPORTED_CANDIDATES");
  if (!r.decision.rule_pack) throw Error("fixture");
  r.decision.rule_pack.sequence = 39;
  r.decision.evaluated_at = "2026-12-29T01:00:00Z";
  r.decision.candidates[0].product_code = code;
  r.display.candidates[0].product_code = code;
  return r;
}
function withPeriods() {
  const r = candidate("E31E"),
    d = r.display.candidates[0];
  Object.assign(d, {
    selected_duration_days: 365,
    duration_options: [365, 730].map((days, i) => ({
      days,
      selected: i === 0,
      pricing_key: { category: "period", item_key: String(days) },
      amount_idr: 1000 + days,
      status: "AVAILABLE",
      reason_code: "PRICE_AVAILABLE",
    })),
  });
  return r;
}
function quotedFamily(code: string) {
  const r = withPeriods();
  const c = r.decision.candidates[0],
    d = r.display.candidates[0];
  const id = "22222222-2222-4222-8222-222222222223";
  c.product_code = d.product_code = code;
  c.product_version_id = d.product_version_id = id;
  Object.assign(d, { name: { en: code, id: code } });
  const pricing = {
    status: "AVAILABLE" as const,
    reason_code: "PRICE_AVAILABLE",
    catalog_sha256: "b".repeat(64),
    row_sha256: "c".repeat(64),
  };
  d.pricing = {
    ...pricing,
    evaluated_at: r.decision.evaluated_at!,
    catalog_last_updated: "2026-12-29",
  };
  r.decision.quotes = [
    {
      ...pricing,
      quote_id: "55555555-5555-4555-8555-555555555555",
      product_version_id: id,
      product_code: code,
      currency: "IDR",
      amount: 1365,
      pricing_key: { category: "period", item_key: "365" },
      catalog_version: "2026.12",
      quoted_at: r.decision.evaluated_at!,
      valid_until: null,
    },
  ];
  return r;
}
function mixed(code: string, first: boolean) {
  const r = candidate("C1"),
    other = quotedFamily(code);
  r.decision.quotes = other.decision.quotes;
  r.decision.candidates.push(other.decision.candidates[0]);
  r.display.candidates.push(other.display.candidates[0]);
  for (const rows of [r.decision.candidates, r.display.candidates]) {
    if (first) rows.reverse();
    rows.forEach((v, i) => {
      v.rank = i + 1;
    });
  }
  return r;
}
function copy(language: "en" | "id") {
  const write = vi.mocked(navigator.clipboard.writeText);
  write.mockClear();
  fireEvent.click(
    screen.getByRole("button", {
      name: translate(language, "outcome.copy_cta"),
    }),
  );
  expect(write).toHaveBeenCalledTimes(1);
  return write.mock.calls[0][0];
}
describe("Family evidence", () => {
  it("keeps the ordinary age exclusion distinct from an individual exception", () => {
    const ordinary = SUPPORT_REASON_COPY.REQ_UNDER_18;
    expect(ordinary.en).toMatch(
      /ordinary.*\(E31E\).*under 18.*Immigration.*exception/i,
    );
    expect(ordinary.id).toMatch(
      /jalur biasa.*\(E31E\).*18 tahun.*Imigrasi.*pengecualian/i,
    );
    expect(SUPPORT_REASON_COPY.E31J_REQ_UNDER_18.en).not.toContain("exception");
  });
  it("does not overlook a second product version in a mixed response", () => {
    const r = candidate("E31E"),
      other = withPeriods();
    other.decision.candidates[0].product_version_id =
      "22222222-2222-4222-8222-222222222223";
    other.display.candidates[0].product_version_id =
      other.decision.candidates[0].product_version_id;
    r.decision.candidates.push(other.decision.candidates[0]);
    r.display.candidates.push(other.display.candidates[0]);
    const hold = pendingEligibilityPolicy(r, [], {
      ...base,
      birth_date: "2010-02-13",
    });
    expect(hold?.outage.code).toBe("FAMILY_AGE_CHECK");
  });
  it.each([
    "2009-02-13",
    "2010-02-13",
    "2010-12-28",
    "2010-12-29",
    "unsure",
    "",
    "2010-02-30",
    "2030-01-01",
  ])(
    "checks the primary term and alternatives against the child's dates (%s)",
    (birth_date) => {
      const r = withPeriods();
      const copy = JSON.stringify(r);
      const hold = pendingEligibilityPolicy(r, [], { ...base, birth_date });
      expect(hold).toMatchObject({
        state: "TEMPORARILY_UNAVAILABLE",
        provenance: "CLIENT_GUARD",
        candidates: [],
        outage: { code: "FAMILY_AGE_CHECK", retryable: false },
      });
      expect(hold?.outage.message.en).toContain("18");
      expect(hold?.outage.message.id).toContain("18");
      expect(JSON.stringify(r)).toEqual(copy);
    },
  );
  it("covers unpriced periods, the requested length and a missing assessment date", () => {
    const r = candidate("E31E");
    const facts = { ...base, birth_date: "2010-02-13", stay_days: "1" };
    expect(pendingEligibilityPolicy(r, [], facts)).toBeNull();
    expect(
      pendingEligibilityPolicy(r, [], { ...facts, stay_days: "600" }),
    ).not.toBeNull();
    r.display.candidates[0].stay_policy.stay.maximum_days = 730;
    expect(pendingEligibilityPolicy(r, [], facts)).not.toBeNull();
    r.decision.evaluated_at = "invalid";
    expect(pendingEligibilityPolicy(r, [], base)).not.toBeNull();
  });
  it("uses the evaluated Bali day including a leap-year calendar term", () => {
    const r = withPeriods(),
      facts = { ...base, birth_date: "2010-12-30" };
    r.decision.evaluated_at = "2026-12-29T15:59:59Z";
    expect(pendingEligibilityPolicy(r, [], facts)).toBeNull();
    r.decision.evaluated_at = "2026-12-29T16:00:00Z";
    expect(pendingEligibilityPolicy(r, [], facts)).not.toBeNull();
  });
  it("never substitutes the parent's age for that of the Indonesian child", () => {
    for (const birth_date of ["1974-01-01", "1998-12-29", "unsure"]) {
      const hold = pendingEligibilityPolicy(candidate("E31G"), [], {
        ...base,
        birth_date,
      });
      expect(hold?.outage.message.en).toContain("child");
      expect(hold?.outage.message.id).toContain("anak");
      expect(hold?.outage.retryable).toBe(false);
    }
  });
  it.each(["C1", "E31C", "E31F", "E31H", "E31J"])(
    "does not export an age condition to %s",
    (code) => {
      expect(
        pendingEligibilityPolicy(candidate(code), [], {
          ...base,
          birth_date: "2009-02-13",
        }),
      ).toBeNull();
    },
  );
  it.each(["en", "id"] as const)(
    "separates the family warning from a verified offshore visit in the result and summary in %s",
    (language) => {
      for (const code of ["E31G", "E31E"])
        for (const first of [false, true]) {
          const r = mixed(code, first);
          const facts = {
            ...base,
            birth_date: "2010-02-13",
            in_indonesia: "no",
          };
          expect(pendingEligibilityPolicy(r, [], facts)).toBeNull();
          const outcome = buildEngineOutcome(r, { facts });
          expect(outcome.candidates.map((c) => c.code)).toEqual(
            first ? [code, "C1"] : ["C1", code],
          );
          const family = outcome.candidates.find((c) => c.code === code);
          expect(family?.price).toMatchObject({
            status: "AVAILABLE",
            amount: 1365,
          });
          expect(family?.duration?.options.map((o) => o.amountIdr)).toEqual([
            1365, 1730,
          ]);
          const { container, unmount } = render(
            <OutcomeSheet
              language={language}
              outcome={outcome}
              facts={facts}
            />,
          );
          expect(
            container.querySelectorAll(".oracle-candidate-card"),
          ).toHaveLength(1);
          expect(
            container.querySelector(".oracle-candidate-card"),
          ).toHaveTextContent("C1");
          const warning = container.querySelector(
            "[data-family-check]",
          )?.textContent;
          expect(warning).toMatch(/child|anak/i);
          const summary = copy(language);
          expect(container.textContent).not.toMatch(/1[.,]365|1[.,]730/);
          expect(summary).not.toMatch(/1[.,]365|1[.,]730/);
          expect(summary).toContain("C1");
          expect(summary).toContain(warning);
          expect(summary).not.toContain(code);
          unmount();
        }
    },
  );
  it("preserves questions, other modes and established holds", () => {
    const r = candidate("E31G");
    r.mode = "CURATED";
    expect(pendingEligibilityPolicy(r, [], base)).toBeNull();
    expect(
      pendingEligibilityPolicy(makeVisaOracleResponse("NEEDS_INPUT"), [], base),
    ).toBeNull();
    expect(
      pendingEligibilityPolicy(withPeriods(), [], {
        ...base,
        birth_date: "2009-02-13",
        family_sponsor_golden_visa_confirmed: "yes",
      })?.outage.code,
    ).toBe("ELIGIBILITY_POLICY_UPDATE");
  });
  it.each(["en", "id"] as const)(
    "does not isolate a visit with no confirmed offshore answer in %s",
    (language) => {
      const r = mixed("E31G", true);
      expect(
        pendingEligibilityPolicy(r, [], { ...base, in_indonesia: "no" }),
      ).toBeNull();
      for (const in_indonesia of ["unsure", "yes"])
        expect(
          pendingEligibilityPolicy(r, [], { ...base, in_indonesia })?.outage
            .code,
        ).toBe("FAMILY_AGE_CHECK");
      const hold = pendingEligibilityPolicy(r, [], base);
      if (!hold) throw Error("unchecked age");
      render(<OutcomeSheet language={language} facts={base} outcome={hold} />);
      expect(
        screen.getByText(hold.outage.message[language]),
      ).toBeInTheDocument();
      expect(document.body).not.toHaveTextContent(
        /\bE31G\b|\bC1\b|\bIDR\b|No evaluation was submitted|tidak ada evaluasi yang dikirim/i,
      );
    },
  );
  it.each(["E31E", "E31H", "E31J"])(
    "asks for the relevant permit dates on a remaining %s result",
    (code) => {
      const out = buildEngineOutcome(quotedFamily(code), { facts: base });
      if (out.state !== "SUPPORTED_CANDIDATES") throw Error(out.state);
      expect(out.candidates[0].notes?.[0]?.message.en).toMatch(/permit/i);
      expect(out.candidates[0].notes?.[0]?.message.id).toMatch(/izin tinggal/i);
      expect(out.candidates[0].notes?.[0]?.message.en.includes("18")).toBe(
        code === "E31E",
      );
      for (const language of ["en", "id"] as const) {
        const { unmount } = render(
          <OutcomeSheet language={language} facts={base} outcome={out} />,
        );
        const summary = copy(language);
        expect(summary).toMatch(/1[.,]365/);
        expect(summary).toContain(
          out.candidates[0].notes?.[0]?.message[language],
        );
        unmount();
      }
    },
  );
});
