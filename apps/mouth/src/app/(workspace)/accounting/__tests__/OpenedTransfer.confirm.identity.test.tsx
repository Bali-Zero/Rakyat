/**
 * The confirm dialog names the invoice and states what confirming does. All values invented.
 */

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { vi, describe, it, expect, beforeEach, afterEach } from "vitest";
import { PaymentPanelFixture } from "./PaymentPanelFixture";
import { accountingApi } from "@/lib/api/workspace/accounting.api";
import { PART_PAYMENT_EMAIL_NOTE } from "../_components/accountingMessages";
import { candidate } from "./fixtures";

const toast = vi.hoisted(() => ({
  error: vi.fn(),
  success: vi.fn(),
  toast: vi.fn(),
  dismiss: vi.fn(),
  warning: vi.fn(),
}));
vi.mock("@/components/ui/toast", () => ({ useToast: () => toast }));
vi.mock("@/lib/logger");
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: { confirm: vi.fn() },
}));

const STATEMENT =
  "Marks the invoice paid. A case waiting for this payment starts.";
const WAY_BACK = "You can undo it from Done today.";

const full = {
  invoice_number: "INV-000000-00001",
  invoice_issued_at: "2026-01-10T00:00:00+00:00",
  service_name: "Example service",
};

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-01-20T04:00:00Z")); // 12:00 WITA
  vi.clearAllMocks();
});

afterEach(() => vi.useRealTimers());

function renderPanel(
  over: Parameters<typeof candidate>[0] = {},
  amount = 500000,
) {
  return render(
    <PaymentPanelFixture
      txn={{
        id: 1,
        amount_idr: amount,
        description: "TRF CONTOH",
        txn_date: "2026-01-15",
      }}
      candidate={candidate(over)}
    />,
  );
}

const confirmButton = () => screen.getByRole("button", { name: /^Confirm / });
const choose = (name: RegExp) =>
  fireEvent.click(screen.getByRole("radio", { name }));
const opened = () => screen.getByTestId("cc-opened");

function expectPartialNote() {
  expect(screen.getByTestId("cc-note")).toHaveTextContent(
    "part payment leaves the invoice open",
  );
  expect(screen.getByTestId("confirm-email-note")).toHaveTextContent(
    PART_PAYMENT_EMAIL_NOTE,
  );
}

describe("the compact invoice identity", () => {
  it("shows the number, issued date, service and invoice amount", () => {
    renderPanel(full);
    for (const value of [
      "INV-000000-00001",
      "10 Jan",
      "Example service",
      "500.000",
    ])
      expect(opened()).toHaveTextContent(value);
  });
  it.each([
    { invoice_number: null, invoice_issued_at: null, service_name: null },
    {},
    { invoice_number: 7, invoice_issued_at: {}, service_name: 3 },
  ])("uses the no-number fallback and omits unknown details", (over) => {
    renderPanel(over as never);
    expect(opened()).toHaveTextContent("No invoice number");
    expect(opened()).not.toHaveTextContent(
      /Issued|null|undefined|object Object/,
    );
  });
});

describe("the visible note under the primary action", () => {
  it.each([
    ["exact", {}, 500000],
    ["withheld", { likely_withheld: true }, 450000],
    ["partial", {}, 400000],
  ] as const)(
    "%s explains the result and the way back",
    (kind, over, amount) => {
      renderPanel(over, amount);
      if (kind === "partial") choose(/Part payment/);
      const statement = screen.getByTestId("cc-note");
      expect(statement).toBeVisible();
      expect(statement).toHaveTextContent(
        kind === "partial"
          ? "A part payment leaves the invoice open for the rest."
          : STATEMENT,
      );
      expect(statement).toHaveTextContent(WAY_BACK);
      expect(
        confirmButton().compareDocumentPosition(statement) &
          Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy();
    },
  );
});

describe("the success toast", () => {
  it("names the invoice number when there is one", async () => {
    vi.mocked(accountingApi.confirm).mockResolvedValue({} as never);
    renderPanel(full);
    fireEvent.click(confirmButton());
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith(
        "Payment confirmed",
        "INV-000000-00001 · CONTOH PT marked paid",
      ),
    );
  });

  it.each([
    ["absent", {}],
    ["whitespace only", { invoice_number: "   " }],
  ])("is unchanged when the number is %s", async (_n, over) => {
    vi.mocked(accountingApi.confirm).mockResolvedValue({} as never);
    renderPanel(over);
    fireEvent.click(confirmButton());
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith(
        "Payment confirmed",
        "CONTOH PT marked paid",
      ),
    );
  });
});

describe("odd invoice fields and unknown reasons", () => {
  it.each(["n/a", ["2026-01-10"]])(
    "omits an unusable issue date and blank number",
    (issued) => {
      renderPanel({
        invoice_number: "   ",
        invoice_issued_at: issued as never,
      });
      expect(opened()).toHaveTextContent("No invoice number");
      expect(opened()).toHaveTextContent("No date");
    },
  );
  it("shows the selected client and every reason", () => {
    renderPanel({
      client_name: "PT CONTOH",
      reasons: ["first reason", "second reason"],
    });
    expect(opened()).toHaveTextContent("PT CONTOH");
    expect(opened()).toHaveTextContent("first reason");
    expect(opened()).toHaveTextContent("second reason");
  });
});

describe("the transfer the panel records: amount, date and memo of THAT transfer", () => {
  // Two transfers of the same amount, distinguishable only by date and memo.
  const first = {
    id: 11,
    amount_idr: 2415000,
    description: "TRF CONTOH SATU INV-000000-00001",
    txn_date: "2026-01-18",
  };
  const second = {
    id: 12,
    amount_idr: 2415000,
    description: "TRF CONTOH DUA INV-000000-00002",
    txn_date: "2026-01-17",
  };

  function renderFor(txn: typeof first, over = {}) {
    return render(
      <PaymentPanelFixture
        txn={txn}
        candidate={candidate({ invoice_amount_idr: 2415000, ...over })}
      />,
    );
  }

  it("shows the date and the memo next to the amount, labelled (in the transfer heading)", () => {
    renderFor(second);
    const head = opened().querySelector("header")!;
    expect(head).toHaveTextContent("Sat 17 Jan");
    expect(head).toHaveTextContent(second.description);
    expect(head).toHaveTextContent("2.415.000");
  });

  it("of two transfers with the same amount, shows the chosen one's and none of the other's", () => {
    renderFor(second);
    const text = document.body.textContent ?? "";
    expect(text).toContain(second.description);
    expect(text).toContain("Sat 17 Jan");
    expect(text).not.toContain(first.description);
    expect(text).not.toContain("Sun 18 Jan");
  });

  it("confirming sends that transfer's id, amount, memo and date, once", async () => {
    vi.mocked(accountingApi.confirm).mockResolvedValue({} as never);
    renderFor(second, { practice_id: 202, invoice_id: 302 });
    fireEvent.click(confirmButton());
    await waitFor(() => expect(accountingApi.confirm).toHaveBeenCalledTimes(1));
    expect(accountingApi.confirm).toHaveBeenCalledWith(
      expect.objectContaining({
        bank_txn_id: 12,
        practice_id: 202,
        invoice_id: 302,
        amount_applied_idr: 2415000,
        payment_reference: "TRF CONTOH DUA INV-000000-00002",
        movement_date: "2026-01-17",
      }),
    );
  });

  it.each([
    ["empty", ""],
    ["null", null],
  ])("a %s memo reads (no memo), as in the inbox row", (_n, description) => {
    renderFor({ ...second, description: description as never });
    expect(screen.getByText("(no memo)")).toHaveTextContent(/^\(no memo\)$/);
  });
});

describe("an instalment against what is still owed", () => {
  const partly = {
    invoice_amount_idr: 10000000,
    paid_idr: 6000000,
    balance_idr: 4000000,
  };

  it("a 4M transfer completing a 10M invoice with 6M paid reads Confirm payment", () => {
    renderPanel(partly, 4000000);
    expect(confirmButton()).toHaveTextContent("Confirm payment");
    expect(opened()).toHaveTextContent("Already paid Rp 6.000.000");
    expect(opened()).toHaveTextContent("Remaining Rp 4.000.000");
    expect(screen.queryByRole("radiogroup")).toBeNull();
  });

  it("a 3M transfer against the 4M balance is still partial", () => {
    renderPanel(partly, 3000000);
    expect(screen.getByRole("radiogroup")).toHaveAccessibleName(
      "This transfer is Rp\u00a01.000.000 less than what is left on the invoice.",
    );
    choose(/Part payment/);
    expectPartialNote();
  });

  it("with nothing paid there are no Already paid / Remaining lines", () => {
    renderPanel({}, 500000);
    expect(opened()).not.toHaveTextContent("Already paid");
    expect(opened()).not.toHaveTextContent("Remaining");
    expect(confirmButton()).toHaveTextContent("Confirm payment");
  });

  it("an older backend (no balance field) is judged against the invoice amount", () => {
    renderPanel({ invoice_amount_idr: 10000000 }, 4000000);
    choose(/Part payment/);
    expectPartialNote();
  });
});

describe("an overpayment applies at most the balance", () => {
  const invoice = { invoice_amount_idr: 10000000 };

  it("a 25M transfer against a 10M invoice applies 10M and says what stays in your to-do list", async () => {
    renderPanel(invoice, 25000000);
    choose(/another invoice/);
    expect(confirmButton()).toHaveTextContent("Confirm payment");
    expect(opened()).toHaveTextContent("Applied here: Rp 10.000.000");
    expect(screen.getByTestId("inbox-excess")).toHaveTextContent(
      "Rp 15.000.000 stays in your to-do list to be matched.",
    );
    expect(screen.getByTestId("inbox-excess").className).toContain(
      "text-[var(--state-warning)]",
    );
    fireEvent.click(confirmButton());
    await waitFor(() => expect(accountingApi.confirm).toHaveBeenCalled());
    expect(accountingApi.confirm).toHaveBeenCalledWith(
      expect.objectContaining({
        amount_applied_idr: 10000000,
        new_status: "paid",
        pph_withheld_idr: 0,
      }),
    );
  });

  it("the cap is the balance of an instalment, not the invoice amount", async () => {
    renderPanel(
      { invoice_amount_idr: 10000000, paid_idr: 6000000, balance_idr: 4000000 },
      9000000,
    );
    choose(/another invoice/);
    expect(screen.getByTestId("inbox-excess")).toHaveTextContent(
      "Rp 5.000.000",
    );
    fireEvent.click(confirmButton());
    await waitFor(() => expect(accountingApi.confirm).toHaveBeenCalled());
    expect(accountingApi.confirm).toHaveBeenCalledWith(
      expect.objectContaining({ amount_applied_idr: 4000000 }),
    );
  });

  it("a transfer within the 1000 tolerance above the balance is applied whole, no excess", async () => {
    renderPanel(invoice, 10000500);
    expect(screen.queryByText(/stays in your to-do list/)).toBeNull();
    expect(opened()).not.toHaveTextContent("Applied here");
    fireEvent.click(confirmButton());
    await waitFor(() => expect(accountingApi.confirm).toHaveBeenCalled());
    expect(accountingApi.confirm).toHaveBeenCalledWith(
      expect.objectContaining({ amount_applied_idr: 10000500 }),
    );
  });

  it("an exact transfer enables payment and shows no difference or excess line", () => {
    renderPanel(invoice, 10000000);
    expect(screen.queryByText(/stays in your to-do list/)).toBeNull();
    expect(screen.queryByTestId("cc-fx-line")).toBeNull();
    expect(confirmButton()).toBeEnabled();
  });

  it("a short transfer is applied whole and stays partial", async () => {
    renderPanel(invoice, 3000000);
    choose(/Part payment/);
    expectPartialNote();
    expect(screen.queryByText(/stays in your to-do list/)).toBeNull();
    fireEvent.click(confirmButton());
    await waitFor(() => expect(accountingApi.confirm).toHaveBeenCalled());
    expect(accountingApi.confirm).toHaveBeenCalledWith(
      expect.objectContaining({ amount_applied_idr: 3000000, new_status: "partial" }),
    );
  });
});
