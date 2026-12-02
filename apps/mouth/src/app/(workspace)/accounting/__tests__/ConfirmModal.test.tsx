/**
 * The confirm dialog must paint an opaque panel with colours this app's theme
 * defines. All names and amounts are invented.
 */

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import { ConfirmModal } from "../_components/ConfirmModal";
import { candidate } from "./fixtures";
import { accountingApi } from "@/lib/api/workspace/accounting.api";
import {
  CONFIRM_EMAIL_NOTE,
  PART_PAYMENT_EMAIL_NOTE,
  NO_EMAIL_NOTE,
} from "../_components/accountingMessages";

vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ error: vi.fn(), success: vi.fn() }),
}));
vi.mock("@/lib/logger");
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: { confirm: vi.fn() },
}));

const css = readFileSync(join(process.cwd(), "src/app/globals.css"), "utf8");

function renderModal() {
  return render(
    <ConfirmModal
      txn={{
        id: 1,
        amount_idr: 500000,
        description: "TRF CONTOH",
        txn_date: "2026-01-15",
      }}
      candidate={candidate()}
      onClose={vi.fn()}
      onConfirmed={vi.fn()}
    />,
  );
}

describe("ConfirmModal theme", () => {
  it("paints the panel with a background variable the theme defines", () => {
    renderModal();
    const panel = screen
      .getByText("Confirm payment match")
      .closest(".max-w-md") as HTMLElement;
    expect(panel).not.toBeNull();
    const bg = Array.from(panel.classList).find((c) =>
      /^bg-\[var\(--[\w-]+\)\]$/.test(c),
    );
    expect(bg).toBeDefined();
    const name = /var\((--[\w-]+)\)/.exec(bg as string)![1];
    expect(css).toMatch(new RegExp(`^\\s*${name}\\s*:`, "m"));
  });
});
// ── The accountant decides what a difference past the tolerance means ───────

describe("ConfirmModal difference choice", () => {
  const INVOICE = 1_470_000;
  const lastConfirm = () => vi.mocked(accountingApi.confirm).mock.calls[0][0];
  const render2 = (
    amount: number,
    over: Parameters<typeof candidate>[0] = {},
    historical = false,
  ) =>
    render(
      <ConfirmModal
        txn={{
          id: 7,
          amount_idr: amount,
          description: "TRF",
          txn_date: "2026-01-15",
        }}
        candidate={candidate({
          invoice_amount_idr: INVOICE,
          balance_idr: INVOICE,
          ...over,
        })}
        onClose={vi.fn()}
        onConfirmed={vi.fn()}
        historical={historical}
      />,
    );
  const pick = (name: RegExp) =>
    fireEvent.click(screen.getByRole("radio", { name }));
  const button = () =>
    screen.getByRole("button", { name: /^(Confirm |Choose)/ });
  const send = async () => {
    fireEvent.click(button());
    await waitFor(() => expect(accountingApi.confirm).toHaveBeenCalledTimes(1));
    return lastConfirm();
  };

  beforeEach(() => vi.clearAllMocks());

  it("short: two options, none selected, confirm disabled and says so", () => {
    render2(1_400_000);
    expect(screen.getByRole("group")).toHaveTextContent(
      "This transfer is Rp 70.000 less than the invoice.",
    );
    const radios = screen.getAllByRole("radio");
    expect(radios).toHaveLength(2);
    radios.forEach((r) => expect(r).not.toBeChecked());
    expect(button()).toBeDisabled();
    expect(button()).toHaveTextContent("Choose one above");
    // Nobody is promised an email before the accountant has chosen.
    expect(screen.queryByTestId("confirm-email-note")).toBeNull();
    expect(screen.getByText("New status").nextElementSibling).toHaveTextContent(
      "—",
    );
  });

  it("short: part payment sends the transfer as partial", async () => {
    render2(1_400_000);
    pick(/Part payment: .*70\.000.* is still owed/);
    expect(button()).toHaveTextContent("Confirm partial");
    expect(screen.getByTestId("confirm-email-note")).toHaveTextContent(
      PART_PAYMENT_EMAIL_NOTE,
    );
    expect(await send()).toMatchObject({
      amount_applied_idr: 1_400_000,
      new_status: "partial",
      pph_withheld_idr: 0,
    });
  });

  it("short: paid in full sends the transfer as paid", async () => {
    render2(1_400_000);
    pick(/Paid in full: accept .*70\.000.* less/);
    expect(button()).toHaveTextContent("Confirm paid");
    expect(screen.getByTestId("confirm-email-note")).toHaveTextContent(
      CONFIRM_EMAIL_NOTE,
    );
    expect(screen.getByText("New status").nextElementSibling).toHaveTextContent(
      "paid",
    );
    expect(await send()).toMatchObject({
      amount_applied_idr: 1_400_000,
      new_status: "paid",
      pph_withheld_idr: 0,
    });
  });

  it("over: two options, none selected, confirm disabled", () => {
    render2(1_600_000);
    expect(screen.getByRole("group")).toHaveTextContent(
      "This transfer is Rp 130.000 more than the invoice.",
    );
    const radios = screen.getAllByRole("radio");
    expect(radios).toHaveLength(2);
    radios.forEach((r) => expect(r).not.toBeChecked());
    expect(button()).toBeDisabled();
    expect(screen.queryByTestId("inbox-excess")).toBeNull();
  });

  it("over: the extra is for another invoice, it stays in the inbox", async () => {
    render2(1_600_000);
    pick(/another invoice: .*130\.000.* stays in the inbox/);
    expect(screen.getByTestId("inbox-excess")).toHaveTextContent("Rp 130.000");
    expect(await send()).toMatchObject({
      amount_applied_idr: INVOICE,
      new_status: "paid",
    });
  });

  it("over: keeping the extra applies the whole transfer, nothing stays", async () => {
    render2(1_600_000);
    pick(/Keep the extra with this payment/);
    expect(screen.queryByTestId("inbox-excess")).toBeNull();
    expect(screen.getByTestId("confirm-email-note")).toHaveTextContent(
      CONFIRM_EMAIL_NOTE,
    );
    expect(await send()).toMatchObject({
      amount_applied_idr: 1_600_000,
      new_status: "paid",
      pph_withheld_idr: 0,
    });
  });

  it("an answer does not carry over to another transfer or another kind of difference", () => {
    const again = (id: number, amount: number) => (
      <ConfirmModal
        txn={{ id, amount_idr: amount, description: "TRF", txn_date: "2026-01-15" }}
        candidate={candidate({ invoice_amount_idr: INVOICE, balance_idr: INVOICE })}
        onClose={vi.fn()}
        onConfirmed={vi.fn()}
      />
    );
    const unanswered = () => {
      screen.getAllByRole("radio").forEach((r) => expect(r).not.toBeChecked());
      expect(button()).toBeDisabled();
      expect(button()).toHaveTextContent("Choose one above");
    };
    const view = render(again(7, 1_400_000));
    pick(/paid in full/i);
    expect(button()).toBeEnabled();
    // the same shortfall on another transfer
    view.rerender(again(8, 1_400_000));
    unanswered();
    pick(/paid in full/i);
    // the difference turns from short to over
    view.rerender(again(8, 1_600_000));
    unanswered();
    expect(accountingApi.confirm).not.toHaveBeenCalled();
  });

  it("on an invoice already paid in part the difference is against what is left", () => {
    render2(9_000_000, {
      invoice_amount_idr: 10_000_000,
      paid_idr: 6_000_000,
      balance_idr: 4_000_000,
    });
    expect(screen.getByRole("group")).toHaveTextContent(
      "This transfer is Rp 5.000.000 more than what is left on the invoice.",
    );
  });

  it("inside the tolerance there is no question and the request is today's", async () => {
    render2(INVOICE + 500);
    expect(screen.queryAllByRole("radio")).toHaveLength(0);
    expect(button()).toBeEnabled();
    expect(await send()).toMatchObject({
      amount_applied_idr: INVOICE + 500,
      new_status: "paid",
    });
  });

  it("net of withholding there is no question and the request is today's", async () => {
    render2(1_400_000, { likely_withheld: true });
    expect(screen.queryAllByRole("radio")).toHaveLength(0);
    expect(button()).toBeEnabled();
    expect(await send()).toMatchObject({
      amount_applied_idr: 1_400_000,
      new_status: "paid",
      pph_withheld_idr: 70_000,
    });
  });

  it("historical mode keeps the no-email note whatever is chosen", () => {
    render2(1_400_000, {}, true);
    expect(screen.getByTestId("confirm-email-note")).toHaveTextContent(
      NO_EMAIL_NOTE,
    );
    pick(/Part payment/);
    expect(screen.getByTestId("confirm-email-note")).toHaveTextContent(
      NO_EMAIL_NOTE,
    );
    pick(/Paid in full/);
    expect(screen.getByTestId("confirm-email-note")).toHaveTextContent(
      NO_EMAIL_NOTE,
    );
  });
});
