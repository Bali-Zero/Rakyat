import { describe, expect, it } from "vitest";

import { parsePracticeLeadsTo } from "./practice-leads-to";

const question = () => ({
  key: "zz_question",
  question: "Zz question?",
  fact_of: "company",
  answers: [
    { value: "yes", label: "Yes" },
    { value: "no", label: "No" },
  ],
  value: null,
  source: null,
});

const link = () => ({
  id: 3,
  to: {
    key: "zz_group",
    label: "Zz service",
    types: [{ id: 9, code: "zz_type", name: "Zz type" }],
  },
  one_per: "case",
  period: null,
  earliest: null,
  needs_document_type: null,
  reason: "Zz reason.",
  source: "house",
  applies: "unknown",
  waits_for: ["zz_question"],
});

const good = () => ({ questions: [question()], links: [link()] });

type Mutable = Record<string, unknown>;

describe("parsePracticeLeadsTo", () => {
  it("accepts the good shape and returns it, with the keys an older API does not send filled in", () => {
    expect(parsePracticeLeadsTo(good())).toEqual({
      questions: good().questions,
      links: [{ ...link(), decision: null, opened: [], periods: null }],
      closed: false,
      can_act: false,
    });
  });

  it("accepts two empty lists", () => {
    expect(parsePracticeLeadsTo({ questions: [], links: [] })).toEqual({
      questions: [],
      links: [],
      closed: false,
      can_act: false,
    });
  });

  it("accepts every value of the enumerations and the stored values", () => {
    const body = good();
    (body.links[0] as Mutable).one_per = "period";
    (body.links[0] as Mutable).period = "quarter";
    (body.links[0] as Mutable).source = "official";
    (body.links[0] as Mutable).applies = "no";
    (body.links[0] as Mutable).earliest = "After the decree";
    (body.links[0] as Mutable).needs_document_type = "zz_paper";
    (body.questions[0] as Mutable).value = "yes";
    (body.questions[0] as Mutable).source = "confirmed";
    (body.questions[0] as Mutable).fact_of = "practice";
    expect(parsePracticeLeadsTo(body)).not.toBeNull();
  });

  it("ignores unknown extra keys, at every level", () => {
    const body = good() as Mutable;
    body.later = 1;
    (body.questions as Mutable[])[0].extra = true;
    (body.links as Mutable[])[0].extra = "x";
    ((body.links as Mutable[])[0].to as Mutable).extra = "x";
    expect(parsePracticeLeadsTo(body)).not.toBeNull();
  });

  it.each([null, undefined, 5, "x", [], [{}]])(
    "refuses a body that is not an object: %j",
    (raw) => {
      expect(parsePracticeLeadsTo(raw)).toBeNull();
    },
  );

  it.each([
    ["no questions key", (b: Mutable) => delete b.questions],
    ["no links key", (b: Mutable) => delete b.links],
    ["questions not a list", (b: Mutable) => (b.questions = {})],
    ["links not a list", (b: Mutable) => (b.links = null)],
  ])("refuses: %s", (_name, change) => {
    const body = good() as Mutable;
    change(body);
    expect(parsePracticeLeadsTo(body)).toBeNull();
  });

  it.each([
    ["key", 4],
    ["question", null],
    ["fact_of", "team"],
    ["fact_of", 1],
    ["answers", "yes"],
    ["answers", [{ value: "yes" }]],
    ["answers", [{ value: 1, label: "Yes" }]],
    ["answers", [null]],
    ["value", 1],
    ["value", undefined],
    ["source", 1],
    ["source", undefined],
  ])("refuses a question with a wrong %s", (field, value) => {
    const body = good();
    (body.questions[0] as Mutable)[field] = value;
    expect(parsePracticeLeadsTo(body)).toBeNull();
  });

  it("refuses a question that is not an object", () => {
    expect(parsePracticeLeadsTo({ questions: ["x"], links: [] })).toBeNull();
  });

  it.each([
    ["id", "3"],
    ["id", 3.5],
    ["to", null],
    ["to", "zz"],
    ["one_per", "year"],
    ["one_per", null],
    ["period", "week"],
    ["period", 1],
    ["period", undefined],
    ["earliest", 1],
    ["earliest", undefined],
    ["needs_document_type", 1],
    ["needs_document_type", undefined],
    ["reason", null],
    ["source", "rumour"],
    ["applies", "maybe"],
    ["applies", true],
    ["waits_for", "zz_question"],
    ["waits_for", [1]],
  ])("refuses a link with a wrong %s", (field, value) => {
    const body = good();
    (body.links[0] as Mutable)[field] = value;
    expect(parsePracticeLeadsTo(body)).toBeNull();
  });

  it.each([
    ["key", 1],
    ["label", null],
    ["types", "x"],
    ["types", [{ id: 1, code: "a" }]],
    ["types", [{ id: "1", code: "a", name: "A" }]],
    ["types", [{ id: 1, code: 2, name: "A" }]],
    ["types", [{ id: 1, code: "a", name: null }]],
    ["types", [null]],
  ])("refuses a link target with a wrong %s", (field, value) => {
    const body = good();
    (body.links[0].to as Mutable)[field] = value;
    expect(parsePracticeLeadsTo(body)).toBeNull();
  });

  it("refuses a link that is not an object", () => {
    expect(parsePracticeLeadsTo({ questions: [], links: [null] })).toBeNull();
  });

  describe("closed, can_act and decision", () => {
    const decision = () => ({
      state: "not_needed",
      reason: "Zz reason",
      decided_by: "zz@example.test",
      decided_at: "2026-12-02T12:00:00+00:00",
    });

    it("accepts the three keys present and right", () => {
      const body = { ...good(), closed: true, can_act: true } as Mutable;
      (body.links as Mutable[])[0].decision = decision();
      const read = parsePracticeLeadsTo(body);
      expect(read?.closed).toBe(true);
      expect(read?.can_act).toBe(true);
      expect(read?.links[0].decision).toEqual(decision());
    });

    it("accepts a later with a reason or without one, and a null decision", () => {
      for (const later of [
        { ...decision(), state: "later", reason: null },
        { ...decision(), state: "later" },
      ]) {
        const body = good() as Mutable;
        (body.links as Mutable[])[0].decision = later;
        expect(parsePracticeLeadsTo(body)).not.toBeNull();
      }
      const body = good() as Mutable;
      (body.links as Mutable[])[0].decision = null;
      expect(parsePracticeLeadsTo(body)?.links[0].decision).toBeNull();
    });

    it("does not check the content of a decision, which the backend owns", () => {
      for (const change of [
        { reason: "   " },
        { reason: "x".repeat(501) },
        { decided_at: "not a date" },
      ]) {
        const body = good() as Mutable;
        (body.links as Mutable[])[0].decision = { ...decision(), ...change };
        const read = parsePracticeLeadsTo(body);
        expect(read).not.toBeNull();
        expect(read?.links[0].decision).toEqual({ ...decision(), ...change });
      }
    });

    it("takes closed and can_act as false when the keys are absent", () => {
      const read = parsePracticeLeadsTo(good());
      expect(read?.closed).toBe(false);
      expect(read?.can_act).toBe(false);
    });

    it.each([
      ["closed", "yes"],
      ["closed", 1],
      ["closed", null],
      ["can_act", "yes"],
      ["can_act", 0],
      ["can_act", null],
    ])("refuses a top-level %s of the wrong shape: %j", (field, value) => {
      const body = good() as Mutable;
      body[field] = value;
      expect(parsePracticeLeadsTo(body)).toBeNull();
    });

    it.each([
      ["a state outside the two", { state: "done" }],
      ["a state that is not text", { state: 1 }],
      ["a not_needed without a reason", { reason: null }],
      ["a reason that is not text", { reason: 5 }],
      ["a decided_by that is not text", { decided_by: 1 }],
      ["a missing decided_by", { decided_by: undefined }],
      ["a decided_at that is not text", { decided_at: 1 }],
      ["a missing decided_at", { decided_at: undefined }],
    ])("refuses a decision with %s", (_name, change) => {
      const body = good() as Mutable;
      (body.links as Mutable[])[0].decision = { ...decision(), ...change };
      expect(parsePracticeLeadsTo(body)).toBeNull();
    });

    it.each([["x"], [5], [[]], [true]])(
      "refuses a decision that is not an object or null: %j",
      (value) => {
        const body = good() as Mutable;
        (body.links as Mutable[])[0].decision = value;
        expect(parsePracticeLeadsTo(body)).toBeNull();
      },
    );
  });

  describe("opened", () => {
    const opened = () => ({
      practice_id: 31,
      from_practice_id: 10,
      code: "zz_code",
      name: "Zz opened",
      status: "on_process",
      opened_at: "2026-12-02T12:00:00+00:00",
    });
    const withOpened = (value: unknown) => {
      const body = good() as Mutable;
      (body.links as Mutable[])[0].opened = value;
      return body;
    };

    it("takes an absent key as an empty list", () => {
      expect(parsePracticeLeadsTo(good())?.links[0].opened).toEqual([]);
    });

    it("accepts the entries, with a null code and a null name", () => {
      const entries = [opened(), { ...opened(), code: null, name: null }];
      expect(
        parsePracticeLeadsTo(withOpened(entries))?.links[0].opened,
      ).toEqual(entries);
      expect(parsePracticeLeadsTo(withOpened([]))?.links[0].opened).toEqual([]);
    });

    it.each([[null], ["x"], [5], [{}]])(
      "refuses an opened that is not a list: %j",
      (value) => {
        expect(parsePracticeLeadsTo(withOpened(value))).toBeNull();
      },
    );

    it.each([[null], ["x"], [5], [[]]])(
      "refuses an entry that is not an object: %j",
      (value) => {
        expect(parsePracticeLeadsTo(withOpened([value]))).toBeNull();
      },
    );

    it.each([
      ["practice_id", 0],
      ["practice_id", -1],
      ["practice_id", 1.5],
      ["practice_id", "31"],
      ["practice_id", undefined],
      ["from_practice_id", 0],
      ["from_practice_id", -4],
      ["from_practice_id", "10"],
      ["from_practice_id", undefined],
      ["code", 1],
      ["code", undefined],
      ["name", 1],
      ["name", undefined],
      ["status", 1],
      ["status", null],
      ["opened_at", 1],
      ["opened_at", null],
    ])("refuses an entry with a wrong %s: %j", (field, value) => {
      expect(
        parsePracticeLeadsTo(withOpened([{ ...opened(), [field]: value }])),
      ).toBeNull();
    });
  });
});

describe("the periods of a link", () => {
  const periods = (): Mutable => ({
    duty_key: "zz_duty",
    unit: "year",
    company: { id: 5, name: "Zz company", extra: 1 },
    company_candidates: [],
    offered: [
      {
        period_key: "FY2026",
        period_label: "FY2026",
        due_date: "2027-03-31",
        overdue: true,
        dates: [{ x: 1 }],
        held_by: null,
      },
      {
        period_key: "FY2027",
        period_label: "FY2027",
        due_date: null,
        overdue: false,
        held_by: { practice_id: 12 },
      },
      {
        period_key: "FY2028",
        period_label: "FY2028",
        due_date: null,
        overdue: false,
        held_by: { hidden: true },
      },
    ],
    covered_periods: [{ period_key: "FY2027", held_by: { practice_id: 12 } }],
    extra: "x",
  });
  const withPeriods = (value: unknown) => {
    const body = good();
    (body.links[0] as Mutable).periods = value;
    return body;
  };
  const periodsOfRead = (value: unknown) =>
    parsePracticeLeadsTo(withPeriods(value))?.links[0].periods;

  it("T1: absent and null both give null", () => {
    expect(parsePracticeLeadsTo(good())?.links[0].periods).toBeNull();
    expect(periodsOfRead(null)).toBeNull();
  });

  it("T2: accepts every kind of holder and a null date, and returns only the keys it knows", () => {
    const read = periodsOfRead(periods());
    expect(read?.offered.map((o) => o.held_by)).toEqual([
      null,
      { practice_id: 12 },
      { hidden: true },
    ]);
    expect(read?.offered[0]).toEqual({
      period_key: "FY2026",
      period_label: "FY2026",
      due_date: "2027-03-31",
      overdue: true,
      held_by: null,
    });
    expect(read?.offered[1].due_date).toBeNull();
    expect(read?.company).toEqual({ id: 5, name: "Zz company" });
    expect(read).not.toHaveProperty("extra");
  });

  it("T3: a null company with candidates, and a company with none", () => {
    const asked: Mutable = { ...periods(), company: null };
    asked.company_candidates = [{ id: 7, name: "Zz seven" }];
    expect(periodsOfRead(asked)?.company_candidates).toEqual([
      { id: 7, name: "Zz seven" },
    ]);
    expect(periodsOfRead(periods())?.company_candidates).toEqual([]);
  });

  const offered = (over: object) => ({
    ...periods(),
    offered: [{ ...(periods().offered as Mutable[])[0], ...over }],
  });
  it.each([
    ["offered not a list", { ...periods(), offered: "x" }],
    ["an entry without period_key", offered({ period_key: undefined })],
    ["overdue not a boolean", offered({ overdue: "yes" })],
    ["due_date a number", offered({ due_date: 5 })],
    ["held_by {}", offered({ held_by: {} })],
    ["held_by hidden false", offered({ held_by: { hidden: false } })],
    ["held_by practice 0", offered({ held_by: { practice_id: 0 } })],
    ["held_by a text id", offered({ held_by: { practice_id: "3" } })],
    ["unit week", { ...periods(), unit: "week" }],
    [
      "covered entry without held_by",
      { ...periods(), covered_periods: [{ period_key: "FY2026" }] },
    ],
    ["company without a name", { ...periods(), company: { id: 1 } }],
    ["candidates holding text", { ...periods(), company_candidates: ["x"] }],
    ["not an object", "x"],
  ])("T4: makes the whole read null: %s", (_name, value) => {
    expect(parsePracticeLeadsTo(withPeriods(value))).toBeNull();
  });
});
