/**
 * A handler rendered for one state of the open transfer does nothing when it is called after
 * the state changed. Every onClick and onChange the panel rendered is collected, the transfer
 * starts again (its state key changes), and each kept handler is called: nothing moves on
 * screen and nothing reaches the page or the server. All names and amounts are invented.
 */

import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { accountingApi } from "@/lib/api/workspace/accounting.api";
import { OpenedTransfer } from "../_components/OpenedTransfer";
import { candidate, inboxItem } from "./fixtures";

vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({
    error: vi.fn(),
    success: vi.fn(),
    toast: vi.fn(),
    dismiss: vi.fn(),
  }),
}));
vi.mock("@/lib/logger");
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: { confirm: vi.fn(), searchInvoices: vi.fn() },
}));

type Props = Parameters<typeof OpenedTransfer>[0];
type Handler = (event: unknown) => void;

/** What the page hands the panel; none of it may be reached by a kept handler. */
const page = () => ({
  onRetry: vi.fn(),
  onChooseAnother: vi.fn(),
  onPick: vi.fn(),
  onConfirmed: vi.fn(),
  onLink: vi.fn(),
  onSkip: vi.fn(),
  onClassify: vi.fn(),
  onInvoiceChanged: vi.fn(),
  exclusive: vi.fn(async (write: () => Promise<unknown>) => write()),
});

const propsOf = (element: Element): Record<string, unknown> => {
  const key = Object.keys(element).find((name) =>
    name.startsWith("__reactProps$"),
  );
  return key
    ? (element as unknown as Record<string, Record<string, unknown>>)[key]
    : {};
};
const handlerOf = (element: Element, name: "onClick" | "onChange") =>
  propsOf(element)[name] as Handler;

/** Every onClick and onChange under `root`, each bound to an event it can read. */
const handlersOf = (root: HTMLElement) =>
  Array.from(root.querySelectorAll("*")).flatMap((element) => {
    const event = {
      detail: 1,
      target: { value: "kept from before", checked: true },
      currentTarget: element,
      preventDefault() {},
      stopPropagation() {},
    };
    return [handlerOf(element, "onClick"), handlerOf(element, "onChange")]
      .filter((handler): handler is Handler => typeof handler === "function")
      .map((handler) => () => handler(event));
  });

const transfer = (amount = 500000) =>
  inboxItem({
    txn_id: 1,
    amount_idr: amount,
    company_key: "example",
    payer_name: "CONTOH PEMBAYAR",
  });
const answer = (
  open: ReturnType<typeof candidate>[],
  recorded: ReturnType<typeof candidate>[] = [],
  amount = 500000,
) => ({
  txn_id: 1,
  transfer_amount_idr: amount,
  candidates: open,
  recorded_candidates: recorded,
});
const base = {
  company: {
    key: "example",
    company_name: "PT Example Receiver",
    bank_name: null,
    account_number: null,
    data_through: null,
    statements: 1,
    to_reconcile: 2,
  },
  rowsCount: 2,
  loading: false,
  failed: false,
  locked: false,
  rowError: null,
} satisfies Partial<Props>;

const short = candidate({ invoice_id: 12, invoice_amount_idr: 1_470_000 });
const other = candidate({
  invoice_id: 13,
  other_company: true,
  issuer_company_name: "PT Example Issuer",
});
const open = candidate({ invoice_id: 11 });
const recorded = candidate({ invoice_id: 14 });
const NOTE = "Note (optional)";
const tile = () => screen.getByRole("radio", { name: "Bank interest or other" });

type Shape = {
  props: Pick<Props, "item" | "candidates" | "pair" | "nothing" | "pick" | "situation"> &
    Partial<Props>;
  prepare?: () => void | Promise<void>;
};
const form: Shape = {
  props: {
    item: transfer(),
    candidates: answer([]),
    pair: false,
    nothing: true,
    pick: null,
    situation: "nomatch",
  },
  prepare: () => {
    fireEvent.click(tile());
    fireEvent.change(screen.getByLabelText(NOTE), {
      target: { value: "an earlier note" },
    });
  },
};
const shapes: [string, Shape][] = [
  [
    "a suggested invoice with a difference answered and the bank line open",
    {
      props: {
        item: transfer(1_000_000),
        candidates: answer([short], [], 1_000_000),
        pair: true,
        nothing: false,
        pick: { txnId: 1, group: "open", candidate: short },
        situation: "confirm",
      },
      prepare: () => {
        fireEvent.click(screen.getByRole("radio", { name: /Paid in full/ }));
        fireEvent.click(screen.getByRole("button", { name: "Show bank line" }));
      },
    },
  ],
  [
    "another company's invoice, approved",
    {
      props: {
        item: transfer(),
        candidates: answer([other]),
        pair: true,
        nothing: false,
        pick: { txnId: 1, group: "open", candidate: other },
        situation: "confirm",
      },
      prepare: () => {
        fireEvent.click(screen.getByRole("checkbox"));
      },
    },
  ],
  [
    "the invoice table with a search typed and answered",
    {
      props: {
        item: transfer(),
        candidates: answer([open], [recorded]),
        pair: false,
        nothing: false,
        pick: null,
        situation: "choose",
      },
      prepare: async () => {
        fireEvent.change(screen.getByRole("searchbox"), {
          target: { value: "contoh" },
        });
        await waitFor(() =>
          expect(accountingApi.searchInvoices).toHaveBeenCalled(),
        );
        await act(async () => {});
      },
    },
  ],
  ["the classification form with a tile and a note", form],
  [
    "a recorded payment to link",
    {
      props: {
        item: transfer(),
        candidates: answer([], [recorded]),
        pair: true,
        nothing: false,
        pick: { txnId: 1, group: "recorded", candidate: recorded },
        situation: "link",
      },
    },
  ],
  [
    "candidates that could not be read",
    {
      props: {
        item: transfer(),
        candidates: null,
        failed: true,
        pair: false,
        nothing: false,
        pick: null,
        situation: "choose",
      },
    },
  ],
];

beforeEach(() => {
  vi.mocked(accountingApi.confirm).mockReset();
  vi.mocked(accountingApi.searchInvoices).mockReset();
  vi.mocked(accountingApi.searchInvoices).mockResolvedValue({
    results: [candidate({ invoice_id: 21 })],
    more: 0,
  });
});

describe("a handler kept from an earlier state of the open transfer", () => {
  it.each(shapes)("does nothing once the transfer started again: %s", async (_, shape) => {
    const calls = page();
    const panel = (epoch: number) => (
      <OpenedTransfer {...base} {...shape.props} {...calls} epoch={epoch} />
    );
    const view = render(panel(0));
    await shape.prepare?.();
    const kept = handlersOf(view.container);
    expect(kept.length).toBeGreaterThan(1);
    Object.values(calls).forEach((spy) => spy.mockClear());
    vi.mocked(accountingApi.searchInvoices).mockClear();

    view.rerender(panel(1));
    const started = view.container.innerHTML;
    for (const call of kept) await act(async () => call());
    // past the delay a search waits before it asks the server
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 300));
    });

    expect(view.container.innerHTML).toBe(started);
    for (const [name, spy] of Object.entries(calls))
      expect(spy, name).not.toHaveBeenCalled();
    expect(accountingApi.confirm).not.toHaveBeenCalled();
    expect(accountingApi.searchInvoices).not.toHaveBeenCalled();
  });

  it("control: the same handlers, called in the state they were rendered for, do act", async () => {
    const calls = page();
    const [, shape] = shapes[0];
    const view = render(
      <OpenedTransfer {...base} {...shape.props} {...calls} epoch={0} />,
    );
    const before = view.container.innerHTML;
    for (const call of handlersOf(view.container)) await act(async () => call());
    expect(calls.onSkip).toHaveBeenCalled();
    expect(calls.onChooseAnother).toHaveBeenCalled();
    expect(view.container.innerHTML).not.toBe(before);
  });

  it("a Back to the invoices kept from before does not close the form she opened again", async () => {
    const calls = page();
    const panel = (epoch: number) => (
      <OpenedTransfer
        {...base}
        item={transfer()}
        candidates={answer([open])}
        pair
        nothing={false}
        pick={{ txnId: 1, group: "open", candidate: open }}
        situation="confirm"
        {...calls}
        epoch={epoch}
      />
    );
    const notClient = () =>
      screen.getByRole("button", { name: "Not a client payment" });
    const view = render(panel(0));
    fireEvent.click(notClient());
    const keptBack = handlerOf(
      screen.getByRole("button", { name: "Back to the invoices" }),
      "onClick",
    );

    view.rerender(panel(1));
    expect(screen.queryByTestId("cc-ignore-form")).toBeNull();
    fireEvent.click(notClient());
    fireEvent.click(tile());
    act(() => keptBack({ detail: 1 }));
    expect(screen.getByTestId("cc-ignore-form")).toBeInTheDocument();
    expect(tile()).toBeChecked();

    fireEvent.click(screen.getByRole("button", { name: "Back to the invoices" }));
    expect(screen.queryByTestId("cc-ignore-form")).toBeNull();
  });

  it("the approval of another company's invoice does not outlive the state it was given in", () => {
    const calls = page();
    const [, shape] = shapes[1];
    const panel = (epoch: number) => (
      <OpenedTransfer {...base} {...shape.props} {...calls} epoch={epoch} />
    );
    const view = render(panel(0));
    fireEvent.click(screen.getByRole("checkbox"));
    expect(screen.getByRole("checkbox")).toBeChecked();
    expect(screen.getByRole("button", { name: "Confirm payment" })).toBeEnabled();
    // the same invoice stays picked: only the state changes
    view.rerender(panel(1));
    expect(screen.getByRole("checkbox")).not.toBeChecked();
    expect(screen.getByRole("button", { name: "Choose one above" })).toBeDisabled();
  });

  it("a classification kept from before is not what Save sends: nothing until a new choice", async () => {
    const calls = page();
    const panel = (epoch: number) => (
      <OpenedTransfer {...base} {...form.props} {...calls} epoch={epoch} />
    );
    const view = render(panel(0));
    await form.prepare?.();
    const keptTile = handlerOf(tile(), "onChange");
    const keptNote = handlerOf(screen.getByLabelText(NOTE), "onChange");

    view.rerender(panel(1));
    act(() => keptNote({ target: { value: "an earlier note, again" } }));
    act(() => keptTile({}));
    expect(tile()).not.toBeChecked();
    expect(screen.queryByLabelText(NOTE)).toBeNull();
    const save = screen.getByRole("button", { name: "Save" });
    expect(save).toBeDisabled();
    act(() => handlerOf(save, "onClick")({ detail: 1 }));
    expect(calls.onClassify).not.toHaveBeenCalled();

    fireEvent.click(tile());
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(calls.onClassify).toHaveBeenCalledTimes(1);
    expect(calls.onClassify.mock.calls[0][0]).toBe("Bank interest or other");
  });
});
