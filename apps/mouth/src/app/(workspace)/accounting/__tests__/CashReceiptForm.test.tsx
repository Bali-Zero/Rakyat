import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CashReceiptForm } from "../_components/CashReceiptForm";
import { CASH_EMAIL_NOTE } from "../_components/accountingMessages";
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
        <button onClick={() => props.onSelect("bnk")}>BNK</button>
      ),
  };
});
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: { getCashInvoices: vi.fn(), createCashReceipt: vi.fn() },
}));
const api = vi.mocked(accountingApi);
let ids = 0;

beforeEach(() => {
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
        amount_idr: 100,
        // The previous API representation of a PostgreSQL NUMERIC during rollout.
        outstanding_idr: JSON.parse('"100.00"'),
      },
    ],
  });
});

async function ready() {
  render(<CashReceiptForm onDone={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "BNK" }));
  fireEvent.change(screen.getByLabelText("Find invoice"), {
    target: { value: "INV" },
  });
  fireEvent.click(await screen.findByText(/INV-1/));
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
    const dialog = screen.getByRole("dialog", { name: "Confirm cash receipt" });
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
    const part = screen.getByRole("dialog", { name: "Confirm cash receipt" });
    // the backend re-reads the balance under lock, so a part payment here can still complete it
    expect(part).toHaveTextContent(CASH_EMAIL_NOTE);
    expect(part).not.toHaveTextContent("No email yet");
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    fireEvent.change(screen.getByLabelText("Amount IDR"), {
      target: { value: "100" },
    });
    step();
    const full = screen.getByRole("dialog", { name: "Confirm cash receipt" });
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
    step();
    confirmStep();
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(2));
    expect(api.createCashReceipt.mock.calls[0][0].request_id).toBe(
      api.createCashReceipt.mock.calls[1][0].request_id,
    );
    expect(toast.success).toHaveBeenCalled();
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
});
