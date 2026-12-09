import { describe, it, expect } from "vitest";
import { daysPhrase, deadlineDays, deadlineState } from "./deadline-days";

const at = (iso: string) => new Date(iso);

describe("deadlineDays (WITA calendar day)", () => {
  it("flips the day at 16:00Z (00:00 WITA), not at UTC midnight", () => {
    const due = "2026-12-11T00:00:00+00:00";
    expect(deadlineDays(due, at("2026-12-10T15:59:00Z"))).toBe(1);
    expect(deadlineDays(due, at("2026-12-10T16:00:00Z"))).toBe(0);
    expect(deadlineDays(due, at("2026-12-11T15:59:00Z"))).toBe(0);
    expect(deadlineDays(due, at("2026-12-11T16:00:00Z"))).toBe(-1);
  });

  it("reads a due instant on its own day as today late in the evening", () => {
    expect(
      deadlineDays("2026-12-10T00:00:00+00:00", at("2026-12-10T14:00:00Z")),
    ).toBe(0);
  });

  it("takes a date-only string as that calendar date", () => {
    expect(deadlineDays("2026-12-13", at("2026-12-10T04:00:00Z"))).toBe(3);
    expect(deadlineDays("2026-12-07", at("2026-12-10T04:00:00Z"))).toBe(-3);
  });

  it("returns null for missing or invalid input and never throws", () => {
    expect(deadlineDays(null)).toBeNull();
    expect(deadlineDays(undefined)).toBeNull();
    expect(deadlineDays("")).toBeNull();
    expect(deadlineDays("not-a-date")).toBeNull();
    expect(deadlineState("not-a-date")).toBeNull();
  });
});

describe("deadlineState / daysPhrase", () => {
  const now = at("2026-12-10T04:00:00Z");
  it("names the kind and gives an absolute count", () => {
    expect(deadlineState("2026-12-07", now)).toEqual({
      kind: "overdue",
      days: 3,
    });
    expect(deadlineState("2026-12-10", now)).toEqual({
      kind: "today",
      days: 0,
    });
    expect(deadlineState("2026-12-13", now)).toEqual({
      kind: "future",
      days: 3,
    });
  });
  it("pluralises", () => {
    expect(daysPhrase(1)).toBe("1 day");
    expect(daysPhrase(3)).toBe("3 days");
    expect(daysPhrase(0)).toBe("0 days");
  });
});
