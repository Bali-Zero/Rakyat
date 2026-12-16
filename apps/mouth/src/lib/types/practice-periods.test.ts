import { afterEach, describe, expect, it, vi } from "vitest";
import {
  isDay,
  monthOfInstant,
  parsePracticePeriodsRead,
  periodLabel,
  periodOptions,
  practiceState,
  primaryDuty,
  unitOfKey,
} from "./practice-periods";

const claim = (over: Record<string, unknown> = {}) => ({
  id: 41,
  company_id: 7,
  company_name: "Example One Ltd",
  duty_key: "monthly_tax",
  duty_label: "Monthly tax",
  unit: "month",
  period_key: "2026-11",
  live: true,
  discharged_on: null,
  discharge_references: null,
  released_at: null,
  ...over,
});
const duty = { key: "monthly_tax", label: "Monthly tax", unit: "month" };
const read = (claims: unknown[] = [claim()], duties: unknown[] = [duty]) => ({
  claims,
  duties,
});

afterEach(() => vi.useRealTimers());

describe("parsePracticePeriodsRead", () => {
  it("accepts live, released and filed claims, and ignores unknown keys", () => {
    const body = {
      ...read(
        [
          claim({ extra: 1 }),
          claim({ id: 42, live: false, released_at: "2026-12-01T00:00:00Z" }),
          claim({
            id: 43,
            duty_key: "investment_report",
            unit: "quarter",
            period_key: "2026-Q3",
            discharged_on: "2026-10-20",
            discharge_references: ["ZZ-TEST-1", "ZZ-TEST-2"],
          }),
        ],
        [{ ...duty, more: true }],
      ),
      more: [],
    };
    const parsed = parsePracticePeriodsRead(body);
    expect(parsed?.claims).toHaveLength(3);
    expect(parsed?.duties).toHaveLength(1);
  });

  it("accepts a read with nothing in it", () => {
    expect(parsePracticePeriodsRead(read([], []))).toEqual({
      claims: [],
      duties: [],
    });
  });

  it.each([
    ["a non-object", "x"],
    ["null", null],
    ["an array", []],
    ["claims not an array", { claims: {}, duties: [] }],
    ["duties not an array", { claims: [], duties: null }],
    ["a duty with no label", read([], [{ key: "a", unit: "month" }])],
    ["a duty of another unit", read([], [{ ...duty, unit: "week" }])],
  ])("returns null for %s", (_name, body) => {
    expect(parsePracticePeriodsRead(body)).toBeNull();
  });

  it.each([
    "id",
    "company_id",
    "company_name",
    "duty_key",
    "duty_label",
    "unit",
    "period_key",
    "live",
    "discharged_on",
    "discharge_references",
    "released_at",
  ])(
    "returns null when the claim lacks %s or has it of the wrong type",
    (key) => {
      const missing: Record<string, unknown> = claim();
      delete missing[key];
      expect(parsePracticePeriodsRead(read([missing]))).toBeNull();
      expect(parsePracticePeriodsRead(read([claim({ [key]: {} })]))).toBeNull();
    },
  );

  it("returns null for a unit outside the three, and a key not of its unit", () => {
    expect(
      parsePracticePeriodsRead(read([claim({ unit: "week" })])),
    ).toBeNull();
    expect(
      parsePracticePeriodsRead(read([claim({ period_key: "2026-Q3" })])),
    ).toBeNull();
    expect(
      parsePracticePeriodsRead(read([claim({ period_key: "2026-13" })])),
    ).toBeNull();
    expect(
      parsePracticePeriodsRead(read([claim({ discharge_references: [1] })])),
    ).toBeNull();
  });

  it("returns null for one id twice and for two live claims on one period", () => {
    expect(
      parsePracticePeriodsRead(
        read([claim(), claim({ period_key: "2026-10" })]),
      ),
    ).toBeNull();
    expect(
      parsePracticePeriodsRead(read([claim(), claim({ id: 99 })])),
    ).toBeNull();
  });

  it("accepts a released claim next to a live one on the same period", () => {
    expect(
      parsePracticePeriodsRead(read([claim({ id: 5, live: false }), claim()])),
    ).not.toBeNull();
  });
});

describe("periodLabel and unitOfKey", () => {
  it.each([
    ["2026-11", "November 2026"],
    ["2026-01", "January 2026"],
    ["2026-12", "December 2026"],
    ["2026-Q4", "2026-Q4"],
    ["FY2026", "FY2026"],
  ])("says %s as %s", (key, label) => {
    expect(periodLabel(key)).toBe(label);
  });

  it("names the unit of a key", () => {
    expect(unitOfKey("2026-11")).toBe("month");
    expect(unitOfKey("2026-Q1")).toBe("quarter");
    expect(unitOfKey("FY2026")).toBe("year");
    expect(unitOfKey("2026-Q5")).toBeNull();
  });
});

describe("monthOfInstant (Bali)", () => {
  it.each([
    ["2026-11-30T16:30:00Z", "2026-12"],
    ["2026-11-30T15:59:59Z", "2026-11"],
    ["2026-12-01T00:30:00+08:00", "2026-12"],
    ["2026-12-01T00:30:00", null],
    ["garbage", null],
    ["", null],
  ])("%s gives %s", (instant, month) => {
    expect(monthOfInstant(instant)).toBe(month);
  });

  it("gives null for a missing instant", () => {
    expect(monthOfInstant(undefined)).toBeNull();
    expect(monthOfInstant(null)).toBeNull();
  });
});

describe("periodOptions", () => {
  it("offers 13 months ending in today's month", () => {
    const months = periodOptions("month", "2026-12-09");
    expect(months).toHaveLength(13);
    expect(months[0]).toBe("2025-12");
    expect(months[12]).toBe("2026-12");
  });

  it("puts an older creation month first", () => {
    const months = periodOptions("month", "2026-12-09", "2025-06");
    expect(months[0]).toBe("2025-06");
    expect(months).toHaveLength(14);
    expect(periodOptions("month", "2026-12-09", "2026-03")).toHaveLength(13);
  });

  it("offers the quarters of three years and four fiscal years", () => {
    const quarters = periodOptions("quarter", "2026-12-09");
    expect(quarters).toHaveLength(12);
    expect(quarters[0]).toBe("2025-Q1");
    expect(quarters[11]).toBe("2027-Q4");
    expect(periodOptions("year", "2026-12-09")).toEqual([
      "FY2024",
      "FY2025",
      "FY2026",
      "FY2027",
    ]);
  });

  it("leaves held keys out", () => {
    expect(
      periodOptions("month", "2026-12-09", null, ["2026-12"]),
    ).toHaveLength(12);
    expect(
      periodOptions("quarter", "2026-12-09", null, ["2026-Q4"]),
    ).not.toContain("2026-Q4");
    expect(periodOptions("year", "2026-12-09", null, ["FY2026"])).not.toContain(
      "FY2026",
    );
  });

  it("follows the year of today", () => {
    expect(periodOptions("month", "2027-01-02")[12]).toBe("2027-01");
    expect(periodOptions("quarter", "2027-01-02")[0]).toBe("2026-Q1");
    expect(periodOptions("year", "2027-01-02")[3]).toBe("FY2028");
  });
});

describe("practiceState", () => {
  it.each([
    ["completed", "done"],
    ["cancelled", "cancelled"],
    ["canceled", "cancelled"],
    [" Cancelled ", "cancelled"],
    ["done", "open"],
    ["inquiry", "open"],
    ["on_process", "open"],
    ["", "open"],
  ])("reads %j as %s", (status, state) => {
    expect(practiceState(status)).toBe(state);
  });

  it("reads a missing status as open", () => {
    expect(practiceState(undefined)).toBe("open");
  });
});
describe("isDay", () => {
  it.each([
    ["2026-12-09", true],
    ["2024-02-29", true],
    ["2026-02-30", false],
    ["2026-1-01", false],
    ["20261201", false],
    [null, false],
  ])("%s is %s", (value, ok) => {
    expect(isDay(value)).toBe(ok);
  });
});

describe("a claim's filing day", () => {
  it.each([["yesterday"], ["2026-02-30"], ["31/10/2026"]])(
    "refuses the read when discharged_on is %s",
    (day) => {
      expect(
        parsePracticePeriodsRead(read([claim({ discharged_on: day })])),
      ).toBeNull();
    },
  );

  it("accepts null and a real day", () => {
    expect(
      parsePracticePeriodsRead(read([claim({ discharged_on: null })])),
    ).not.toBeNull();
    expect(
      parsePracticePeriodsRead(read([claim({ discharged_on: "2026-11-30" })])),
    ).not.toBeNull();
  });
});

describe("primaryDuty", () => {
  const d = (key: string, unit: "month" | "quarter" | "year") => ({
    key,
    unit,
  });
  it("takes the month before the quarter before the year", () => {
    expect(
      primaryDuty([d("a", "year"), d("b", "quarter"), d("c", "month")])?.key,
    ).toBe("c");
    expect(primaryDuty([d("a", "year"), d("b", "quarter")])?.key).toBe("b");
  });
  it("takes the first key when the unit is the same", () => {
    expect(primaryDuty([d("z", "month"), d("m", "month")])?.key).toBe("m");
  });
  it("gives null for no duty and accepts a desk duty list", () => {
    expect(primaryDuty([])).toBeNull();
    const kinds = [
      { key: "x", label: "X", unit: "year" as const, open_types: [] },
      { key: "y", label: "Y", unit: "month" as const, open_types: [] },
    ];
    expect(primaryDuty(kinds)?.label).toBe("Y");
  });
});
