/** My HR bonuses grouped by bonus month (WITA calendar month of awarded_at, as the bonus runs cut it) and by source. */

export interface BonusRow {
  id: number;
  practice_type_code: string;
  awarded_at: string;
  status: string;
  amount_idr: number;
}

export type BonusSource = "delivery" | "editorial" | "manual" | "impact";
export type BonusMonthState =
  "paid" | "pending_review" | "waiting_payment" | "none";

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
  approved_unpaid_idr: number; // counted rows approved, not yet paid
  pending_idr: number; // counted rows still in review
  excluded_count: number;
  excluded_rows: BonusRow[];
  sources: BonusSourceGroup[];
  state: BonusMonthState;
}

// Same rule as the server (EXCLUDED_BONUS_STATUSES): never summed.
const EXCLUDED = new Set(["rejected", "reversed", "cancelled"]);
const SOURCE_ORDER: BonusSource[] = [
  "delivery",
  "editorial",
  "manual",
  "impact",
];
const WITA_OFFSET_MS = 8 * 60 * 60 * 1000; // Asia/Makassar, UTC+8, no daylight saving

export function bonusSource(code: string | null | undefined): BonusSource {
  if (code === "my_impact") return "impact";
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
    const list = byMonth.get(m);
    if (list) list.push(b);
    else byMonth.set(m, [b]);
  }
  return [...byMonth.entries()]
    .sort(([a], [b]) => b.localeCompare(a))
    .map(([monthIso, rows]) => {
      const st = (r: BonusRow) => (r.status ?? "").toLowerCase();
      const counted = rows.filter((r) => !EXCLUDED.has(st(r)));
      const excluded_rows = rows.filter((r) => EXCLUDED.has(st(r)));
      const sumOf = (status: string) =>
        counted
          .filter((r) => st(r) === status)
          .reduce((s, r) => s + r.amount_idr, 0);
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
      const state: BonusMonthState =
        counted.length === 0
          ? "none"
          : counted.some((r) => st(r) === "pending")
            ? "pending_review"
            : counted.every((r) => st(r) === "paid")
              ? "paid"
              : "waiting_payment";
      return {
        monthIso,
        total_idr: counted.reduce((s, r) => s + r.amount_idr, 0),
        count: counted.length,
        approved_unpaid_idr: sumOf("approved"),
        pending_idr: sumOf("pending"),
        excluded_count: excluded_rows.length,
        excluded_rows,
        sources,
        state,
      };
    });
}
