import { describe, expect, it } from "vitest";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";

/**
 * Amounts in kita read "Rp 1.500.000", and the short form "Rp 45,2 jt" (owner
 * 2026-12-07): never a hand-made K/M/B suffix. "Rp 24M" is 24 million in
 * English and 24 miliar in Indonesian. The one short form is formatIDRCompact
 * in @balizero/core; these folders may not build their own.
 */

const SRC = join(__dirname, "..", "..", "..", "..");
const FOLDERS = [
  "app/(workspace)/accounting",
  "app/(workspace)/hr",
  "app/(workspace)/clients",
  "app/(workspace)/process",
  "components/hr",
  "components/process",
];
// A figure divided and rounded, then a K/M/B/T letter: `${(v / 1e6).toFixed(1)}M`.
const HAND_SUFFIX = /toFixed\(\d\)\}\s?[KMBT]\b/;

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return name === "__tests__" ? [] : sources(path);
    return /\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name) ? [path] : [];
  });
}

describe("kita amounts: no hand-made K/M/B short form", () => {
  it("scans real files", () => {
    expect(FOLDERS.flatMap((f) => sources(join(SRC, f))).length).toBeGreaterThan(50);
  });

  it("builds no figure with a K, M, B or T suffix", () => {
    const found = FOLDERS.flatMap((f) => sources(join(SRC, f)))
      .filter((path) => HAND_SUFFIX.test(readFileSync(path, "utf8")))
      .map((path) => relative(SRC, path));
    expect(found).toEqual([]);
  });

  it("ticks both owner cash-out chart axes with the shared short form", () => {
    const charts = readFileSync(join(SRC, "components/hr/OwnerCashoutCharts.tsx"), "utf8");
    expect(charts.match(/tickFormatter=\{formatIDRCompact\}/g)).toHaveLength(2);
    expect(charts).not.toMatch(/function formatShort/);
  });

  it("gives the margin chart's amount axis room for a negative miliar", () => {
    const charts = readFileSync(join(SRC, "components/hr/OwnerCashoutCharts.tsx"), "utf8");
    const margin = charts.slice(charts.indexOf("function MarginTrendChart"), charts.indexOf("function TopVisaChart"));
    const yAxis = margin.slice(margin.indexOf("<YAxis"), margin.indexOf("/>", margin.indexOf("<YAxis")));
    expect(yAxis).toMatch(/tickFormatter=\{formatIDRCompact\}/);
    const width = Number(yAxis.match(/width=\{(\d+)\}/)?.[1] ?? 0);
    expect(width).toBeGreaterThanOrEqual(80);
  });
});
