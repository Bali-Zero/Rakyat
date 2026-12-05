import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CashReceiptForm } from "../_components/CashReceiptForm";
import { CASH_EMAIL_NOTE } from "../_components/accountingMessages";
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

/** The page as the shell holds it: the form sits in the `main` beside the page's own controls. */
const Main = ({ children }: { children: ReactNode }) => (
  <main>
    <select aria-label="Period">
      <option>All dates</option>
    </select>
    {children}
  </main>
);
/** The form inside a modal of the page (a drawer): what that modal holds is behind the dialog. */
const Drawer = ({ children }: { children: ReactNode }) => (
  <main>
    <div role="dialog" aria-modal="true" aria-label="Drawer">
      {children}
    </div>
  </main>
);

async function search(
  props: { onCancel?: () => void } = {},
  wrapper?: (props: { children: ReactNode }) => ReactNode,
) {
  render(<CashReceiptForm onDone={vi.fn()} {...props} />, wrapper ? { wrapper } : undefined);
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

describe("CashReceiptForm: the confirmation holds the keyboard, over what it covers and no more", () => {
  const here = () =>
    document.activeElement === dialog()
      ? "the dialog"
      : document.activeElement === document.body
        ? "nowhere"
        : (document.activeElement?.textContent ?? "");

  it("Tab and Shift+Tab go round its two buttons and never leave it", async () => {
    const user = userEvent.setup();
    await search({ onCancel: vi.fn() });
    press(result(2));
    press(trigger());
    const forward: string[] = [];
    for (let i = 0; i < 6; i++) {
      await user.tab();
      forward.push(here());
    }
    expect(forward).toEqual(["Back", "Record cash", "Back", "Record cash", "Back", "Record cash"]);
    const backward: string[] = [];
    for (let i = 0; i < 4; i++) {
      await user.tab({ shift: true });
      backward.push(here());
    }
    expect(backward).toEqual(["Back", "Record cash", "Back", "Record cash"]);
    // backwards from the dialog itself, where the focus is when it opens
    dialog()!.focus();
    await user.tab({ shift: true });
    expect(here()).toBe("Record cash");
    expect(dialog()).not.toBeNull();
    expect(api.createCashReceipt).not.toHaveBeenCalled();
  });

  it("only Escape closes it: Tab, Enter, Space and a letter leave it open", async () => {
    await search();
    press(result(2));
    press(trigger());
    for (const key of ["Tab", "Enter", " ", "a"]) {
      for (const on of [
        dialog()!,
        screen.getByRole("button", { name: "Back" }),
        screen.getByRole("button", { name: "Record cash" }),
      ]) {
        fireEvent.keyDown(on, { key });
        expect(dialog()).not.toBeNull();
      }
    }
    expect(api.createCashReceipt).not.toHaveBeenCalled();
    fireEvent.keyDown(dialog()!, { key: "Escape" });
    expect(dialog()).toBeNull();
  });

  it("a surface that opens above it keeps its own focus, and its keys stay its own", async () => {
    const user = userEvent.setup();
    await search({ onCancel: vi.fn() });
    press(result(2));
    press(trigger());
    const done = vi.fn();
    // a second render is a second tree in the document: not the form's, as the shell's surfaces
    const above = render(
      <div role="dialog" aria-modal="true" aria-label="Guide">
        <input aria-label="Note" />
        <button>Later</button>
        <button onClick={done}>Done</button>
      </div>,
    );
    const note = screen.getByLabelText("Note");
    note.focus();
    expect(document.activeElement).toBe(note);
    // the three keys that, sent to the confirmation, would record the cash
    await user.tab();
    await user.tab();
    expect(here()).toBe("Done");
    await user.keyboard("{Enter}");
    expect(done).toHaveBeenCalledTimes(1);
    expect(api.createCashReceipt).not.toHaveBeenCalled();
    expect(dialog()).not.toBeNull();
    // the surface gone, the page behind is covered as before
    above.unmount();
    screen.getByLabelText("Find invoice").focus();
    expect(document.activeElement).toBe(dialog());
  });

  it("the shell around the page keeps the focus it is given, and the page behind gives it back", async () => {
    await search({ onCancel: vi.fn() }, Main);
    press(result(2));
    press(trigger());
    // a top bar button, and a palette that is a dialog without saying it is modal
    render(
      <>
        <header>
          <button>Search</button>
        </header>
        <div role="dialog" aria-label="Command palette">
          <input aria-label="Type a command" />
        </div>
      </>,
    );
    for (const control of [
      screen.getByRole("button", { name: "Search" }),
      screen.getByLabelText("Type a command"),
    ]) {
      control.focus();
      expect(document.activeElement).toBe(control);
    }
    for (const behind of [
      // the page's own control, outside the form: the dialog covers the page, not the form alone
      screen.getByLabelText("Period"),
      screen.getByTestId("cc-cash-cancel"),
      screen.getByRole("button", { name: "Change invoice" }),
      screen.getByLabelText("Find invoice"),
      screen.getByLabelText("Amount IDR"),
    ]) {
      behind.focus();
      expect(document.activeElement).toBe(dialog());
    }
  });

  it("a modal that holds the form is not above the confirmation: the form in it is behind", async () => {
    await search({ onCancel: vi.fn() }, Drawer);
    press(result(2));
    press(trigger());
    for (const behind of [
      screen.getByLabelText("Find invoice"),
      screen.getByLabelText("Amount IDR"),
      trigger(),
    ]) {
      behind.focus();
      expect(document.activeElement).toBe(dialog());
    }
  });

  it("the focus left on nothing comes back to it at the next key or click", async () => {
    const user = userEvent.setup();
    await search({ onCancel: vi.fn() }, Main);
    press(result(2));
    press(trigger());
    const nowhere = () => {
      (document.activeElement as HTMLElement).blur();
      expect(here()).toBe("nowhere");
    };
    // a surface above closes under the focus: the focus falls to the body, and no event says so
    const above = render(
      <div role="dialog" aria-modal="true" aria-label="Guide">
        <input aria-label="Note" />
      </div>,
    );
    screen.getByLabelText("Note").focus();
    above.unmount();
    expect(here()).toBe("nowhere");
    // the release of the key that closed it
    fireEvent.keyUp(document.body, { key: "Escape" });
    expect(here()).toBe("the dialog");
    // She leaves a surface that is still open (Tab past its last control): that focus is hers.
    const palette = render(
      <div role="dialog" aria-label="Command palette">
        <input aria-label="Type a command" />
        <button>Run</button>
      </div>,
    );
    const field = screen.getByLabelText("Type a command");
    field.focus();
    field.blur();
    expect(here()).toBe("nowhere");
    fireEvent.keyUp(document.body, { key: "Tab" });
    expect(fireEvent.keyDown(document.body, { key: "Tab" })).toBe(true);
    fireEvent.click(document.body);
    expect(here()).toBe("nowhere");
    // A control switched off under the focus: a browser drops the focus to the body. jsdom
    // leaves it on the button, so the two halves are done by hand, the drop first.
    const run = screen.getByRole("button", { name: "Run" });
    run.focus();
    run.blur();
    run.setAttribute("disabled", "");
    expect(here()).toBe("nowhere");
    fireEvent.keyUp(document.body, { key: "Enter" });
    expect(here()).toBe("the dialog");
    palette.unmount();
    nowhere();
    fireEvent.click(document.body);
    expect(here()).toBe("the dialog");
    nowhere();
    // Tab pressed on nothing is answered here, not left to the browser's own order of stops
    expect(fireEvent.keyDown(document.body, { key: "Tab" })).toBe(false);
    expect(here()).toBe("Back");
    nowhere();
    expect(fireEvent.keyDown(document.body, { key: "Tab", shiftKey: true })).toBe(false);
    expect(here()).toBe("Record cash");
    nowhere();
    // a key that is not Tab brings the focus back and does nothing else
    await user.keyboard("{Enter}");
    expect(here()).toBe("the dialog");
    expect(dialog()).not.toBeNull();
    expect(api.createCashReceipt).not.toHaveBeenCalled();
    await user.keyboard("{Escape}");
    expect(dialog()).toBeNull();
  });

  it("a key or a click while the focus is in the shell leaves it there, and nothing listens once it is closed", async () => {
    await search({ onCancel: vi.fn() }, Main);
    press(result(2));
    const on = vi.spyOn(document, "addEventListener");
    const off = vi.spyOn(document, "removeEventListener");
    try {
      press(trigger());
      render(
        <header>
          <button>Search</button>
        </header>,
      );
      const shell = screen.getByRole("button", { name: "Search" });
      shell.focus();
      fireEvent.keyDown(shell, { key: "a" });
      fireEvent.keyUp(shell, { key: "a" });
      fireEvent.click(shell);
      expect(document.activeElement).toBe(shell);
      fireEvent.keyDown(dialog()!, { key: "Escape" });
      expect(dialog()).toBeNull();
      const mine = on.mock.calls.filter(([type]) =>
        ["focusin", "keydown", "keyup", "click"].includes(type),
      );
      expect(mine.map(([type]) => type).sort()).toEqual(["click", "focusin", "keydown", "keyup"]);
      for (const [type, listener] of mine) {
        expect(off.mock.calls.some(([t, l]) => t === type && l === listener)).toBe(true);
      }
    } finally {
      on.mockRestore();
      off.mockRestore();
    }
  });

  it("as the write starts the focus is on the dialog, before its buttons are switched off, and Tab stays on it", async () => {
    await search();
    press(result(2));
    const at: (Element | null)[] = [];
    api.createCashReceipt.mockImplementationOnce(() => {
      at.push(document.activeElement);
      return new Promise(() => {}) as never;
    });
    press(trigger());
    const box = dialog()!;
    press(screen.getByRole("button", { name: "Record cash" }));
    // A browser drops the focus of a button that is switched off under it, and jsdom does not.
    // So the focus is read as the write is sent, before the buttons change: the same in both.
    expect(at).toEqual([box]);
    await waitFor(() => expect(screen.getByRole("button", { name: "Back" })).toBeDisabled());
    expect(document.activeElement).toBe(box);
    for (const shiftKey of [false, true]) {
      expect(fireEvent.keyDown(box, { key: "Tab", shiftKey })).toBe(false);
      expect(document.activeElement).toBe(box);
    }
  });

  it("says the email too: what the write sends is part of what it asks", async () => {
    await search();
    press(result(2));
    press(trigger());
    const said = (dialog()!.getAttribute("aria-describedby") ?? "")
      .split(" ")
      .map((id) => document.getElementById(id)?.textContent ?? null);
    expect(said).toHaveLength(2);
    expect(said[0]).toMatch(/^Rp\s?200 received in cash from Client 2 for invoice INV-2, dated .+\.$/);
    expect(said[1]).toBe(CASH_EMAIL_NOTE);
  });

  it("the chosen invoice takes the focus when she chooses, and Tab does not stop on it", async () => {
    await search();
    press(result(2));
    expect(screen.getByTestId("cc-cash-chosen")).toHaveAttribute("tabindex", "-1");
  });
});
