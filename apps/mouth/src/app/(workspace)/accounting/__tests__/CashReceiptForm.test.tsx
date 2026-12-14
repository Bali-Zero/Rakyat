import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CashReceiptForm } from "../_components/CashReceiptForm";
import { CASH_EMAIL_NOTE, GENERIC_ERROR } from "../_components/accountingMessages";
import { ccFull } from "../_components/ccFormat";
import { accountingApi } from "@/lib/api/workspace/accounting.api";

const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn(), toast: vi.fn(), dismiss: vi.fn(), warning: vi.fn() }));
vi.mock("@/components/ui/toast", () => ({ useToast: () => toast }));
const strip = vi.hoisted(() => ({ real: false }));
vi.mock("../_components/CompanyStrip", async (importActual) => {
  const actual = await importActual<typeof import("../_components/CompanyStrip")>();
  const rows = [
    { key: "bnk", company_name: "PT CONTOH BNK", bank_name: "BANK BNK", account_number: "1", data_through: "2026-12-03", statements: 1, to_reconcile: 4 },
    { key: "lain", company_name: "CV CONTOH LAIN", bank_name: null, account_number: null, data_through: null, statements: 0, to_reconcile: 0 },
  ];
  return {
    useCompanies: () => ({ status: "ok", rows: strip.real ? rows : [] }),
    CompanyStrip: (props: Parameters<typeof actual.CompanyStrip>[0]) =>
      strip.real ? (
        <actual.CompanyStrip {...props} />
      ) : (
        <>
          <button onClick={() => props.onSelect("bnk")}>BNK</button>
          <button onClick={() => props.onSelect("lain")}>LAIN</button>
        </>
      ),
  };
});
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: { getCashInvoices: vi.fn(), createCashReceipt: vi.fn() },
}));
const api = vi.mocked(accountingApi);
const UNSURE =
  'We could not confirm that the receipt was recorded. Stay on this form and do not reload the page. Press "Record cash receipt" again, then "Record cash", without changing anything: the same receipt is not recorded twice. If it keeps failing, leave this page open and tell Zero.';
const RETRY =
  "If you try again from this form, the same receipt is not recorded twice.";
const RETRY_AFTER_SIGN_IN =
  "Your session expired. Sign in again, then record the same receipt again in this tab, with nothing changed: it is not recorded twice.";
const PENDING_KEY = "accounting:cash-receipt:pending";
let ids = 0;

beforeEach(() => {
  vi.restoreAllMocks();
  sessionStorage.clear();
  vi.resetAllMocks();
  strip.real = false;
  ids = 0;
  vi.stubGlobal("crypto", { randomUUID: () => `uuid-${++ids}` });
  api.getCashInvoices.mockResolvedValue({
    items: [
      {
        invoice_id: 1,
        invoice_number: "INV-1",
        practice_id: 2,
        client_name: "Client",
        service_name: "Visa",
        // the invoice's total, unlike what is left: a rule reading the total would let 250 through
        amount_idr: 250,
        // The previous API representation of a PostgreSQL NUMERIC during rollout.
        outstanding_idr: JSON.parse('"100.00"'),
      },
    ],
  });
});

async function ready(
  props: { onCancel?: () => void; onDone?: (day: string) => void } = {},
  companyName = "BNK",
  invoiceText: RegExp = /INV-1/,
) {
  const view = render(<CashReceiptForm onDone={vi.fn()} {...props} />);
  fireEvent.click(screen.getByRole("button", { name: companyName }));
  fireEvent.change(screen.getByLabelText("Find invoice"), {
    target: { value: "INV" },
  });
  fireEvent.click(await screen.findByText(invoiceText));
  return view;
}

const step = () =>
  fireEvent.click(screen.getByRole("button", { name: "Record cash receipt" }));
const confirmStep = () =>
  fireEvent.click(screen.getByRole("button", { name: "Record cash" }));

describe("CashReceiptForm", () => {
  it("asks which company received the cash once and keeps the chosen company", () => {
    strip.real = true;
    render(<CashReceiptForm onDone={vi.fn()} />);
    expect(screen.getByText("Which company received the cash?")).toBeInTheDocument();
    expect(
      screen.getByRole("radiogroup", { name: "Which company received the cash?" }),
    ).not.toHaveAttribute("aria-label");
    expect(screen.getByTestId("cc-company-bnk").textContent).toBe("PT CONTOH BNK");
    expect(screen.getByTestId("cc-company-lain").textContent).toBe("CV CONTOH LAIN");
    expect(screen.queryByTestId("cc-company-dot")).toBeNull();
    fireEvent.click(screen.getByTestId("cc-company-bnk"));
    expect(screen.getAllByTestId("cc-company-dot")).toHaveLength(1);
    fireEvent.click(screen.getByTestId("cc-company-bnk"));
    expect(screen.getByTestId("cc-company-bnk")).toHaveAttribute("aria-checked", "true");
    expect(screen.getByLabelText("Find invoice")).toBeInTheDocument();
    expect(screen.getByTestId("cc-company-bnk")).toHaveAttribute("aria-checked", "true");
    expect(screen.getByTestId("cc-company-lain")).toHaveAttribute("aria-checked", "false");
  });

  it("asks first: nothing is sent until Record cash, Back sends nothing", async () => {
    await ready();
    step();
    // the line that says a write is on its way is empty until there is one
    expect(screen.getByTestId("cc-cash-recording")).toBeEmptyDOMElement();
    const dialog = screen.getByRole("dialog", { name: "Record this cash?" });
    expect(dialog).toHaveTextContent("Client");
    expect(dialog).toHaveTextContent("INV-1");
    expect(dialog).toHaveTextContent("Rp");
    expect(dialog).toHaveTextContent(CASH_EMAIL_NOTE);
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(api.createCashReceipt).not.toHaveBeenCalled();
    step();
    expect(api.createCashReceipt).not.toHaveBeenCalled();
    api.createCashReceipt.mockResolvedValueOnce({
      cashout_id: 9,
      status_after: "paid",
      outstanding_idr: 0,
    });
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));
  });

  it("states the email as a rule on completing the invoice, for a part and a full amount", async () => {
    await ready();
    fireEvent.change(screen.getByLabelText("Amount IDR"), {
      target: { value: "50" },
    });
    step();
    const part = screen.getByRole("dialog", { name: "Record this cash?" });
    // the backend re-reads the balance under lock, so a part payment here can still complete it
    expect(part).toHaveTextContent(CASH_EMAIL_NOTE);
    expect(part).not.toHaveTextContent("No email yet");
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    fireEvent.change(screen.getByLabelText("Amount IDR"), {
      target: { value: "100" },
    });
    step();
    const full = screen.getByRole("dialog", { name: "Record this cash?" });
    expect(full).toHaveTextContent(CASH_EMAIL_NOTE);
    expect(full).not.toHaveTextContent("No email yet");
  });

  it("keeps the UUID and form data for an ambiguous retry, then reports the receipt", async () => {
    await ready();
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));
    api.createCashReceipt.mockResolvedValueOnce({
      cashout_id: 9,
      status_after: "partial",
      outstanding_idr: 50,
    });
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    // no answer came: it may be recorded, so she is told to stay and send the same receipt again
    expect(toast.error).toHaveBeenCalledWith(
      "Check cash receipt",
      UNSURE,
    );
    expect(toast.error.mock.calls[0][1]).not.toMatch(/reload the page and try again/i);
    // the toast goes after eight seconds: the same words stay above the button, tied to it
    const record = screen.getByRole("button", { name: "Record cash receipt" });
    expect(screen.getByTestId("cc-cash-unsure")).toHaveTextContent(
      UNSURE,
    );
    expect(record).toHaveAccessibleDescription(
      UNSURE,
    );
    expect(record).toBeEnabled();
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(2));
    expect(api.createCashReceipt.mock.calls[0][0].request_id).toBe(
      api.createCashReceipt.mock.calls[1][0].request_id,
    );
    await waitFor(() => expect(toast.success).toHaveBeenCalled());
    // an answer came: the line is over
    expect(screen.queryByTestId("cc-cash-unsure")).toBeNull();
  });

  it("the line about a write with no answer is about that request: it goes when she changes anything", async () => {
    await ready();
    api.createCashReceipt.mockRejectedValueOnce(new Error("Failed to fetch"));
    step();
    confirmStep();
    expect(await screen.findByTestId("cc-cash-unsure")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Amount IDR"), { target: { value: "50" } });
    expect(screen.queryByTestId("cc-cash-unsure")).toBeNull();
    expect(screen.getByRole("button", { name: "Record cash receipt" })).toHaveAccessibleDescription("");
    // a failure of the server itself is no answer either; and a write still on its way shows
    // the status line, not the old warning
    api.createCashReceipt.mockRejectedValueOnce(
      Object.assign(new Error("Bad Gateway"), { statusCode: 502 }),
    );
    step();
    confirmStep();
    expect(await screen.findByTestId("cc-cash-unsure")).toBeInTheDocument();
    expect(toast.error).toHaveBeenLastCalledWith(
      "Check cash receipt",
      UNSURE,
    );
    api.createCashReceipt.mockImplementationOnce(() => new Promise(() => {}) as never);
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(3));
    expect(screen.queryByTestId("cc-cash-unsure")).toBeNull();
  });

  it("a refusal the page knows keeps its own words, with where to try again", async () => {
    await ready();
    api.createCashReceipt.mockRejectedValueOnce(
      Object.assign(new Error("The amount exceeds the current invoice balance. Refresh the invoice list."), { statusCode: 422 }),
    );
    step();
    confirmStep();
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    expect(toast.error).toHaveBeenCalledWith(
      "Check cash receipt",
      "The amount exceeds the current invoice balance. Refresh the invoice list. If you try again from this form, the same receipt is not recorded twice.",
    );
    // the confirmation is gone and the form is hers again; a refusal is an answer, so no warning line
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.queryByTestId("cc-cash-unsure")).toBeNull();

    // a refusal in words the page does not know is still a refusal: nothing was recorded, so
    // the general sentence (a reload is safe here) and no warning line
    api.createCashReceipt.mockRejectedValueOnce(
      Object.assign(new Error("Validation error: body.amount_idr: nope"), { statusCode: 422 }),
    );
    step();
    confirmStep();
    await waitFor(() => expect(toast.error).toHaveBeenCalledTimes(2));
    expect(toast.error).toHaveBeenLastCalledWith("Check cash receipt", GENERIC_ERROR);
    expect(screen.queryByTestId("cc-cash-unsure")).toBeNull();
    expect(screen.getByRole("button", { name: "Record cash receipt" })).toBeEnabled();
  });

  it("the browser's own deadline is a write with no answer: the status decides, not the words", async () => {
    await ready();
    api.createCashReceipt.mockRejectedValueOnce(new Error("Request timeout"));
    step();
    confirmStep();
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    expect(toast.error).toHaveBeenCalledWith("Check cash receipt", UNSURE);
    expect(toast.error.mock.calls[0][1]).not.toMatch(/took too long/i);
    expect(toast.error.mock.calls[0][1]).not.toMatch(/reload the page to see/i);
    expect(screen.getByTestId("cc-cash-unsure")).toHaveTextContent(UNSURE);
    const record = screen.getByRole("button", { name: "Record cash receipt" });
    expect(record).toHaveAccessibleDescription(UNSURE);
    expect(record).toBeEnabled();
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(2));
    expect(api.createCashReceipt.mock.calls[0][0].request_id).toBe(
      api.createCashReceipt.mock.calls[1][0].request_id,
    );
  });

  it("uses the pending request id again after the form is remounted with the same values", async () => {
    const firstView = await ready();
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));
    const firstId = api.createCashReceipt.mock.calls[0][0].request_id;
    firstView.unmount();

    await ready();
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(2));
    expect(api.createCashReceipt.mock.calls[1][0].request_id).toBe(firstId);
  });

  it("writes the pending slot before calling createCashReceipt", async () => {
    await ready();
    let slotDuringCall: string | null = null;
    api.createCashReceipt.mockImplementationOnce(() => {
      slotDuringCall = sessionStorage.getItem(PENDING_KEY);
      return new Promise(() => {}) as never;
    });

    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));

    const sentId = api.createCashReceipt.mock.calls[0][0].request_id;
    expect(slotDuringCall).not.toBeNull();
    expect(JSON.parse(slotDuringCall ?? "").requestId).toBe(sentId);
  });

  it("does not read the pending slot before the first press", async () => {
    const getItem = vi.spyOn(Storage.prototype, "getItem");
    render(<CashReceiptForm onDone={vi.fn()} />);
    expect(getItem).toHaveBeenCalledTimes(0);

    fireEvent.click(screen.getByRole("button", { name: "BNK" }));
    fireEvent.change(screen.getByLabelText("Find invoice"), {
      target: { value: "INV" },
    });
    fireEvent.click(await screen.findByText(/INV-1/));
    fireEvent.change(screen.getByLabelText("Amount IDR"), {
      target: { value: "50" },
    });
    fireEvent.change(screen.getByLabelText("Date received"), {
      target: { value: "2026-11-30" },
    });
    fireEvent.change(screen.getByLabelText("Receipt number or note (optional)"), {
      target: { value: "R-1" },
    });

    expect(getItem).toHaveBeenCalledTimes(0);
  });

  it("heals malformed pending JSON with the fresh request being sent", async () => {
    sessionStorage.setItem(PENDING_KEY, "{broken");
    await ready();
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));

    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));

    const sentId = api.createCashReceipt.mock.calls[0][0].request_id;
    expect(JSON.parse(sessionStorage.getItem(PENDING_KEY) as string).requestId).toBe(
      sentId,
    );
  });

  it("ignores an empty request id even when its fingerprint matches", async () => {
    const firstView = await ready();
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));
    const pending = JSON.parse(sessionStorage.getItem(PENDING_KEY) as string);
    sessionStorage.setItem(
      PENDING_KEY,
      JSON.stringify({ ...pending, requestId: "" }),
    );
    firstView.unmount();

    await ready();
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(2));

    const sentId = api.createCashReceipt.mock.calls[1][0].request_id;
    expect(sentId).not.toBe("");
    expect(JSON.parse(sessionStorage.getItem(PENDING_KEY) as string).requestId).toBe(
      sentId,
    );
  });

  it.each([
    { ageMinutes: 31, reuses: false },
    { ageMinutes: 29, reuses: true },
  ])(
    "$ageMinutes-minute-old pending slot reuse is $reuses",
    async ({ ageMinutes, reuses }) => {
      const base = Date.now();
      const now = vi.spyOn(Date, "now").mockReturnValue(base);
      try {
        const firstView = await ready();
        api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
        step();
        confirmStep();
        await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));
        const firstId = api.createCashReceipt.mock.calls[0][0].request_id;
        firstView.unmount();
        now.mockReturnValue(base + ageMinutes * 60 * 1000);

        await ready();
        api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
        step();
        confirmStep();
        await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(2));

        const secondId = api.createCashReceipt.mock.calls[1][0].request_id;
        if (reuses) expect(secondId).toBe(firstId);
        else expect(secondId).not.toBe(firstId);
      } finally {
        now.mockRestore();
      }
    },
  );

  it('compares a remounted receipt reference after trimming " R-1 "', async () => {
    const firstView = await ready();
    fireEvent.change(screen.getByLabelText("Receipt number or note (optional)"), {
      target: { value: " R-1 " },
    });
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));
    const firstId = api.createCashReceipt.mock.calls[0][0].request_id;
    firstView.unmount();

    await ready();
    fireEvent.change(screen.getByLabelText("Receipt number or note (optional)"), {
      target: { value: "R-1" },
    });
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(2));

    expect(api.createCashReceipt.mock.calls[1][0].request_id).toBe(firstId);
  });

  it("uses a fresh request id after the form is remounted with different values", async () => {
    const firstView = await ready();
    fireEvent.change(screen.getByLabelText("Amount IDR"), { target: { value: "50" } });
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));
    const firstId = api.createCashReceipt.mock.calls[0][0].request_id;
    firstView.unmount();

    await ready();
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(2));
    expect(api.createCashReceipt.mock.calls[1][0].request_id).not.toBe(firstId);
  });

  it.each([
    { field: "movement date", label: "Date received", value: "2026-11-30" },
    { field: "reference", label: "Receipt number or note (optional)", value: "RCPT-2" },
  ])("uses a fresh request id after a remount with a different $field", async ({ label, value }) => {
    const firstView = await ready();
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));
    const firstId = api.createCashReceipt.mock.calls[0][0].request_id;
    firstView.unmount();

    await ready();
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(2));
    expect(api.createCashReceipt.mock.calls[1][0].request_id).not.toBe(firstId);
  });

  it("uses a fresh request id after a remount with a different company", async () => {
    const firstView = await ready();
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));
    const firstId = api.createCashReceipt.mock.calls[0][0].request_id;
    firstView.unmount();

    await ready({}, "LAIN");
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(2));
    expect(api.createCashReceipt.mock.calls[1][0].request_id).not.toBe(firstId);
  });

  it("uses a fresh request id after a remount with a different invoice", async () => {
    const firstView = await ready();
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));
    const firstId = api.createCashReceipt.mock.calls[0][0].request_id;
    firstView.unmount();

    api.getCashInvoices.mockResolvedValue({
      items: [
        {
          invoice_id: 2,
          invoice_number: "INV-2",
          practice_id: 3,
          client_name: "Client 2",
          service_name: "Service 2",
          amount_idr: 100,
          outstanding_idr: 100,
        },
      ],
    });
    await ready({}, "BNK", /INV-2/);
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(2));
    expect(api.createCashReceipt.mock.calls[1][0].request_id).not.toBe(firstId);
  });

  it("restores the pending request id after an edit is undone", async () => {
    await ready();
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));
    const firstId = api.createCashReceipt.mock.calls[0][0].request_id;

    fireEvent.change(screen.getByLabelText("Amount IDR"), { target: { value: "50" } });
    fireEvent.change(screen.getByLabelText("Amount IDR"), { target: { value: "100" } });
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(2));
    expect(api.createCashReceipt.mock.calls[1][0].request_id).toBe(firstId);
  });

  it("clears the pending request after success", async () => {
    await ready();
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));
    const firstId = api.createCashReceipt.mock.calls[0][0].request_id;

    api.createCashReceipt.mockResolvedValueOnce({
      cashout_id: 9,
      status_after: "paid",
      outstanding_idr: 0,
    });
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(2));
    expect(api.createCashReceipt.mock.calls[1][0].request_id).toBe(firstId);

    api.createCashReceipt.mockResolvedValueOnce({
      cashout_id: 10,
      status_after: "paid",
      outstanding_idr: 0,
    });
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(3));
    expect(api.createCashReceipt.mock.calls[2][0].request_id).not.toBe(firstId);
  });

  it("clears the pending request after a first-attempt 422 refusal", async () => {
    await ready();
    api.createCashReceipt.mockRejectedValueOnce(
      Object.assign(new Error("The amount exceeds the current invoice balance. Refresh the invoice list."), { statusCode: 422 }),
    );
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));
    const firstId = api.createCashReceipt.mock.calls[0][0].request_id;

    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(2));
    expect(api.createCashReceipt.mock.calls[1][0].request_id).not.toBe(firstId);
  });

  it("treats a 422 answering an unconfirmed retry as a refusal", async () => {
    await ready();
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));

    const refusal =
      "The amount exceeds the current invoice balance. Refresh the invoice list.";
    api.createCashReceipt.mockRejectedValueOnce(
      Object.assign(new Error(refusal), { statusCode: 422 }),
    );
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(2));

    expect(sessionStorage.getItem(PENDING_KEY)).toBeNull();
    expect(screen.queryByTestId("cc-cash-unsure")).toBeNull();
    expect(toast.error).toHaveBeenLastCalledWith(
      "Check cash receipt",
      `${refusal} ${RETRY}`,
    );
  });

  it.each([
    {
      statusCode: 401,
      message: "Authentication required",
      refusal: "Your session expired. Sign in again.",
    },
    {
      statusCode: 429,
      message: "Too Many Requests",
      refusal: "",
    },
  ])("keeps the pending request and warning when a retry is refused with $statusCode", async ({ statusCode, message, refusal }) => {
    await ready();
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));
    const firstId = api.createCashReceipt.mock.calls[0][0].request_id;

    api.createCashReceipt.mockRejectedValueOnce(
      Object.assign(new Error(message), { statusCode }),
    );
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(2));
    expect(api.createCashReceipt.mock.calls[1][0].request_id).toBe(firstId);
    // Words the page does not know add nothing: the generic sentence says to reload.
    expect(toast.error).toHaveBeenLastCalledWith(
      "Check cash receipt",
      statusCode === 401 ? RETRY_AFTER_SIGN_IN : refusal ? `${refusal} ${UNSURE}` : UNSURE,
    );
    expect(screen.getByTestId("cc-cash-unsure")).toHaveTextContent(UNSURE);
    expect(screen.getByRole("button", { name: "Record cash receipt" })).toHaveAccessibleDescription(UNSURE);
    expect(JSON.parse(sessionStorage.getItem(PENDING_KEY) as string).requestId).toBe(
      firstId,
    );

    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(3));
    expect(api.createCashReceipt.mock.calls[2][0].request_id).toBe(firstId);
  });

  it("keeps the in-memory unconfirmed id through a retry 429 when storage throws", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("storage unavailable");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("storage unavailable");
    });
    await ready();
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));
    const firstId = api.createCashReceipt.mock.calls[0][0].request_id;

    api.createCashReceipt.mockRejectedValueOnce(
      Object.assign(new Error("Too Many Requests"), { statusCode: 429 }),
    );
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(2));
    expect(screen.getByTestId("cc-cash-unsure")).toHaveTextContent(UNSURE);

    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(3));
    expect(api.createCashReceipt.mock.calls[2][0].request_id).toBe(firstId);
  });

  it("treats a 408 as no answer and retries with the same request id", async () => {
    await ready();
    api.createCashReceipt.mockRejectedValueOnce(
      Object.assign(new Error("Request Timeout"), { statusCode: 408 }),
    );
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));
    const firstId = api.createCashReceipt.mock.calls[0][0].request_id;
    expect(toast.error).toHaveBeenLastCalledWith("Check cash receipt", UNSURE);
    expect(screen.getByTestId("cc-cash-unsure")).toHaveTextContent(UNSURE);

    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(2));
    expect(api.createCashReceipt.mock.calls[1][0].request_id).toBe(firstId);
  });

  it.each(["getItem", "setItem"] as const)("still records with in-memory request ids when sessionStorage.%s throws", async (method) => {
    vi.spyOn(Storage.prototype, method).mockImplementation(() => {
      throw new Error("storage unavailable");
    });
    await ready();
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));
    const firstId = api.createCashReceipt.mock.calls[0][0].request_id;
    expect(screen.getByTestId("cc-cash-unsure")).toHaveTextContent(UNSURE);

    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(2));
    expect(api.createCashReceipt.mock.calls[1][0].request_id).toBe(firstId);

    fireEvent.change(screen.getByLabelText("Amount IDR"), { target: { value: "50" } });
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(3));
    expect(api.createCashReceipt.mock.calls[2][0].request_id).not.toBe(firstId);
  });

  it.each([500, 502, 504])("a failure of the server itself (%i) is no answer", async (statusCode) => {
    await ready();
    api.createCashReceipt.mockRejectedValueOnce(
      Object.assign(new Error("Internal server error"), { statusCode }),
    );
    step();
    confirmStep();
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    expect(toast.error).toHaveBeenCalledWith("Check cash receipt", UNSURE);
    expect(screen.getByTestId("cc-cash-unsure")).toHaveTextContent(UNSURE);
  });

  it("a 5xx whose words the page knows is still no answer", async () => {
    await ready();
    api.createCashReceipt.mockRejectedValueOnce(
      Object.assign(new Error("The amount exceeds the current invoice balance. Refresh the invoice list."), { statusCode: 502 }),
    );
    step();
    confirmStep();
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    expect(toast.error).toHaveBeenCalledWith("Check cash receipt", UNSURE);
    expect(toast.error.mock.calls[0][1]).not.toContain("The amount exceeds");
    expect(screen.getByTestId("cc-cash-unsure")).toHaveTextContent(UNSURE);
  });

  it.each([400, 499])("a refusal (%i) in words the page does not know is the general sentence", async (statusCode) => {
    await ready();
    api.createCashReceipt.mockRejectedValueOnce(
      Object.assign(new Error("Some words the page does not know"), { statusCode }),
    );
    step();
    confirmStep();
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    expect(toast.error).toHaveBeenCalledWith("Check cash receipt", GENERIC_ERROR);
    expect(screen.queryByTestId("cc-cash-unsure")).toBeNull();
    expect(screen.getByRole("button", { name: "Record cash receipt" })).toBeEnabled();
  });

  it("choosing the company already chosen changes nothing", async () => {
    await ready();
    api.createCashReceipt.mockRejectedValueOnce(new Error("Failed to fetch"));
    step();
    confirmStep();
    expect(await screen.findByTestId("cc-cash-unsure")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "BNK" }));
    expect(screen.getByTestId("cc-cash-unsure")).toBeInTheDocument();
    expect(screen.getByTestId("cc-cash-chosen")).toBeInTheDocument();
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(2));
    expect(api.createCashReceipt.mock.calls[0][0].request_id).toBe(
      api.createCashReceipt.mock.calls[1][0].request_id,
    );
  });

  it("generates a fresh UUID after a payload edit and prevents rapid duplicate submits", async () => {
    await ready();
    let resolve!: (v: any) => void;
    api.createCashReceipt.mockImplementationOnce(
      () =>
        new Promise((r) => {
          resolve = r;
        }) as any,
    );
    step();
    const submit = screen.getByRole("button", { name: "Record cash" });
    fireEvent.click(submit);
    fireEvent.click(submit);
    expect(api.createCashReceipt).toHaveBeenCalledTimes(1);
    const first = api.createCashReceipt.mock.calls[0][0].request_id;
    resolve({ cashout_id: 9, status_after: "partial", outstanding_idr: 50 });
    await waitFor(() => expect(toast.success).toHaveBeenCalled());
    fireEvent.change(screen.getByLabelText("Amount IDR"), {
      target: { value: "50" },
    });
    api.createCashReceipt.mockResolvedValueOnce({
      cashout_id: 10,
      status_after: "partial",
      outstanding_idr: 0,
    });
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(2));
    expect(api.createCashReceipt.mock.calls[1][0].request_id).not.toBe(first);
  });

  it("says what to type to find the invoice", () => {
    render(<CashReceiptForm onDone={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "BNK" }));
    expect(screen.getByLabelText("Find invoice")).toHaveAttribute(
      "placeholder",
      "Type the client's name or the invoice number",
    );
  });

  it("reads the amount back as money and says why the button waits", async () => {
    await ready();
    const amount = screen.getByLabelText("Amount IDR");
    const record = screen.getByRole("button", { name: "Record cash receipt" });
    const read = () => screen.queryByTestId("cc-cash-amount-read");
    const note = () => screen.queryByTestId("cc-cash-amount-note");
    // prefilled with what is left on the invoice
    expect(read()?.textContent).toMatch(/^Rp\s?100$/);
    expect(note()).toBeNull();
    expect(record).toBeEnabled();
    expect(amount).toHaveAccessibleDescription(/^Rp\s?100$/);

    fireEvent.change(amount, { target: { value: "1500000" } });
    expect(read()?.textContent).toMatch(/^Rp\s?1\.500\.000$/);
    expect(note()).toHaveTextContent(/^This is more than what is left to pay on this invoice \(Rp\s?100\)\.$/);
    expect(record).toBeDisabled();

    for (const typed of ["1.500", "1500,50", "abc", "", "-5", "1 500"]) {
      fireEvent.change(amount, { target: { value: typed } });
      expect(read()).toBeNull();
      expect(note()).toHaveTextContent(
        "Write the amount in digits only, without dots or commas. For example 1500000.",
      );
      expect(record).toBeDisabled();
    }

    // digits, so the digits line would be wrong: each case says its own reason
    for (const typed of ["0", "000"]) {
      fireEvent.change(amount, { target: { value: typed } });
      expect(read()).toBeNull();
      expect(note()).toHaveTextContent(/^The amount must be more than zero\.$/);
      expect(record).toBeDisabled();
    }
    fireEvent.change(amount, { target: { value: "99999999999999999999" } });
    expect(read()).toBeNull();
    expect(note()).toHaveTextContent(/^This is more than what is left to pay on this invoice \(Rp\s?100\)\.$/);
    expect(record).toBeDisabled();
    // the invoice's total is 250 and 100 is left: 101 is already too much
    fireEvent.change(amount, { target: { value: "101" } });
    expect(note()).toHaveTextContent(/^This is more than what is left to pay on this invoice \(Rp\s?100\)\.$/);
    expect(record).toBeDisabled();

    fireEvent.change(amount, { target: { value: "50" } });
    expect(read()?.textContent).toMatch(/^Rp\s?50$/);
    expect(note()).toBeNull();
    expect(record).toBeEnabled();
  });

  it("says why the button waits when the day is missing or after today", async () => {
    await ready();
    const day = screen.getByLabelText("Date received") as HTMLInputElement;
    const record = screen.getByRole("button", { name: "Record cash receipt" });
    const note = () => screen.queryByTestId("cc-cash-date-note");
    expect(note()).toBeNull();
    expect(day).toHaveAccessibleDescription("");
    expect(record).toBeEnabled();
    const live = document.getElementById(day.getAttribute("aria-describedby") as string) as HTMLElement;
    expect(live).not.toBeNull();
    expect(live).toBeEmptyDOMElement();
    expect(live).toHaveAttribute("aria-live", "polite");

    fireEvent.change(day, { target: { value: "" } });
    expect(note()).toHaveTextContent(/^Choose the day the cash was received\.$/);
    expect(live).toContainElement(note());
    expect(day).toHaveAccessibleDescription("Choose the day the cash was received.");
    expect(record).toBeDisabled();

    fireEvent.change(day, { target: { value: "2999-01-01" } });
    expect(note()).toHaveTextContent(/^The day cannot be after today\.$/);
    expect(day).toHaveAccessibleDescription("The day cannot be after today.");
    expect(record).toBeDisabled();

    fireEvent.change(day, { target: { value: "2026-11-30" } });
    expect(note()).toBeNull();
    expect(record).toBeEnabled();
    // the amount's line is its own: a bad day does not put words under the amount
    expect(screen.queryByTestId("cc-cash-amount-note")).toBeNull();
  });

  it("asks the day the cash was received and reads it back in words", async () => {
    const onDone = vi.fn();
    await ready({ onDone });
    const day = screen.getByLabelText("Date received") as HTMLInputElement;
    expect(screen.queryByLabelText("Effective date")).toBeNull();
    fireEvent.change(day, { target: { value: "2026-11-30" } });
    step();
    const dialog = screen.getByRole("dialog", { name: "Record this cash?" });
    expect(ccFull("2026-11-30")).toBe("Mon 30 Nov 2026");
    expect(dialog).toHaveTextContent("dated Mon 30 Nov 2026.");
    expect(dialog).not.toHaveTextContent("2026-11-30");
    api.createCashReceipt.mockResolvedValueOnce({
      cashout_id: 9,
      status_after: "paid",
      outstanding_idr: 0,
    });
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));
    // what is sent is the date itself, not its reading
    expect(api.createCashReceipt.mock.calls[0][0]).toMatchObject({
      movement_date: "2026-11-30",
      amount_idr: 100,
    });
    // the page is told the day that was saved, as the form's own date
    await waitFor(() => expect(onDone).toHaveBeenCalledTimes(1));
    expect(onDone).toHaveBeenCalledWith("2026-11-30");
  });

  it("Cancel leaves with nothing sent, before and after an invoice is chosen", async () => {
    const onCancel = vi.fn();
    const first = render(<CashReceiptForm onDone={vi.fn()} onCancel={onCancel} />);
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onCancel).toHaveBeenCalledTimes(1);
    first.unmount();
    await ready({ onCancel });
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onCancel).toHaveBeenCalledTimes(2);
    expect(api.createCashReceipt).not.toHaveBeenCalled();
  });

  it("shows no Cancel where the page gives it nowhere to go", () => {
    render(<CashReceiptForm onDone={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "Cancel" })).toBeNull();
  });

  it("Cancel waits while the receipt is being recorded", async () => {
    await ready({ onCancel: vi.fn() });
    api.createCashReceipt.mockImplementationOnce(() => new Promise(() => {}) as never);
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));
    expect(screen.getByTestId("cc-cash-cancel")).toBeDisabled();
    // both buttons of the confirmation are off: one line says why
    const dialog = screen.getByRole("dialog", { name: "Record this cash?" });
    expect(dialog).toContainElement(screen.getByTestId("cc-cash-recording"));
    expect(screen.getByTestId("cc-cash-recording")).toHaveAttribute("role", "status");
    expect(screen.getByTestId("cc-cash-recording")).toHaveTextContent(/^Recording…$/);
  });

  describe("after an invoice is chosen", () => {
    const three = () =>
      api.getCashInvoices.mockResolvedValue({
        items: [1, 2, 3].map((n) => ({
          invoice_id: n,
          invoice_number: `INV-${n}`,
          practice_id: 10 + n,
          client_name: `Client ${n}`,
          service_name: `Layanan ${n}`,
          amount_idr: 1000 * n,
          outstanding_idr: 100 * n,
        })),
      });
    const results = () =>
      screen
        .queryAllByRole("button")
        .map((b) => b.textContent ?? "")
        .filter((text) => /^INV-\d/.test(text));
    async function search() {
      render(<CashReceiptForm onDone={vi.fn()} />);
      fireEvent.click(screen.getByRole("button", { name: "BNK" }));
      fireEvent.change(screen.getByLabelText("Find invoice"), { target: { value: "INV" } });
      await screen.findByText(/INV-3/);
    }

    it("the results give way to the chosen invoice, with what to fill in right under it", async () => {
      three();
      await search();
      expect(results()).toHaveLength(3);
      expect(screen.queryByTestId("cc-cash-chosen")).toBeNull();
      fireEvent.click(screen.getByText(/INV-2/));
      expect(results()).toEqual([]);
      const chosen = screen.getByTestId("cc-cash-chosen");
      expect(chosen).toHaveTextContent(/^INV-2 · Client 2 · Layanan 2 · Outstanding Rp\s?200\s*Change invoice$/);
      expect(screen.getByLabelText("Amount IDR")).toHaveValue("200");
      // the chosen invoice comes before the amount in the page
      expect(
        chosen.compareDocumentPosition(screen.getByLabelText("Amount IDR")) &
          Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy();
    });

    it("Change invoice brings the results back and sends nothing; another choice sets its own amount", async () => {
      three();
      await search();
      fireEvent.click(screen.getByText(/INV-2/));
      fireEvent.change(screen.getByLabelText("Amount IDR"), { target: { value: "150" } });
      fireEvent.click(screen.getByRole("button", { name: "Change invoice" }));
      expect(results()).toHaveLength(3);
      expect(screen.queryByTestId("cc-cash-chosen")).toBeNull();
      expect(screen.queryByLabelText("Amount IDR")).toBeNull();
      expect(screen.queryByRole("button", { name: "Record cash receipt" })).toBeNull();
      // no new search: the results are the ones she already had
      expect(api.getCashInvoices).toHaveBeenCalledTimes(1);
      fireEvent.click(screen.getByText(/INV-3/));
      expect(screen.getByTestId("cc-cash-chosen")).toHaveTextContent("INV-3 · Client 3");
      expect(screen.getByLabelText("Amount IDR")).toHaveValue("300");
      api.createCashReceipt.mockResolvedValueOnce({
        cashout_id: 9,
        status_after: "paid",
        outstanding_idr: 0,
      });
      step();
      confirmStep();
      await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));
      expect(api.createCashReceipt.mock.calls[0][0]).toMatchObject({
        invoice_id: 3,
        amount_idr: 300,
      });
    });

    it("typing a new search drops the choice, as before", async () => {
      three();
      await search();
      fireEvent.click(screen.getByText(/INV-2/));
      fireEvent.change(screen.getByLabelText("Find invoice"), { target: { value: "INV-" } });
      expect(screen.queryByTestId("cc-cash-chosen")).toBeNull();
      await waitFor(() => expect(results()).toHaveLength(3));
    });
  });
});
