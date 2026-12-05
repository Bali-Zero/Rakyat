import { it, expect } from "vitest";
import { plainTransferReason } from "../_components/plainTransferReason";

it.each([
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
])("explains %s even with a backend suffix", (reason, expected) => {
  expect(plainTransferReason(reason + " (detail)")).toBe(expected);
});

it.each([
  ["FX difference \u22122.900", "Rp 2.900 less: a small difference"],
  ["FX difference +1.459", "Rp 1.459 more: a small difference"],
  ["FX difference -100.000", "Rp 100.000 less: a small difference"],
])("says the amount of %s, never FX", (reason, expected) => {
  expect(plainTransferReason(reason)).toBe(expected);
  expect(
    plainTransferReason(reason, { amount_delta_idr: 0, paid_idr: 0 }),
  ).toBe(expected);
});

it("on a partly paid invoice the small difference is measured on what is left", () => {
  expect(
    plainTransferReason("FX difference \u22122.900", {
      amount_delta_idr: -2_900,
      paid_idr: 4_000_000,
    }),
  ).toBe("Rp 2.900 less than what is left: a small difference");
});

const NET = "matches amount net of PPh23 (withheld ~80,010 IDR)";

it.each([
  [-80_500, "Rp 80.500 less: the tax the client keeps (PPh)"],
  [-1_234_567, "Rp 1.234.567 less: the tax the client keeps (PPh)"],
])(
  "the tax reason says the transfer's own difference %i, never the matcher's estimate",
  (delta, expected) => {
    expect(plainTransferReason(NET, { amount_delta_idr: delta })).toBe(
      expected,
    );
  },
);

it.each([
  ["no candidate", undefined],
  ["a zero difference", { amount_delta_idr: 0 }],
  ["a transfer above the invoice", { amount_delta_idr: 5_000 }],
  ["an unreadable difference", { amount_delta_idr: Number.NaN }],
])("the tax reason names no amount with %s", (_label, candidate) => {
  expect(plainTransferReason(NET, candidate)).toBe(
    "Same amount less the tax the client keeps (PPh)",
  );
});

it("preserves an unrecognised reason verbatim", () => {
  expect(plainTransferReason("Manual reference")).toBe("Manual reference");
});

it.each([
  [
    "possible partial payment (transfer < invoice)",
    "Less than what is left on the invoice",
    "Less than the invoice",
  ],
  [
    "transfer exceeds this invoice (overpayment or covers several)",
    "More than what is left on the invoice",
    "More than the invoice",
  ],
])(
  "measures %s on what is left of a partly paid invoice",
  (reason, partlyPaid, unpaid) => {
    expect(
      plainTransferReason(reason, { amount_delta_idr: 0, paid_idr: 4_000_000 }),
    ).toBe(partlyPaid);
    expect(
      plainTransferReason(reason, { amount_delta_idr: 0, paid_idr: 0 }),
    ).toBe(unpaid);
    expect(plainTransferReason(reason)).toBe(unpaid);
  },
);
