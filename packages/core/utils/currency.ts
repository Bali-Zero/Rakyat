/**
 * Canonical IDR/USD formatters — the ONLY place money formatting lives.
 *
 * Two notations, used everywhere (owner 2026-12-07: "Rp 1.500.000" with dots,
 * and "jt" for the short form, never "M"):
 *  - formatIDR(n)        → "Rp 1.850.000"  (full, id-ID grouping) — detail
 *    views, invoices, payroll, tooltips.
 *  - formatIDRCompact(n) → "Rp 1,85 jt"    (juta / miliar)        — KPIs,
 *    stat chips, dense tables, chart axes. Under a million it is the full
 *    amount. Never K/M/B: "M" is a million in English and a miliar (a
 *    thousand million) in Indonesian, so "Rp 24M" reads two ways.
 */

const IDR_FORMATTER = new Intl.NumberFormat("id-ID", {
  style: "currency",
  currency: "IDR",
  minimumFractionDigits: 0,
  maximumFractionDigits: 0,
});

// The number of a short amount, id-ID: "45,2", "1.150".
const IDR_COMPACT_NUMBER = new Intl.NumberFormat("id-ID", {
  maximumFractionDigits: 2,
});

const JUTA = 1_000_000;
const MILIAR = 1_000_000_000;

const USD_FORMATTER = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 0,
  maximumFractionDigits: 2,
});

export function formatIDR(amount: number): string {
  return IDR_FORMATTER.format(amount);
}

/**
 * "Rp 45,2 jt", "Rp 1,15 miliar"; under a million the full "Rp 800.000".
 * Spaces are non-breaking, as in formatIDR, so a chip never splits "45,2 jt".
 */
export function formatIDRCompact(amount: number): string {
  const abs = Math.abs(amount);
  if (!(abs >= JUTA)) return formatIDR(amount);
  const sign = amount < 0 ? "-" : "";
  // The unit follows the rounded figure: 999.999.999 is "1 miliar", not "1.000 jt".
  const juta = Math.round((abs / JUTA) * 100) / 100;
  if (juta < 1000) return `${sign}Rp\u00a0${IDR_COMPACT_NUMBER.format(juta)}\u00a0jt`;
  return `${sign}Rp\u00a0${IDR_COMPACT_NUMBER.format(abs / MILIAR)}\u00a0miliar`;
}

export function formatUSD(amount: number): string {
  return USD_FORMATTER.format(amount);
}

export function formatCurrency(
  amount: number,
  currency: string = "IDR",
): string {
  if (currency === "USD") return formatUSD(amount);
  return formatIDR(amount);
}
