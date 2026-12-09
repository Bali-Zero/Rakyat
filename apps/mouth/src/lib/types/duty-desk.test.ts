import { describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api/error-handler";

vi.mock("@/hooks/useTeamMembers", async () => {
  const actual = await vi.importActual<typeof import("@/hooks/useTeamMembers")>(
    "@/hooks/useTeamMembers",
  );
  return { isTeamRole: actual.isTeamRole };
});

import {
  dayOf,
  firstOfPair,
  parseDecisionAnswer,
  parseDutyDesk,
  parseOpenAnswer,
  parseTaxMembers,
  refOf,
  refusalOf,
  type DutyProposal,
} from "./duty-desk";

const date = (over: Record<string, unknown> = {}) => ({
  rule_id: "pph21_payment",
  rule_name: "Monthly return",
  due_date: "2027-01-15",
  overdue: false,
  verified: true,
  condition: null,
  needs_review_reason: null,
  ...over,
});

const proposal = (over: Record<string, unknown> = {}) => ({
  company_id: 7,
  company_name: "Example One Ltd",
  duty_key: "monthly_tax",
  duty_label: "Monthly tax",
  unit: "month",
  period_key: "2026-12",
  period_label: "December 2026",
  title: "Monthly tax · December 2026",
  due_date: "2027-01-15",
  overdue: false,
  dates: [date()],
  consultant: { email: "consultant@example.test", name: "Example Consultant" },
  latest_claim: {
    claim_id: 5,
    period_key: "2026-11",
    practice_type_id: 99,
    practice_type_code: "tax_monthly",
    practice: { practice_id: 31 },
  },
  client_id: 3,
  clients: [{ client_id: 3, client_name: "Example Client" }],
  add_to: { practice_id: 31 },
  set_period_of: [],
  closure_on_file: [],
  earlier_without_practice: 0,
  ...over,
});

const body = (over: Record<string, unknown> = {}) => ({
  as_of: "2026-12-09",
  duties: [
    {
      key: "monthly_tax",
      label: "Monthly tax",
      unit: "month",
      opens: "period_start",
      look_back: 3,
      open_types: [{ practice_type_id: 99, code: "tax_monthly", name: "Tier" }],
    },
  ],
  proposals: [proposal()],
  practices_without_period: [],
  inactive_company_open_duty: [],
  to_review: [],
  stopped: [],
  ...over,
});

describe("parseDutyDesk accepts", () => {
  it("the contract example, with its optional shapes and unknown keys", () => {
    const raw = body({
      future: 1,
      duties: [
        { ...body().duties[0], extra: true },
        {
          key: "annual_company_tax",
          label: "Annual tax",
          unit: "year",
          open_types: [],
        },
      ],
      proposals: [
        proposal({ extra: 1, consultant: null, due_date: null, dates: [] }),
        proposal({
          period_key: "2026-11",
          consultant: { email: "consultant@example.test", name: null },
          company_name: null,
          client_id: null,
          clients: [{ client_id: 3, client_name: null }],
          add_to: { hidden: true, extra: 1 },
          set_period_of: [{ practice_id: 8 }, { hidden: true }],
          closure_on_file: [{ practice_id: 9 }],
          earlier_without_practice: 2,
          dates: [
            date({
              condition: { attrs: ["has_employees"], label: "if PKP" },
              needs_review_reason: "Check the date",
              extra: 1,
            }),
          ],
        }),
        proposal({
          duty_key: "annual_company_tax",
          unit: "year",
          period_key: "FY2026",
        }),
      ],
    });
    const parsed = parseDutyDesk(raw);
    expect(parsed?.proposals).toHaveLength(3);
    expect(parsed?.as_of).toBe("2026-12-09");
  });
});

describe("parseDutyDesk refuses", () => {
  it.each([
    ["a non-object", null],
    ["an array", []],
    ["no as_of", { ...body(), as_of: undefined }],
    ["duties not an array", body({ duties: {} })],
    ["proposals not an array", body({ proposals: "x" })],
    [
      "a duty without open_types",
      body({ duties: [{ key: "monthly_tax", label: "M", unit: "month" }] }),
    ],
    [
      "a duty with a unit outside the three",
      body({ duties: [{ ...body().duties[0], unit: "week" }] }),
    ],
  ])("%s", (_name, raw) => {
    expect(parseDutyDesk(raw)).toBeNull();
  });

  const fields = [
    "company_id",
    "company_name",
    "duty_key",
    "duty_label",
    "unit",
    "period_key",
    "period_label",
    "title",
    "due_date",
    "overdue",
    "dates",
    "consultant",
    "latest_claim",
    "client_id",
    "clients",
    "add_to",
    "set_period_of",
    "closure_on_file",
    "earlier_without_practice",
  ];
  it.each(fields)("a proposal missing %s", (field) => {
    const bad = { ...proposal() } as Record<string, unknown>;
    delete bad[field];
    expect(parseDutyDesk(body({ proposals: [bad] }))).toBeNull();
  });

  it.each([
    ["company_id", "7"],
    ["company_name", 4],
    ["overdue", "no"],
    ["dates", [{}]],
    ["consultant", { email: 4, name: null }],
    ["client_id", "3"],
    ["clients", [{ client_id: "3", client_name: "X" }]],
    ["add_to", {}],
    ["set_period_of", [{ practice_id: "7" }]],
    ["closure_on_file", [{}]],
    ["latest_claim", { practice_type_id: "99" }],
    ["earlier_without_practice", -1],
    ["earlier_without_practice", 1.5],
    ["unit", "week"],
    ["period_key", "2026-Q4"],
  ])("a proposal with a mistyped %s", (field, value) => {
    expect(
      parseDutyDesk(body({ proposals: [proposal({ [field]: value })] })),
    ).toBeNull();
  });

  it.each([
    ["a malformed as_of", { as_of: "not-a-day" }],
    ["an impossible as_of", { as_of: "2026-02-30" }],
  ])("%s", (_name, over) => {
    expect(parseDutyDesk(body(over))).toBeNull();
  });

  it.each([
    ["a proposal due_date", { due_date: "2026-13-40" }],
    ["a date due_date", { dates: [date({ due_date: "soon" })] }],
    ["a numeric rule_id", { dates: [date({ rule_id: 1 })] }],
    ["an empty rule_id", { dates: [date({ rule_id: "" })] }],
    ["a hidden ref with an id", { add_to: { hidden: true, practice_id: 77 } }],
    [
      "a hidden ref with a mistyped id",
      { add_to: { hidden: true, practice_id: "77" } },
    ],
    ["hidden false", { closure_on_file: [{ hidden: false, practice_id: 7 }] }],
    ["a mistyped hidden", { set_period_of: [{ hidden: "yes" }] }],
  ])("a proposal with %s", (_name, over) => {
    expect(parseDutyDesk(body({ proposals: [proposal(over)] }))).toBeNull();
  });

  it("accepts the backend's string rule ids", () => {
    const dates = [
      date({ rule_id: "pph21_payment" }),
      date({ rule_id: "lkpm_quarterly" }),
    ];
    expect(
      parseDutyDesk(body({ proposals: [proposal({ dates })] }))?.proposals[0]
        .dates[1].rule_id,
    ).toBe("lkpm_quarterly");
  });

  it("refuses each nested read field missing or mistyped", () => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    type Bag = Record<string, any>;
    const cases: [string, (p: Bag) => void][] = [
      ["claim type", (p) => delete p.latest_claim.practice_type_id],
      ["claim type type", (p) => (p.latest_claim.practice_type_id = "9")],
      ["client id", (p) => delete p.clients[0].client_id],
      ["client name", (p) => delete p.clients[0].client_name],
      ["consultant email", (p) => delete p.consultant.email],
      ["consultant name", (p) => delete p.consultant.name],
      ["date rule_id", (p) => delete p.dates[0].rule_id],
      ["date rule_name", (p) => delete p.dates[0].rule_name],
      ["date due_date", (p) => delete p.dates[0].due_date],
      ["date overdue", (p) => delete p.dates[0].overdue],
      ["date condition", (p) => delete p.dates[0].condition],
      ["date condition label", (p) => (p.dates[0].condition = { attrs: [] })],
      ["date condition attrs", (p) => (p.dates[0].condition = { label: "x" })],
      ["date note", (p) => delete p.dates[0].needs_review_reason],
    ];
    for (const [name, mutate] of cases) {
      const bad = JSON.parse(JSON.stringify(proposal())) as Bag;
      mutate(bad);
      expect(parseDutyDesk(body({ proposals: [bad] })), name).toBeNull();
    }
    const kinds: [string, (k: Bag) => void][] = [
      ["duty key", (k) => delete k.key],
      ["duty label", (k) => delete k.label],
      ["open type id", (k) => delete k.open_types[0].practice_type_id],
      ["open type code", (k) => delete k.open_types[0].code],
      ["open type name", (k) => delete k.open_types[0].name],
    ];
    for (const [name, mutate] of kinds) {
      const bad = JSON.parse(JSON.stringify(body().duties));
      mutate(bad[0]);
      expect(parseDutyDesk(body({ duties: bad })), name).toBeNull();
    }
  });

  it("never lets a hidden ref supply an id", () => {
    const parsed = parseDutyDesk(
      body({ proposals: [proposal({ add_to: { hidden: true, extra: 1 } })] }),
    );
    expect(refOf(parsed?.proposals[0].add_to ?? null)).toBeNull();
    expect(refOf({ hidden: true, practice_id: 77 } as never)).toBeNull();
  });

  it("a duty not among duties, and two proposals with one key", () => {
    expect(
      parseDutyDesk(body({ proposals: [proposal({ duty_key: "other" })] })),
    ).toBeNull();
    expect(
      parseDutyDesk(body({ proposals: [proposal(), proposal()] })),
    ).toBeNull();
  });
});

describe("answers", () => {
  it("parseOpenAnswer reads the 201 and the replay", () => {
    const answer = {
      practice_id: 41,
      already: false,
      assigned_to: null,
      claim: {},
    };
    expect(parseOpenAnswer(answer)).toEqual({
      practice_id: 41,
      already: false,
      assigned_to: null,
    });
    expect(parseOpenAnswer({ ...answer, already: true })?.already).toBe(true);
    expect(parseOpenAnswer({ already: true, assigned_to: null })).toBeNull();
    expect(parseOpenAnswer({ practice_id: 41, assigned_to: null })).toBeNull();
    expect(parseOpenAnswer(null)).toBeNull();
  });

  it("parseDecisionAnswer reads id and already", () => {
    expect(parseDecisionAnswer({ id: 5, already: false, x: 1 })).toEqual({
      id: 5,
      already: false,
    });
    expect(parseDecisionAnswer({ already: false })).toBeNull();
    expect(parseDecisionAnswer({ id: 5 })).toBeNull();
  });
});

describe("helpers", () => {
  it("refOf names a visible practice and never a hidden one", () => {
    expect(refOf({ practice_id: 7 })).toBe(7);
    expect(refOf({ hidden: true })).toBeNull();
    expect(refOf(null)).toBeNull();
  });

  it("firstOfPair marks the first proposal of each company and duty", () => {
    const list = [
      proposal(),
      proposal({ period_key: "2026-11" }),
      proposal({ company_id: 8 }),
      proposal({ duty_key: "quarterly" }),
    ] as unknown as DutyProposal[];
    expect(firstOfPair(list)).toEqual([true, false, true, true]);
  });

  it("dayOf is the civil day whatever the zone", () => {
    expect(dayOf("2027-01-15")).toBe("15 Jan 2027");
    expect(dayOf("2026-11-30")).toBe("30 Nov 2026");
  });
});

describe("parseTaxMembers", () => {
  const member = (over: Record<string, unknown>) => ({
    email: "a@example.test",
    role: "Tax Lead",
    department: "tax",
    full_name: "Member A",
    ...over,
  });

  it("keeps the active tax team and drops the rest", () => {
    const out = parseTaxMembers([
      member({ department: " Tax " }),
      member({ email: "b@example.test", department: "visa" }),
      member({ email: "c@example.test", department: null }),
      member({ email: "d@example.test", active: false }),
      member({ email: "e@example.test", role: "client" }),
      member({ email: "f@example.test", role: "monitoring" }),
      member({ email: undefined }),
      member({ email: "A@example.test" }),
      "junk",
      member({ email: "g@example.test", full_name: "", name: "Named G" }),
      member({
        email: "h@example.test",
        full_name: undefined,
        name: undefined,
      }),
    ]);
    expect(out).toEqual([
      { email: "a@example.test", label: "Member A" },
      { email: "g@example.test", label: "Named G" },
      { email: "h@example.test", label: "h@example.test" },
    ]);
  });

  it("gives nothing for undefined or a non-array", () => {
    expect(parseTaxMembers(undefined)).toEqual([]);
    expect(parseTaxMembers({ members: [] })).toEqual([]);
  });
});

describe("refusalOf", () => {
  it("reads a 409 with and without a holder", () => {
    const detail = { code: "period_already_claimed", message: "Taken." };
    expect(
      refusalOf(
        new ApiError("x", 409, {
          detail: { ...detail, holder: { practice_id: 77 } },
        }),
      ),
    ).toEqual({
      status: 409,
      code: "period_already_claimed",
      message: "Taken.",
      holder: 77,
    });
    expect(refusalOf(new ApiError("x", 409, { detail })).holder).toBeNull();
  });

  it("reads a string detail and ignores a non-ApiError", () => {
    expect(refusalOf(new ApiError("x", 403, { detail: "No." }))).toMatchObject({
      status: 403,
      message: "No.",
      code: null,
    });
    expect(refusalOf(new Error("boom"))).toEqual({
      status: null,
      code: null,
      message: null,
      holder: null,
    });
  });
});
