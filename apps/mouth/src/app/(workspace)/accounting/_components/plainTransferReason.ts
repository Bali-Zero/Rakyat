const reasons = [
  ["exact amount match", "Same amount"],
  ["exact remaining balance", "Same amount as what is left on the invoice"],
  [
    "matches amount net of PPh23",
    "Same amount less the 2% tax the client keeps (PPh 23)",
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

// The matcher's band of a small difference, any cause (a bank fee, a rate): "FX difference −2.900".
// Every statement is in rupiah, so the reason says the amount, never "FX".
const SMALL_DIFFERENCE = /^FX difference ([+\u2212-])\s*(\d[\d.]*)/;
// "matches amount net of PPh23 (withheld ~81,633 IDR)": the withheld tax, in Indonesian dots.
const WITHHELD = /^matches amount net of PPh23 \(withheld ~(\d[\d,]*) IDR\)/;

export function plainTransferReason(reason: string): string {
  const small = SMALL_DIFFERENCE.exec(reason);
  if (small)
    return `Rp ${small[2]} ${small[1] === "+" ? "more" : "less"}: a small difference`;
  const withheld = WITHHELD.exec(reason);
  if (withheld)
    return `Rp ${withheld[1].replace(/,/g, ".")} less: the client kept the 2% tax (PPh 23)`;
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
