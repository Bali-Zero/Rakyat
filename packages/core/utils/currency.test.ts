import { describe, it, expect } from "vitest";
import {
  formatIDR,
  formatIDRCompact,
  formatUSD,
  formatCurrency,
} from "./currency";

// id-ID currency output uses a non-breaking space between "Rp" and digits.
const nbsp = (s: string) => s.replace(/ /g, " ");

describe("formatIDR (full)", () => {
  it("formats with id-ID grouping and no decimals", () => {
    expect(nbsp(formatIDR(1_850_000))).toBe("Rp 1.850.000");
    expect(nbsp(formatIDR(0))).toBe("Rp 0");
    expect(nbsp(formatIDR(1_481))).toBe("Rp 1.481");
  });
});

describe("formatIDRCompact", () => {
  it("writes juta as jt and miliar in full, with id-ID digits (owner 2026-12-07)", () => {
    expect(nbsp(formatIDRCompact(45_200_000))).toBe("Rp 45,2 jt");
    expect(nbsp(formatIDRCompact(2_000_000))).toBe("Rp 2 jt");
    expect(nbsp(formatIDRCompact(1_000_000))).toBe("Rp 1 jt");
    expect(nbsp(formatIDRCompact(24_350_000))).toBe("Rp 24,35 jt");
    expect(nbsp(formatIDRCompact(1_150_000_000))).toBe("Rp 1,15 miliar");
    expect(nbsp(formatIDRCompact(-1_500_000))).toBe("-Rp 1,5 jt");
  });

  it("shows an amount under a million in full, as formatIDR does", () => {
    expect(nbsp(formatIDRCompact(800_000))).toBe("Rp 800.000");
    expect(nbsp(formatIDRCompact(999_999))).toBe("Rp 999.999");
    expect(nbsp(formatIDRCompact(0))).toBe("Rp 0");
    expect(formatIDRCompact(800_000)).toBe(formatIDR(800_000));
  });

  it("names the unit of the rounded figure: 999.999.999 is 1 miliar, not 1.000 jt", () => {
    expect(nbsp(formatIDRCompact(999_999_999))).toBe("Rp 1 miliar");
    expect(nbsp(formatIDRCompact(999_994_999))).toBe("Rp 999,99 jt");
  });

  it("never writes K, M or B after a figure, and never splits figure and unit", () => {
    for (const n of [1, 999, 1_000, 800_000, 1_000_000, 45_200_000, 999_999_999, 1_150_000_000, 7e12, -24_000_000]) {
      const out = formatIDRCompact(n);
      expect(out).not.toMatch(/\d\s?[KMBT]\b/u);
      expect(out).not.toMatch(/\d (jt|miliar)/u);
    }
  });
});

describe("formatUSD / formatCurrency", () => {
  it("formats USD", () => {
    expect(formatUSD(1500)).toBe("$1,500");
  });

  it("routes by currency code, defaulting to IDR", () => {
    expect(formatCurrency(1500, "USD")).toBe("$1,500");
    expect(nbsp(formatCurrency(1500))).toBe("Rp 1.500");
  });
});
