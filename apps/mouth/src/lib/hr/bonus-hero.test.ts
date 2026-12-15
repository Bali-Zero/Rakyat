import { describe, expect, it } from "vitest";
import {
  diffBonus,
  formatRp,
  instantDigits,
  stepPath,
  summarizeBonuses,
} from "./bonus-hero";
import { groupBonusMonths, type BonusRow } from "./bonus-months";
import { bonusMonthLabel } from "./bonus-run-format";

// Thursday 4 Dec 2026, 11:00 WITA. Synthetic rows only.
const NOW = Date.UTC(2026, 11, 4, 3, 0);
const row = (
  id: number,
  awarded_at: string,
  amount_idr: number,
  status = "approved",
  practice_type_code = "VISA",
): BonusRow => ({ id, awarded_at, amount_idr, status, practice_type_code });

describe("summarizeBonuses", () => {
  it("counts an impact entry once in the same monthly total and tracks its payout", () => {
    const at = "2026-12-02T04:00:00Z";
    const impact = row(2, at, 70, "approved", "my_impact");
    const rows = [row(1, at, 15), impact];
    const approved = summarizeBonuses(rows, NOW);
    expect(approved.total).toBe(85);
    expect(approved.sources).toContainEqual({ source: "impact", total: 70 });
    expect(approved.approved).toBe(85);
    const paid = summarizeBonuses(
      [rows[0], { ...impact, status: "paid" }],
      NOW,
    );
    expect([paid.total, paid.approved, paid.paid]).toEqual([85, 15, 70]);
    expect(
      summarizeBonuses([rows[0], { ...impact, status: "reversed" }], NOW).total,
    ).toBe(15);
  });
  it("cuts the month on the WITA day, not the UTC one", () => {
    const s = summarizeBonuses(
      [
        row(1, "2026-11-30T23:30:00Z", 100_000), // 1 Dec 07:30 WITA
        row(2, "2026-11-30T15:30:00Z", 40_000), // 30 Nov 23:30 WITA
      ],
      NOW,
    );
    expect(s.total).toBe(100_000);
    expect(s.month).toBe("December");
    expect(s.previous?.line).toContain("November");
  });

  it("never counts rejected, reversed or cancelled rows", () => {
    const s = summarizeBonuses(
      [
        row(1, "2026-12-02T01:00:00Z", 100_000),
        row(2, "2026-12-02T01:00:00Z", 70_000, "rejected"),
        row(3, "2026-12-02T01:00:00Z", 30_000, "cancelled"),
        row(4, "2026-12-02T01:00:00Z", 20_000, "reversed"),
      ],
      NOW,
    );
    expect([s.total, s.rows.length]).toEqual([100_000, 1]);
  });

  it("builds a monotone cumulative series that ends at the total", () => {
    const s = summarizeBonuses(
      [
        row(1, "2026-12-01T01:00:00Z", 100_000),
        row(2, "2026-12-03T01:00:00Z", 5_000, "pending", "editorial_x"),
      ],
      NOW,
    );
    expect(s.series).toEqual([100_000, 100_000, 105_000, 105_000]);
    expect(s.series[s.series.length - 1]).toBe(s.total);
    expect(s.days).toBe(31);
    expect(stepPath(s, 320, 48).d.startsWith("M")).toBe(true);
    expect([s.approved, s.pending]).toEqual([100_000, 5_000]);
  });

  it("counts a future-dated award from today so the series ends at the total", () => {
    const s = summarizeBonuses(
      [
        row(1, "2026-12-01T01:00:00Z", 100_000),
        row(2, "2026-12-10T01:00:00Z", 50_000),
      ],
      NOW,
    );
    expect(s.total).toBe(150_000);
    expect(s.series[s.series.length - 1]).toBe(150_000);
  });

  it("names the digits that would roll against the change", () => {
    expect([...instantDigits(999, 1_000)].sort()).toEqual([0, 1, 2]);
    expect([...instantDigits(1_000, 999)].sort()).toEqual([0, 1, 2]);
    expect([...instantDigits(100, 200)]).toEqual([]);
    expect([...instantDigits(190, 200)]).toEqual([1]);
    expect([...instantDigits(5, 5)]).toEqual([]);
  });

  it("states the previous month: waiting, in review, paid, none", () => {
    const at = "2026-11-10T01:00:00Z";
    const line = (rows: BonusRow[]) =>
      summarizeBonuses(rows, NOW).previous?.line;
    expect(line([row(1, at, 200_000)])).toBe(
      "November · Rp 200.000 · awaiting the bonus run",
    );
    expect(line([row(1, at, 200_000), row(2, at, 50_000, "pending")])).toBe(
      "November · Rp 250.000 · awaiting the run, Rp 50.000 in review",
    );
    expect(line([row(2, at, 50_000, "pending")])).toBe(
      "November · Rp 50.000 · in review",
    );
    const paid = summarizeBonuses([row(1, at, 200_000, "paid")], NOW);
    expect(paid.previous).toEqual({
      paid: true,
      line: "November · Rp 200.000",
    });
    expect(line([])).toBeUndefined();
    // January: the previous year is not in the overview, the line is simply absent
    expect(summarizeBonuses([], Date.UTC(2027, 0, 5)).previous).toBeNull();
  });
});

describe("diffBonus", () => {
  const base = summarizeBonuses([row(1, "2026-12-01T01:00:00Z", 100_000)], NOW);
  const next = (rows: BonusRow[]) => summarizeBonuses(rows, NOW);

  it("names the source of one new row, counts several", () => {
    const one = next([
      row(1, "2026-12-01T01:00:00Z", 100_000),
      row(2, "2026-12-04T01:00:00Z", 100_000),
    ]);
    expect(diffBonus(base, one)).toEqual({
      delta: 100_000,
      big: true,
      tag: "+Rp 100.000 · Deliveries",
    });
    const three = next([
      row(1, "2026-12-01T01:00:00Z", 100_000),
      row(2, "2026-12-04T01:00:00Z", 10_000),
      row(3, "2026-12-04T01:00:00Z", 10_000),
      row(4, "2026-12-04T01:00:00Z", 10_000),
    ]);
    expect(diffBonus(base, three)?.tag).toBe("+Rp 30.000 · 3 items");
  });

  it("does not credit a source when a rejection netted into the same read", () => {
    const mixed = next([
      row(2, "2026-12-04T01:00:00Z", 80_000),
      row(1, "2026-12-01T01:00:00Z", 50_000, "rejected"),
    ]);
    // +80.000 delivery and the 100.000 row gone/rejected: the net is honest, the source is not claimed
    expect(diffBonus(base, mixed)?.tag).toBeNull();
    const up = next([
      row(1, "2026-12-01T01:00:00Z", 100_000),
      row(2, "2026-12-04T01:00:00Z", 80_000),
      row(3, "2026-12-02T01:00:00Z", 50_000, "rejected"),
    ]);
    expect(diffBonus(base, up)?.tag).toBe("+Rp 80.000 · Deliveries");
    // a positive net that the new row alone does not explain: 180.000 added, 100.000 rejected
    const net = next([
      row(1, "2026-12-01T01:00:00Z", 100_000, "rejected"),
      row(2, "2026-12-04T01:00:00Z", 180_000),
    ]);
    expect(diffBonus(base, net)?.tag).toBe("+Rp 80.000 · net of changes");
  });

  it("does not diff across a month rollover", () => {
    const jan = summarizeBonuses([], Date.UTC(2027, 0, 5));
    expect(diffBonus(base, jan)).toBeNull();
    const nextYearSameMonth = { ...base, year: base.year + 1, total: 1 };
    expect(diffBonus(base, nextYearSameMonth)).toBeNull();
  });

  it("keeps a small rise quiet and a decrease tagless", () => {
    const small = next([
      row(1, "2026-12-01T01:00:00Z", 100_000),
      row(2, "2026-12-04T01:00:00Z", 5_000, "pending", "editorial_x"),
    ]);
    expect(diffBonus(base, small)).toMatchObject({
      big: false,
      tag: "+Rp 5.000 · Editorial",
    });
    expect(diffBonus(small, base)).toMatchObject({ delta: -5_000, tag: null });
    expect(diffBonus(base, base)).toBeNull();
  });
});

describe("a January view", () => {
  it("shows last December with its waiting amount, not a year-less month", () => {
    const jan = Date.UTC(2027, 0, 3, 3, 0); // 3 Jan 2027, 11:00 WITA
    const s = summarizeBonuses(
      [
        row(1, "2026-12-10T04:00:00Z", 200_000, "approved"),
        row(2, "2026-12-11T04:00:00Z", 50_000, "pending"),
        row(3, "2027-01-02T04:00:00Z", 30_000),
      ],
      jan,
    );
    expect([s.month, s.year, s.total]).toEqual(["January", 2027, 30_000]);
    expect(s.previous).toEqual({
      paid: false,
      line: "December · Rp 250.000 · awaiting the run, Rp 50.000 in review",
    });
    expect(
      groupBonusMonths([row(4, "2026-12-10T04:00:00Z", 1)])[0].monthIso,
    ).toBe("2026-12-01");
    expect(bonusMonthLabel("2026-12-01")).toBe("December 2026");
  });
});

describe("formatRp", () => {
  it("is whole rupiah with dots, never compact", () => {
    expect(formatRp(1_850_000)).toBe("Rp 1.850.000");
    expect(formatRp(1_300_000)).not.toMatch(/jt|,/);
  });
});
