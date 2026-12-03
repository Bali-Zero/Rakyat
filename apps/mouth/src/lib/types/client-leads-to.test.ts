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
