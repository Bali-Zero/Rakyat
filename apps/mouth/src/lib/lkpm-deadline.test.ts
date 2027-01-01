import { describe, expect, it } from "vitest";
import { OSS_ADJUSTED_LKPM_DUE, lkpmDeadlineIso } from "./lkpm-deadline";

describe("lkpmDeadlineIso", () => {
  it("follows the 15th of the month after the quarter", () => {
    expect([1, 2, 3, 4].map((q) => lkpmDeadlineIso(q, 2027))).toEqual([
      "2027-04-15",
      "2027-07-15",
      "2027-10-15",
      "2028-01-15",
    ]);
    expect(lkpmDeadlineIso(4, 2025)).toBe("2026-01-15");
  });

  it("uses the date OSS announced for Q4 2026 only", () => {
    expect(lkpmDeadlineIso(4, 2026)).toBe("2027-01-10");
    expect(lkpmDeadlineIso(3, 2026)).toBe("2026-10-15");
  });

  it("every adjusted period replaces a real due date, inside the same month", () => {
    for (const [usual, announced] of Object.entries(OSS_ADJUSTED_LKPM_DUE)) {
      expect(usual).toMatch(/^\d{4}-(01|04|07|10)-15$/);
      expect(announced.slice(0, 7)).toBe(usual.slice(0, 7));
    }
  });
});
