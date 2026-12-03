import { it, expect } from "vitest";
import { plainTransferReason } from "../_components/plainTransferReason";

it.each([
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
])("explains %s even with a backend suffix", (reason, expected) => {
  expect(plainTransferReason(reason + " (detail)")).toBe(expected);
});
it("preserves an unrecognised reason verbatim", () => {
  expect(plainTransferReason("Manual reference")).toBe("Manual reference");
});
