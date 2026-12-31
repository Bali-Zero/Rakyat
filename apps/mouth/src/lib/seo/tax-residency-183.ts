export interface StayPeriod {
  id: string;
  start: string;
  end: string;
  label?: string;
}

export interface DomicileSignals {
  holdsKitasOrKitap: boolean;
  hasPermanentHomeOrLongLease: boolean;
  hasIndonesiaWorkOrFamilyTies: boolean;
}

export interface ResidencyCalculation {
  totalUniqueDays: number;
  peakRolling12MonthDays: number;
  peakWindowStart: string | null;
  peakWindowEnd: string | null;
  triggeredByPresence: boolean;
  daysRemainingBeforeTrigger: number;
  domicileReviewRecommended: boolean;
  status: "spdn-presence" | "spdn-domicile-review" | "spln-below-threshold";
  validPeriodCount: number;
}

const ISO_DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/;
const MS_PER_DAY = 86_400_000;
export const INDONESIA_PRESENCE_THRESHOLD_DAYS = 183;

function parseIsoUtc(iso: string): number | null {
  const m = ISO_DATE_RE.exec(iso.trim());
  if (!m) return null;
  const [y, mo, d] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const ms = Date.UTC(y, mo - 1, d);
  const dt = new Date(ms);
  return dt.getUTCFullYear() === y && dt.getUTCMonth() === mo - 1 && dt.getUTCDate() === d ? ms : null;
}

function rolling12MonthWindowEnd(startMs: number): number {
  const dt = new Date(startMs);
  const nextYear = dt.getUTCFullYear() + 1;
  const month = dt.getUTCMonth();
  const nextSameDay = Date.UTC(nextYear, month, dt.getUTCDate());
  if (new Date(nextSameDay).getUTCMonth() !== month) return Date.UTC(nextYear, month + 1, 0);
  return nextSameDay - MS_PER_DAY;
}

/**
 * Physical-presence residency under UU PPh Pasal 2(3)(a) (UU 7/2021 & UU 6/2023)
 * and PER-23/PJ/2025: strictly MORE THAN 183 days (>183, i.e. Day 184+) within
 * any rolling 12-month period triggers SPDN by physical presence.
 */
export function calculateIndonesiaTaxResidency(
  periods: readonly StayPeriod[],
  signals: DomicileSignals,
): ResidencyCalculation {
  const daySet = new Set<number>();
  let validPeriodCount = 0;
  for (const period of periods) {
    const startMs = parseIsoUtc(period.start);
    const endMs = parseIsoUtc(period.end);
    if (startMs === null || endMs === null || endMs < startMs || (endMs - startMs) / MS_PER_DAY > 3660) continue;
    validPeriodCount += 1;
    for (let ms = startMs; ms <= endMs; ms += MS_PER_DAY) daySet.add(ms);
  }
  const sortedDays = Array.from(daySet).sort((a, b) => a - b);
  let peakDays = 0;
  let peakStart: number | null = null;
  let peakEnd: number | null = null;
  let right = 0;
  for (let left = 0; left < sortedDays.length; left += 1) {
    const winStart = sortedDays[left];
    const winEnd = rolling12MonthWindowEnd(winStart);
    while (right < sortedDays.length && sortedDays[right] <= winEnd) right += 1;
    const count = right - left;
    if (count > peakDays) {
      peakDays = count;
      peakStart = winStart;
      peakEnd = winEnd;
    }
  }
  const triggeredByPresence = peakDays > INDONESIA_PRESENCE_THRESHOLD_DAYS;
  const domicileReviewRecommended =
    signals.holdsKitasOrKitap || signals.hasPermanentHomeOrLongLease || signals.hasIndonesiaWorkOrFamilyTies;
  const status: ResidencyCalculation["status"] = triggeredByPresence
    ? "spdn-presence"
    : domicileReviewRecommended
      ? "spdn-domicile-review"
      : "spln-below-threshold";
  return {
    totalUniqueDays: sortedDays.length,
    peakRolling12MonthDays: peakDays,
    peakWindowStart: peakStart !== null ? new Date(peakStart).toISOString().slice(0, 10) : null,
    peakWindowEnd: peakEnd !== null ? new Date(peakEnd).toISOString().slice(0, 10) : null,
    triggeredByPresence,
    daysRemainingBeforeTrigger: Math.max(0, INDONESIA_PRESENCE_THRESHOLD_DAYS - peakDays),
    domicileReviewRecommended,
    status,
    validPeriodCount,
  };
}
