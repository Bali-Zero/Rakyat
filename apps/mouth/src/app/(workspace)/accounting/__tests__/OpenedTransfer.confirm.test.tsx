/**
 * The payment review must paint an opaque panel with colours this app's theme
 * defines. All names and amounts are invented.
 */

import { readFileSync } from "node:fs";
import { join } from "node:path";
import { useState } from "react";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { vi, describe, it, expect, beforeEach, afterEach } from "vitest";
import { PaymentPanelFixture } from "./PaymentPanelFixture";
import { candidate, confirmButton } from "./fixtures";
import { accountingApi } from "@/lib/api/workspace/accounting.api";
import {
  CONFIRM_EMAIL_NOTE,
  INVOICE_CHANGED_NOTICE,
  PART_PAYMENT_EMAIL_NOTE,
  NO_EMAIL_NOTE,
  CASE_STARTS_NOTE,
  CASE_STAYS_NOTE,
} from "../_components/accountingMessages";
import { isOldPayment } from "../_components/PaymentReview";

vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ error: vi.fn(), success: vi.fn() }),
}));
vi.mock("@/lib/logger");
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: { confirm: vi.fn() },
}));

const css = readFileSync(
  join(process.cwd(), "src/app/(workspace)/accounting/control-centre.css"),
  "utf8",
);

function renderPanel() {
  return render(
    <PaymentPanelFixture
      txn={{
        id: 1,
        amount_idr: 500000,
        description: "TRF CONTOH",
        txn_date: "2026-01-15",
      }}
      candidate={candidate()}
    />,
  );
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-01-17T04:00:00Z")); // 12:00 WITA
});

afterEach(() => vi.useRealTimers());

describe("Opened transfer theme", () => {
  it("paints the panel with a background variable the theme defines", () => {
    renderPanel();
    const panel = screen.getByRole("region", { name: "Opened transfer" });
    expect(screen.queryByRole("dialog")).toBeNull();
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

describe("Inline difference choice", () => {
  const INVOICE = 1_470_000;
  const lastConfirm = () => vi.mocked(accountingApi.confirm).mock.calls[0][0];
  const render2 = (
    amount: number,
    over: Parameters<typeof candidate>[0] = {},
    txnDate = "2026-01-15",
  ) =>
    render(
      <PaymentPanelFixture
        txn={{
          id: 7,
          amount_idr: amount,
          description: "TRF",
          txn_date: txnDate,
        }}
        candidate={candidate({
          invoice_amount_idr: INVOICE,
          balance_idr: INVOICE,
          ...over,
        })}
      />,
    );
  const pick = (name: RegExp) =>
    fireEvent.click(screen.getByRole("radio", { name }));
  const button = () =>
    screen.getByRole("button", {
      name: /^(Confirm payment( for .+)?|Choose one above)$/,
    });
  const send = async () => {
    fireEvent.click(button());
    await waitFor(() => expect(accountingApi.confirm).toHaveBeenCalledTimes(1));
    return lastConfirm();
  };

  beforeEach(() => vi.clearAllMocks());

  it("short: two options, none selected, confirm disabled and says so", () => {
    render2(1_400_000);
    expect(screen.getByRole("radiogroup")).toHaveAccessibleName(
      "This transfer is Rp\u00a070.000 less than the invoice.",
    );
    const radios = screen.getAllByRole("radio");
    expect(radios).toHaveLength(2);
    radios.forEach((r) => expect(r).not.toBeChecked());
    expect(button()).toBeDisabled();
    expect(button()).toHaveTextContent("Choose one above");
    // Nobody is promised an email before the accountant has chosen.
    expect(screen.queryByTestId("confirm-email-note")).toBeNull();
  });

  it("short: part payment sends the transfer as partial", async () => {
    render2(1_400_000);
    pick(/Part payment: .*70\.000.* is still owed/);
    expect(button()).toHaveTextContent("Confirm payment");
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
    expect(button()).toHaveTextContent("Confirm payment");
    expect(screen.getByTestId("confirm-email-note")).toHaveTextContent(
      CONFIRM_EMAIL_NOTE,
    );
    expect(await send()).toMatchObject({
      amount_applied_idr: 1_400_000,
      new_status: "paid",
      pph_withheld_idr: 0,
    });
  });

  it("over: two options, none selected, confirm disabled", () => {
    render2(1_600_000);
    expect(screen.getByRole("radiogroup")).toHaveAccessibleName(
      "This transfer is Rp\u00a0130.000 more than the invoice.",
    );
    const radios = screen.getAllByRole("radio");
    expect(radios).toHaveLength(2);
    radios.forEach((r) => expect(r).not.toBeChecked());
    expect(button()).toBeDisabled();
    expect(screen.queryByTestId("inbox-excess")).toBeNull();
  });

  it("over: the extra is for another invoice, it stays in your to-do list", async () => {
    render2(1_600_000);
    pick(/another invoice: .*130\.000.* stays in your to-do list/);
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
    const again = (id: number, amount: number, invoice = 11) => (
      <PaymentPanelFixture
        txn={{
          id,
          amount_idr: amount,
          description: "TRF",
          txn_date: "2026-01-15",
        }}
        candidate={candidate({
          invoice_id: invoice,
          invoice_amount_idr: INVOICE,
          balance_idr: INVOICE,
        })}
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
    view.rerender(again(8, 1_400_000, 21));
    unanswered();
    pick(/paid in full/i);
    view.rerender(again(8, 1_400_001, 21));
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
    expect(screen.getByRole("radiogroup")).toHaveAccessibleName(
      "This transfer is Rp\u00a05.000.000 more than what is left on the invoice.",
    );
  });

  it("inside the tolerance only the email question is asked, Yes already chosen, and the request is today's", async () => {
    render2(INVOICE + 500);
    expect(screen.queryAllByRole("radio")).toHaveLength(2);
    expect(
      screen.getByRole("radio", { name: "Yes, send them" }),
    ).toBeChecked();
    expect(button()).toBeEnabled();
    expect(await send()).toMatchObject({
      amount_applied_idr: INVOICE + 500,
      new_status: "paid",
    });
  });

  it("net of withholding there is no question and the request is today's", async () => {
    render2(1_400_000, { likely_withheld: true });
    expect(screen.getByTestId("cc-opened")).toHaveTextContent(
      "Withheld tax: Rp 70.000",
    );
    expect(screen.queryAllByRole("radio")).toHaveLength(2);
    expect(
      screen.getByRole("radio", { name: "Yes, send them" }),
    ).toBeChecked();
    expect(button()).toBeEnabled();
    expect(await send()).toMatchObject({
      amount_applied_idr: 1_400_000,
      new_status: "paid",
      pph_withheld_idr: 70_000,
    });
  });

  it("the tax reason says the transfer's own difference, the one recorded as withheld tax", () => {
    render2(3_920_000, {
      invoice_amount_idr: 4_000_500,
      balance_idr: 4_000_500,
      likely_withheld: true,
      amount_delta_idr: -80_500,
      reasons: ["matches amount net of PPh23 (withheld ~80,010 IDR)"],
    });
    expect(screen.getByTestId("cc-opened")).toHaveTextContent(
      "Rp 80.500 less: the tax the client keeps (PPh)",
    );
    expect(screen.getByTestId("cc-opened")).toHaveTextContent(
      "Withheld tax: Rp 80.500",
    );
    expect(screen.getByTestId("cc-opened")).not.toHaveTextContent("80.010");
    expect(screen.getByTestId("cc-opened")).not.toHaveTextContent("2%");
  });

  it("an 8-day-old transfer asks about emails, defaults to No, and sends historical", async () => {
    render2(INVOICE, {}, "2026-01-09");
    const question = screen.getByRole("group", {
      name: "This payment arrived on Fri 9 Jan. Send the 'payment received' emails?",
    });
    expect(
      within(question).getByRole("radio", { name: "Yes, send them" }),
    ).not.toBeChecked();
    expect(
      within(question).getByRole("radio", { name: "No, it is an old payment" }),
    ).toBeChecked();
    expect(
      within(question).getByTestId("confirm-email-note"),
    ).toHaveTextContent(NO_EMAIL_NOTE);
    const note = screen.getByTestId("cc-note").textContent ?? "";
    expect(note).toBe(
      `Marks the invoice paid. ${CASE_STAYS_NOTE} You can undo it from Done today.`,
    );
    expect(note).not.toContain(CASE_STARTS_NOTE);
    expect(await send()).toMatchObject({ historical: true });
  });

  it("an old payment whose case does not wait leaves the 'case stays' sentence out", () => {
    render2(INVOICE, { case_waits: false }, "2026-01-09");
    expect(screen.getByTestId("cc-note").textContent).toBe(
      "Marks the invoice paid. You can undo it from Done today.",
    );
  });

  it("an old payment whose case waits, or an older answer without the field, keeps the sentence", () => {
    const { unmount } = render2(INVOICE, { case_waits: true }, "2026-01-09");
    expect(screen.getByTestId("cc-note")).toHaveTextContent(CASE_STAYS_NOTE);
    unmount();
    render2(INVOICE, { case_waits: undefined }, "2026-01-09");
    expect(screen.getByTestId("cc-note")).toHaveTextContent(CASE_STAYS_NOTE);
  });

  it("choosing Yes for an 8-day-old transfer shows the ordinary note and omits historical", async () => {
    render2(INVOICE, {}, "2026-01-09");
    pick(/Yes, send them/);
    expect(screen.getByTestId("confirm-email-note")).toHaveTextContent(
      CONFIRM_EMAIL_NOTE,
    );
    expect(screen.getByTestId("cc-note")).toHaveTextContent(CASE_STARTS_NOTE);
    expect(screen.getByTestId("cc-note")).not.toHaveTextContent(
      CASE_STAYS_NOTE,
    );
    const request = await send();
    expect(request).not.toHaveProperty("historical");
  });

  it("an old part payment asks no email question, keeps its note, and omits historical", async () => {
    render2(1_400_000, {}, "2026-01-09");
    pick(/Part payment/);
    expect(
      screen.queryByRole("group", {
        name: /Send the 'payment received' emails/,
      }),
    ).toBeNull();
    expect(screen.getByTestId("confirm-email-note")).toHaveTextContent(
      PART_PAYMENT_EMAIL_NOTE,
    );
    const request = await send();
    expect(request).toMatchObject({ new_status: "partial" });
    expect(request).not.toHaveProperty("historical");
  });

  it("a 2-day-old transfer asks the email question with no day, Yes already chosen, and omits historical", async () => {
    render2(INVOICE, {}, "2026-01-15");
    const question = screen.getByRole("group", {
      name: "Send the 'payment received' emails?",
    });
    expect(
      within(question).getByRole("radio", { name: "Yes, send them" }),
    ).toBeChecked();
    expect(
      within(question).getByRole("radio", { name: "No, do not send them" }),
    ).not.toBeChecked();
    expect(within(question).getByTestId("confirm-email-note")).toHaveTextContent(
      CONFIRM_EMAIL_NOTE,
    );
    expect(screen.getByTestId("cc-note")).not.toHaveTextContent(
      CONFIRM_EMAIL_NOTE,
    );
    const request = await send();
    expect(request).not.toHaveProperty("historical");
  });

  it("a 2-day-old transfer answered No sends historical and says the case keeps waiting", async () => {
    render2(INVOICE, {}, "2026-01-15");
    fireEvent.click(
      screen.getByRole("radio", { name: "No, do not send them" }),
    );
    expect(screen.getByTestId("confirm-email-note")).toHaveTextContent(
      NO_EMAIL_NOTE,
    );
    expect(screen.getByTestId("cc-note")).toHaveTextContent(CASE_STAYS_NOTE);
    expect(await send()).toMatchObject({ historical: true });
  });

  it("a 2-day-old transfer answered No, whose case does not wait, leaves the 'case stays' sentence out", async () => {
    render2(INVOICE, { case_waits: false }, "2026-01-15");
    fireEvent.click(
      screen.getByRole("radio", { name: "No, do not send them" }),
    );
    expect(screen.getByTestId("cc-note").textContent).toBe(
      "Marks the invoice paid. You can undo it from Done today.",
    );
    expect(screen.getByTestId("cc-note")).not.toHaveTextContent(
      CASE_STAYS_NOTE,
    );
    expect(await send()).toMatchObject({ historical: true });
  });

  it("uses the new WITA day even while UTC is still on the previous date", () => {
    vi.setSystemTime(new Date("2026-01-17T16:30:00Z")); // Jan 18 in WITA
    render2(INVOICE, {}, "2026-01-10");
    expect(
      screen.getByRole("group", {
        name: "This payment arrived on Sat 10 Jan. Send the 'payment received' emails?",
      }),
    ).toBeInTheDocument();
  });

  it("asks only on day eight in WITA and rejects impossible calendar dates", () => {
    expect(isOldPayment("2026-01-10", new Date("2026-01-17T15:59:59Z"))).toBe(
      false,
    );
    expect(isOldPayment("2026-01-10", new Date("2026-01-17T16:00:00Z"))).toBe(
      true,
    );
    expect(isOldPayment("2026-02-31", new Date("2026-03-15T04:00:00Z"))).toBe(
      false,
    );
  });

  it("choosing No again restores the old-payment request", async () => {
    render2(INVOICE, {}, "2026-01-09");
    pick(/Yes, send them/);
    pick(/No, it is an old payment/);
    expect(screen.getByTestId("confirm-email-note")).toHaveTextContent(
      NO_EMAIL_NOTE,
    );
    expect(await send()).toMatchObject({ historical: true });
  });

  it("resets the old-payment choice when the invoice pick changes but the transfer state key does not", async () => {
    const oldPick = (invoiceId: number) => (
      <PaymentPanelFixture
        txn={{
          id: 8,
          amount_idr: INVOICE,
          description: "TRF",
          txn_date: "2026-01-09",
        }}
        candidate={candidate({
          invoice_id: invoiceId,
          invoice_amount_idr: INVOICE,
          balance_idr: INVOICE,
        })}
        suggestion={null}
      />
    );
    const view = render(oldPick(11));
    pick(/Yes, send them/);

    view.rerender(oldPick(12));

    expect(
      screen.getByRole("radio", { name: "No, it is an old payment" }),
    ).toBeChecked();
    expect(
      screen.getByRole("radio", { name: "Yes, send them" }),
    ).not.toBeChecked();
    expect(await send()).toMatchObject({ invoice_id: 12, historical: true });
  });

  it("resets the old-payment choice after an invoice-changed refusal bumps the page epoch", async () => {
    vi.mocked(accountingApi.confirm).mockRejectedValueOnce(
      Object.assign(
        new Error("The invoice balance changed since you opened the list."),
        {
          code: "invoice_changed",
        },
      ),
    );
    function RefusalFixture() {
      const [epoch, setEpoch] = useState(0);
      return (
        <PaymentPanelFixture
          txn={{
            id: 8,
            amount_idr: INVOICE,
            description: "TRF",
            txn_date: "2026-01-09",
          }}
          candidate={candidate({
            invoice_id: 11,
            invoice_amount_idr: INVOICE,
            balance_idr: INVOICE,
          })}
          epoch={epoch}
          onInvoiceChanged={() => setEpoch((current) => current + 1)}
        />
      );
    }
    render(<RefusalFixture />);
    pick(/Yes, send them/);

    fireEvent.click(button());

    await waitFor(() =>
      expect(
        screen.getByRole("radio", { name: "No, it is an old payment" }),
      ).toBeChecked(),
    );
    fireEvent.click(button());
    await waitFor(() => expect(accountingApi.confirm).toHaveBeenCalledTimes(2));
    expect(vi.mocked(accountingApi.confirm).mock.calls[1][0]).toMatchObject({
      invoice_id: 11,
      historical: true,
    });
  });

  it("an old transfer on the recorded-invoice link path asks no email question and sends no historical field", () => {
    const onLink = vi.fn();
    render(
      <PaymentPanelFixture
        txn={{
          id: 8,
          amount_idr: INVOICE,
          description: "TRF",
          txn_date: "2026-01-09",
        }}
        candidate={candidate()}
        group="recorded"
        onLink={onLink}
      />,
    );

    expect(
      screen.queryByRole("group", {
        name: /Send the 'payment received' emails/,
      }),
    ).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Link payment" }));
    expect(onLink).toHaveBeenCalledWith();
    expect(accountingApi.confirm).not.toHaveBeenCalled();
  });

  it("resets the old-payment choice for each transfer, invoice, and return", () => {
    const old = (txnId: number, invoiceId: number, balance = INVOICE) => (
      <PaymentPanelFixture
        txn={{
          id: txnId,
          amount_idr: INVOICE,
          description: "TRF",
          txn_date: "2026-01-09",
        }}
        candidate={candidate({
          invoice_id: invoiceId,
          invoice_amount_idr: balance,
          balance_idr: balance,
        })}
      />
    );
    const yes = () => screen.getByRole("radio", { name: "Yes, send them" });
    const no = () =>
      screen.getByRole("radio", { name: "No, it is an old payment" });
    const chooseYes = () => {
      fireEvent.click(yes());
      expect(yes()).toBeChecked();
    };
    const expectDefault = () => expect(no()).toBeChecked();

    const view = render(old(7, 11));
    chooseYes();
    view.rerender(old(8, 11));
    expectDefault();
    chooseYes();
    view.rerender(old(8, 12));
    expectDefault();
    chooseYes();
    view.rerender(old(8, 11));
    expectDefault();

    chooseYes();
    view.rerender(old(8, 11, INVOICE + 70_000));
    expect(screen.queryByRole("radio", { name: "Yes, send them" })).toBeNull();
    pick(/Paid in full/);
    expectDefault();

    chooseYes();
    fireEvent.click(
      screen.getByRole("button", { name: "Not a client payment" }),
    );
    expect(screen.queryByRole("radio", { name: "Yes, send them" })).toBeNull();
    fireEvent.click(
      screen.getByRole("button", { name: "Back to the invoices" }),
    );
    expectDefault();
  });

  it("resets a recent No to Yes for another invoice, another transfer and a new page epoch", async () => {
    const recent = (txnId: number, invoiceId: number, epoch = 0) => (
      <PaymentPanelFixture
        txn={{
          id: txnId,
          amount_idr: INVOICE,
          description: "TRF",
          txn_date: "2026-01-15",
        }}
        candidate={candidate({
          invoice_id: invoiceId,
          invoice_amount_idr: INVOICE,
          balance_idr: INVOICE,
        })}
        epoch={epoch}
      />
    );
    const yes = () => screen.getByRole("radio", { name: "Yes, send them" });
    const no = () =>
      screen.getByRole("radio", { name: "No, do not send them" });
    const answerNo = () => {
      fireEvent.click(no());
      expect(no()).toBeChecked();
    };

    const view = render(recent(7, 11));
    expect(yes()).toBeChecked();
    answerNo();
    view.rerender(recent(7, 12));
    expect(yes()).toBeChecked();
    answerNo();
    view.rerender(recent(8, 12));
    expect(yes()).toBeChecked();
    answerNo();
    view.rerender(recent(8, 12, 1));
    expect(yes()).toBeChecked();
    expect(no()).not.toBeChecked();
    expect(await send()).not.toHaveProperty("historical");
  });
});

describe.each([
  ["whole invoice", {}],
  [
    "partly paid invoice",
    { invoice_amount_idr: 700000, paid_idr: 200000, balance_idr: 500000 },
  ],
  [
    "older partly paid candidate",
    { invoice_amount_idr: 700000, paid_idr: 200000 },
  ],
] as const)("the request for the reviewed %s", (_label, invoice) => {
  it.each([
    ["exact", 500000, {}, null, 500000, "paid", 0, false],
    ["part payment", 490000, {}, /Part payment/, 490000, "partial", 0, false],
    [
      "accepted shortfall",
      490000,
      {},
      /Paid in full/,
      490000,
      "paid",
      0,
      false,
    ],
    ["excess retained", 510000, {}, /Keep the extra/, 510000, "paid", 0, false],
    ["excess split", 510000, {}, /another invoice/, 500000, "paid", 0, false],
    [
      "withheld",
      490000,
      { likely_withheld: true },
      null,
      490000,
      "paid",
      10000,
      false,
    ],
    ["FX", 502000, { fx_tolerance_idr: 3000 }, null, 502000, "paid", 0, false],
    ["historical", 500000, {}, null, 500000, "paid", 0, true],
  ] as const)(
    "%s sends the reviewed balance and payment details once on a double click",
    async (
      _case,
      amount,
      over,
      choice,
      applied,
      status,
      withheld,
      historical,
    ) => {
      vi.clearAllMocks();
      let finish!: () => void;
      vi.mocked(accountingApi.confirm).mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            finish = () => resolve({} as never);
          }),
      );
      render(
        <PaymentPanelFixture
          txn={{
            id: 71,
            amount_idr: amount,
            description: "TRF CONTOH",
            txn_date: historical ? "2026-01-09" : "2026-01-15",
          }}
          candidate={candidate({ ...invoice, ...over })}
        />,
      );
      if (choice) fireEvent.click(screen.getByRole("radio", { name: choice }));
      expect(accountingApi.confirm).not.toHaveBeenCalled();
      const button = screen.getByRole("button", { name: /^Confirm payment/ });
      fireEvent.click(button);
      fireEvent.click(button);
      expect(vi.mocked(accountingApi.confirm).mock.calls).toEqual([
        [
          {
            bank_txn_id: 71,
            practice_id: 21,
            invoice_id: 11,
            seen_balance_idr: 500000,
            amount_applied_idr: applied,
            new_status: status,
            payment_method: "bank_transfer",
            payment_reference: "TRF CONTOH",
            movement_date: historical ? "2026-01-09" : "2026-01-15",
            pph_withheld_idr: withheld,
            ...(historical ? { historical: true } : {}),
          },
        ],
      ]);
      await act(async () => finish());
      expect(screen.queryByRole("dialog")).toBeNull();
    },
  );
});

describe("Payment into another company's account", () => {
  beforeEach(() => vi.clearAllMocks());

  const panel = (
    txn = 7,
    invoice = 11,
    amount = 500000,
    exclusive?: (write: () => Promise<unknown>) => Promise<unknown>,
  ) => (
    <PaymentPanelFixture
      txn={{
        id: txn,
        amount_idr: amount,
        description: "TRF Example",
        txn_date: "2026-01-15",
      }}
      candidate={candidate({
        invoice_id: invoice,
        other_company: true,
        issuer_company_name: "PT Example Issuer",
      })}
      exclusive={exclusive}
    />
  );
  const box = () =>
    screen.getByRole("checkbox", {
      name: "Record the payment anyway. The money stays on PT Example Receiver's account.",
    });
  const choose = () => screen.getByRole("button", { name: "Choose one above" });
  const confirm = () => screen.getByRole("button", { name: /^Confirm payment/ });

  it("requires an explicit word, and sends it once for the named invoice", async () => {
    render(panel());
    expect(
      screen.getByRole("group", {
        name: "This invoice is PT Example Issuer's. The money arrived on PT Example Receiver's account.",
      }),
    ).toContainElement(box());
    expect(box()).not.toBeChecked();
    expect(choose()).toBeDisabled();
    fireEvent.click(choose());
    expect(accountingApi.confirm).not.toHaveBeenCalled();
    fireEvent.click(box());
    expect(screen.getByTestId("cc-note")).toHaveTextContent(
      /It is marked as paid on another company's account\.$/,
    );
    fireEvent.click(confirm(), { detail: 1 });
    fireEvent.click(confirm(), { detail: 2 });
    await waitFor(() => expect(accountingApi.confirm).toHaveBeenCalledTimes(1));
    expect(vi.mocked(accountingApi.confirm).mock.calls[0][0]).toStrictEqual({
      bank_txn_id: 7,
      practice_id: 21,
      invoice_id: 11,
      amount_applied_idr: 500000,
      seen_balance_idr: 500000,
      new_status: "paid",
      payment_method: "bank_transfer",
      payment_reference: "TRF Example",
      movement_date: "2026-01-15",
      pph_withheld_idr: 0,
      other_company: true,
    });
  });

  it("an old transfer asks both questions and sends both historical and other-company fields", async () => {
    render(
      <PaymentPanelFixture
        txn={{
          id: 7,
          amount_idr: 500000,
          description: "TRF Example",
          txn_date: "2026-01-09",
        }}
        candidate={candidate({
          invoice_id: 11,
          other_company: true,
          issuer_company_name: "PT Example Issuer",
        })}
      />,
    );
    expect(
      screen.getByRole("group", {
        name: "This invoice is PT Example Issuer's. The money arrived on PT Example Receiver's account.",
      }),
    ).toContainElement(box());
    expect(
      screen.getByRole("group", {
        name: "This payment arrived on Fri 9 Jan. Send the 'payment received' emails?",
      }),
    ).toBeInTheDocument();

    fireEvent.click(box());
    fireEvent.click(confirm());

    await waitFor(() => expect(accountingApi.confirm).toHaveBeenCalledTimes(1));
    expect(vi.mocked(accountingApi.confirm).mock.calls[0][0]).toMatchObject({
      other_company: true,
      historical: true,
    });
  });

  it("forgets approval on a different invoice or transfer, including a return to the first", () => {
    const view = render(panel());
    for (const next of [
      panel(7, 12),
      panel(7, 11),
      panel(8, 11),
      panel(7, 11),
    ]) {
      fireEvent.click(box());
      expect(confirm()).toBeEnabled();
      view.rerender(next);
      expect(box()).not.toBeChecked();
      expect(choose()).toBeDisabled();
    }
  });

  it("does not bring the tick back when the first invoice is picked again", () => {
    const view = render(panel());
    fireEvent.click(box());
    expect(confirm()).toBeEnabled();
    view.rerender(panel(7, 12));
    expect(box()).not.toBeChecked();
    view.rerender(panel());
    expect(box()).not.toBeChecked();
    expect(choose()).toBeDisabled();
  });

  it("requires both the amount decision and the account decision", () => {
    render(panel(7, 11, 400000));
    fireEvent.click(box());
    expect(choose()).toBeDisabled();
    fireEvent.click(box());
    fireEvent.click(screen.getByRole("radio", { name: /Part payment/ }));
    expect(choose()).toBeDisabled();
    fireEvent.click(box());
    expect(confirm()).toBeEnabled();
  });

  it("discards a delayed submit after the pick changes", async () => {
    let pending!: () => Promise<unknown>;
    const view = render(
      panel(7, 11, 500000, async (write) => {
        pending = write;
      }),
    );
    fireEvent.click(box());
    fireEvent.click(confirm());
    view.rerender(panel(7, 12));
    await act(async () => {
      await pending();
    });
    expect(accountingApi.confirm).not.toHaveBeenCalled();
  });
});

// ── A refusal that says the invoice changed belongs to the page, which reads the invoices again ──

describe("A confirmation refused because the invoice changed", () => {
  const RELOAD =
    "Another payment or a correction changed this invoice after you opened the list. Reload the page to see the current balance and decide again.";
  const TEXT = "The invoice balance changed since you opened the list.";
  const changed = () =>
    Object.assign(new Error(TEXT), { code: "invoice_changed" });
  const txn = {
    id: 1,
    amount_idr: 500000,
    description: "TRF CONTOH",
    txn_date: "2026-01-15",
  };
  const panel = (
    onInvoiceChanged?: (message: string, invoiceId: number) => void,
  ) =>
    render(
      <PaymentPanelFixture
        txn={txn}
        candidate={candidate()}
        onInvoiceChanged={onInvoiceChanged}
      />,
    );

  beforeEach(() => {
    vi.mocked(accountingApi.confirm).mockReset();
  });

  it.each([
    ["its code", changed()],
    ["today's text alone", new Error(TEXT)],
  ])(
    "told by %s, it goes to the page with the notice, and the panel keeps no line of its own",
    async (_, refusal) => {
      vi.mocked(accountingApi.confirm).mockRejectedValue(refusal);
      const onInvoiceChanged = vi.fn();
      panel(onInvoiceChanged);
      fireEvent.click(await confirmButton());
      await waitFor(() =>
        expect(onInvoiceChanged).toHaveBeenCalledWith(
          INVOICE_CHANGED_NOTICE,
          candidate().invoice_id,
        ),
      );
      expect(onInvoiceChanged).toHaveBeenCalledTimes(1);
      expect(screen.queryByRole("alert")).toBeNull();
    },
  );

  it("any other refusal stays a line in the panel and asks the page for nothing", async () => {
    vi.mocked(accountingApi.confirm).mockRejectedValue(
      new Error("bank transaction 1 is not unmatched"),
    );
    const onInvoiceChanged = vi.fn();
    panel(onInvoiceChanged);
    fireEvent.click(await confirmButton());
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This transfer was already handled.",
    );
    expect(onInvoiceChanged).not.toHaveBeenCalled();
  });

  it("with no page to read the invoices again, the panel says it and asks for a reload", async () => {
    vi.mocked(accountingApi.confirm).mockRejectedValue(changed());
    panel();
    fireEvent.click(await confirmButton());
    expect(await screen.findByRole("alert")).toHaveTextContent(RELOAD);
  });
});

// ── An input kept from before the transfer started again answers nothing after it ──

describe("An input kept from an earlier state of the transfer", () => {
  const kept = (element: HTMLElement) => {
    const key = Object.keys(element).find((name) =>
      name.startsWith("__reactProps$"),
    );
    if (!key) throw new Error("rendered props not found");
    return (
      element as unknown as Record<
        string,
        { onChange: (event?: unknown) => void }
      >
    )[key].onChange;
  };
  const txn = {
    id: 7,
    amount_idr: 1_000_000,
    description: "TRF",
    txn_date: "2026-01-15",
  };
  const paidInFull = () => screen.getByRole("radio", { name: /Paid in full/ });

  it("does not answer the difference question, and the same click made now does", async () => {
    const short = (epoch: number) => (
      <PaymentPanelFixture
        txn={txn}
        candidate={candidate({ invoice_amount_idr: 1_470_000 })}
        epoch={epoch}
      />
    );
    const view = render(short(0));
    const before = kept(paidInFull());
    view.rerender(short(1));
    act(() => before());
    expect(paidInFull()).not.toBeChecked();
    expect(
      screen.getByRole("button", { name: "Choose one above" }),
    ).toBeDisabled();
    fireEvent.click(paidInFull());
    expect(paidInFull()).toBeChecked();
    expect(await confirmButton()).toBeEnabled();
  });

  it("does not approve another company's invoice, and the same click made now does", async () => {
    const other = (epoch: number) => (
      <PaymentPanelFixture
        txn={{ ...txn, amount_idr: 500000 }}
        candidate={candidate({
          other_company: true,
          issuer_company_name: "PT Example Issuer",
        })}
        epoch={epoch}
      />
    );
    const view = render(other(0));
    const before = kept(screen.getByRole("checkbox"));
    view.rerender(other(1));
    act(() => before({ target: { checked: true } }));
    expect(screen.getByRole("checkbox")).not.toBeChecked();
    expect(
      screen.getByRole("button", { name: "Choose one above" }),
    ).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox"));
    expect(screen.getByRole("checkbox")).toBeChecked();
    expect(await confirmButton()).toBeEnabled();
  });
});

describe("the Confirm button says whose invoice it marks paid", () => {
  const panel = (client_name: string, amount = 500000) =>
    render(
      <PaymentPanelFixture
        txn={{
          id: 81,
          amount_idr: amount,
          description: "TRF CONTOH",
          txn_date: "2026-01-15",
        }}
        candidate={candidate({ client_name, balance_idr: 500000 })}
      />,
    );

  it("names the picked invoice's client, on a button that wraps a long name", () => {
    panel("Ana Contoh");
    const named = screen.getByRole("button", {
      name: "Confirm payment for Ana Contoh",
    });
    expect(named).toBeEnabled();
    expect(named).toHaveClass("!whitespace-normal", "!h-auto", "max-w-full");
  });

  it("keeps the plain words when the invoice names no client", () => {
    panel("   ");
    const plain = screen.getByRole("button", { name: "Confirm payment" });
    expect(plain).toBeEnabled();
    expect(plain).not.toHaveClass("!whitespace-normal");
  });

  it("asks for the difference first, and names the client once it is answered", () => {
    panel("Ana Contoh", 400000);
    expect(
      screen.getByRole("button", { name: "Choose one above" }),
    ).toBeDisabled();
    fireEvent.click(screen.getByRole("radio", { name: /part payment/i }));
    expect(
      screen.getByRole("button", { name: "Confirm payment for Ana Contoh" }),
    ).toBeEnabled();
  });
});

describe("a transfer that turns old while it is open", () => {
  it("is asked again with the old payment's start, No, and sends historical", async () => {
    vi.setSystemTime(new Date("2026-01-17T15:59:00Z")); // 23:59 WITA, day 7
    const panel = () => (
      <PaymentPanelFixture
        txn={{
          id: 91,
          amount_idr: 500000,
          description: "TRF CONTOH",
          txn_date: "2026-01-10",
        }}
        candidate={candidate({ balance_idr: 500000 })}
      />
    );
    const view = render(panel());
    expect(
      screen.getByRole("group", { name: "Send the 'payment received' emails?" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Yes, send them" })).toBeChecked();
    vi.setSystemTime(new Date("2026-01-17T16:01:00Z")); // 00:01 WITA, day 8
    view.rerender(panel());
    expect(
      screen.getByRole("group", {
        name: "This payment arrived on Sat 10 Jan. Send the 'payment received' emails?",
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("radio", { name: "No, it is an old payment" }),
    ).toBeChecked();
    vi.mocked(accountingApi.confirm).mockResolvedValueOnce({} as never);
    fireEvent.click(
      screen.getByRole("button", { name: /^Confirm payment for / }),
    );
    await waitFor(() =>
      expect(accountingApi.confirm).toHaveBeenCalledWith(
        expect.objectContaining({ historical: true }),
      ),
    );
  });
});
