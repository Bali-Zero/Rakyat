/**
 * LKPM filing deadlines, in one place for the public tax calendar and the
 * client portal.
 *
 * Usual rule: the 15th of April, July, October and January (Permen
 * Investasi/BKPM 5/2025 art. 286(5)). Art. 286(7), as amended by Permen 7/2026,
 * lets OSS adjust a single period by official notice. Each adjusted period is
 * listed here by its usual due date; every other period keeps the rule.
 */
export const OSS_ADJUSTED_LKPM_DUE: Readonly<Record<string, string>> = {
  // Q4 2026 and Semester II 2026: filed from 1 to 10 January 2027. OSS notice
  // of 14 December 2026:
  // https://oss.go.id/id/pengumuman/penyampaian-lkpm-triwulan-iv-dan-semester-ii-tahun-2026
  "2027-01-15": "2027-01-10",
};

/** Due [month, day] of each quarter; Q4 falls in January of the next year. */
const USUAL_DUE: Readonly<Record<number, readonly [number, number]>> = {
  1: [4, 15],
  2: [7, 15],
  3: [10, 15],
  4: [1, 15],
};

/** Due date (YYYY-MM-DD) of quarter `q` (1–4) of `year`. */
export function lkpmDeadlineIso(q: number, year: number): string {
  const [month, day] = USUAL_DUE[q];
  const dueYear = q === 4 ? year + 1 : year;
  const usual = `${dueYear}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
  return OSS_ADJUSTED_LKPM_DUE[usual] ?? usual;
}
