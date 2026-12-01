import { formatIDR } from "@balizero/core/utils";
import type { OwnerAgentRow } from "@/types/owner-cashout";

/** The plain reasons a row is flagged, in words. */
export function flagReasons(row: OwnerAgentRow): string[] {
  const reasons: string[] = [];
  if (row.negative_margin) reasons.push("Margin below zero");
  if (row.sheet_differs)
    reasons.push(
      `The sheet says ${formatIDR(row.sheet_margin_idr)}, the numbers give ${formatIDR(row.margin_idr)}`,
    );
  if (row.pnbp_unusual && row.usual_pnbp_idr !== null)
    reasons.push(
      `PNBP ${formatIDR(row.pnbp_idr)}, usually ${formatIDR(row.usual_pnbp_idr)} for this service`,
    );
  return reasons;
}
