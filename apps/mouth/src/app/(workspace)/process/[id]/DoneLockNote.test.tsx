import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import React from "react";
import { DoneLockNote } from "./DoneLockNote";

const TEXT =
  "Done terbuka setelah Accounting mencatat lunas. Status pembayaran saat ini: ";

const PROCESS_STATUSES = [
  "on_process",
  "in_progress",
  "submitted_to_gov",
  "approved",
];

const NOT_PAID: Array<[string | null | undefined, string]> = [
  ["unpaid", "belum dibayar"],
  ["", "belum dibayar"],
  [null, "belum dibayar"],
  [undefined, "belum dibayar"],
  ["partial", "sebagian"],
];

describe("DoneLockNote", () => {
  describe.each(PROCESS_STATUSES)("status %s", (status) => {
    it.each(NOT_PAID)(
      "payment %s: says Done waits for Accounting, payment in bold",
      (payment, words) => {
        render(<DoneLockNote status={status} paymentStatus={payment} />);
        const note = screen.getByRole("note");
        expect(note).toHaveAttribute("data-testid", "done-lock-note");
        expect(note).toHaveTextContent(`${TEXT}${words}.`);
        expect(note.querySelector("strong")).toHaveTextContent(words);
        expect(note.closest("button")).toBeNull();
        expect(screen.queryByRole("button")).toBeNull();
      },
    );

    it("payment paid: says nothing (Final delivery is shown)", () => {
      render(<DoneLockNote status={status} paymentStatus="paid" />);
      expect(screen.queryByTestId("done-lock-note")).toBeNull();
    });
  });

  describe.each([
    "inquiry",
    "waiting_documents",
    "sending_invoice",
    "completed",
    "done",
    "cancelled",
    null,
    undefined,
  ])("status %s (not in process)", (status) => {
    it.each([...NOT_PAID.map(([p]) => p), "paid"])(
      "payment %s: says nothing",
      (payment) => {
        render(<DoneLockNote status={status} paymentStatus={payment} />);
        expect(screen.queryByTestId("done-lock-note")).toBeNull();
      },
    );
  });
});
