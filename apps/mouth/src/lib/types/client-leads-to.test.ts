import { describe, expect, it } from "vitest";
import { parseClientLeadsTo } from "./client-leads-to";

const fixture = () => ({
  practices: [
    {
      id: 1,
      type: { code: null, name: "Zz type" },
      completed: false,
      company: null,
      unanswered: 1,
      suggested: 1,
    },
  ],
  rows: [
    {
      company: { id: 2, name: "Zz company" },
      to: { key: "zz", label: "Zz service" },
      reason: null,
      earliest: null,
      one_per: "case",
      period: null,
      state: "missing",
      from: [{ practice_id: 1, type_name: null, link_id: 2 }],
      has: [
        {
          practice_id: 3,
          type_name: null,
          completed: false,
          company_id: null,
          created_at: "2026-11-12",
        },
      ],
      covered_periods: [] as unknown[],
    },
  ],
});
describe("parseClientLeadsTo", () => {
  it("parses the documented answer", () => {
    const read = fixture();
    expect(parseClientLeadsTo(read)).toEqual(read);
  });
  it("parses a periodic row unchanged", () => {
    const read = fixture();
    Object.assign(read.rows[0], {
      one_per: "period",
      period: "year",
      state: "periodic",
    });
    expect(parseClientLeadsTo(read)).toEqual(read);
  });
  it("rejects row companies with a missing name or string id", () => {
    for (const company of [{ id: 2 }, { id: "2", name: "Zz company" }]) {
      const read = fixture();
      expect(
        parseClientLeadsTo({ ...read, rows: [{ ...read.rows[0], company }] }),
      ).toBeNull();
    }
  });
  it("preserves null practice and source type names", () => {
    const read = fixture();
    const input = {
      ...read,
      practices: [{ ...read.practices[0], type: { code: null, name: null } }],
    };
    expect(parseClientLeadsTo(input)).toEqual(input);
  });
  it("rejects invalid shapes and missing keys", () => {
    const cases: unknown[] = [null, "bad", { practices: [], rows: "bad" }];
    for (const [part, key, value] of [
      ["row", "state", "bad"],
      ["row", "one_per", "bad"],
      ["row", "period", "bad"],
      ["row", "reason", undefined],
      ["from", "link_id", undefined],
      ["has", "created_at", undefined],
      ["practice", "suggested", undefined],
      ["practice", "id", "1"],
    ] as const) {
      const read = fixture();
      const target: Record<string, unknown> =
        part === "row"
          ? read.rows[0]
          : part === "from"
            ? read.rows[0].from[0]
            : part === "has"
              ? read.rows[0].has[0]
              : read.practices[0];
      if (value === undefined) delete target[key];
      else target[key] = value;
      cases.push(read);
    }
    for (const value of cases) expect(parseClientLeadsTo(value)).toBeNull();
  });
  it("rejects a company whose name is null and an id that is not an integer", () => {
    const named = fixture();
    Object.assign(named.rows[0], { company: { id: 2, name: null } });
    expect(parseClientLeadsTo(named)).toBeNull();
    const fraction = fixture();
    Object.assign(fraction.practices[0], { id: 1.5 });
    expect(parseClientLeadsTo(fraction)).toBeNull();
    const link = fixture();
    Object.assign(link.rows[0].from[0], { link_id: 2.5 });
    expect(parseClientLeadsTo(link)).toBeNull();
  });
});
describe("covered_periods of a row", () => {
  const periodic = () => {
    const read = fixture();
    Object.assign(read.rows[0], { one_per: "period", state: "periodic" });
    return read;
  };
  it("T5: absent gives [], a list is returned as sent, a hidden holder is accepted", () => {
    const absent = periodic();
    delete (absent.rows[0] as Record<string, unknown>).covered_periods;
    expect(parseClientLeadsTo(absent)?.rows[0].covered_periods).toEqual([]);
    const listed = periodic();
    const list = [
      { period_key: "FY2026", held_by: { practice_id: 12 } },
      { period_key: "FY2027", held_by: { hidden: true } },
    ];
    listed.rows[0].covered_periods = list;
    expect(parseClientLeadsTo(listed)?.rows[0].covered_periods).toEqual(list);
  });
  it.each([
    ["a bad holder", [{ period_key: "FY2026", held_by: { practice_id: 0 } }]],
    ["a non-list", "FY2026"],
    ["an entry without period_key", [{ held_by: { hidden: true } }]],
  ])("T5: %s makes the read null", (_name, value) => {
    const read = periodic();
    read.rows[0].covered_periods = value as unknown[];
    expect(parseClientLeadsTo(read)).toBeNull();
  });
  it("T5: an unknown key is ignored", () => {
    const read = periodic();
    read.rows[0].covered_periods = [
      { period_key: "FY2026", held_by: { hidden: true, who: "x" }, extra: 1 },
    ];
    expect(parseClientLeadsTo(read)?.rows[0].covered_periods).toEqual([
      { period_key: "FY2026", held_by: { hidden: true } },
    ]);
  });
});
