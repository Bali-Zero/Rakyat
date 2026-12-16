import { describe, expect, it } from "vitest";
import { parseCompanyDuties, periodLabel, unitOfKey } from "./company-duties";

// Synthetic fixture only: invented companies, @example.test authors, small invented ids.
const full = () => ({
  client_id: 7,
  as_of: "2026-12-09",
  companies: [
    {
      company_id: 101,
      company_name: "Example One Ltd",
      company_type: "PT PMA",
      active: true,
      fiscal_year_end: "12-31",
      duties: [
        {
          duty_key: "monthly_tax",
          duty_label: "Monthly tax",
          unit: "month",
          carried: true,
          claims: [
            {
              claim_id: 43,
              period_key: "2026-11",
              period_label: "November 2026",
              discharged_on: null,
              discharge_references: null,
              recorded_at: "2026-12-10T02:00:00+00:00",
              fiscal_year_end_at_claim: "12-31",
              review_reasons: [],
              practice: {
                practice_id: 31,
                state: "open",
                status: "in_progress",
                practice_type_code: "tax_monthly_bundled_0_50",
              },
            },
            {
              claim_id: 42,
              period_key: "2026-10",
              period_label: "October 2026",
              discharged_on: "2026-11-20",
              practice: { practice_id: 30, state: "done" },
            },
            {
              claim_id: 41,
              period_key: "2026-09",
              period_label: "September 2026",
              discharged_on: null,
              practice: { hidden: true },
            },
            {
              claim_id: 40,
              period_key: "2026-08",
              period_label: "August 2026",
              discharged_on: null,
              practice: { practice_id: 29, state: "cancelled" },
            },
          ],
          decisions: [
            {
              id: 1,
              decision: "not_needed",
              period_key: "2026-10",
              reason: "Dormant that month",
              decided_by: "staff@example.test",
              decided_at: "2026-12-10T02:00:00+00:00",
            },
          ],
          stopped_from: "2027-01",
          next_due: {
            period_key: "2026-12",
            period_label: "December 2026",
            due_date: "2027-01-15",
            overdue: false,
            dates: [],
          },
        },
        {
          duty_key: "annual_tax",
          duty_label: "Annual company tax",
          unit: "year",
          carried: true,
          claims: [],
          decisions: [],
          stopped_from: null,
          next_due: null,
        },
      ],
    },
    {
      company_id: 102,
      company_name: "Example Two Ltd",
      active: false,
      duties: [
        {
          duty_key: "lkpm",
          duty_label: "Investment activity report (LKPM)",
          unit: "quarter",
          carried: false,
          claims: [],
          decisions: [
            {
              id: 2,
              decision: "stop_from",
              period_key: "2026-Q4",
              reason: "Client left",
              decided_by: "staff@example.test",
              decided_at: "2026-12-10T02:00:00+00:00",
            },
          ],
          stopped_from: "2026-Q4",
          next_due: null,
        },
      ],
    },
  ],
});

type Mutable = ReturnType<typeof full>;
const duty0 = (b: Mutable) => b.companies[0].duties[0] as Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

describe("parseCompanyDuties accepts", () => {
  it("the full fixture, with two companies, every practice shape and a stop", () => {
    const read = parseCompanyDuties(full(), 7);
    expect(read?.companies.map((c) => c.company_name)).toEqual([
      "Example One Ltd",
      "Example Two Ltd",
    ]);
    const claims = read?.companies[0].duties[0].claims ?? [];
    expect(claims.map((c) => c.practice)).toEqual([
      { hidden: false, practice_id: 31, state: "open" },
      { hidden: false, practice_id: 30, state: "done" },
      { hidden: true },
      { hidden: false, practice_id: 29, state: "cancelled" },
    ]);
    expect(claims[1].discharged_on).toBe("2026-11-20");
    expect(read?.companies[0].duties[0].stopped_from).toBe("2027-01");
    expect(read?.companies[0].duties[0].next_due).toEqual({
      period_key: "2026-12",
      period_label: "December 2026",
    });
    expect(read?.companies[1].active).toBe(false);
  });

  it("no company, and a company with no duty", () => {
    expect(parseCompanyDuties({ client_id: 7, companies: [] }, 7)).toEqual({
      client_id: 7,
      companies: [],
    });
    const body = full();
    (body.companies[1] as Record<string, unknown>).duties = [];
    expect(parseCompanyDuties(body, 7)?.companies[1].duties).toEqual([]);
  });

  it("a body without any field the section does not draw, or with those of another type", () => {
    const bare = full();
    delete (bare as Record<string, unknown>).as_of;
    for (const c of bare.companies) {
      delete (c as Record<string, unknown>).company_type;
      delete (c as Record<string, unknown>).fiscal_year_end;
    }
    const d = duty0(bare);
    for (const claim of d.claims) {
      for (const k of [
        "recorded_at",
        "discharge_references",
        "fiscal_year_end_at_claim",
        "review_reasons",
      ]) {
        delete claim[k];
      }
      if (!claim.practice.hidden) {
        delete claim.practice.status;
        delete claim.practice.practice_type_code;
      }
    }
    for (const k of ["due_date", "overdue", "dates"]) delete d.next_due[k];
    expect(parseCompanyDuties(bare, 7)).not.toBeNull();

    const odd = full();
    (odd as Record<string, unknown>).as_of = 5;
    (odd.companies[0] as Record<string, unknown>).company_type = null;
    (odd.companies[0] as Record<string, unknown>).fiscal_year_end = 12;
    const o = duty0(odd);
    o.claims[0].recorded_at = 1;
    o.claims[0].review_reasons = "x";
    o.claims[0].practice.status = 4;
    o.next_due.due_date = false;
    o.next_due.overdue = "no";
    o.next_due.dates = "none";
    (o as Record<string, unknown>).extra = { any: "thing" };
    expect(parseCompanyDuties(odd, 7)).not.toBeNull();
  });
});

describe("parseCompanyDuties returns null for", () => {
  it("a non-object, another client, companies not an array", () => {
    for (const raw of [null, undefined, "x", 4, [], [full()]]) {
      expect(parseCompanyDuties(raw, 7)).toBeNull();
    }
    expect(parseCompanyDuties(full(), 8)).toBeNull();
    const body = full();
    (body as Record<string, unknown>).companies = {};
    expect(parseCompanyDuties(body, 7)).toBeNull();
    const noId = full();
    delete (noId as Record<string, unknown>).client_id;
    expect(parseCompanyDuties(noId, 7)).toBeNull();
  });

  const cases: [string, (b: Mutable) => void][] = [
    [
      "company_id missing",
      (b) => delete (b.companies[0] as Record<string, unknown>).company_id,
    ],
    [
      "company_id a string",
      (b) => ((b.companies[0] as Record<string, unknown>).company_id = "101"),
    ],
    [
      "company_name missing",
      (b) => delete (b.companies[0] as Record<string, unknown>).company_name,
    ],
    [
      "company_name a number",
      (b) => ((b.companies[0] as Record<string, unknown>).company_name = 1),
    ],
    [
      "active missing",
      (b) => delete (b.companies[0] as Record<string, unknown>).active,
    ],
    [
      "active a string",
      (b) => ((b.companies[0] as Record<string, unknown>).active = "yes"),
    ],
    [
      "duties missing",
      (b) => delete (b.companies[0] as Record<string, unknown>).duties,
    ],
    [
      "duties an object",
      (b) => ((b.companies[0] as Record<string, unknown>).duties = {}),
    ],
    ["duty_key missing", (b) => delete duty0(b).duty_key],
    ["duty_label a number", (b) => (duty0(b).duty_label = 3)],
    ["duty_label missing", (b) => delete duty0(b).duty_label],
    ["unit missing", (b) => delete duty0(b).unit],
    ["unit outside the three", (b) => (duty0(b).unit = "week")],
    ["carried missing", (b) => delete duty0(b).carried],
    ["carried a string", (b) => (duty0(b).carried = "true")],
    ["claims missing", (b) => delete duty0(b).claims],
    ["decisions missing", (b) => delete duty0(b).decisions],
    ["decisions an object", (b) => (duty0(b).decisions = {})],
    ["stopped_from absent", (b) => delete duty0(b).stopped_from],
    [
      "stopped_from not of the unit",
      (b) => (duty0(b).stopped_from = "2027-Q1"),
    ],
    ["stopped_from a bad month", (b) => (duty0(b).stopped_from = "2027-13")],
    ["next_due absent", (b) => delete duty0(b).next_due],
    ["next_due a string", (b) => (duty0(b).next_due = "2026-12")],
    ["next_due period_key missing", (b) => delete duty0(b).next_due.period_key],
    [
      "next_due period_key not of the unit",
      (b) => (duty0(b).next_due.period_key = "FY2026"),
    ],
    [
      "next_due period_label missing",
      (b) => delete duty0(b).next_due.period_label,
    ],
    ["claim_id missing", (b) => delete duty0(b).claims[0].claim_id],
    ["claim_id a float", (b) => (duty0(b).claims[0].claim_id = 1.5)],
    ["claim period_key missing", (b) => delete duty0(b).claims[0].period_key],
    [
      "claim period_key not of the unit",
      (b) => (duty0(b).claims[0].period_key = "2026-Q4"),
    ],
    [
      "claim period_label missing",
      (b) => delete duty0(b).claims[0].period_label,
    ],
    [
      "claim discharged_on absent",
      (b) => delete duty0(b).claims[0].discharged_on,
    ],
    [
      "claim discharged_on not a day",
      (b) => (duty0(b).claims[0].discharged_on = "20 Nov"),
    ],
    ["claim practice missing", (b) => delete duty0(b).claims[0].practice],
    [
      "practice hidden false",
      (b) => (duty0(b).claims[0].practice = { hidden: false }),
    ],
    [
      "practice id zero",
      (b) => (duty0(b).claims[0].practice = { practice_id: 0, state: "open" }),
    ],
    [
      "practice id missing",
      (b) => (duty0(b).claims[0].practice = { state: "open" }),
    ],
    [
      "practice state missing",
      (b) => (duty0(b).claims[0].practice = { practice_id: 3 }),
    ],
    [
      "practice state outside the three",
      (b) => (duty0(b).claims[0].practice.state = "completed"),
    ],
    ["decision id missing", (b) => delete duty0(b).decisions[0].id],
    [
      "decision outside the three",
      (b) => (duty0(b).decisions[0].decision = "pause"),
    ],
    [
      "decision period_key missing",
      (b) => delete duty0(b).decisions[0].period_key,
    ],
    [
      "decision period_key not of the unit",
      (b) => (duty0(b).decisions[0].period_key = "2026-Q4"),
    ],
    ["decision reason missing", (b) => delete duty0(b).decisions[0].reason],
    [
      "decision decided_by a number",
      (b) => (duty0(b).decisions[0].decided_by = 9),
    ],
    [
      "decision decided_at missing",
      (b) => delete duty0(b).decisions[0].decided_at,
    ],
    [
      "two companies with one company_id",
      (b) => (b.companies[1].company_id = 101),
    ],
    [
      "two duties with one duty_key",
      (b) => (b.companies[0].duties[1].duty_key = "monthly_tax"),
    ],
  ];
  it.each(cases)("%s", (_name, mutate) => {
    const body = full();
    mutate(body);
    expect(parseCompanyDuties(body, 7)).toBeNull();
  });
});

describe("periodLabel and unitOfKey", () => {
  it("words a period as the backend does", () => {
    expect(periodLabel("2026-11")).toBe("November 2026");
    expect(periodLabel("2026-01")).toBe("January 2026");
    expect(periodLabel("2026-12")).toBe("December 2026");
    expect(periodLabel("2027-03")).toBe("March 2027");
    expect(periodLabel("2026-Q4")).toBe("2026-Q4");
    expect(periodLabel("FY2026")).toBe("FY2026");
  });

  it("agrees with the label the backend sent for every claim of the fixture", () => {
    const read = parseCompanyDuties(full(), 7);
    const claims = read!.companies.flatMap((c) =>
      c.duties.flatMap((d) => d.claims),
    );
    expect(claims.length).toBeGreaterThan(0);
    for (const claim of claims) {
      expect(periodLabel(claim.period_key)).toBe(claim.period_label);
    }
  });

  it("tells the unit of a key", () => {
    expect(unitOfKey("2026-11")).toBe("month");
    expect(unitOfKey("2026-Q3")).toBe("quarter");
    expect(unitOfKey("FY2026")).toBe("year");
    for (const bad of ["2026-13", "2026-00", "2026-Q5", "FY26", "", "2026-1"]) {
      expect(unitOfKey(bad)).toBeNull();
    }
  });
});
