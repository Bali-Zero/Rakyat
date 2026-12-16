import { describe, expect, it } from "vitest";

import { formatCapital, formatCapitalFull } from "./editorial-tokens";

// Owner 2026-12-07: amounts read "Rp 1.500.000", the short form says "jt",
// never K/M/B/T. The formatters keep non-breaking spaces; compare them as spaces.
const plain = (text: string | null) => text?.replace(/\u00a0/g, " ") ?? null;

describe("company capital amounts", () => {
  it("GUILT: the short capital says jt or miliar, never M/B/T", () => {
    expect(plain(formatCapital(10, 1_000_000))).toBe("Rp 10 jt");
    expect(plain(formatCapital(2_500, 1_000_000))).toBe("Rp 2,5 miliar");
    expect(plain(formatCapital(10_000, 1_000_000))).toBe("Rp 10 miliar");
    for (const shares of [1, 10, 999, 1_000, 25_000, 1_000_000]) {
      expect(formatCapital(shares, 1_000_000)).not.toMatch(/\d\s?[KMBT]\b/);
    }
  });

  it("GUILT: under a million the short capital is the full amount with dots, not commas", () => {
    expect(plain(formatCapital(5, 100_000))).toBe("Rp 500.000");
  });

  it("the full capital is written with dots", () => {
    expect(plain(formatCapitalFull(10_000, 1_000_000))).toBe(
      "Rp 10.000.000.000",
    );
    expect(plain(formatCapitalFull(5, 100_000))).toBe("Rp 500.000");
  });

  it("INNOCENCE: no shares, no capital", () => {
    expect(formatCapital(0, 1_000_000)).toBeNull();
    expect(formatCapitalFull(undefined, 1_000_000)).toBeNull();
  });
});
