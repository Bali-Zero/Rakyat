import type { MatchCandidate } from "@/lib/api/workspace/accounting.api";
import { rp } from "./fxDifference";

const reasons = [
  ["exact amount match", "Same amount"],
  ["exact remaining balance", "Same amount as what is left on the invoice"],
  [
    "matches amount net of PPh23",
    "Same amount less the tax the client keeps (PPh)",
  ],
  ["possible partial payment", "Less than the invoice"],
  ["transfer exceeds this invoice", "More than the invoice"],
  [
    "invoice number in bank memo",
    "The client wrote this invoice number on the transfer",
  ],
  [
    "payer matches the company on the invoice",
    "Paid by the company on the invoice",
  ],
  ["payer name ~ client", "Same name as the payer"],
  [
    "payer paid for this client before",
    "This payer paid for this client before",
  ],
  [
    "invoice issued after the bank transfer",
    "Invoice made after the money came",
  ],
  [
    "outside 60-day date window",
    "Invoice and transfer more than 60 days apart",
  ],
] as const;

// The matcher measures a part payment or an excess on what is still owed (matcher.py, due).
const LEFT = [
  ["possible partial payment", "Less than what is left on the invoice"],
  ["transfer exceeds this invoice", "More than what is left on the invoice"],
] as const;

// The matcher's band of a small difference, any cause (a bank fee, a rate): "FX difference −2.900".
// Every statement is in rupiah, so the reason says the amount, never "FX".
const SMALL_DIFFERENCE = /^FX difference ([+\u2212-])\s*(\d[\d.]*)/;
const NET_OF_TAX = "matches amount net of PPh23";

/**
 * The matcher's reason in plain words. With the candidate, the tax reason says the transfer's own
 * difference (what Confirm records as withheld tax), never the matcher's estimate, and on a partly
 * paid invoice a small difference, a part payment or an excess says it is measured on what is left.
 */
export function plainTransferReason(
  reason: string,
  candidate?: Pick<MatchCandidate, "amount_delta_idr" | "paid_idr">,
): string {
  const small = SMALL_DIFFERENCE.exec(reason);
  if (small) {
    const direction = small[1] === "+" ? "more" : "less";
    const referent = (candidate?.paid_idr ?? 0) > 0 ? " than what is left" : "";
    return `Rp ${small[2]} ${direction}${referent}: a small difference`;
  }
  const delta = candidate?.amount_delta_idr;
  if (
    reason.startsWith(NET_OF_TAX) &&
    typeof delta === "number" &&
    Number.isFinite(delta) &&
    delta < 0
  )
    return `${rp(-delta)} less: the tax the client keeps (PPh)`;
  const table =
    (candidate?.paid_idr ?? 0) > 0 ? [...LEFT, ...reasons] : reasons;
  return table.find(([prefix]) => reason.startsWith(prefix))?.[1] ?? reason;
}

/** The matcher's reasons that read the transfer as the invoice's amount: exact, net of PPh23, or inside the FX band (applied whole). */
const SAME_AMOUNT = [
  "exact amount match",
  "exact remaining balance",
  "matches amount net of PPh23",
  "FX difference",
] as const;

/** The matcher's reasons that tie the transfer to the client, not only to the amount. */
const TIES_TO_CLIENT = [
  "invoice number in bank memo",
  "payer matches the company on the invoice",
  "payer name ~ client",
  "payer paid for this client before",
] as const;

const anyStartsWith = (
  reasons: readonly string[],
  prefixes: readonly string[],
) =>
  reasons.some((reason) =>
    prefixes.some((prefix) => reason.startsWith(prefix)),
  );

export const isSameAmount = (reasons: readonly string[]) =>
  anyStartsWith(reasons, SAME_AMOUNT);

export const tiesToClient = (reasons: readonly string[]) =>
  anyStartsWith(reasons, TIES_TO_CLIENT);

/** What the row already says with the invoice's date and its distance from the transfer. */
const SAID_BY_THE_DATE = [
  "invoice issued after the bank transfer",
  "outside 60-day date window",
] as const;

export const isDateReason = (reason: string) =>
  anyStartsWith([reason], SAID_BY_THE_DATE);

/** The reason a "Same amount" heading already says. The matcher gives it up to Rp 1.000 apart. */
export const isExactAmount = (reason: string) =>
  reason.startsWith("exact amount match");
