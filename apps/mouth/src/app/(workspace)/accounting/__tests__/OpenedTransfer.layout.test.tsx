/**
 * The "Which invoice is this payment for?" panel at a phone width. jsdom has no layout, so this
 * pins the classes that stack the bank box and place each invoice row on two lines. All values
 * are invented.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { OpenedTransfer } from "../_components/OpenedTransfer";
import { candidate, inboxItem } from "./fixtures";

const noop = vi.fn();

function renderChoose() {
  return render(
    <OpenedTransfer
      situation="choose"
      item={inboxItem({ amount_idr: 3300000, open_candidates: 1 })}
      rowsCount={2}
      candidates={{
        txn_id: 1,
        transfer_amount_idr: 3300000,
        candidates: [candidate({ invoice_amount_idr: 3300000 })],
        recorded_candidates: [],
      }}
      loading={false}
      failed={false}
      pair={false}
      nothing={false}
      pick={null}
      ignoreForm={null}
      reasonOk={false}
      locked={false}
      rowError={null}
      onRetry={noop}
      onChooseAnother={noop}
      onPick={noop}
      onConfirm={noop}
      onLink={noop}
      onSkip={noop}
      onIgnore={noop}
      onIgnoreReason={noop}
      onSendIgnore={noop}
      onCancelIgnore={noop}
    />,
  );
}

function renderLong() {
  const longRef = "REF".concat("0123456789".repeat(8));
  return render(
    <OpenedTransfer
      situation="choose"
      item={inboxItem({ amount_idr: 3300000, open_candidates: 1, description: longRef })}
      rowsCount={2}
      candidates={{
        txn_id: 1,
        transfer_amount_idr: 3300000,
        candidates: [
          candidate({
            invoice_amount_idr: 3300000,
            invoice_number: "INV-".concat("9".repeat(40)),
            client_name: "CONTOH ".concat("PANJANG".repeat(12)),
          }),
        ],
        recorded_candidates: [],
      }}
      loading={false}
      failed={false}
      pair={false}
      nothing={false}
      pick={null}
      ignoreForm={null}
      reasonOk={false}
      locked={false}
      rowError={null}
      onRetry={noop}
      onChooseAnother={noop}
      onPick={noop}
      onConfirm={noop}
      onLink={noop}
      onSkip={noop}
      onIgnore={noop}
      onIgnoreReason={noop}
      onSendIgnore={noop}
      onCancelIgnore={noop}
    />,
  );
}

describe("choose panel on a phone", () => {
  it("breaks a long bank reference, a long invoice number and truncates a long client", () => {
    renderLong();
    expect(screen.getByTestId("cc-bank-memo")).toHaveClass("[overflow-wrap:anywhere]");
    const cells = Array.from(screen.getByTestId("cc-cand-11").children) as HTMLElement[];
    const number = cells.find((c) => c.textContent?.startsWith("INV-9999"));
    const client = cells.find((c) => c.textContent?.startsWith("CONTOH PANJANG"));
    expect(number).toHaveClass("max-md:[overflow-wrap:anywhere]", "max-md:min-w-0");
    expect(client).toHaveClass("truncate", "max-md:min-w-0");
  });

  it("stacks the bank box and its amount under 480px, with no fixed width", () => {
    renderChoose();
    const box = screen.getByTestId("cc-bank-box");
    expect(box).toHaveClass("max-[480px]:grid-cols-1");
    expect(box.className).not.toMatch(/(^|\s)(min-w|w)-\[\d+px\]/);
    expect(box.firstElementChild).toHaveClass("min-w-0");
  });

  it("puts number and date on line 1 and client and amount on line 2", () => {
    renderChoose();
    const row = screen.getByTestId("cc-cand-11");
    expect(row).toHaveClass("max-md:grid-cols-[18px_minmax(0,1fr)_auto]");
    const cells = Array.from(row.children) as HTMLElement[];
    const client = cells.find((c) => c.textContent?.startsWith("CONTOH PT"));
    const amount = cells.find((c) => /3\.300\.000/.test(c.textContent ?? ""));
    expect(client).toHaveClass("max-md:row-start-2", "max-md:col-start-2");
    expect(amount).toHaveClass("max-md:row-start-2", "max-md:col-start-3");
    expect(
      cells.filter((c) => c.className.includes("max-md:row-start-1")).length,
    ).toBeGreaterThanOrEqual(2);
  });

  it("keeps the desktop columns untouched above the phone breakpoint (innocence)", () => {
    renderChoose();
    expect(screen.getByTestId("cc-cand-11")).toHaveClass(
      "grid-cols-[18px_150px_minmax(50px,auto)_minmax(0,1fr)_minmax(0,1.2fr)_auto]",
    );
    expect(screen.getByTestId("cc-bank-box")).toHaveClass("grid-cols-[1fr_auto]");
  });
});
