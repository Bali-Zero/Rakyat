const reasons = [
  ["exact amount match", "Same amount"],
  ["exact remaining balance", "Same amount as what is left on the invoice"],
  [
    "matches amount net of PPh23",
    "Same amount after the 2% tax the client withholds",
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
    "Invoice issued after the transfer",
  ],
  ["outside 60-day date window", "More than 60 days apart"],
] as const;

export function plainTransferReason(reason: string): string {
  return reasons.find(([prefix]) => reason.startsWith(prefix))?.[1] ?? reason;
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
