import { it, expect } from "vitest";
import { plainTransferReason } from "../_components/plainTransferReason";

it.each([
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
])("explains %s even with a backend suffix", (reason, expected) => {
  expect(plainTransferReason(reason + " (detail)")).toBe(expected);
});

it.each([
  ["FX difference \u22122.900", "Rp 2.900 less: a small difference"],
  ["FX difference +1.459", "Rp 1.459 more: a small difference"],
  ["FX difference -100.000", "Rp 100.000 less: a small difference"],
  [
    "matches amount net of PPh23 (withheld ~81,633 IDR)",
    "Rp 81.633 less: the client kept the 2% tax (PPh 23)",
  ],
  [
    "matches amount net of PPh23 (withheld ~1,234,567 IDR)",
    "Rp 1.234.567 less: the client kept the 2% tax (PPh 23)",
  ],
])("says the amount of %s, never FX", (reason, expected) => {
  expect(plainTransferReason(reason)).toBe(expected);
});

it("preserves an unrecognised reason verbatim", () => {
  expect(plainTransferReason("Manual reference")).toBe("Manual reference");
});
