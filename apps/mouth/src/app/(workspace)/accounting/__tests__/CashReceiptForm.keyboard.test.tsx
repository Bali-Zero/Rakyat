import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CashReceiptForm } from "../_components/CashReceiptForm";
import { accountingApi } from "@/lib/api/workspace/accounting.api";

const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn(), toast: vi.fn(), dismiss: vi.fn(), warning: vi.fn() }));
vi.mock("@/components/ui/toast", () => ({ useToast: () => toast }));
vi.mock("../_components/CompanyStrip", () => ({
  useCompanies: () => ({ status: "ok", rows: [] }),
  CompanyStrip: (props: { onSelect: (key: string) => void }) => (
    <button onClick={() => props.onSelect("bnk")}>BNK</button>
  ),
}));
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: { getCashInvoices: vi.fn(), createCashReceipt: vi.fn() },
}));
const api = vi.mocked(accountingApi);
let ids = 0;
/** What was asked into view, and how: jsdom has no layout and no scrollIntoView of its own. */
let intoView: [Element, unknown][] = [];

beforeEach(() => {
  vi.resetAllMocks();
  ids = 0;
  intoView = [];
  vi.stubGlobal("crypto", { randomUUID: () => `uuid-${++ids}` });
  Element.prototype.scrollIntoView = function (this: Element, how?: unknown) {
    intoView.push([this, how]);
  };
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
});
afterEach(() => {
  delete (Element.prototype as { scrollIntoView?: unknown }).scrollIntoView;
});

const result = (n: number) => screen.getByText(new RegExp(`^INV-${n} · `));
const results = () =>
  screen
    .queryAllByRole("button")
    .filter((b) => /^INV-\d/.test(b.textContent ?? ""));
/** Press as she does: the control she presses has the focus when it is pressed. */
const press = (control: HTMLElement) => {
  control.focus();
  fireEvent.click(control);
};
const trigger = () => screen.getByRole("button", { name: "Record cash receipt" });
const dialog = () => screen.queryByRole("dialog", { name: "Confirm cash receipt" });

async function search(props: { onCancel?: () => void } = {}) {
  render(<CashReceiptForm onDone={vi.fn()} {...props} />);
  fireEvent.click(screen.getByRole("button", { name: "BNK" }));
  fireEvent.change(screen.getByLabelText("Find invoice"), { target: { value: "INV" } });
  await screen.findByText(/INV-3/);
}

describe("CashReceiptForm: the focus follows her choice", () => {
  it("after a choice the focus is on the chosen invoice, which says itself", async () => {
    await search();
    press(result(2));
    const chosen = screen.getByTestId("cc-cash-chosen");
    expect(document.activeElement).toBe(chosen);
    expect(
      screen.getByRole("group", {
        name: /^INV-2 · Client 2 · Layanan 2 · Outstanding Rp\s?200$/,
      }),
    ).toBe(chosen);
  });

  it("after a choice the amount and its read-back are asked into view, by the least movement", async () => {
    await search();
    press(result(2));
    const help = document.getElementById(
      screen.getByLabelText("Amount IDR").getAttribute("aria-describedby")!,
    );
    expect(help).toHaveTextContent(/^Rp\s?200$/);
    expect(intoView).toEqual([[help, { block: "nearest" }]]);
  });

  it("after Change invoice the focus is on the first result, and nothing is asked into view", async () => {
    await search();
    press(result(2));
    intoView = [];
    press(screen.getByRole("button", { name: "Change invoice" }));
    expect(results()).toHaveLength(3);
    expect(document.activeElement).toBe(result(1));
    expect(intoView).toEqual([]);
  });

  it("a new search leaves the focus where she is typing", async () => {
    await search();
    press(result(2));
    const find = screen.getByLabelText("Find invoice");
    find.focus();
    fireEvent.change(find, { target: { value: "INV-" } });
    expect(screen.queryByTestId("cc-cash-chosen")).toBeNull();
    expect(document.activeElement).toBe(find);
    await waitFor(() => expect(results()).toHaveLength(3));
    expect(document.activeElement).toBe(find);
  });

  it("the chosen line keeps saying what is left to pay while she edits the amount", async () => {
    await search();
    press(result(2));
    fireEvent.change(screen.getByLabelText("Amount IDR"), { target: { value: "150" } });
    expect(screen.getByTestId("cc-cash-chosen")).toHaveTextContent(
      /^INV-2 · Client 2 · Layanan 2 · Outstanding Rp\s?200\s*Change invoice$/,
    );
  });
});

describe("CashReceiptForm: the confirmation by keyboard", () => {
  it("takes the focus, says what it asks, and keeps the keyboard off the page behind", async () => {
    await search({ onCancel: vi.fn() });
    press(result(2));
    press(trigger());
    const box = dialog()!;
    expect(document.activeElement).toBe(box);
    expect(box).toHaveAttribute("aria-modal", "true");
    expect(box).toHaveAccessibleDescription(
      /^Rp\s?200 received in cash from Client 2 for invoice INV-2, dated .+\.$/,
    );
    for (const behind of [
      screen.getByTestId("cc-cash-cancel"),
      screen.getByRole("button", { name: "Change invoice" }),
      screen.getByLabelText("Find invoice"),
      screen.getByLabelText("Amount IDR"),
    ]) {
      behind.focus();
      expect(document.activeElement).toBe(box);
    }
    // inside it she moves as she likes
    for (const name of ["Back", "Record cash"]) {
      const inside = screen.getByRole("button", { name });
      inside.focus();
      expect(document.activeElement).toBe(inside);
    }
  });

  it("Escape and Back close it with nothing sent, and the focus is back on the button that opened it", async () => {
    const on = vi.spyOn(document, "addEventListener");
    const off = vi.spyOn(document, "removeEventListener");
    const guards = (spy: { mock: { calls: unknown[][] } }) =>
      spy.mock.calls.filter(([type]) => type === "focusin").map(([, listener]) => listener);
    await search();
    press(result(2));
    press(trigger());
    fireEvent.keyDown(screen.getByRole("button", { name: "Back" }), { key: "Escape" });
    expect(dialog()).toBeNull();
    expect(document.activeElement).toBe(trigger());
    press(trigger());
    press(screen.getByRole("button", { name: "Back" }));
    expect(dialog()).toBeNull();
    expect(document.activeElement).toBe(trigger());
    expect(api.createCashReceipt).not.toHaveBeenCalled();
    // closed, it holds nothing: the page behind takes the focus again
    const find = screen.getByLabelText("Find invoice");
    find.focus();
    expect(document.activeElement).toBe(find);
    // each opening put one guard on the page, and each closing took that same one off
    expect(guards(on)).toHaveLength(2);
    expect(guards(off)).toEqual(guards(on));
    on.mockRestore();
    off.mockRestore();
  });

  it("Escape waits while the receipt is being recorded", async () => {
    await search();
    press(result(2));
    api.createCashReceipt.mockImplementationOnce(() => new Promise(() => {}) as never);
    press(trigger());
    press(screen.getByRole("button", { name: "Record cash" }));
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(1));
    fireEvent.keyDown(dialog()!, { key: "Escape" });
    expect(dialog()).not.toBeNull();
  });

  it("after a write that failed it closes and the focus is back on the button", async () => {
    await search();
    press(result(2));
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    press(trigger());
    press(screen.getByRole("button", { name: "Record cash" }));
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    expect(dialog()).toBeNull();
    await waitFor(() => expect(trigger()).toBeEnabled());
    expect(document.activeElement).toBe(trigger());
  });
});

describe("CashReceiptForm: one confirmation for one choice", () => {
  it("Change invoice puts the confirmation down: the next choice does not open it", async () => {
    await search();
    press(result(2));
    fireEvent.click(trigger());
    expect(dialog()).not.toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Change invoice" }));
    expect(dialog()).toBeNull();
    fireEvent.click(result(3));
    expect(dialog()).toBeNull();
    expect(api.createCashReceipt).not.toHaveBeenCalled();
    // asked again for this choice, it is about this choice
    fireEvent.click(trigger());
    expect(dialog()).toHaveTextContent(/Rp\s?300 received in cash from Client 3 for invoice INV-3/);
  });

  it("a new search puts the confirmation down too", async () => {
    await search();
    press(result(2));
    fireEvent.click(trigger());
    expect(dialog()).not.toBeNull();
    fireEvent.change(screen.getByLabelText("Find invoice"), { target: { value: "INV-" } });
    expect(dialog()).toBeNull();
    await waitFor(() => expect(results()).toHaveLength(3));
    fireEvent.click(result(1));
    expect(dialog()).toBeNull();
    expect(api.createCashReceipt).not.toHaveBeenCalled();
  });

  it("another invoice after a write that failed is another request", async () => {
    await search();
    press(result(2));
    api.createCashReceipt.mockRejectedValueOnce(new Error("network"));
    fireEvent.click(trigger());
    fireEvent.click(screen.getByRole("button", { name: "Record cash" }));
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: "Change invoice" }));
    fireEvent.click(result(3));
    api.createCashReceipt.mockResolvedValueOnce({
      cashout_id: 9,
      status_after: "paid",
      outstanding_idr: 0,
    });
    await waitFor(() => expect(trigger()).toBeEnabled());
    fireEvent.click(trigger());
    fireEvent.click(screen.getByRole("button", { name: "Record cash" }));
    await waitFor(() => expect(api.createCashReceipt).toHaveBeenCalledTimes(2));
    const [first, second] = api.createCashReceipt.mock.calls.map((c) => c[0]);
    expect(first).toMatchObject({ invoice_id: 2, amount_idr: 200 });
    expect(second).toMatchObject({ invoice_id: 3, amount_idr: 300 });
    expect(second.request_id).not.toBe(first.request_id);
  });
});
