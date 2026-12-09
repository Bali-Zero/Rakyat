/**
 * The periods a practice holds: the read of `/api/crm/practices/{id}/periods`, and the body every
 * write of that path answers with, plus the words and the options the practice page draws from it.
 *
 * The parser is strict about every field the page reads and ignores keys it does not know, so a
 * later version of the API can add keys without breaking this one.
 */
import { workDayOf } from "@/lib/format/work-day";

export type PeriodUnit = "month" | "quarter" | "year";

export interface PeriodClaim {
  id: number;
  company_id: number;
  company_name: string;
  duty_key: string;
  duty_label: string;
  unit: PeriodUnit;
  period_key: string;
  live: boolean;
  discharged_on: string | null;
  discharge_references: string[] | null;
  released_at: string | null;
}

export interface PeriodDuty {
  key: string;
  label: string;
  unit: PeriodUnit;
}

export interface PracticePeriodsRead {
  /** Every claim of the practice, the released ones too. */
  claims: PeriodClaim[];
  /** The duties the type of the practice may claim; empty for a type that claims none. */
  duties: PeriodDuty[];
}

export type PracticeState = "open" | "done" | "cancelled";

/** Smallest unit first: the order that decides which duty of a bundle is the primary one. */
export const UNIT_ORDER: readonly PeriodUnit[] = ["month", "quarter", "year"];

/** The primary duty: the one of the smallest unit (then by key); null for no duty. */
export function primaryDuty<T extends { key: string; unit: PeriodUnit }>(
  duties: readonly T[],
): T | null {
  return (
    [...duties].sort(
      (a, b) =>
        UNIT_ORDER.indexOf(a.unit) - UNIT_ORDER.indexOf(b.unit) ||
        a.key.localeCompare(b.key),
    )[0] ?? null
  );
}

const KEY_OF: Record<PeriodUnit, RegExp> = {
  month: /^\d{4}-(0[1-9]|1[0-2])$/,
  quarter: /^\d{4}-Q[1-4]$/,
  year: /^FY\d{4}$/,
};

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isId(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value);
}

function isUnit(value: unknown): value is PeriodUnit {
  return typeof value === "string" && UNIT_ORDER.includes(value as PeriodUnit);
}

function isTextOrNull(value: unknown): value is string | null {
  return value === null || typeof value === "string";
}

/** A real calendar day, "YYYY-MM-DD": what a day drawer can draw without throwing. */
export function isDay(value: unknown): value is string {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    return false;
  }
  const [y, m, d] = value.split("-").map(Number);
  const at = new Date(Date.UTC(y, m - 1, d));
  return (
    at.getUTCFullYear() === y &&
    at.getUTCMonth() === m - 1 &&
    at.getUTCDate() === d
  );
}

/** The unit a period key is written in, or null when it is none of the three shapes. */
export function unitOfKey(key: string): PeriodUnit | null {
  return UNIT_ORDER.find((unit) => KEY_OF[unit].test(key)) ?? null;
}

function isClaim(entry: unknown): entry is PeriodClaim {
  if (!isPlainObject(entry)) return false;
  return (
    isId(entry.id) &&
    isId(entry.company_id) &&
    typeof entry.company_name === "string" &&
    typeof entry.duty_key === "string" &&
    typeof entry.duty_label === "string" &&
    isUnit(entry.unit) &&
    typeof entry.period_key === "string" &&
    unitOfKey(entry.period_key) === entry.unit &&
    typeof entry.live === "boolean" &&
    (entry.discharged_on === null || isDay(entry.discharged_on)) &&
    (entry.discharge_references === null ||
      (Array.isArray(entry.discharge_references) &&
        entry.discharge_references.every((r) => typeof r === "string"))) &&
    isTextOrNull(entry.released_at)
  );
}

function isDuty(entry: unknown): entry is PeriodDuty {
  if (!isPlainObject(entry)) return false;
  return (
    typeof entry.key === "string" &&
    typeof entry.label === "string" &&
    isUnit(entry.unit)
  );
}

/** The read, or null when the body is not the shape above. Unknown extra keys are ignored. */
export function parsePracticePeriodsRead(
  raw: unknown,
): PracticePeriodsRead | null {
  if (!isPlainObject(raw)) return null;
  const { claims, duties } = raw;
  if (!Array.isArray(claims) || !claims.every(isClaim)) return null;
  if (!Array.isArray(duties) || !duties.every(isDuty)) return null;
  if (new Set(claims.map((c) => c.id)).size !== claims.length) return null;
  const live = claims
    .filter((c) => c.live)
    .map((c) => `${c.duty_key}|${c.period_key}`);
  if (new Set(live).size !== live.length) return null;
  return { claims, duties };
}

const monthYear = new Intl.DateTimeFormat("en-GB", {
  month: "long",
  year: "numeric",
  timeZone: "UTC",
});

/** "2026-11" becomes "November 2026"; a quarter or a fiscal year is its key (as the desk says it). */
export function periodLabel(key: string): string {
  if (!KEY_OF.month.test(key)) return key;
  const [y, m] = key.split("-").map(Number);
  return monthYear.format(new Date(Date.UTC(y, m - 1, 1)));
}

/** The `YYYY-MM` month, in Bali, of an instant written with an explicit zone; else null. */
export function monthOfInstant(
  instant: string | null | undefined,
): string | null {
  if (typeof instant !== "string" || !/(Z|[+-]\d{2}:?\d{2})$/i.test(instant)) {
    return null;
  }
  const at = new Date(instant);
  return Number.isNaN(at.getTime()) ? null : workDayOf(at).slice(0, 7);
}

const pad = (n: number) => String(n).padStart(2, "0");

/**
 * The keys a person may choose for a unit, ascending. `today` is a work day; `extra` is a month
 * kept in the list when it is older than the window; `held` are the keys already live on the duty.
 */
export function periodOptions(
  unit: PeriodUnit,
  today: string,
  extra: string | null = null,
  held: readonly string[] = [],
): string[] {
  const year = Number(today.slice(0, 4));
  const month = Number(today.slice(5, 7));
  let keys: string[] = [];
  if (unit === "month") {
    keys = Array.from({ length: 13 }, (_, i) => {
      const at = new Date(Date.UTC(year, month - 1 - 12 + i, 1));
      return `${at.getUTCFullYear()}-${pad(at.getUTCMonth() + 1)}`;
    });
    if (extra && KEY_OF.month.test(extra) && extra < keys[0])
      keys.unshift(extra);
  } else if (unit === "quarter") {
    for (let y = year - 1; y <= year + 1; y++) {
      for (let q = 1; q <= 4; q++) keys.push(`${y}-Q${q}`);
    }
  } else {
    keys = [year - 2, year - 1, year, year + 1].map((y) => `FY${y}`);
  }
  return keys.filter((key) => !held.includes(key));
}

/** The backend's rule, not the board's: only `completed` is done, only `cancelled` is cancelled. */
export function practiceState(
  status: string | null | undefined,
): PracticeState {
  const value = (status ?? "").trim().toLowerCase();
  if (value === "completed") return "done";
  if (value === "cancelled" || value === "canceled") return "cancelled";
  return "open";
}
