import { describe, expect, it } from "vitest";
import { groupBonusMonths, type BonusRow } from "./bonus-months";

let n = 0;
const row = (
  code: string,
  at: string,
  status = "approved",
  amount = 1000,
): BonusRow => ({
  id: ++n,
  practice_type_code: code,
  awarded_at: at,
  status,
  amount_idr: amount,
});

describe("groupBonusMonths", () => {
  it("maps codes to sources", () => {
    const [m] = groupBonusMonths([
      row("editorial_article", "2026-11-10T01:00:00Z"),
      row("editorial_carousel", "2026-11-10T02:00:00Z"),
      row("manual", "2026-11-10T03:00:00Z"),
      row("VISA", "2026-11-10T04:00:00Z"),
    ]);
    expect(m.sources.map((s) => [s.source, s.count])).toEqual([
      ["delivery", 1],
      ["editorial", 2],
      ["manual", 1],
    ]);
    expect(m.total_idr).toBe(4000);
  });

  it("cuts months in WITA", () => {
    const months = groupBonusMonths([
      row("VISA", "2026-11-30T16:30:00Z"),
      row("VISA", "2026-11-30T15:59:00Z"),
    ]);
    expect(months.map((x) => [x.monthIso, x.count])).toEqual([
      ["2026-12-01", 1],
      ["2026-11-01", 1],
    ]);
  });

  it("counts but does not sum rejected, reversed, cancelled", () => {
    const [m] = groupBonusMonths([
      row("VISA", "2026-11-10T01:00:00Z", "approved", 700),
      row("VISA", "2026-11-10T01:00:00Z", "rejected", 100),
      row("VISA", "2026-11-10T01:00:00Z", "reversed", 100),
      row("VISA", "2026-11-10T01:00:00Z", "cancelled", 100),
    ]);
    expect(m.total_idr).toBe(700);
    expect(m.count).toBe(1);
    expect(m.excluded_count).toBe(3);
  });

  it("derives the state", () => {
    const at = "2026-11-10T01:00:00Z";
    const st = (...s: string[]) =>
      groupBonusMonths(s.map((x) => row("VISA", at, x)))[0].state;
    expect(st("paid", "paid")).toBe("paid");
    expect(st("paid", "pending", "approved")).toBe("pending_review");
    expect(st("paid", "approved")).toBe("waiting_payment");
  });

  it("orders months newest first", () => {
    const months = groupBonusMonths([
      row("VISA", "2026-09-10T01:00:00Z"),
      row("VISA", "2026-11-10T01:00:00Z"),
      row("VISA", "2026-10-10T01:00:00Z"),
    ]);
    expect(months.map((x) => x.monthIso)).toEqual([
      "2026-11-01",
      "2026-10-01",
      "2026-09-01",
    ]);
  });
  it("exposes the unpaid figures of a partly paid month, never the paid rows", () => {
    const at = "2026-10-10T01:00:00Z";
    const [m] = groupBonusMonths([
      row("VISA", at, "paid", 4000),
      row("VISA", at, "approved", 500),
      row("VISA", at, "pending", 200),
    ]);
    expect(m.total_idr).toBe(4700);
    expect(m.approved_unpaid_idr).toBe(500);
    expect(m.pending_idr).toBe(200);
  });

  it("gives a month with nothing counted the state none", () => {
    const [m] = groupBonusMonths([
      row("VISA", "2026-11-10T01:00:00Z", "rejected"),
      row("VISA", "2026-11-10T01:00:00Z", "Reversed"),
    ]);
    expect(m.count).toBe(0);
    expect(m.excluded_count).toBe(2);
    expect(m.state).toBe("none");
  });
});
