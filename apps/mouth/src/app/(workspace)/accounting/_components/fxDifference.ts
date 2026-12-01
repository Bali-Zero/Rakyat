import type { MatchCandidate } from "@/lib/api/workspace/accounting.api";

/** The rounding zone the backend treats as an exact match. */
export const EXACT_TOLERANCE_IDR = 1_000;

/** The band of a candidate: the backend sends it, an older backend does not. */
export function fxTolerance(
  candidate: Pick<MatchCandidate, "fx_tolerance_idr">,
) {
  return candidate.fx_tolerance_idr ?? EXACT_TOLERANCE_IDR;
}

/** Rp 1.459 (Indonesian thousand dots). */
export function rp(value: number): string {
  return `Rp ${Math.abs(Math.round(value)).toLocaleString("id-ID")}`;
}

/** "+Rp 1.459" / "−Rp 12.000". */
export function signedRp(value: number): string {
  return `${value < 0 ? "\u2212" : "+"}${rp(value)}`;
}

/**
 * The difference between a transfer and what an invoice still asks, when it is an exchange-rate
 * or bank-charge difference: more than the rounding zone, inside the candidate's band. A transfer
 * net of PPh23 withholding is the withholding's, never this one.
 */
export function fxDifference(
  transferIdr: number,
  candidate: MatchCandidate,
): number | null {
  if (candidate.likely_withheld) return null;
  const paid = candidate.paid_idr ?? 0;
  const balance = candidate.balance_idr ?? candidate.invoice_amount_idr - paid;
  const delta = transferIdr - balance;
  const size = Math.abs(delta);
  return size > EXACT_TOLERANCE_IDR && size <= fxTolerance(candidate)
    ? delta
    : null;
}
