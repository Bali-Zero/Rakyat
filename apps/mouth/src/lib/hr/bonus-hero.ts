/** The live monthly-bonus plate: pure logic over the grouping the bonus desk already uses. */
import {
  groupBonusMonths,
  type BonusRow,
  type BonusSource,
} from "./bonus-months";

const WITA_MS = 8 * 3600_000;
/** A rise of at least this much earns the dip and the light sweep. */
export const BIG_DELTA_IDR = 50_000;
export const SOURCE_LABEL: Record<BonusSource, string> = {
  delivery: "Deliveries",
  editorial: "Editorial",
  manual: "Manual",
  impact: "My impact",
};

export interface BonusSummary {
  month: string; // English month name, WITA
  year: number;
  total: number;
  approved: number;
  pending: number;
  paid: number;
  sources: { source: BonusSource; total: number }[];
  rows: { id: number; amount: number; source: BonusSource }[];
  days: number; // days in the WITA month
  series: number[]; // cumulative counted rupiah, day 1..today (WITA)
  previous: { paid: boolean; line: string } | null;
}

/** "Rp 1.850.000": whole rupiah, never compact. */
export const formatRp = (n: number) =>
  `Rp ${Math.round(n).toLocaleString("id-ID", { notation: "standard" })}`;

const name = (y: number, m: number) =>
  new Date(Date.UTC(y, m - 1)).toLocaleDateString("en-GB", {
    month: "long",
    timeZone: "UTC",
  });
const key = (y: number, m: number) => `${y}-${String(m).padStart(2, "0")}-01`;

export function summarizeBonuses(
  bonuses: BonusRow[],
  now: number,
): BonusSummary {
  const t = new Date(now + WITA_MS);
  const [y, m, today] = [
    t.getUTCFullYear(),
    t.getUTCMonth() + 1,
    t.getUTCDate(),
  ];
  const [py, pm] = m === 1 ? [y - 1, 12] : [y, m - 1];
  const months = groupBonusMonths(bonuses);
  const cur = months.find((x) => x.monthIso === key(y, m));
  const old = months.find((x) => x.monthIso === key(py, pm));
  const rows = (cur?.sources ?? []).flatMap((g) =>
    g.rows.map((r) => ({ ...r, source: g.source })),
  );
  const perDay = new Array<number>(today).fill(0);
  for (const r of rows) {
    const day = new Date(Date.parse(r.awarded_at) + WITA_MS).getUTCDate();
    perDay[Math.min(day, today) - 1] += r.amount_idr; // a future-dated award counts from today
  }
  let run = 0;
  const done = old?.state === "paid";
  const open = old ? old.approved_unpaid_idr + old.pending_idr : 0;
  const waitText = !old?.pending_idr
    ? "awaiting the bonus run"
    : old.approved_unpaid_idr
      ? `awaiting the run, ${formatRp(old.pending_idr)} in review`
      : "in review";
  return {
    month: name(y, m),
    year: y,
    total: cur?.total_idr ?? 0,
    approved: cur?.approved_unpaid_idr ?? 0,
    pending: cur?.pending_idr ?? 0,
    paid: rows
      .filter((r) => (r.status ?? "").toLowerCase() === "paid")
      .reduce((s, r) => s + r.amount_idr, 0),
    sources: (cur?.sources ?? []).map((g) => ({
      source: g.source,
      total: g.total_idr,
    })),
    rows: rows.map((r) => ({
      id: r.id,
      amount: r.amount_idr,
      source: r.source,
    })),
    days: new Date(Date.UTC(y, m, 0)).getUTCDate(),
    series: perDay.map((v) => (run += v)),
    previous:
      old && old.state !== "none"
        ? {
            paid: done,
            line: done
              ? `${name(py, pm)} · ${formatRp(old.total_idr)}`
              : `${name(py, pm)} · ${formatRp(open)} · ${waitText}`,
          }
        : null,
  };
}

/** Places from the right whose digit would roll against the change (carry up, borrow down): they swap. */
export function instantDigits(from: number, to: number) {
  const [a, b] = [from, to].map((n) => String(Math.round(Math.abs(n))));
  const out = new Set<number>();
  for (let p = 0; p < Math.min(a.length, b.length); p++) {
    const [x, y] = [+a[a.length - 1 - p], +b[b.length - 1 - p]];
    if (to > from ? y < x : to < from && y > x) out.add(p);
  }
  return out;
}

/** What changed between two server answers; null when the total did not move. */
export function diffBonus(a: BonusSummary, b: BonusSummary) {
  if (a.month !== b.month || a.year !== b.year) return null; // a rollover is not a change
  const delta = b.total - a.total;
  if (delta === 0) return null;
  const known = new Set(a.rows.map((r) => r.id));
  const fresh = b.rows.filter((r) => !known.has(r.id));
  const added = fresh.reduce((n, r) => n + r.amount, 0);
  // the new rows name the change only when they account for all of it (else a rejection netted in)
  const what =
    fresh.length && added !== delta
      ? "net of changes"
      : fresh.length > 1
        ? `${fresh.length} items`
        : fresh[0] && SOURCE_LABEL[fresh[0].source];
  const tag =
    delta > 0 ? `+${formatRp(delta)}${what ? ` · ${what}` : ""}` : null;
  return { delta, big: delta >= BIG_DELTA_IDR, tag };
}

/** Step path (+ its closed area) of the cumulative line in a w x h box, to today only, with its tip. */
export function stepPath(s: BonusSummary, w: number, h: number) {
  const x = (d: number) => ((d - 1) / Math.max(s.days - 1, 1)) * w;
  const y = (v: number) => h - 6 - (v / Math.max(s.total, 1)) * (h - 12);
  const end = s.series.length;
  const d = s.series.reduce(
    (p, v, i) => `${p} H${x(i + 1)} V${y(v)}`,
    `M${x(1)} ${y(0)}`,
  );
  return {
    d,
    area: `${d} V${h} H0 Z`,
    x: x(end),
    y: y(s.series[end - 1] ?? 0),
  };
}
