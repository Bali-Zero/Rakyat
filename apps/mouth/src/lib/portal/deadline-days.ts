/**
 * Day arithmetic for portal deadlines on ONE basis: the Asia/Makassar (WITA,
 * UTC+8, no DST) calendar day, the same convention as DeadlineBadge and
 * lib/format/work-day. Backend due dates arrive as `YYYY-MM-DDT00:00:00+00:00`
 * (08:00 WITA, same calendar date); a bare `YYYY-MM-DD` is that date as is.
 */

const WITA_OFFSET_MS = 8 * 3600_000;
const DAY_MS = 86400000;
const DATE_ONLY = /^(\d{4})-(\d{2})-(\d{2})$/;

export type DeadlineKind = "overdue" | "today" | "future";

function witaDayNumber(value: string | Date): number | null {
  if (typeof value === "string") {
    const m = DATE_ONLY.exec(value);
    if (m) return Date.UTC(+m[1], +m[2] - 1, +m[3]) / DAY_MS;
  }
  const t = (value instanceof Date ? value : new Date(value)).getTime();
  if (Number.isNaN(t)) return null;
  return Math.floor((t + WITA_OFFSET_MS) / DAY_MS);
}

/** WITA calendar days from today to `due` (negative = past); null if invalid. */
export function deadlineDays(
  due: string | Date | null | undefined,
  now: Date = new Date(),
): number | null {
  if (due === null || due === undefined || due === "") return null;
  const target = witaDayNumber(due);
  const today = witaDayNumber(now);
  if (target === null || today === null) return null;
  return target - today;
}

export function deadlineState(
  due: string | Date | null | undefined,
  now?: Date,
): { kind: DeadlineKind; days: number } | null {
  const d = deadlineDays(due, now);
  if (d === null) return null;
  return {
    kind: d < 0 ? "overdue" : d === 0 ? "today" : "future",
    days: Math.abs(d),
  };
}

export function daysPhrase(n: number): string {
  return n === 1 ? "1 day" : `${n} days`;
}
