/** My HR bonuses grouped by bonus month (WITA calendar month of awarded_at, as the bonus runs cut it) and by source. */

export interface BonusRow {
  id: number;
  practice_type_code: string;
  awarded_at: string;
  status: string;
  amount_idr: number;
}

export type BonusSource = "delivery" | "editorial" | "manual";
export type BonusMonthState = "paid" | "pending_review" | "waiting_payment";

export interface BonusSourceGroup {
  source: BonusSource;
  count: number;
  total_idr: number;
  rows: BonusRow[];
}

export interface BonusMonth {
  monthIso: string; // "YYYY-MM-01"
  total_idr: number;
  count: number; // counted rows only
  excluded_count: number;
  excluded_rows: BonusRow[];
  sources: BonusSourceGroup[];
  state: BonusMonthState;
}

// Same rule as the server (EXCLUDED_BONUS_STATUSES): never summed.
const EXCLUDED = new Set(["rejected", "reversed", "cancelled"]);
const SOURCE_ORDER: BonusSource[] = ["delivery", "editorial", "manual"];
const WITA_OFFSET_MS = 8 * 60 * 60 * 1000; // Asia/Makassar, UTC+8, no daylight saving

export function bonusSource(code: string | null | undefined): BonusSource {
  if (code === "manual") return "manual";
  return (code ?? "").startsWith("editorial_") ? "editorial" : "delivery";
}

export function bonusMonthIso(awardedAt: string): string {
  const t = Date.parse(awardedAt);
  if (Number.isNaN(t)) return "";
  return new Date(t + WITA_OFFSET_MS).toISOString().slice(0, 7) + "-01";
}

/** Months newest first; rows keep the order they arrive in (newest first) inside a source. */
export function groupBonusMonths(bonuses: BonusRow[]): BonusMonth[] {
  const byMonth = new Map<string, BonusRow[]>();
  for (const b of bonuses) {
    const m = bonusMonthIso(b.awarded_at);
    if (!m) continue;
    byMonth.set(m, [...(byMonth.get(m) ?? []), b]);
  }
  return [...byMonth.entries()]
    .sort(([a], [b]) => b.localeCompare(a))
    .map(([monthIso, rows]) => {
      const counted = rows.filter((r) => !EXCLUDED.has(r.status));
      const excluded_rows = rows.filter((r) => EXCLUDED.has(r.status));
      const sources = SOURCE_ORDER.map((source) => {
        const srows = counted.filter(
          (r) => bonusSource(r.practice_type_code) === source,
        );
        return {
          source,
          count: srows.length,
          total_idr: srows.reduce((s, r) => s + r.amount_idr, 0),
          rows: srows,
        };
      }).filter((g) => g.count > 0);
      const state: BonusMonthState = counted.some((r) => r.status === "pending")
        ? "pending_review"
        : counted.every((r) => r.status === "paid")
          ? "paid"
          : "waiting_payment";
      return {
        monthIso,
        total_idr: counted.reduce((s, r) => s + r.amount_idr, 0),
        count: counted.length,
        excluded_count: excluded_rows.length,
        excluded_rows,
        sources,
        state,
      };
    });
}
