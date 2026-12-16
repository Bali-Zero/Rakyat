import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  accountingApi,
  type BankTransaction,
} from "@/lib/api/workspace/accounting.api";
import { ReconciliationInbox } from "../_components/ReconciliationInbox";
import {
  CONFIRM_EMAIL_NOTE,
  PART_PAYMENT_EMAIL_NOTE,
  GENERIC_ERROR,
  IGNORE_NOTE,
  INVOICE_CHANGED_NOTICE,
  LINK_NOTE,
  NO_EMAIL_NOTE,
} from "../_components/accountingMessages";
import {
  candidate,
  importFixture,
  inboxItem,
  previewFixture,
  classifyButton,
  confirmButton,
  linkButton,
  skipButton,
} from "./fixtures";

const toast = vi.hoisted(() => ({ error: vi.fn(), success: vi.fn(), toast: vi.fn(), dismiss: vi.fn(), warning: vi.fn() }));
vi.mock("@/components/ui/toast", () => ({ useToast: () => toast }));
vi.mock("@/lib/logger");
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: {
    getReconciliationInbox: vi.fn(),
    getMatchCandidates: vi.fn(),
    searchInvoices: vi.fn(),
    getBankTransactions: vi.fn(),
    getDoneToday: vi.fn(),
    linkRecorded: vi.fn(),
    ignoreTransaction: vi.fn(),
    setAsideTransaction: vi.fn(),
    getSetAsideLabel: vi.fn(),
    reopenTransaction: vi.fn(),
    undoConfirmation: vi.fn(),
    confirm: vi.fn(),
    previewBankStatement: vi.fn(),
    importBankStatement: vi.fn(),
  },
}));

const api = vi.mocked(accountingApi);
const deferred = <T,>() => {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
};
const ack = {
  bank_txn_id: 1,
  reconciled_status: "manual",
  reconciliation_log_id: 1,
};
const openOne = candidate({
  invoice_id: 11,
  practice_id: 21,
  client_name: "PT CONTOH SATU",
  invoice_number: "INV-000000-00001",
  invoice_issued_at: "2026-01-02T00:00:00Z",
  service_name: "Example service",
  reasons: ["same amount", "invoice number in memo"],
});
const openTwo = candidate({
  invoice_id: 13,
  practice_id: 23,
  client_name: "PT CONTOH TIGA",
  invoice_number: "INV-000000-00003",
});
const recorded = candidate({
  invoice_id: 12,
  practice_id: 22,
  client_name: "PT CONTOH DUA",
  invoice_number: "INV-000000-00002",
  reasons: ["payment already recorded"],
});
const four = () => [
  inboxItem({
    txn_id: 1,
    light: "green",
    description: "ROW GREEN",
    open_candidates: 1,
    suggestion: openOne,
  }),
  inboxItem({
    txn_id: 2,
    light: "recorded",
    description: "ROW RECORDED",
    recorded_candidates: 1,
    suggestion: recorded,
  }),
  inboxItem({
    txn_id: 3,
    light: "yellow",
    description: "ROW YELLOW",
    open_candidates: 2,
  }),
  inboxItem({
    txn_id: 4,
    light: "red",
    description: "ROW RED",
  }),
];
const done = {
  day: "2026-01-05",
  timezone: "Asia/Makassar",
  counts: { confirmed: 1, linked: 1, ignored: 0, total: 2 },
  items: [],
  truncated: false,
};
const bank = {
  id: 99,
  statement_id: null,
  txn_date: "2026-01-05",
  description: "BANK",
  amount_idr: 1,
  direction: "credit",
  running_balance_idr: null,
  bank_account_id: null,
  reconciled_status: "unmatched",
  matched_practice_id: null,
  matched_invoice_id: null,
  created_at: null,
} satisfies BankTransaction;
const candidatesFor = (id: number) => ({
  txn_id: id,
  transfer_amount_idr: 500000,
  candidates:
    id === 1 || id === 3 ? [openOne, ...(id === 3 ? [openTwo] : [])] : [],
  recorded_candidates: id === 2 || id === 3 ? [recorded] : [],
});

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-01-07T04:00:00Z")); // 12:00 WITA
  vi.resetAllMocks();
  api.getReconciliationInbox.mockResolvedValue(four());
  api.getMatchCandidates.mockImplementation(async (id) => candidatesFor(id));
  api.getBankTransactions.mockImplementation(async (options) =>
    options?.limit === 1 ? [bank] : [],
  );
  api.getDoneToday.mockResolvedValue(done);
  api.linkRecorded.mockResolvedValue(ack);
  api.ignoreTransaction.mockResolvedValue(ack);
  api.getSetAsideLabel.mockResolvedValue(null);
  api.setAsideTransaction.mockResolvedValue(ack);
  api.reopenTransaction.mockResolvedValue(ack);
  api.confirm.mockResolvedValue({} as never);
});

afterEach(() => vi.useRealTimers());

const renderInbox = (onConfirmed = vi.fn()) => {
  render(
    <ReconciliationInbox
      onConfirmed={onConfirmed}
      doneVersion={0}
      onOpenCashout={vi.fn()}
      onOpenOutgoings={vi.fn()}
    />,
  );
  return onConfirmed;
};
const ready = async () => screen.findByTestId("inbox-row-1");
const tab = (key: string) => screen.getByTestId(`cc-tab-${key}`);
const row = (id: number) => screen.getByTestId(`inbox-row-${id}`);
const opened = () => screen.getByTestId("cc-opened");
const renderedClick = (element: HTMLElement) => {
  const propsKey = Object.keys(element).find((key) =>
    key.startsWith("__reactProps$"),
  );
  if (!propsKey) throw new Error("Rendered click handler not found");
  const { onClick } = (element as unknown as Record<
    string,
    { onClick: (event: MouseEvent) => void }
  >)[propsKey];
  return () => onClick(new MouseEvent("click", { detail: 1 }));
};
const openTransfer = async (situation: string, text: string) => {
  const list = within(screen.getByRole("list", { name: "Transfers" }));
  const button = list.getByText(text).closest("button")!;
  expect(button).toHaveClass(`cc-s-${situation}`);
  fireEvent.click(button);
  await waitFor(() => expect(button).toHaveAttribute("aria-current", "true"));
};
/** The Undo buttons of the rows of Linked and ignored, never Done today's own Undo. */
const linkedUndos = async () =>
  (await screen.findAllByTestId(/^linked-row-/)).map((row) =>
    within(row).getByRole("button", { name: "Undo" }),
  );
/** The recorded invoices wait behind their link until the accountant asks for them. */
const showPaid = async () => {
  fireEvent.click(await screen.findByTestId("cc-show-paid"));
  await screen.findByRole("heading", { name: "Already marked paid" });
};
const chooseTable = async () => {
  await screen.findByRole("button", { name: "Choose a different invoice" });
  fireEvent.click(screen.getByRole("button", { name: "Choose a different invoice" }));
};
const openIgnore = async () => {
  fireEvent.click(await classifyButton());
  fireEvent.click(screen.getByRole("radio", {name: "Bank interest or other"}));
  return screen.getByLabelText("Note (optional)");
};

describe("consecutive transfer writes", () => {
  it.each(["confirm", "link"] as const)(
    "%s waits 500 ms before accepting a fresh click for the next transfer",
    async (action) => {
      const first = four()[action === "confirm" ? 0 : 1];
      const nextPick = candidate({ invoice_id: 81, practice_id: 91 });
      const next = inboxItem({ ...first, txn_id: 72, suggestion: nextPick });
      api.getReconciliationInbox
        .mockResolvedValueOnce([first, next])
        .mockResolvedValueOnce([next])
        .mockResolvedValue([]);
      api.getMatchCandidates.mockImplementation(async (id) =>
        id === next.txn_id
          ? {
              ...candidatesFor(id),
              candidates: action === "confirm" ? [nextPick] : [],
              recorded_candidates: action === "link" ? [nextPick] : [],
            }
          : candidatesFor(id),
      );
      renderInbox();
      const firstButton = await (action === "confirm" ? confirmButton() : linkButton());
      const name = action === "confirm" ? /^Confirm payment/ : "Link payment";
      const write = action === "confirm" ? api.confirm : api.linkRecorded;

      vi.useFakeTimers();
      try {
        await act(async () => { fireEvent.click(firstButton, { detail: 1 }); });
        expect(write).toHaveBeenCalledTimes(1);
        expect(write).toHaveBeenCalledWith(expect.objectContaining({
          bank_txn_id: first.txn_id,
          invoice_id: first.suggestion!.invoice_id,
        }));
        expect(row(next.txn_id)).toHaveAttribute("aria-current", "true");
        const primary = screen.getByRole("button", { name });
        expect(primary).toBeDisabled();
        act(() => { vi.advanceTimersByTime(499); });
        fireEvent.click(primary, { detail: 1 });
        expect(write).toHaveBeenCalledTimes(1);
        act(() => { vi.advanceTimersByTime(1); });
        expect(primary).toBeEnabled();
        fireEvent.click(primary, { detail: 2 });
        expect(write).toHaveBeenCalledTimes(1);
        await act(async () => { fireEvent.click(primary, { detail: 1 }); });
        expect(write).toHaveBeenCalledTimes(2);
        expect(write).toHaveBeenLastCalledWith(expect.objectContaining({
          bank_txn_id: next.txn_id,
          invoice_id: nextPick.invoice_id,
          practice_id: nextPick.practice_id,
        }));
      } finally {
        cleanup();
        vi.useRealTimers();
      }
    },
  );

  it("opens the following transfer after saving a classification in the middle", async () => {
    const [green, link, yellow, red] = four();
    api.getReconciliationInbox.mockResolvedValueOnce([red, yellow, link, green])
      .mockResolvedValue([red, link, green]);
    renderInbox();
    await ready();
    await openTransfer("choose", "ROW YELLOW");
    await openIgnore();
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByTestId("inbox-row-3")).toBeNull());
    expect(api.ignoreTransaction).toHaveBeenCalledWith(expect.objectContaining({ bank_txn_id: 3 }));
    expect(row(4)).toHaveAttribute("aria-current", "true");
  });

  it("clears the post-write timer when the inbox unmounts", async () => {
    renderInbox();
    const button = await confirmButton();
    api.getReconciliationInbox.mockResolvedValue(four().slice(1));
    vi.useFakeTimers();
    try {
      await act(async () => { fireEvent.click(button); });
      expect(screen.getByRole("button", { name: "Link payment" })).toBeDisabled();
      expect(vi.getTimerCount()).toBe(1);
      cleanup();
      expect(vi.getTimerCount()).toBe(0);
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("ported reconciliation contract", () => {
  it("01: maps every light and unknown values to their situation in To do", async () => {
    api.getReconciliationInbox.mockResolvedValue([
      ...four(),
      inboxItem({ txn_id: 5, light: "odd" as never, description: "ROW ODD" }),
    ]);
    renderInbox();
    await ready();
    expect(screen.getByTestId("cc-count-todo")).toHaveTextContent(/^5$/);
    expect(screen.getByTestId("cc-todo-summary")).toHaveTextContent(/^Ready \(2\) · Pick the invoice \(2\) · Look for the invoice \(1\)$/);
    expect(within(screen.getByRole("list", { name: "Transfers" })).getAllByRole("button")).toHaveLength(5);
    await openTransfer("confirm", "ROW GREEN");
    await openTransfer("link", "ROW RECORDED");
    await openTransfer("choose", "ROW YELLOW");
    await openTransfer("choose", "ROW ODD");
    await openTransfer("nomatch", "ROW RED");
  });

  it("02: manually opening a lower row enables its ready panel without a settling delay", async () => {
    const first = four()[0];
    const rows = Array.from({ length: 48 }, (_, index) =>
      inboxItem({ ...first, txn_id: index + 1, description: `ROW GREEN ${index + 1}` }),
    );
    api.getReconciliationInbox.mockResolvedValue(rows);
    api.getMatchCandidates.mockImplementation(async (id) => ({
      ...candidatesFor(1),
      txn_id: id,
    }));
    renderInbox();
    await confirmButton();
    expect(row(1)).toHaveAttribute("aria-current", "true");
    expect(row(45)).not.toHaveAttribute("aria-current");
    vi.useFakeTimers();
    try {
      await act(async () => { fireEvent.click(row(45)); });
      expect(row(45)).toHaveAttribute("aria-current", "true");
      expect(row(1)).not.toHaveAttribute("aria-current");
      expect(opened()).toHaveTextContent("ROW GREEN 45");
      expect(screen.getByRole("button", { name: /^Confirm payment/ })).toBeEnabled();
    } finally {
      vi.useRealTimers();
    }
  });

  it("03: To do counts all rows and opens them client-side", async () => {
    renderInbox();
    await ready();
    expect(screen.getByTestId("cc-count-todo")).toHaveTextContent(/^4$/);
    expect(screen.getByTestId("cc-todo-summary")).toHaveTextContent(/^Ready \(2\) · Pick the invoice \(1\) · Look for the invoice \(1\)$/);
    await openTransfer("link", "ROW RECORDED");
    expect(row(1)).toBeVisible();
    expect(api.getReconciliationInbox).toHaveBeenCalledTimes(1);
  });

  it("04: first render sends the R1 request census", async () => {
    renderInbox();
    await ready();
    await waitFor(() =>
      expect(api.getMatchCandidates).toHaveBeenCalledTimes(1),
    );
    expect(api.getReconciliationInbox).toHaveBeenCalledTimes(1);
    expect(api.getBankTransactions).toHaveBeenCalledTimes(1);
    expect(api.getBankTransactions).toHaveBeenCalledWith({ limit: 1 });
    expect(api.getDoneToday).toHaveBeenCalledTimes(1);
    for (const mock of [
      api.linkRecorded,
      api.ignoreTransaction,
      api.reopenTransaction,
      api.confirm,
      api.previewBankStatement,
      api.importBankStatement,
    ]) {
      expect(mock).not.toHaveBeenCalled();
    }
  });

  it("05: To link explains linking and marks the recorded suggestion in table view", async () => {
    renderInbox();
    await ready();
    await openTransfer("link", "ROW RECORDED");
    expect(
      await screen.findByRole("button", {name:"Link payment"}),
    ).toBeInTheDocument();
    expect(
      await screen.findByText(LINK_NOTE),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole("button", { name: "Link payment" }),
    ).toBeInTheDocument();
    await chooseTable();
    expect(screen.getByText("Already marked paid")).toBeInTheDocument();
    expect(
      within(screen.getByTestId("cc-cand-12")).getByText("Suggested"),
    ).toBeInTheDocument();
  });

  it("06: Link sends only on click with the selected ids", async () => {
    const onConfirmed = renderInbox();
    await ready();
    await openTransfer("link", "ROW RECORDED");
    expect(api.linkRecorded).not.toHaveBeenCalled();
    fireEvent.click(await linkButton());
    await waitFor(() => expect(onConfirmed).toHaveBeenCalledTimes(1));
    expect(api.linkRecorded).toHaveBeenCalledTimes(1);
    expect(api.linkRecorded).toHaveBeenCalledWith({
      bank_txn_id: 2,
      practice_id: 22,
      invoice_id: 12,
    });
  });

  it("07: a successful link reloads and reports the write", async () => {
    const onConfirmed = renderInbox();
    await ready();
    await openTransfer("link", "ROW RECORDED");
    fireEvent.click(await linkButton());
    await waitFor(() => expect(onConfirmed).toHaveBeenCalledTimes(1));
    expect(api.getReconciliationInbox).toHaveBeenCalledTimes(2);
  });

  it("08: a link error is shown and the row remains", async () => {
    api.linkRecorded.mockRejectedValueOnce(new Error("link_refused"));
    const onConfirmed = renderInbox();
    await ready();
    await openTransfer("link", "ROW RECORDED");
    fireEvent.click(await linkButton());
    expect(await screen.findByRole("alert")).toHaveTextContent(GENERIC_ERROR);
    expect(onConfirmed).not.toHaveBeenCalled();
    expect(api.getReconciliationInbox).toHaveBeenCalledTimes(1);
    expect(row(2)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Link payment" })).toBeEnabled();
  });

  it("09: a pending link disables its controls and cannot double-send", async () => {
    const held = deferred<typeof ack>();
    api.linkRecorded.mockReturnValueOnce(held.promise);
    renderInbox();
    await ready();
    await openTransfer("link", "ROW RECORDED");
    const button = await linkButton();
    fireEvent.click(button);
    fireEvent.click(button);
    fireEvent.click(button);
    expect(api.linkRecorded).toHaveBeenCalledTimes(1);
    expect(button).toBeDisabled();
    for (const ignore of screen.getAllByRole("button", { name: "Not a client payment" })) {
      expect(ignore).toBeDisabled();
    }
    await act(async () => held.resolve(ack));
    await waitFor(() =>
      expect(api.getReconciliationInbox).toHaveBeenCalledTimes(2),
    );
    expect(api.linkRecorded).toHaveBeenCalledTimes(1);
  });

  it("10: Save requires a selected classification", async () => {
    renderInbox(); await ready();
    fireEvent.click(await classifyButton());
    const save = screen.getByRole("button",{name:"Save"});
    expect(save).toBeDisabled(); fireEvent.click(save);
    expect(api.ignoreTransaction).not.toHaveBeenCalled();
  });

  it("11: a valid trimmed ignore reason is sent with the opened id", async () => {
    const onConfirmed = renderInbox();
    await ready();
    const input = await openIgnore();
    fireEvent.change(input, { target: { value: "  not   a payment " } });
    expect(api.ignoreTransaction).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onConfirmed).toHaveBeenCalledTimes(1));
    expect(api.ignoreTransaction).toHaveBeenCalledTimes(1);
    expect(api.ignoreTransaction).toHaveBeenCalledWith({
      bank_txn_id: 1,
      reason: "Bank interest or other: not a payment",
    });
    expect(JSON.stringify(toast.success.mock.calls)).not.toContain(
      "not a payment",
    );
    expect(JSON.stringify(toast.error.mock.calls)).not.toContain(
      "not a payment",
    );
  });

  it("12: an ignore error keeps the form and server text", async () => {
    api.ignoreTransaction.mockRejectedValueOnce(new Error("ignore_refused"));
    const onConfirmed = renderInbox();
    await ready();
    fireEvent.change(await openIgnore(), { target: { value: "abc" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      GENERIC_ERROR,
    );
    expect(onConfirmed).not.toHaveBeenCalled();
    expect(screen.getByLabelText("Note (optional)")).toHaveValue("abc");
    expect(screen.getByTestId("cc-ignore-form")).toBeInTheDocument();
  });

  it("13: Cancel closes the ignore form without a request", async () => {
    renderInbox();
    await ready();
    await openIgnore();
    fireEvent.click(screen.getByRole("button", { name: "Back to the invoices" }));
    expect(screen.queryByTestId("cc-ignore-form")).toBeNull();
    expect(api.ignoreTransaction).not.toHaveBeenCalled();
  });

  it("14: a pending ignore cannot double-send", async () => {
    const held = deferred<typeof ack>();
    api.ignoreTransaction.mockReturnValueOnce(held.promise);
    renderInbox();
    await ready();
    fireEvent.change(await openIgnore(), { target: { value: "valid reason" } });
    const send = screen.getByRole("button", { name: "Save" });
    fireEvent.click(send);
    fireEvent.click(send);
    expect(api.ignoreTransaction).toHaveBeenCalledTimes(1);
    expect(send).toBeDisabled();
    await act(async () => held.resolve(ack));
    await waitFor(() =>
      expect(api.getReconciliationInbox).toHaveBeenCalledTimes(2),
    );
  });

  it("15: linked and ignored loads with the Done view and one tap shows its rows", async () => {
    api.getBankTransactions.mockImplementation(async (options) =>
      options?.limit === 1
        ? [bank]
        : options?.reconciledStatus === "manual"
          ? [
              {
                ...bank,
                id: 31,
                description: "ROW LINKED",
                reconciled_status: "manual",
              },
            ]
          : options?.reconciledStatus === "ignored"
            ? [
                {
                  ...bank,
                  id: 32,
                  description: "ROW IGNORED",
                  reconciled_status: "ignored",
                },
              ]
            : [],
    );
    renderInbox();
    await ready();
    fireEvent.click(tab("done"));
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    expect(await screen.findByText("ROW IGNORED")).toBeInTheDocument();
    await screen.findAllByText("ROW LINKED");
    await waitFor(() =>
      expect(api.getBankTransactions).toHaveBeenCalledTimes(3),
    );
    const statuses = api.getBankTransactions.mock.calls
      .map((call) => call[0]?.reconciledStatus)
      .filter(Boolean);
    expect(statuses.sort()).toEqual(["ignored", "manual"]);
  });

  it("16: Reopen sends the row id, reloads and reports the write", async () => {
    api.getBankTransactions.mockImplementation(async (options) =>
      options?.limit === 1
        ? [bank]
        : options?.reconciledStatus === "manual"
          ? [
              {
                ...bank,
                id: 76,
                description: "ROW LINKED",
                reconciled_status: "manual",
              },
            ]
          : options?.reconciledStatus === "ignored"
            ? [
                {
                  ...bank,
                  id: 77,
                  description: "ROW IGNORED",
                  reconciled_status: "ignored",
                },
              ]
            : [],
    );
    // A payment confirmed today has its own Undo, earlier on the tab than the rows below.
    api.getDoneToday.mockResolvedValue({
      ...done,
      items: [
        {
          txn_id: 5,
          action: "confirmed" as const,
          done_at: "2026-01-05T10:00:00+08:00",
          txn_date: "2026-01-05",
          amount_idr: 4000000,
          description: "TRF CONTOH DUA",
          invoice_number: "INV-000000-00002",
          client_name: "PT CONTOH DUA",
        },
      ],
    } as never);
    const onConfirmed = renderInbox();
    await ready();
    fireEvent.click(tab("done"));
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    await screen.findAllByText("ROW IGNORED");
    const [reopen] = await linkedUndos();
    expect(screen.getAllByRole("button", { name: "Undo" })[0]).not.toBe(reopen);
    expect(api.reopenTransaction).not.toHaveBeenCalled();
    const before = api.getBankTransactions.mock.calls.length;
    fireEvent.click(reopen);
    expect(api.reopenTransaction).toHaveBeenCalledWith(77);
    await waitFor(() => expect(onConfirmed).toHaveBeenCalledTimes(1));
    expect(api.reopenTransaction).toHaveBeenCalledTimes(1);
    await waitFor(() =>
      expect(api.getReconciliationInbox).toHaveBeenCalledTimes(2),
    );
    await waitFor(() =>
      expect(api.getBankTransactions).toHaveBeenCalledTimes(before + 2),
    );
  });

  it("17: pending and failed Reopen stays single and shows its error", async () => {
    api.getBankTransactions.mockImplementation(async (options) =>
      options?.limit === 1
        ? [bank]
        : options?.reconciledStatus === "manual"
          ? [
              {
                ...bank,
                id: 78,
                description: "ROW LINKED",
                reconciled_status: "manual",
              },
            ]
          : options?.reconciledStatus === "ignored"
            ? [
                {
                  ...bank,
                  id: 79,
                  description: "ROW IGNORED",
                  reconciled_status: "ignored",
                },
              ]
            : [],
    );
    const held = deferred<typeof ack>();
    api.reopenTransaction.mockReturnValueOnce(held.promise);
    const onConfirmed = renderInbox();
    await ready();
    fireEvent.click(tab("done"));
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    await screen.findAllByText("ROW LINKED");
    const reopen = await linkedUndos();
    fireEvent.click(reopen[0]);
    fireEvent.click(reopen[0]);
    expect(api.reopenTransaction).toHaveBeenCalledTimes(1);
    expect(reopen[0]).toBeDisabled();
    for (const button of reopen) expect(button).toBeDisabled();
    await act(async () => held.reject(new Error("reopen_refused")));
    const alerts = await screen.findAllByRole("alert");
    expect(alerts).toHaveLength(1);
    expect(alerts[0]).toHaveTextContent(GENERIC_ERROR);
    expect(onConfirmed).not.toHaveBeenCalled();
    expect(screen.getAllByRole("button", { name: "Undo" })[0]).toBeEnabled();
  });

  it("18: Confirm payment writes the reviewed request directly", async () => {
    const onConfirmed = renderInbox();
    await ready();
    expect(await screen.findByRole("button", {name:"Choose a different invoice"})).toBeInTheDocument();
    expect(opened()).toHaveTextContent("INV-000000-00001");
    expect(opened()).toHaveTextContent("PT CONTOH SATU");
    fireEvent.click(await confirmButton());

    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() => expect(onConfirmed).toHaveBeenCalledTimes(1));
    expect(api.confirm).toHaveBeenCalledTimes(1);
    expect(api.confirm).toHaveBeenCalledWith({
      bank_txn_id: 1,
      practice_id: 21,
      invoice_id: 11,
      amount_applied_idr: 500000,
      seen_balance_idr: 500000,
      new_status: "paid",
      payment_method: "bank_transfer",
      payment_reference: "ROW GREEN",
      movement_date: "2026-01-05",
      pph_withheld_idr: 0,
    });
  });

  it("18b: a partly applied transfer reads what is still to match and confirms its remainder", async () => {
    api.getReconciliationInbox.mockResolvedValue(
      four().map((item, i) =>
        i === 0 ? { ...item, amount_idr: 750000, applied_idr: 400000 } : item,
      ),
    );
    const onConfirmed = renderInbox();
    await ready();
    expect(await screen.findByRole("button", {name:"Choose a different invoice"})).toBeInTheDocument();
    expect(opened()).toHaveTextContent("Rp350.000 of Rp750.000 still to match");

    // 350,000 are left against a 500,000 invoice: the accountant says it is a part payment
    fireEvent.click(screen.getByRole("radio", { name: /Part payment/ }));
    fireEvent.click(await confirmButton());
    await waitFor(() => expect(onConfirmed).toHaveBeenCalledTimes(1));
    expect(api.confirm).toHaveBeenCalledWith(
      expect.objectContaining({
        bank_txn_id: 1,
        amount_applied_idr: 350000,
        new_status: "partial",
      }),
    );
  });

  it("18c: a transfer with nothing applied has no still-to-match line", async () => {
    renderInbox();
    await ready();
    expect(await screen.findByRole("button", {name:"Choose a different invoice"})).toBeInTheDocument();
    expect(opened()).not.toHaveTextContent("still to match");
  });

  it("19: a late candidate answer for A never lands under B", async () => {
    const a = deferred<ReturnType<typeof candidatesFor>>();
    api.getMatchCandidates.mockReturnValueOnce(a.promise);
    renderInbox();
    await ready();
    fireEvent.click(row(2));
    await screen.findByRole("button", {name:"Link payment"});
    await act(async () => a.resolve(candidatesFor(1)));
    expect(opened()).toHaveTextContent("PT CONTOH DUA");
    expect(opened()).not.toHaveTextContent("PT CONTOH SATU");
    fireEvent.click(await linkButton());
    await waitFor(() => expect(api.linkRecorded).toHaveBeenCalledTimes(1));
    expect(api.linkRecorded).toHaveBeenCalledWith({
      bank_txn_id: 2,
      practice_id: 22,
      invoice_id: 12,
    });
  });

  it("20: a candidate answer with the wrong txn id is dropped", async () => {
    api.getMatchCandidates.mockResolvedValueOnce(candidatesFor(2));
    renderInbox();
    await ready();
    await waitFor(() => expect(api.getMatchCandidates).toHaveBeenCalledWith(1));
    expect(screen.getByText("Looking for invoices…")).toBeInTheDocument();
    expect(screen.queryByTestId("cc-cand-12")).toBeNull();
  });

  it("21: an acted row leaves immediately and the next row opens", async () => {
    const reload = deferred<ReturnType<typeof four>>();
    api.getReconciliationInbox
      .mockResolvedValueOnce([
        four()[0],
        inboxItem({ ...four()[0], txn_id: 5, description: "ROW GREEN TWO" }),
        four()[2],
      ])
      .mockReturnValueOnce(reload.promise);
    renderInbox();
    await ready();
    fireEvent.change(await openIgnore(), {
      target: { value: "valid reason" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.ignoreTransaction).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.queryByTestId("inbox-row-1")).toBeNull());
    expect(row(5)).toHaveAttribute("aria-current", "true");
    expect(screen.getAllByText("ROW GREEN TWO").length).toBeGreaterThan(0);
    expect(screen.queryByText("Loading your to-do list…")).toBeNull();
    await openTransfer("choose", "ROW YELLOW");
    await openTransfer("confirm", "ROW GREEN TWO");
    await act(async () =>
      reload.resolve([
        inboxItem({ txn_id: 9, light: "green", description: "ROW SERVER" }),
      ]),
    );
    await screen.findAllByText("ROW SERVER");
    expect(screen.queryByText("ROW GREEN TWO")).toBeNull();
  });

  it("22: an older inbox reload never replaces a newer one", async () => {
    const old = deferred<ReturnType<typeof four>>();
    const newer = deferred<ReturnType<typeof four>>();
    api.getReconciliationInbox
      .mockResolvedValueOnce(four())
      .mockReturnValueOnce(old.promise)
      .mockReturnValueOnce(newer.promise);
    renderInbox();
    await ready();
    fireEvent.change(await openIgnore(), {
      target: { value: "valid reason" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(api.getReconciliationInbox).toHaveBeenCalledTimes(2),
    );
    await waitFor(() => expect(screen.queryByText("ROW GREEN")).toBeNull());
    await openTransfer("choose", "ROW YELLOW");
    fireEvent.change(await openIgnore(), {
      target: { value: "valid second reason" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(api.getReconciliationInbox).toHaveBeenCalledTimes(3),
    );
    await waitFor(() => expect(screen.queryByText("ROW YELLOW")).toBeNull());
    await act(async () =>
      newer.resolve([
        inboxItem({
          ...four()[1],
          txn_id: 9,
          description: "ROW NEWER",
        }),
      ]),
    );
    expect(screen.getAllByText("ROW NEWER").length).toBeGreaterThan(0);
    await act(async () =>
      old.resolve([
        four()[0],
        inboxItem({
          ...four()[1],
          txn_id: 8,
          description: "ROW OLDER",
        }),
      ]),
    );
    expect(screen.getAllByText("ROW NEWER").length).toBeGreaterThan(0);
    expect(screen.queryByText("ROW GREEN")).toBeNull();
    expect(screen.queryByText("ROW OLDER")).toBeNull();
  });

  it("23: a failed background reload keeps the remaining rows", async () => {
    api.getReconciliationInbox
      .mockResolvedValueOnce(four())
      .mockRejectedValueOnce(new Error("reload failed"));
    renderInbox();
    await ready();
    fireEvent.change(await openIgnore(), {
      target: { value: "valid reason" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    expect(tab("todo")).toBeEnabled();
    expect(toast.error).toHaveBeenCalledWith(
      "Could not load your to-do list",
      "Please try again",
    );
    await openTransfer("link", "ROW RECORDED");
    await openTransfer("choose", "ROW YELLOW");
  });

  it("24: a full list of twenty opens five rows, offers the other 15 and the paid list behind links that carry their counts", async () => {
    api.getReconciliationInbox.mockResolvedValue([
      inboxItem({
        ...four()[2],
        open_candidates: 21,
        recorded_candidates: 25,
      }),
    ]);
    api.getMatchCandidates.mockResolvedValue({
      ...candidatesFor(3),
      candidates: Array.from({ length: 20 }, (_, i) => candidate({ invoice_id: 1 + i })),
      recorded_candidates: Array.from({ length: 20 }, (_, index) =>
        candidate({
          invoice_id: 21 + index,
          practice_id: 31 + index,
          client_name: "PT CONTOH SATU",
        }),
      ),
    });
    renderInbox();
    await screen.findAllByText("ROW YELLOW");
    // The footnote is gone: the page says what it has, in the links that open the rest.
    expect(await screen.findByTestId("cc-more-open")).toHaveTextContent(
      "Show 15 more invoices",
    );
    expect(screen.getByTestId("cc-show-paid")).toHaveTextContent(
      "Show invoices already marked paid (20)",
    );
    expect(screen.queryByText(/closest are shown/)).toBeNull();
  });

  it("25: an untruncated candidate group has no truncation sentence", async () => {
    renderInbox();
    await ready();
    await openTransfer("choose", "ROW YELLOW");
    await screen.findByTestId("cc-cand-11");
    expect(screen.queryByText(/closest are shown/)).toBeNull();
  });

  it("26: a positive count with zero rows still shows its heading", async () => {
    api.getReconciliationInbox.mockResolvedValue([
      inboxItem({ ...four()[2], open_candidates: 3 }),
    ]);
    api.getMatchCandidates.mockResolvedValue({
      ...candidatesFor(3),
      candidates: [],
      recorded_candidates: [],
    });
    renderInbox();
    await screen.findAllByText("ROW YELLOW");
    expect(await screen.findByText("Open invoices")).toBeInTheDocument();
    expect(
      screen.queryByText(/closest are shown/),
    ).toBeNull();
  });

  it("27: failed candidates show Try again and retry the same id", async () => {
    api.getMatchCandidates.mockRejectedValueOnce(new Error("rank failed"));
    renderInbox();
    await ready();
    expect(
      await screen.findByText("Could not load the invoices for this transfer."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Looking for invoices…")).toBeNull();
    api.getMatchCandidates.mockResolvedValueOnce(candidatesFor(1));
    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
    await waitFor(() =>
      expect(api.getMatchCandidates).toHaveBeenLastCalledWith(1),
    );
    expect(api.getMatchCandidates).toHaveBeenCalledTimes(2);
    expect(await screen.findByText("PT CONTOH SATU")).toBeInTheDocument();
    await waitFor(() =>
      expect(
        screen.queryByText("Could not load the invoices for this transfer."),
      ).toBeNull(),
    );
  });

  it("28: an empty reload removes the review without confirming", async () => {
    const reload = deferred<ReturnType<typeof four>>();
    api.getReconciliationInbox
      .mockResolvedValueOnce([four()[0], four()[1]])
      .mockReturnValueOnce(reload.promise);
    renderInbox();
    await ready();
    await openTransfer("link", "ROW RECORDED");
    fireEvent.click(await linkButton());
    await waitFor(() => expect(api.linkRecorded).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect(api.getReconciliationInbox).toHaveBeenCalledTimes(2),
    );
    await screen.findByRole("button", {name:"Choose a different invoice"});
    await act(async () => reload.resolve([]));
    expect(await screen.findByTestId("cc-calm")).toBeInTheDocument();
    expect(screen.queryByTestId("cc-opened")).toBeNull();
    expect(api.confirm).not.toHaveBeenCalled();
  });

  it("29: a pending confirmation blocks other-tab writes", async () => {
    api.getBankTransactions.mockImplementation(async (options) =>
      options?.limit === 1
        ? [bank]
        : options?.reconciledStatus === "manual"
          ? [{ ...bank, id: 77, reconciled_status: "manual" }]
          : [],
    );
    const held = deferred<never>();
    api.confirm.mockReturnValueOnce(held.promise);
    renderInbox();
    await ready();
    fireEvent.click(await confirmButton());
    fireEvent.click(row(2));
    expect(row(1)).toHaveAttribute("aria-current", "true");
    expect(screen.queryByRole("button", { name: "Link payment" })).toBeNull();
    const ignore = screen.getByRole("button", { name: "Not a client payment" });
    expect(ignore).toBeDisabled();
    fireEvent.click(ignore);
    expect(api.linkRecorded).not.toHaveBeenCalled();
    expect(screen.queryByTestId("cc-ignore-form")).toBeNull();
    fireEvent.click(tab("done"));
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    const reopen = (await linkedUndos())[0];
    expect(reopen).toBeDisabled();
    fireEvent.click(reopen);
    expect(api.reopenTransaction).not.toHaveBeenCalled();
    expect(api.confirm).toHaveBeenCalledOnce();
    await act(async () => held.resolve({} as never));
  });

  it("30: an inbox write shares the lock with Done-today reopen", async () => {
    api.getBankTransactions.mockImplementation(async (options) =>
      options?.limit === 1
        ? [bank]
        : options?.reconciledStatus === "manual"
          ? [{ ...bank, id: 78, reconciled_status: "manual" }]
          : [],
    );
    const held = deferred<typeof ack>();
    api.linkRecorded.mockReturnValueOnce(held.promise);
    renderInbox();
    await ready();
    await openTransfer("link", "ROW RECORDED");
    fireEvent.click(await linkButton());
    fireEvent.click(tab("done"));
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    const reopen = (await linkedUndos())[0];
    expect(reopen).toBeDisabled();
    fireEvent.click(reopen);
    expect(api.reopenTransaction).not.toHaveBeenCalled();
    await act(async () => held.resolve(ack));
    await waitFor(() =>
      expect(api.getReconciliationInbox).toHaveBeenCalledTimes(2),
    );
  });

  it("31: a pending reopen uses the same shared lock", async () => {
    api.getBankTransactions.mockImplementation(async (options) =>
      options?.limit === 1 ? [bank] : [{ ...bank, id: 79 }],
    );
    const held = deferred<typeof ack>();
    api.reopenTransaction.mockReturnValueOnce(held.promise);
    renderInbox();
    await ready();
    await openTransfer("link", "ROW RECORDED");
    fireEvent.click(tab("done"));
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    fireEvent.click((await linkedUndos())[0]);
    fireEvent.click(tab("todo"));
    const link = await screen.findByRole("button", {
      name: "Link payment",
    });
    const ignore = screen.getByRole("button", { name: "Not a client payment" });
    expect(link).toBeDisabled();
    expect(ignore).toBeDisabled();
    fireEvent.click(link);
    fireEvent.click(ignore);
    expect(api.linkRecorded).not.toHaveBeenCalled();
    expect(screen.queryByTestId("cc-ignore-form")).toBeNull();
    await act(async () => held.resolve(ack));
    await waitFor(() =>
      expect(api.getReconciliationInbox).toHaveBeenCalledTimes(2),
    );
  });

  it("32: changing rows clears classification details", async () => {
    const onConfirmed = renderInbox();
    await ready();
    fireEvent.change(await openIgnore(), { target: { value: "kept reason" } });
    await openTransfer("link", "ROW RECORDED");
    expect(screen.queryByTestId("cc-ignore-form")).toBeNull();
    api.getReconciliationInbox.mockResolvedValue(
      four().filter((item) => item.txn_id !== 2),
    );
    fireEvent.click(await linkButton());
    await waitFor(() => expect(onConfirmed).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect(api.getReconciliationInbox).toHaveBeenCalledTimes(2),
    );
    expect(screen.queryByText("ROW RECORDED")).toBeNull();
    fireEvent.click(row(1));
    expect(await openIgnore()).toHaveValue("");
  });

  it("33: the ignore form states the reversible no-money effect", async () => {
    renderInbox();
    await ready();
    await openIgnore();
    expect(screen.getByTestId("cc-note")).toHaveTextContent(
      IGNORE_NOTE,
    );
  });

  it("34: pending confirmation disables further actions", async () => {
    const held = deferred<never>();
    api.confirm.mockReturnValueOnce(held.promise);
    renderInbox();
    await ready();
    fireEvent.click(await confirmButton());
    const confirm = screen.getByRole("button", {name: /^Confirm payment/});
    expect(confirm).toBeDisabled(); fireEvent.click(confirm);
    expect(screen.getByRole("button",{name:"Not a client payment"})).toBeDisabled();
    expect(screen.queryByRole("dialog")).toBeNull();
    api.getReconciliationInbox.mockResolvedValue(
      four().filter((item) => item.txn_id !== 1),
    );
    await act(async () => held.resolve({} as never));
    await waitFor(() =>
      expect(screen.queryByText("Confirm payment match")).toBeNull(),
    );
    await waitFor(() => expect(screen.queryByText("ROW GREEN")).toBeNull());
    expect(api.confirm).toHaveBeenCalledTimes(1);
  });

  it("35: Link then Confirm in one tick sends only the link", async () => {
    const held = deferred<typeof ack>();
    api.linkRecorded.mockReturnValueOnce(held.promise);
    renderInbox();
    await ready();
    await openTransfer("choose", "ROW YELLOW");
    await screen.findByTestId("cc-cand-11");
    await showPaid();
    const recordedRadio = within(
      await screen.findByTestId("cc-cand-12"),
    ).getByRole("radio");
    const openRadio = within(screen.getByTestId("cc-cand-11")).getByRole(
      "radio",
    );
    fireEvent.click(openRadio);
    const confirmClick = renderedClick(
      screen.getByRole("button", { name: /^Confirm payment/ }),
    );
    fireEvent.click(recordedRadio);
    const link = screen.getByRole("button", { name: "Link payment" });
    act(() => {
      link.click();
      openRadio.click();
      confirmClick();
    });
    expect(api.linkRecorded).toHaveBeenCalledTimes(1);
    expect(screen.queryByText("Confirm payment match")).toBeNull();
    expect(api.confirm).not.toHaveBeenCalled();
    api.getReconciliationInbox.mockResolvedValue(
      four().filter((item) => item.txn_id !== 3),
    );
    await act(async () => held.resolve(ack));
    await waitFor(() => expect(screen.queryByText("ROW YELLOW")).toBeNull());
    expect(api.getReconciliationInbox).toHaveBeenCalledTimes(2);
    expect(api.confirm).not.toHaveBeenCalled();
  });

  it("36: Confirm then Link in one tick sends only the confirmation", async () => {
    renderInbox();
    await ready();
    await openTransfer("choose", "ROW YELLOW");
    const openRadio = within(await screen.findByTestId("cc-cand-11")).getByRole(
      "radio",
    );
    await showPaid();
    const recordedRadio = within(screen.getByTestId("cc-cand-12")).getByRole(
      "radio",
    );
    fireEvent.click(recordedRadio);
    const linkClick = renderedClick(
      screen.getByRole("button", { name: "Link payment" }),
    );
    fireEvent.click(openRadio);
    const confirm = screen.getByRole("button", { name: /^Confirm payment/ });
    act(() => {
      confirm.click();
      recordedRadio.click();
      linkClick();
    });
    expect(api.confirm).toHaveBeenCalledOnce();
    expect(api.linkRecorded).not.toHaveBeenCalled();
  });

  it.each(["Not sure, skip", "Not a client payment"])("37: %s stays inert during confirmation", async name => {
    const held = deferred<never>(); api.confirm.mockReturnValueOnce(held.promise);
    renderInbox(); await ready();
    await screen.findByRole("button",{name:"Choose a different invoice"});
    const confirm = screen.getByRole("button", {name: /^Confirm payment/});
    const control = screen.getByRole("button",{name});
    act(() => { confirm.click(); control.click(); });
    expect(control).toBeDisabled(); expect(screen.queryByTestId("cc-ignore-form")).toBeNull();
    expect(api.confirm).toHaveBeenCalledOnce();
    await act(async () => held.resolve({} as never));
  });

  it.each(["confirm", "link"])("38: a pending statement import locks reconciliation actions (%s)", async (action) => {
    const held = deferred<ReturnType<typeof importFixture>>();
    api.previewBankStatement.mockResolvedValue(previewFixture());
    api.importBankStatement.mockReturnValueOnce(held.promise);
    renderInbox();
    await ready();
    if (action === "link") await openTransfer("link", "ROW RECORDED");
    api.getBankTransactions.mockImplementation(async (options) =>
      options?.limit === 1
        ? [bank]
        : options?.reconciledStatus === "manual"
          ? [{ ...bank, id: 80, reconciled_status: "manual" }]
          : [],
    );
    fireEvent.change(screen.getByTestId("bank-statement-input"), {
      target: { files: [new File(["x"], "statement.csv")] },
    });
    fireEvent.click(
      await screen.findByRole("button", { name: /Import 3 transactions/i }),
    );
    const primary = screen.getByRole("button", {
      name: action === "confirm" ? /^Confirm payment/ : "Link payment",
    });
    const ignore = screen.getByRole("button", { name: "Not a client payment" });
    expect(primary).toBeDisabled();
    expect(ignore).toBeDisabled();
    fireEvent.click(primary);
    fireEvent.click(ignore);
    fireEvent.click(tab("done"));
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    const reopen = (await linkedUndos())[0];
    expect(reopen).toBeDisabled();
    fireEvent.click(reopen);
    expect(api.confirm).not.toHaveBeenCalled();
    expect(screen.queryByText("Confirm payment match")).toBeNull();
    expect(api.linkRecorded).not.toHaveBeenCalled();
    expect(api.reopenTransaction).not.toHaveBeenCalled();
    expect(screen.queryByTestId("cc-ignore-form")).toBeNull();
    await act(async () => held.resolve(importFixture()));
    await screen.findByText(/transactions added to/);
    await waitFor(() => expect(reopen).toBeEnabled());
    fireEvent.click(tab("todo"));
    fireEvent.click(row(2));
    await linkButton();
    fireEvent.click(row(1));
    await confirmButton();
    await classifyButton();
  });

  it("39: a pending link disables statement Import", async () => {
    const held = deferred<typeof ack>();
    api.linkRecorded.mockReturnValueOnce(held.promise);
    api.previewBankStatement.mockResolvedValue(previewFixture());
    renderInbox();
    await ready();
    fireEvent.change(screen.getByTestId("bank-statement-input"), {
      target: { files: [new File(["x"], "statement.csv")] },
    });
    const importButton = await screen.findByRole("button", {
      name: /Import 3 transactions/i,
    });
    await openTransfer("link", "ROW RECORDED");
    fireEvent.click(await linkButton());
    expect(importButton).toBeDisabled();
    fireEvent.click(importButton);
    expect(api.importBankStatement).not.toHaveBeenCalled();
    await act(async () => held.resolve(ack));
    await waitFor(() => expect(importButton).toBeEnabled());
    fireEvent.click(importButton);
    await waitFor(() =>
      expect(api.importBankStatement).toHaveBeenCalledTimes(1),
    );
  });

  it("40: Link then Ignore in one tick never half-opens a form", async () => {
    const held = deferred<typeof ack>();
    api.linkRecorded.mockReturnValueOnce(held.promise);
    renderInbox();
    await ready();
    await openTransfer("link", "ROW RECORDED");
    const link = await linkButton();
    const ignore = screen.getByRole("button", { name: "Not a client payment" });
    act(() => {
      link.click();
      ignore.click();
    });
    expect(api.linkRecorded).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId("cc-ignore-form")).toBeNull();
    expect(api.ignoreTransaction).not.toHaveBeenCalled();
    await act(async () => held.resolve(ack));
    await waitFor(() =>
      expect(api.getReconciliationInbox).toHaveBeenCalledTimes(2),
    );
    expect(screen.queryByTestId("cc-ignore-form")).toBeNull();
    expect(api.ignoreTransaction).not.toHaveBeenCalled();
  });

  it("41: Save then Cancel in one tick keeps a refused form", async () => {
    const held = deferred<typeof ack>();
    api.ignoreTransaction.mockReturnValueOnce(held.promise);
    renderInbox();
    await ready();
    fireEvent.change(await openIgnore(), { target: { value: "valid reason" } });
    const send = screen.getByRole("button", { name: "Save" });
    const cancel = screen.getByRole("button", { name: "Back to the invoices" });
    act(() => {
      send.click();
      cancel.click();
    });
    await act(async () => held.reject(new Error("x_refused")));
    expect(await screen.findByRole("alert")).toHaveTextContent(GENERIC_ERROR);
    expect(screen.getByLabelText("Note (optional)")).toHaveValue(
      "valid reason",
    );
  });

  it("42: Confirm then classify in one tick only confirms", async () => {
    renderInbox();
    await ready();
    const confirm = await confirmButton();
    const ignore = screen.getByRole("button", { name: "Not a client payment" });
    act(() => {
      confirm.click();
      ignore.click();
    });
    expect(api.confirm).toHaveBeenCalledOnce();
    expect(screen.queryByTestId("cc-ignore-form")).toBeNull();
  });

  it("43: confirmation preserves empty and populated payment references", async () => {
    for (const [memo, expected] of [
      ["", ""],
      ["MEMO CONTOH", "MEMO CONTOH"],
    ] as const) {
      api.confirm.mockClear();
      api.getReconciliationInbox.mockResolvedValue([
        inboxItem({ ...four()[0], description: memo }),
      ]);
      const { unmount } = render(
        <ReconciliationInbox
          onConfirmed={vi.fn()}
          doneVersion={0}
          onOpenCashout={vi.fn()}
          onOpenOutgoings={vi.fn()}
        />,
      );
      await screen.findAllByText(memo || "(no memo)");
      fireEvent.click(await confirmButton());
      await waitFor(() => expect(api.confirm).toHaveBeenCalledTimes(1));
      expect(api.confirm.mock.calls[0][0].payment_reference).toBe(expected);
      unmount();
    }
  });

  it("44: ignore counts code points after collapsing whitespace", async () => {
    renderInbox(); await ready();
    const field = await openIgnore();
    const room = 200 - "Bank interest or other: ".length;
    fireEvent.change(field, {target: {value: "😀".repeat(room + 1)}});
    fireEvent.click(screen.getByRole("button", {name:"Save"}));
    await waitFor(() => expect(api.ignoreTransaction).toHaveBeenCalledWith({
      bank_txn_id: 1, reason: "Bank interest or other: " + "😀".repeat(room),
    }));
  });

  it("45: a failed first load retries into the calm view", async () => {
    for (const hasBankData of [true, false]) {
      api.getReconciliationInbox
        .mockReset()
        .mockRejectedValueOnce(new Error("first failed"))
        .mockResolvedValueOnce([]);
      api.getBankTransactions.mockResolvedValue(hasBankData ? [bank] : []);
      const { unmount } = render(
        <ReconciliationInbox
          onConfirmed={vi.fn()}
          doneVersion={0}
          onOpenCashout={vi.fn()}
          onOpenOutgoings={vi.fn()}
        />,
      );
      expect(
        await screen.findByText("Could not load your to-do list."),
      ).toBeInTheDocument();
      expect(screen.queryByText("All done for today")).toBeNull();
      fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
      if (hasBankData) {
        expect(await screen.findByTestId("cc-calm")).toHaveTextContent(
          "All done for today",
        );
      } else {
        expect(await screen.findByTestId("cc-dayone")).toBeInTheDocument();
        expect(screen.queryByTestId("cc-calm")).toBeNull();
      }
      expect(screen.queryByText("Could not load your to-do list.")).toBeNull();
      unmount();
    }
  });

  it("46: a newer failed load drops an older held answer", async () => {
    const held = deferred<ReturnType<typeof four>>();
    api.getReconciliationInbox
      .mockReturnValueOnce(held.promise)
      .mockRejectedValueOnce(new Error("failed"));
    api.previewBankStatement.mockResolvedValue(previewFixture());
    api.importBankStatement.mockResolvedValue(importFixture());
    renderInbox();
    expect(screen.getByText("Loading your to-do list…")).toBeInTheDocument();
    fireEvent.change(screen.getByTestId("bank-statement-input"), {
      target: { files: [new File(["x"], "statement.csv")] },
    });
    fireEvent.click(
      await screen.findByRole("button", { name: /Import 3 transactions/i }),
    );
    expect(
      await screen.findByText("Could not load your to-do list."),
    ).toBeInTheDocument();
    await act(async () => held.resolve([]));
    expect(screen.getByText("Could not load your to-do list.")).toBeInTheDocument();
    expect(screen.queryByText("All done for today")).toBeNull();
  });

  it("47: a failed reload with rows on screen keeps those rows", async () => {
    api.getReconciliationInbox
      .mockResolvedValueOnce(four())
      .mockRejectedValueOnce(new Error("reload failed"));
    renderInbox();
    await ready();
    fireEvent.change(await openIgnore(), { target: { value: "valid reason" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    expect(tab("todo")).toBeEnabled();
    await openTransfer("choose", "ROW YELLOW");
    expect(screen.queryByText("Could not load your to-do list.")).toBeNull();
  });

  it("48: when the last row leaves, a held reload shows loading", async () => {
    const held = deferred<ReturnType<typeof four>>();
    api.getReconciliationInbox
      .mockResolvedValueOnce([four()[0]])
      .mockReturnValueOnce(held.promise);
    renderInbox();
    await ready();
    fireEvent.change(await openIgnore(), { target: { value: "valid reason" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Loading your to-do list…")).toBeInTheDocument();
    expect(screen.queryByText("All done for today")).toBeNull();
    expect(screen.queryByText("Could not load your to-do list.")).toBeNull();
    await act(async () => held.resolve([]));
    expect(await screen.findByTestId("cc-calm")).toHaveTextContent(
      "All done for today",
    );
  });

  it("49: when the last-row reload fails, the failure view wins", async () => {
    const reload = deferred<ReturnType<typeof four>>();
    api.getReconciliationInbox
      .mockResolvedValueOnce([four()[0]])
      .mockReturnValueOnce(reload.promise);
    renderInbox();
    await ready();
    fireEvent.change(await openIgnore(), { target: { value: "valid reason" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Loading your to-do list…")).toBeInTheDocument();
    await act(async () => reload.reject(new Error("reload failed")));
    expect(
      await screen.findByText("Could not load your to-do list."),
    ).toBeInTheDocument();
  });

  it("50: a new last-row reload replaces an older failure with loading", async () => {
    const held = deferred<ReturnType<typeof four>>();
    api.getReconciliationInbox
      .mockResolvedValueOnce([four()[0], four()[2]])
      .mockRejectedValueOnce(new Error("reload failed"))
      .mockReturnValueOnce(held.promise);
    renderInbox();
    await ready();
    await openTransfer("choose", "ROW YELLOW");
    fireEvent.change(await openIgnore(), { target: { value: "valid reason" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    await openTransfer("confirm", "ROW GREEN");
    fireEvent.change(await openIgnore(), { target: { value: "valid reason" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Loading your to-do list…")).toBeInTheDocument();
    expect(screen.queryByText("Could not load your to-do list.")).toBeNull();
    await act(async () => held.resolve([]));
  });

  it("51: Cancel then Save in one tick sends nothing", async () => {
    renderInbox();
    await ready();
    fireEvent.change(await openIgnore(), { target: { value: "valid reason" } });
    const send = screen.getByRole("button", { name: "Save" });
    const cancel = screen.getByRole("button", { name: "Back to the invoices" });
    act(() => {
      cancel.click();
      send.click();
    });
    expect(api.ignoreTransaction).not.toHaveBeenCalled();
    expect(screen.queryByTestId("cc-ignore-form")).toBeNull();
  });

  it("52: Ignore on B replaces A's hidden form instead of opening two", async () => {
    api.getReconciliationInbox.mockResolvedValue([
      four()[0],
      inboxItem({ ...four()[0], txn_id: 5, description: "ROW GREEN TWO" }),
    ]);
    renderInbox();
    await ready();
    fireEvent.change(await openIgnore(), { target: { value: "reason A" } });
    const cancelA = screen.getByRole("button", { name: "Back to the invoices" });
    fireEvent.click(row(5));
    const ignoreB = await classifyButton();
    act(() => {
      ignoreB.click();
      cancelA.click();
    });
    expect(screen.getAllByTestId("cc-ignore-form")).toHaveLength(1);
    expect(screen.getByRole("button",{name:"Save"})).toBeDisabled();
    fireEvent.click(row(1));
    expect(screen.queryByTestId("cc-ignore-form")).toBeNull();
  });

  it("53: typing and sending in one act uses the latest ref value", async () => {
    renderInbox();
    await ready();
    const input = await openIgnore();
    const send = screen.getByRole("button", { name: "Save" });
    fireEvent.change(input, { target: { value: "first reason" } });
    act(() => {
      fireEvent.change(input, { target: { value: "latest reason" } });
      send.click();
    });
    await waitFor(() => expect(api.ignoreTransaction).toHaveBeenCalledTimes(1));
    expect(api.ignoreTransaction).toHaveBeenCalledWith({
      bank_txn_id: 1,
      reason: "Bank interest or other: latest reason",
    });
    expect(api.ignoreTransaction).toHaveBeenCalledTimes(1);
  });

  it("54: a refused import lock still permits choosing and previewing a file", async () => {
    const held = deferred<typeof ack>();
    api.linkRecorded.mockReturnValueOnce(held.promise);
    api.previewBankStatement.mockResolvedValue(previewFixture());
    renderInbox();
    await ready();
    const input = screen.getByTestId("bank-statement-input");
    fireEvent.change(input, {
      target: { files: [new File(["x"], "first.csv")] },
    });
    const importButton = await screen.findByRole("button", {
      name: /Import 3 transactions/i,
    });
    await openTransfer("link", "ROW RECORDED");
    const link = await linkButton();
    api.previewBankStatement.mockClear();
    const file = new File(["y"], "second.csv");
    act(() => {
      link.click();
      importButton.click();
      fireEvent.change(input, { target: { files: [file] } });
    });
    expect(api.importBankStatement).not.toHaveBeenCalled();
    expect(api.previewBankStatement).toHaveBeenCalledTimes(1);
    expect(api.previewBankStatement).toHaveBeenCalledWith(file);
    await act(async () => held.resolve(ack));
    await waitFor(() =>
      expect(api.getReconciliationInbox).toHaveBeenCalledTimes(2),
    );
  });

  it("55: table rows show invoice number, INV date and service", async () => {
    api.getMatchCandidates.mockResolvedValue({
      ...candidatesFor(1),
      recorded_candidates: [
        candidate({
          ...recorded,
          invoice_issued_at: "2026-01-03T00:00:00Z",
          service_name: "Example recorded service",
        }),
      ],
    });
    renderInbox();
    await ready();
    await chooseTable();
    const candidateRow = screen.getByTestId("cc-cand-11");
    expect(candidateRow).toHaveTextContent("INV-000000-00001");
    expect(candidateRow).toHaveTextContent("2 Jan");
    expect(candidateRow).toHaveTextContent("Example service");
    expect(within(candidateRow).getByText("2 Jan")).toHaveTextContent(
      /^2 Jan$/,
    );
    await showPaid();
    const recordedRow = screen.getByTestId("cc-cand-12");
    expect(recordedRow).toHaveTextContent("INV-000000-00002");
    expect(recordedRow).toHaveTextContent("3 Jan");
    expect(recordedRow).toHaveTextContent("Example recorded service");
    expect(within(recordedRow).getByText("3 Jan")).toHaveTextContent(/^3 Jan$/);
  });

  it("56: missing invoice identity shows only No invoice number", async () => {
    const missing = candidate({
      invoice_id: 44,
      invoice_number: null,
      invoice_issued_at: null,
      service_name: null,
    });
    const absent = candidate({ invoice_id: 13, practice_id: 23 });
    api.getReconciliationInbox.mockResolvedValue([four()[2]]);
    api.getMatchCandidates.mockResolvedValue({
      ...candidatesFor(3),
      candidates: [missing, absent],
      recorded_candidates: [],
    });
    renderInbox();
    await screen.findAllByText("ROW YELLOW");
    const candidateRow = await screen.findByTestId("cc-cand-44");
    expect(candidateRow).toHaveTextContent("No invoice number");
    expect(candidateRow).not.toHaveTextContent("Example service");
    const absentRow = await screen.findByTestId("cc-cand-13");
    for (const row of [candidateRow, absentRow]) {
      expect(row).toHaveTextContent("No invoice number");
      expect(row).not.toHaveTextContent(/undefined|null|issued/i);
    }
  });

  it("57: linking the last recorded row advances into the next situation", async () => {
    const reload = deferred<ReturnType<typeof four>>();
    api.getReconciliationInbox
      .mockResolvedValueOnce(four())
      .mockReturnValueOnce(reload.promise);
    renderInbox();
    await ready();
    await openTransfer("link", "ROW RECORDED");
    fireEvent.click(await linkButton());
    await waitFor(() =>
      expect(row(3)).toHaveAttribute("aria-current", "true"),
    );
    expect(tab("todo")).toHaveAttribute("aria-selected", "true");
    await act(async () =>
      reload.resolve(four().filter((item) => item.txn_id !== 2)),
    );
  });

  it("58: a held link disables Choose a different invoice and Ignore in the pair view", async () => {
    const held = deferred<typeof ack>();
    api.linkRecorded.mockReturnValueOnce(held.promise);
    renderInbox();
    await ready();
    await openTransfer("link", "ROW RECORDED");
    fireEvent.click(await linkButton());
    expect(
      screen.getByRole("button", { name: "Choose a different invoice" }),
    ).toBeDisabled();
    expect(screen.getByRole("button", { name: "Not a client payment" })).toBeDisabled();
    await act(async () => held.resolve(ack));
  });

  it("59: stale Link handler rejects an open pick changed in the same act", async () => {
    renderInbox();
    await ready();
    await openTransfer("choose", "ROW YELLOW");
    const openRadio = within(await screen.findByTestId("cc-cand-11")).getByRole(
      "radio",
    );
    await showPaid();
    fireEvent.click(
      within(screen.getByTestId("cc-cand-12")).getByRole("radio"),
    );
    const staleLink = screen.getByRole("button", {
      name: "Link payment",
    });
    const staleClick = renderedClick(staleLink);
    act(() => {
      openRadio.click();
      staleClick();
    });
    expect(api.linkRecorded).not.toHaveBeenCalled();
    expect(screen.queryByText("Confirm payment match")).toBeNull();
  });

  it("60: stale Confirm handler rejects a recorded pick changed in the same act", async () => {
    renderInbox();
    await ready();
    await openTransfer("choose", "ROW YELLOW");
    fireEvent.click(
      within(await screen.findByTestId("cc-cand-11")).getByRole("radio"),
    );
    await showPaid();
    const recordedRadio = within(screen.getByTestId("cc-cand-12")).getByRole(
      "radio",
    );
    const staleConfirm = screen.getByRole("button", {
      name: /^Confirm payment/,
    });
    const staleClick = renderedClick(staleConfirm);
    act(() => {
      recordedRadio.click();
      staleClick();
    });
    expect(screen.queryByText("Confirm payment match")).toBeNull();
    expect(api.linkRecorded).not.toHaveBeenCalled();
  });

  it("61: a held import disables Not sure, skip and Ignore in the To choose table view", async () => {
    api.getReconciliationInbox.mockResolvedValue([
      ...four(),
      inboxItem({
        txn_id: 5,
        light: "yellow",
        description: "ROW YELLOW TWO",
        open_candidates: 1,
      }),
    ]);
    const held = deferred<ReturnType<typeof importFixture>>();
    api.previewBankStatement.mockResolvedValue(previewFixture());
    api.importBankStatement.mockReturnValueOnce(held.promise);
    renderInbox();
    await ready();
    await openTransfer("choose", "ROW YELLOW");
    await screen.findByTestId("cc-cand-11");
    const skip = screen.getByRole("button", { name: "Not sure, skip" });
    const ignore = screen.getByRole("button", { name: "Not a client payment" });
    expect(skip).toBeEnabled();
    expect(ignore).toBeEnabled();
    fireEvent.change(screen.getByTestId("bank-statement-input"), {
      target: { files: [new File(["x"], "statement.csv")] },
    });
    fireEvent.click(
      await screen.findByRole("button", { name: /Import 3 transactions/i }),
    );
    expect(skip).toBeDisabled();
    expect(ignore).toBeDisabled();
    fireEvent.click(skip);
    fireEvent.click(ignore);
    expect(row(3)).toHaveAttribute("aria-current", "true");
    expect(screen.queryByTestId("cc-ignore-form")).toBeNull();
    await act(async () => held.resolve(importFixture()));
    await waitFor(() => {
      expect(skip).toBeEnabled();
      expect(ignore).toBeEnabled();
    });
  });

  it("62: a Confirm handler of an earlier transfer rejects the pick of the one opened after it", async () => {
    api.getReconciliationInbox.mockResolvedValue([
      inboxItem({
        txn_id: 101,
        light: "green",
        description: "ROW CONFIRM A",
        open_candidates: 1,
        suggestion: openOne,
      }),
      inboxItem({
        txn_id: 102,
        light: "green",
        description: "ROW CONFIRM B",
        open_candidates: 1,
        suggestion: openTwo,
      }),
    ]);
    api.getMatchCandidates.mockImplementation(async (txnId) => ({
      txn_id: txnId,
      transfer_amount_idr: 500000,
      candidates: [txnId === 101 ? openOne : openTwo],
      recorded_candidates: [],
    }));
    renderInbox();
    await screen.findAllByText("ROW CONFIRM A");
    await within(opened()).findByText("INV-000000-00001", { exact: false });
    const staleClick = renderedClick(
      screen.getByRole("button", { name: /^Confirm payment/ }),
    );

    fireEvent.click(row(102));
    await within(opened()).findByText("INV-000000-00003", { exact: false });
    await act(async () => staleClick());

    expect(screen.queryByText("Confirm payment match")).toBeNull();
    expect(api.confirm).not.toHaveBeenCalled();
  });

  it("63: a Link handler of an earlier transfer rejects the pick of the one opened after it", async () => {
    const recordedTwo = candidate({
      invoice_id: 14,
      practice_id: 24,
      client_name: "PT CONTOH EMPAT",
      invoice_number: "INV-000000-00004",
      reasons: ["payment already recorded"],
    });
    api.getReconciliationInbox.mockResolvedValue([
      inboxItem({
        txn_id: 201,
        light: "recorded",
        description: "ROW LINK A",
        recorded_candidates: 1,
        suggestion: recorded,
      }),
      inboxItem({
        txn_id: 202,
        light: "recorded",
        description: "ROW LINK B",
        recorded_candidates: 1,
        suggestion: recordedTwo,
      }),
    ]);
    api.getMatchCandidates.mockImplementation(async (txnId) => ({
      txn_id: txnId,
      transfer_amount_idr: 500000,
      candidates: [],
      recorded_candidates: [txnId === 201 ? recorded : recordedTwo],
    }));
    renderInbox();
    await screen.findAllByText("ROW LINK A");
    await within(opened()).findByText("INV-000000-00002", { exact: false });
    const staleClick = renderedClick(
      screen.getByRole("button", { name: "Link payment" }),
    );

    fireEvent.click(row(202));
    await within(opened()).findByText("INV-000000-00004", { exact: false });
    await act(async () => staleClick());

    expect(api.linkRecorded).not.toHaveBeenCalled();
  });

  it("64: confirming a hand-picked invoice sends that invoice", async () => {
    renderInbox();
    await ready();
    await openTransfer("choose", "ROW YELLOW");
    fireEvent.click(
      within(await screen.findByTestId("cc-cand-13")).getByRole("radio"),
    );
    fireEvent.click(await confirmButton());
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() => expect(api.confirm).toHaveBeenCalledTimes(1));
    expect(api.confirm).toHaveBeenCalledWith({
      bank_txn_id: 3,
      practice_id: 23,
      invoice_id: 13,
      amount_applied_idr: 500000,
      seen_balance_idr: 500000,
      new_status: "paid",
      payment_method: "bank_transfer",
      payment_reference: "ROW YELLOW",
      movement_date: "2026-01-05",
      pph_withheld_idr: 0,
    });
  });

  it("65: linking a hand-picked invoice sends that invoice", async () => {
    api.getMatchCandidates.mockResolvedValue({
      ...candidatesFor(1),
      recorded_candidates: [recorded],
    });
    renderInbox();
    await ready();
    fireEvent.click(
      await screen.findByRole("button", { name: "Choose a different invoice" }),
    );
    await showPaid();
    fireEvent.click(
      within(await screen.findByTestId("cc-cand-12")).getByRole("radio"),
    );
    fireEvent.click(await linkButton());
    await waitFor(() => expect(api.linkRecorded).toHaveBeenCalledTimes(1));
    expect(api.linkRecorded).toHaveBeenCalledWith({
      bank_txn_id: 1,
      practice_id: 22,
      invoice_id: 12,
    });
    expect(api.confirm).not.toHaveBeenCalled();
  });

  it("66: a stale Save handler rejects a form moved to another transfer", async () => {
    api.getReconciliationInbox.mockResolvedValue([
      four()[0],
      inboxItem({ ...four()[0], txn_id: 5, description: "ROW GREEN TWO" }),
    ]);
    renderInbox();
    await ready();
    fireEvent.change(await openIgnore(), { target: { value: "reason A" } });
    const staleClick = renderedClick(
      screen.getByRole("button", { name: "Save" }),
    );

    fireEvent.click(row(5));
    fireEvent.click(await classifyButton());
    fireEvent.click(screen.getByRole("radio",{name:"Bank interest or other"}));
    fireEvent.change(screen.getByLabelText("Note (optional)"), {
      target: { value: "reason B" },
    });
    await act(async () => staleClick());

    expect(api.ignoreTransaction).not.toHaveBeenCalled();
  });

  it("67: a held import disables the picked TABLE VIEW primary", async () => {
    const held = deferred<ReturnType<typeof importFixture>>();
    api.previewBankStatement.mockResolvedValue(previewFixture());
    api.importBankStatement.mockReturnValueOnce(held.promise);
    renderInbox();
    await ready();
    await openTransfer("choose", "ROW YELLOW");
    fireEvent.click(
      within(await screen.findByTestId("cc-cand-11")).getByRole("radio"),
    );
    const primary = screen.getByRole("button", { name: /^Confirm payment/ });
    expect(primary).toBeEnabled();

    fireEvent.change(screen.getByTestId("bank-statement-input"), {
      target: { files: [new File(["x"], "statement.csv")] },
    });
    fireEvent.click(
      await screen.findByRole("button", { name: /Import 3 transactions/i }),
    );
    await waitFor(() => {
      expect(api.importBankStatement).toHaveBeenCalledTimes(1);
      expect(primary).toBeDisabled();
    });

    await act(async () => held.resolve(importFixture()));
    await waitFor(() => expect(primary).toBeEnabled());
  });

  it("68: a held import disables both NOTHING VIEW footer controls", async () => {
    api.getReconciliationInbox.mockResolvedValue([
      four()[3],
      inboxItem({ txn_id: 6, light: "red", description: "ROW RED TWO" }),
    ]);
    const held = deferred<ReturnType<typeof importFixture>>();
    api.previewBankStatement.mockResolvedValue(previewFixture());
    api.importBankStatement.mockReturnValueOnce(held.promise);
    renderInbox();
    await screen.findAllByText("ROW RED");
    await screen.findByText("No open invoice fits this amount.");
    const skip = screen.getByRole("button", { name: "Not sure, skip" });
    const ignore = screen.getByRole("button", {
      name: "Save",
    });
    fireEvent.click(screen.getByRole("radio",{name:"Bank interest or other"}));
    expect(skip).toBeEnabled();
    expect(ignore).toBeEnabled();

    fireEvent.change(screen.getByTestId("bank-statement-input"), {
      target: { files: [new File(["x"], "statement.csv")] },
    });
    fireEvent.click(
      await screen.findByRole("button", { name: /Import 3 transactions/i }),
    );
    await waitFor(() => {
      expect(api.importBankStatement).toHaveBeenCalledTimes(1);
      expect(skip).toBeDisabled();
      expect(ignore).toBeDisabled();
    });

    await act(async () => held.resolve(importFixture()));
    await waitFor(() => {
      expect(skip).toBeEnabled();
      expect(ignore).toBeEnabled();
    });
  });

  it("69: a held import disables the ignore form reason and Cancel", async () => {
    const held = deferred<ReturnType<typeof importFixture>>();
    api.previewBankStatement.mockResolvedValue(previewFixture());
    api.importBankStatement.mockReturnValueOnce(held.promise);
    renderInbox();
    await ready();
    const reason = await openIgnore();
    const cancel = screen.getByRole("button", { name: "Back to the invoices" });
    expect(reason).toBeEnabled();
    expect(cancel).toBeEnabled();

    fireEvent.change(screen.getByTestId("bank-statement-input"), {
      target: { files: [new File(["x"], "statement.csv")] },
    });
    fireEvent.click(
      await screen.findByRole("button", { name: /Import 3 transactions/i }),
    );
    await waitFor(() => {
      expect(api.importBankStatement).toHaveBeenCalledTimes(1);
      expect(reason).toBeDisabled();
      expect(cancel).toBeDisabled();
    });

    await act(async () => held.resolve(importFixture()));
    await waitFor(() => {
      expect(reason).toBeEnabled();
      expect(cancel).toBeEnabled();
    });
  });

  it("70: confirming a hand-picked invoice overrides the suggested invoice", async () => {
    api.getMatchCandidates.mockResolvedValue({
      ...candidatesFor(1),
      candidates: [openOne, openTwo],
    });
    renderInbox();
    await ready();
    fireEvent.click(
      await screen.findByRole("button", { name: "Choose a different invoice" }),
    );
    fireEvent.click(
      within(await screen.findByTestId("cc-cand-13")).getByRole("radio"),
    );
    fireEvent.click(await confirmButton());
    expect(screen.queryByRole("dialog")).toBeNull();

    await waitFor(() => expect(api.confirm).toHaveBeenCalledTimes(1));
    expect(api.confirm).toHaveBeenCalledWith({
      bank_txn_id: 1,
      practice_id: 23,
      invoice_id: 13,
      amount_applied_idr: 500000,
      seen_balance_idr: 500000,
      new_status: "paid",
      payment_method: "bank_transfer",
      payment_reference: "ROW GREEN",
      movement_date: "2026-01-05",
      pph_withheld_idr: 0,
    });
  });
});

describe("the transfer acted on (TEST-SPEC T2, T3)", () => {
  const transferAmount = (txnId: number) => 1_000_000 + txnId;

  const candidatesForTransfer = (txnId: number) => {
    const makeCandidate = (slot: 1 | 2 | 3) => {
      const identity = txnId * 10 + slot;
      return candidate({
        invoice_id: 10_000 + identity,
        practice_id: 20_000 + identity,
        client_name: `ACCOUNT ${identity}`,
        invoice_number: `TEST-${identity}`,
        invoice_issued_at: `2026-03-${String(slot).padStart(2, "0")}T00:00:00Z`,
        service_name: `SERVICE ${identity}`,
        invoice_amount_idr: 500_000 + identity,
        reasons: [`fixture reason ${identity}`],
      });
    };
    const firstOpen = makeCandidate(1);
    const suggestedOpen = makeCandidate(2);
    const recordedCandidate = makeCandidate(3);
    return {
      txn_id: txnId,
      transfer_amount_idr: transferAmount(txnId),
      candidates: [firstOpen, suggestedOpen],
      recorded_candidates: [recordedCandidate],
    };
  };

  const transfer = (
    txnId: number,
    light: "green" | "recorded" | "yellow" | "red",
  ) => {
    const answer = candidatesForTransfer(txnId);
    return inboxItem({
      txn_id: txnId,
      txn_date: `2026-02-${String(txnId - 100).padStart(2, "0")}`,
      amount_idr: transferAmount(txnId),
      description: `TRANSFER ${txnId}`,
      light,
      open_candidates: 2,
      recorded_candidates: 1,
      suggestion: answer.candidates[1],
    });
  };

  const twelve = () => [
    transfer(101, "green"),
    transfer(102, "green"),
    transfer(103, "green"),
    transfer(104, "recorded"),
    transfer(105, "recorded"),
    transfer(106, "recorded"),
    transfer(107, "yellow"),
    transfer(108, "yellow"),
    transfer(109, "yellow"),
    transfer(110, "red"),
    transfer(111, "red"),
    transfer(112, "red"),
  ];

  it("71: confirms the third transfer with its complete identity and after-effect", async () => {
    const initial = twelve();
    const reload = deferred<ReturnType<typeof twelve>>();
    api.getReconciliationInbox
      .mockResolvedValueOnce(initial)
      .mockReturnValueOnce(reload.promise);
    api.getMatchCandidates.mockImplementation(async (txnId) =>
      candidatesForTransfer(txnId),
    );
    const onConfirmed = renderInbox();
    await screen.findAllByText("TRANSFER 101");

    fireEvent.click(row(103));
    await waitFor(() =>
      expect(row(103)).toHaveAttribute("aria-current", "true"),
    );
    await within(opened()).findByText("TEST-1032", { exact: false });
    expect(opened()).toHaveTextContent("Rp1.000.103");
    expect(opened()).toHaveTextContent("TRANSFER 103");
    expect(opened()).toHaveTextContent("Tue 3 Feb");

    expect(opened()).toHaveTextContent("TEST-1032");
    expect(opened()).toHaveTextContent("ACCOUNT 1032");
    expect(api.confirm).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("radio", { name: /another invoice/ }));
    fireEvent.click(await confirmButton());
    await waitFor(() => expect(api.confirm).toHaveBeenCalledTimes(1));
    expect(api.confirm).toHaveBeenCalledWith({
      bank_txn_id: 103,
      practice_id: 21_032,
      invoice_id: 11_032,
      // the invoice balance: the excess of the 1,000,103 transfer stays in your to-do list
      amount_applied_idr: 501_032,
      seen_balance_idr: 501_032,
      new_status: "paid",
      payment_method: "bank_transfer",
      payment_reference: "TRANSFER 103",
      movement_date: "2026-02-03",
      pph_withheld_idr: 0,
    });
    expect(api.linkRecorded).not.toHaveBeenCalled();
    expect(api.ignoreTransaction).not.toHaveBeenCalled();

    await waitFor(() =>
      expect(screen.queryByTestId("inbox-row-103")).toBeNull(),
    );
    expect(row(101)).toBeInTheDocument();
    expect(row(102)).toBeInTheDocument();
    expect(row(104)).toHaveAttribute("aria-current", "true");
    expect(opened()).toHaveTextContent("TRANSFER 104");
    expect(screen.getByTestId("cc-count-todo")).toHaveTextContent(/^11$/);
    expect(screen.getByTestId("cc-todo-summary")).toHaveTextContent(/^Ready \(5\) · Pick the invoice \(3\) · Look for the invoice \(3\)$/);
    expect(onConfirmed).toHaveBeenCalledTimes(1);
  });

  it("72: links the second transfer with its exact ids and after-effect", async () => {
    const initial = twelve();
    const reload = deferred<ReturnType<typeof twelve>>();
    api.getReconciliationInbox
      .mockResolvedValueOnce(initial)
      .mockReturnValueOnce(reload.promise);
    api.getMatchCandidates.mockImplementation(async (txnId) =>
      candidatesForTransfer(txnId),
    );
    const onConfirmed = renderInbox();
    await screen.findAllByText("TRANSFER 101");

    await openTransfer("link", "TRANSFER 104");
    fireEvent.click(row(105));
    await waitFor(() =>
      expect(row(105)).toHaveAttribute("aria-current", "true"),
    );
    fireEvent.click(
      within(await screen.findByTestId("cc-cand-11053")).getByRole("radio"),
    );
    fireEvent.click(await linkButton());

    await waitFor(() => expect(api.linkRecorded).toHaveBeenCalledTimes(1));
    expect(api.linkRecorded).toHaveBeenCalledWith({
      bank_txn_id: 105,
      practice_id: 21_053,
      invoice_id: 11_053,
    });
    expect(api.confirm).not.toHaveBeenCalled();
    expect(api.ignoreTransaction).not.toHaveBeenCalled();

    await waitFor(() =>
      expect(screen.queryByTestId("inbox-row-105")).toBeNull(),
    );
    expect(row(104)).toBeInTheDocument();
    expect(row(106)).toBeInTheDocument();
    expect(row(106)).toHaveAttribute("aria-current", "true");
    expect(opened()).toHaveTextContent("TRANSFER 106");
    expect(screen.getByTestId("cc-count-todo")).toHaveTextContent(/^11$/);
    expect(screen.getByTestId("cc-todo-summary")).toHaveTextContent(/^Ready \(5\) · Pick the invoice \(3\) · Look for the invoice \(3\)$/);
    expect(onConfirmed).toHaveBeenCalledTimes(1);
  });

  it("73: ignores the third transfer with its exact id and after-effect", async () => {
    const initial = twelve();
    const reload = deferred<ReturnType<typeof twelve>>();
    api.getReconciliationInbox
      .mockResolvedValueOnce(initial)
      .mockReturnValueOnce(reload.promise);
    api.getMatchCandidates.mockImplementation(async (txnId) =>
      candidatesForTransfer(txnId),
    );
    const onConfirmed = renderInbox();
    await screen.findAllByText("TRANSFER 101");

    await openTransfer("nomatch", "TRANSFER 110");
    fireEvent.click(row(112));
    await waitFor(() =>
      expect(row(112)).toHaveAttribute("aria-current", "true"),
    );
    await screen.findByTestId("cc-cand-11121");
    fireEvent.click(await classifyButton());
    fireEvent.click(screen.getByRole("radio",{name:"Bank interest or other"}));
    fireEvent.change(screen.getByLabelText("Note (optional)"), {
      target: { value: "duplicate test transfer" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(api.ignoreTransaction).toHaveBeenCalledTimes(1));
    expect(api.ignoreTransaction).toHaveBeenCalledWith({
      bank_txn_id: 112,
      reason: "Bank interest or other: duplicate test transfer",
    });
    expect(api.confirm).not.toHaveBeenCalled();
    expect(api.linkRecorded).not.toHaveBeenCalled();

    await waitFor(() =>
      expect(screen.queryByTestId("inbox-row-112")).toBeNull(),
    );
    expect(row(110)).toBeInTheDocument();
    expect(row(111)).toBeInTheDocument();
    expect(row(101)).toHaveAttribute("aria-current", "true");
    expect(opened()).toHaveTextContent("TRANSFER 101");
    expect(screen.getByTestId("cc-count-todo")).toHaveTextContent(/^11$/);
    expect(screen.getByTestId("cc-todo-summary")).toHaveTextContent(/^Ready \(6\) · Pick the invoice \(3\) · Look for the invoice \(2\)$/);
    expect(screen.queryByTestId("cc-ignore-form")).toBeNull();
    expect(onConfirmed).toHaveBeenCalledTimes(1);
  });

  it("74: keeps a failed link on the second transfer only", async () => {
    api.getReconciliationInbox.mockResolvedValueOnce(twelve());
    api.getMatchCandidates.mockImplementation(async (txnId) =>
      candidatesForTransfer(txnId),
    );
    api.linkRecorded.mockRejectedValueOnce(new Error("link_target_failed"));
    renderInbox();
    await screen.findAllByText("TRANSFER 101");

    await openTransfer("link", "TRANSFER 104");
    fireEvent.click(row(105));
    fireEvent.click(
      within(await screen.findByTestId("cc-cand-11053")).getByRole("radio"),
    );
    fireEvent.click(await linkButton());

    expect(await within(opened()).findByRole("alert")).toHaveTextContent(
      GENERIC_ERROR,
    );
    expect(row(105)).toBeInTheDocument();
    await waitFor(() =>
      expect(
        within(opened()).getByRole("button", {
          name: "Link payment",
        }),
      ).toBeEnabled(),
    );
    expect(api.linkRecorded).toHaveBeenCalledTimes(1);
    expect(api.linkRecorded).toHaveBeenCalledWith({
      bank_txn_id: 105,
      practice_id: 21_053,
      invoice_id: 11_053,
    });

    fireEvent.click(row(104));
    await screen.findByTestId("cc-cand-11043");
    expect(within(opened()).queryByRole("alert")).toBeNull();
    expect(opened()).not.toHaveTextContent(GENERIC_ERROR);
  });

  it("75: Not sure, skip advances through three rows and wraps", async () => {
    api.getReconciliationInbox.mockResolvedValueOnce(twelve());
    api.getMatchCandidates.mockImplementation(async (txnId) =>
      candidatesForTransfer(txnId),
    );
    renderInbox();
    await screen.findAllByText("TRANSFER 101");
    await openTransfer("choose", "TRANSFER 107");
    await screen.findByTestId("cc-cand-11071");
    api.getMatchCandidates.mockClear();

    fireEvent.click(await skipButton());
    await screen.findByTestId("cc-cand-11081");
    expect(row(108)).toHaveAttribute("aria-current", "true");
    expect(row(109)).not.toHaveAttribute("aria-current");
    expect(api.getMatchCandidates).toHaveBeenCalledTimes(1);
    expect(api.getMatchCandidates).toHaveBeenLastCalledWith(108);
    api.getMatchCandidates.mockClear();

    fireEvent.click(await skipButton());
    await screen.findByTestId("cc-cand-11091");
    expect(row(109)).toHaveAttribute("aria-current", "true");
    expect(api.getMatchCandidates).toHaveBeenCalledTimes(1);
    expect(api.getMatchCandidates).toHaveBeenLastCalledWith(109);
    api.getMatchCandidates.mockClear();

    fireEvent.click(await skipButton());
    await waitFor(() => expect(row(110)).toHaveAttribute("aria-current", "true"));
    expect(api.getMatchCandidates).toHaveBeenCalledTimes(1);
    expect(api.getMatchCandidates).toHaveBeenLastCalledWith(110);
    fireEvent.click(row(112));
    fireEvent.click(await skipButton());
    expect(row(101)).toHaveAttribute("aria-current", "true");
  });

  it("76: Try again reloads candidates for the failed non-first transfer", async () => {
    api.getReconciliationInbox.mockResolvedValueOnce(twelve());
    let targetAttempts = 0;
    api.getMatchCandidates.mockImplementation(async (txnId) => {
      if (txnId === 108 && targetAttempts++ === 0)
        throw new Error("candidate target failed");
      return candidatesForTransfer(txnId);
    });
    renderInbox();
    await screen.findAllByText("TRANSFER 101");

    await openTransfer("choose", "TRANSFER 107");
    await screen.findByTestId("cc-cand-11071");
    fireEvent.click(row(108));
    expect(
      await within(opened()).findByText(
        "Could not load the invoices for this transfer.",
      ),
    ).toBeInTheDocument();
    expect(row(108)).toHaveAttribute("aria-current", "true");
    api.getMatchCandidates.mockClear();

    fireEvent.click(
      within(opened()).getByRole("button", { name: "Try again" }),
    );
    const targetCandidate = await screen.findByTestId("cc-cand-11081");
    expect(targetCandidate).toHaveTextContent("TEST-1081");
    expect(opened()).toHaveTextContent("TRANSFER 108");
    expect(api.getMatchCandidates).toHaveBeenCalledTimes(1);
    expect(api.getMatchCandidates).toHaveBeenLastCalledWith(108);
  });

  it("77: a submitted confirmation retains its transfer across a tab switch", async () => {
    const initial = twelve();
    const reload = deferred<ReturnType<typeof twelve>>();
    api.getReconciliationInbox
      .mockResolvedValueOnce(initial)
      .mockReturnValueOnce(reload.promise);
    api.getMatchCandidates.mockImplementation(async (txnId) =>
      candidatesForTransfer(txnId),
    );
    const onConfirmed = renderInbox();
    await screen.findAllByText("TRANSFER 101");

    fireEvent.click(row(103));
    await within(opened()).findByText("TEST-1032", { exact: false });
    fireEvent.click(screen.getByRole("radio", {name:/another invoice/}));
    fireEvent.click(await confirmButton());
    fireEvent.click(tab("done"));
    await waitFor(() => expect(api.confirm).toHaveBeenCalledTimes(1));
    expect(api.confirm).toHaveBeenCalledWith({
      bank_txn_id: 103,
      practice_id: 21_032,
      invoice_id: 11_032,
      // the invoice balance: the excess of the 1,000,103 transfer stays in your to-do list
      amount_applied_idr: 501_032,
      seen_balance_idr: 501_032,
      new_status: "paid",
      payment_method: "bank_transfer",
      payment_reference: "TRANSFER 103",
      movement_date: "2026-02-03",
      pph_withheld_idr: 0,
    });
    expect(api.linkRecorded).not.toHaveBeenCalled();
    expect(api.ignoreTransaction).not.toHaveBeenCalled();

    fireEvent.click(tab("todo"));
    await waitFor(() =>
      expect(screen.getByTestId("cc-count-todo")).toHaveTextContent(/^11$/),
    );
    expect(screen.getByTestId("cc-todo-summary")).toHaveTextContent(/^Ready \(5\) · Pick the invoice \(3\) · Look for the invoice \(3\)$/);
    const transfers = within(screen.getByRole("list", { name: "Transfers" }));
    expect(transfers.getAllByRole("button")).toHaveLength(11);
    expect(row(104)).toBeInTheDocument();
    expect(row(105)).toBeInTheDocument();
    expect(row(106)).toBeInTheDocument();
    expect(onConfirmed).toHaveBeenCalledTimes(1);
  });

  it("78: classification resets when leaving the second transfer", async () => {
    api.getReconciliationInbox.mockResolvedValueOnce(twelve());
    api.getMatchCandidates.mockImplementation(async (txnId) =>
      candidatesForTransfer(txnId),
    );
    renderInbox();
    await screen.findAllByText("TRANSFER 101");

    await openTransfer("choose", "TRANSFER 107");
    await screen.findByTestId("cc-cand-11071");
    fireEvent.click(row(108));
    await screen.findByTestId("cc-cand-11081");
    fireEvent.click(await classifyButton());
    fireEvent.click(screen.getByRole("radio",{name:"Bank interest or other"}));
    fireEvent.change(screen.getByLabelText("Note (optional)"), {
      target: { value: "second transfer reason" },
    });

    expect(within(opened()).getByTestId("cc-ignore-form")).toBeInTheDocument();
    expect(within(opened()).getByTestId("cc-foot")).toBeInTheDocument();
    expect(
      within(opened()).queryByRole("button", { name: /^Confirm payment/ }),
    ).toBeNull();
    expect(
      within(opened()).getByRole("button", { name: "Not sure, skip" }),
    ).toBeInTheDocument();
    expect(
      within(opened()).queryByRole("button", { name: "Not a client payment" }),
    ).toBeNull();

    fireEvent.click(row(107));
    await screen.findByTestId("cc-cand-11071");
    expect(within(opened()).queryByTestId("cc-ignore-form")).toBeNull();
    expect(within(opened()).getByTestId("cc-foot")).toBeInTheDocument();
    expect(
      within(opened()).getByRole("button", { name: /^Confirm payment/ }),
    ).toBeInTheDocument();
    expect(
      within(opened()).getByRole("button", { name: "Not sure, skip" }),
    ).toBeInTheDocument();
    expect(
      within(opened()).getByRole("button", { name: "Not a client payment" }),
    ).toBeInTheDocument();

    fireEvent.click(row(108));
    expect(await openIgnore()).toHaveValue("");
    expect(within(opened()).getByTestId("cc-foot")).toBeInTheDocument();
  });

  it("79: positive item counts keep empty No match answers in table view", async () => {
    api.getReconciliationInbox.mockResolvedValueOnce([
      inboxItem({
        txn_id: 201,
        light: "red",
        description: "OPEN COUNT TRANSFER",
        open_candidates: 2,
        recorded_candidates: 0,
      }),
      inboxItem({
        txn_id: 202,
        light: "red",
        description: "RECORDED COUNT TRANSFER",
        open_candidates: 0,
        recorded_candidates: 1,
      }),
    ]);
    api.getMatchCandidates.mockImplementation(async (txnId) => ({
      txn_id: txnId,
      transfer_amount_idr: transferAmount(txnId),
      candidates: [],
      recorded_candidates: [],
    }));
    renderInbox();

    await screen.findByTestId("inbox-row-201");
    await within(opened()).findByText("Open invoices");
    expect(opened()).not.toHaveTextContent("No open invoice fits this amount.");
    expect(opened()).not.toHaveTextContent("closest are shown");

    fireEvent.click(row(202));
    await within(opened()).findByText("Already marked paid");
    expect(opened()).not.toHaveTextContent("No open invoice fits this amount.");
    expect(opened()).not.toHaveTextContent("closest are shown");
  });

  it("80: Suggested stays in the matching candidate group and situation tab", async () => {
    const ids = [101, 104, 107, 110] as const;
    const lights = ["green", "recorded", "yellow", "red"] as const;
    const suggestions = new Map<
      number,
      ReturnType<typeof candidatesForTransfer>["candidates"][number]
    >(ids.map((txnId) => [txnId, candidatesForTransfer(txnId).candidates[1]]));
    api.getReconciliationInbox.mockResolvedValueOnce(
      ids.map((txnId, index) => ({
        ...transfer(txnId, lights[index]),
        open_candidates: 1,
        recorded_candidates: 1,
        suggestion: suggestions.get(txnId)!,
      })),
    );
    api.getMatchCandidates.mockImplementation(async (txnId) => {
      const suggested = suggestions.get(txnId)!;
      return {
        txn_id: txnId,
        transfer_amount_idr: transferAmount(txnId),
        candidates: [suggested],
        recorded_candidates: [suggested],
      };
    });
    renderInbox();
    await screen.findAllByText("TRANSFER 101");

    const OPEN_GROUP = /^(Same|Different) amount \(\d+\)$/;
    const suggestedIn = (heading: RegExp | "Already marked paid") => {
      const group = within(opened())
        .getByRole("heading", { name: heading })
        .closest("div");
      if (!group) throw new Error(`Missing ${heading} group`);
      return within(group).queryAllByText("Suggested");
    };

    fireEvent.click(
      await within(opened()).findByRole("button", { name: "Choose a different invoice" }),
    );
    expect(suggestedIn(OPEN_GROUP)).toHaveLength(1);
    await showPaid();
    expect(suggestedIn("Already marked paid")).toHaveLength(0);

    await openTransfer("link", "TRANSFER 104");
    fireEvent.click(
      await within(opened()).findByRole("button", { name: "Choose a different invoice" }),
    );
    expect(suggestedIn(OPEN_GROUP)).toHaveLength(0);
    expect(suggestedIn("Already marked paid")).toHaveLength(1);

    await openTransfer("choose", "TRANSFER 107");
    await within(opened()).findByRole("heading", { name: OPEN_GROUP });
    expect(within(opened()).queryAllByText("Suggested")).toHaveLength(0);

    await openTransfer("nomatch", "TRANSFER 110");
    await within(opened()).findByRole("heading", { name: OPEN_GROUP });
    expect(within(opened()).queryAllByText("Suggested")).toHaveLength(0);
  });
});

describe("email question for old transfers", () => {
  const ORDINARY = {
    bank_txn_id: 1,
    practice_id: 21,
    invoice_id: 11,
    amount_applied_idr: 500000,
    seen_balance_idr: 500000,
    new_status: "paid",
    payment_method: "bank_transfer",
    payment_reference: "ROW GREEN",
    movement_date: "2026-01-05",
    pph_withheld_idr: 0,
  };
  beforeEach(() => {
    vi.setSystemTime(new Date("2026-01-13T04:00:00Z")); // Jan 5 is 8 days old in WITA
    api.getReconciliationInbox.mockResolvedValue([
      inboxItem({
        txn_id: 1,
        light: "green",
        description: "ROW GREEN",
        suggestion: candidate(),
      }),
    ]);
    api.getMatchCandidates.mockResolvedValue({
      txn_id: 1,
      transfer_amount_idr: 500000,
      candidates: [candidate()],
      recorded_candidates: [],
    });
    api.confirm.mockResolvedValue({} as never);
  });
  const reviewInvoice = () =>
    screen.findByRole("button", { name: "Choose a different invoice" });
  const emailQuestion = () =>
    screen.getByRole("group", {
      name: "This payment arrived on Mon 5 Jan. Send the 'payment received' emails?",
    });

  it("removes the page-wide box, defaults an 8-day-old payment to No, and sends historical", async () => {
    const onConfirmed = renderInbox();
    expect(await screen.findByTestId("inbox-row-1")).toBeInTheDocument();
    expect(screen.queryByTestId("historical-mode")).toBeNull();
    await reviewInvoice();
    expect(
      within(emailQuestion()).getByRole("radio", {
        name: "No, it is an old payment",
      }),
    ).toBeChecked();
    expect(screen.getByTestId("confirm-email-note")).toHaveTextContent(
      NO_EMAIL_NOTE,
    );
    fireEvent.click(await confirmButton());
    await waitFor(() => expect(onConfirmed).toHaveBeenCalledTimes(1));
    expect(api.confirm).toHaveBeenCalledWith({ ...ORDINARY, historical: true });
  });

  it("choosing Yes sends the ordinary request and shows the truthful paid-in-full note", async () => {
    const onConfirmed = renderInbox();
    expect(await screen.findByTestId("inbox-row-1")).toBeInTheDocument();
    await reviewInvoice();
    fireEvent.click(
      within(emailQuestion()).getByRole("radio", { name: "Yes, send them" }),
    );
    expect(screen.getByTestId("confirm-email-note")).toHaveTextContent(
      CONFIRM_EMAIL_NOTE,
    );
    fireEvent.click(await confirmButton());
    await waitFor(() => expect(onConfirmed).toHaveBeenCalledTimes(1));
    expect(api.confirm).toHaveBeenCalledWith(ORDINARY);
  });

  it("an old part payment asks no email question, keeps its note, and omits historical", async () => {
    api.getMatchCandidates.mockResolvedValue({
      txn_id: 1,
      transfer_amount_idr: 500000,
      candidates: [candidate({ invoice_amount_idr: 900000 })],
      recorded_candidates: [],
    });
    renderInbox();
    expect(await screen.findByTestId("inbox-row-1")).toBeInTheDocument();
    await reviewInvoice();
    fireEvent.click(screen.getByRole("radio", { name: /Part payment/ }));
    expect(
      screen.queryByRole("group", {
        name: /Send the 'payment received' emails/,
      }),
    ).toBeNull();
    expect(
      screen.getByRole("button", { name: /^Confirm payment/ }),
    ).toBeInTheDocument();
    const note = screen.getByTestId("confirm-email-note");
    expect(note).toHaveTextContent(PART_PAYMENT_EMAIL_NOTE);
    expect(note).not.toHaveTextContent(CONFIRM_EMAIL_NOTE);
    fireEvent.click(await confirmButton());
    await waitFor(() => expect(api.confirm).toHaveBeenCalledTimes(1));
    expect(api.confirm).toHaveBeenCalledWith({
      ...ORDINARY,
      seen_balance_idr: 900000,
      new_status: "partial",
    });
  });

  it("a 2-day-old transfer asks the email question with Yes chosen and sends no historical field", async () => {
    api.getReconciliationInbox.mockResolvedValue([
      inboxItem({
        txn_id: 1,
        txn_date: "2026-01-11",
        light: "green",
        description: "ROW GREEN",
        suggestion: candidate(),
      }),
    ]);
    const onConfirmed = renderInbox();
    expect(await screen.findByTestId("inbox-row-1")).toBeInTheDocument();
    await reviewInvoice();
    const question = screen.getByRole("group", {
      name: "Send the 'payment received' emails?",
    });
    expect(
      within(question).getByRole("radio", { name: "Yes, send them" }),
    ).toBeChecked();
    expect(screen.getByTestId("confirm-email-note")).toHaveTextContent(
      CONFIRM_EMAIL_NOTE,
    );
    fireEvent.click(await confirmButton());
    await waitFor(() => expect(onConfirmed).toHaveBeenCalledTimes(1));
    expect(api.confirm).toHaveBeenCalledWith({
      ...ORDINARY,
      movement_date: "2026-01-11",
    });
  });
});

describe("plain words before and after every action", () => {
  const lastSlip = () =>
    toast.toast.mock.calls[toast.toast.mock.calls.length - 1][0];

  it("the foot says what Ignore is for next to the button, and what Link and Confirm do", async () => {
    renderInbox();
    await ready();
    await openTransfer("confirm", "ROW GREEN");
    await classifyButton();

    await openTransfer("link", "ROW RECORDED");
    await screen.findByRole("button", { name: "Link payment" });
    expect(screen.getByTestId("cc-note")).toHaveTextContent(LINK_NOTE);

  });

  it("the ignore form says the same in one line", async () => {
    renderInbox();
    await ready();
    await openIgnore();
    expect(screen.getByTestId("cc-note")).toHaveTextContent(IGNORE_NOTE);
  });

  it("after a confirm the toast offers Undo for ten seconds and Undo calls undo-confirmation", async () => {
    api.undoConfirmation.mockResolvedValue(ack);
    renderInbox();
    await ready();
    fireEvent.click(await confirmButton());
    await waitFor(() => expect(toast.toast).toHaveBeenCalled());
    const slip = lastSlip();
    expect(slip).toMatchObject({
      title: "Payment confirmed",
      variant: "slip",
      duration: 10_000,
      action: { label: "Undo" },
    });
    expect(api.undoConfirmation).not.toHaveBeenCalled();
    await act(async () => slip.action.onClick());
    expect(api.undoConfirmation).toHaveBeenCalledWith(1);
    expect(toast.dismiss).toHaveBeenCalled();
  });

  it("a refused confirm shows the plain sentence in the dialog and the toast, never the raw text", async () => {
    api.confirm.mockRejectedValueOnce(
      Object.assign(new Error("bank transaction 1 is not unmatched"), {}),
    );
    renderInbox();
    await ready();
    fireEvent.click(await confirmButton());
    const sentence =
      "This transfer was already handled. Reload the page to see where it is now.";
    expect(await screen.findByRole("alert")).toHaveTextContent(sentence);
    expect(toast.error).toHaveBeenCalledWith("Confirm failed", sentence);
    expect(screen.getByRole("alert")).not.toHaveTextContent("bank transaction 1");
  });

  const CHANGED_SENTENCE = INVOICE_CHANGED_NOTICE;
  const invoiceChanged = () =>
    Object.assign(
      new Error("The invoice balance changed since you opened the list."),
      { code: "invoice_changed" },
    );

  it("a confirm refused because the invoice changed refreshes the transfer in place, and the next confirm names the balance now on screen", async () => {
    const now = { ...openOne, paid_idr: 5000, balance_idr: 495000, fx_tolerance_idr: 10000 };
    let refused = false;
    api.getMatchCandidates.mockImplementation(async (id) =>
      id === 1 && refused ? { ...candidatesFor(1), candidates: [now] } : candidatesFor(id),
    );
    api.confirm.mockImplementationOnce(async () => {
      refused = true;
      throw invoiceChanged();
    });
    // a payer next to the memo gives the panel a bank line she can open
    api.getReconciliationInbox.mockResolvedValue([
      { ...four()[0], payer_name: "CONTOH PEMBAYAR" },
      ...four().slice(1),
    ]);
    renderInbox();
    await ready();
    const first = await confirmButton();
    fireEvent.click(screen.getByRole("button", { name: "Show bank line" }));
    expect(screen.getByRole("button", { name: "Hide bank line" })).toBeInTheDocument();
    const lists = api.getReconciliationInbox.mock.calls.length;
    const reads = () =>
      api.getMatchCandidates.mock.calls.filter(([id]) => id === 1).length;
    const before = reads();

    fireEvent.click(first);
    expect(await screen.findByRole("alert")).toHaveTextContent(CHANGED_SENTENCE);
    expect(toast.error).toHaveBeenCalledWith("Confirm failed", CHANGED_SENTENCE);
    await waitFor(() => {
      expect(api.getReconciliationInbox.mock.calls.length).toBe(lists + 1);
      expect(reads()).toBe(before + 1);
    });
    // the panel started again, and the notice is the only line
    expect(await screen.findByRole("button", { name: "Show bank line" })).toBeInTheDocument();
    expect(screen.getAllByRole("alert")).toHaveLength(1);

    fireEvent.click(await confirmButton());
    await waitFor(() => expect(api.confirm).toHaveBeenCalledTimes(2));
    expect(api.confirm.mock.calls[0][0]).toMatchObject({ seen_balance_idr: 500000 });
    expect(api.confirm.mock.calls[1][0]).toMatchObject({
      invoice_id: 11,
      seen_balance_idr: 495000,
    });
    expect(api.confirm.mock.calls[1][0]).not.toHaveProperty("historical");
  });

  it("after the refusal the same transfer stays open with its notice, wherever the list read again sorts it", async () => {
    let refused = false;
    api.confirm.mockImplementationOnce(async () => {
      refused = true;
      throw invoiceChanged();
    });
    // read again, the refused transfer has two invoices to choose from: it sorts after the
    // recorded one, which becomes the first row
    api.getReconciliationInbox.mockImplementation(async () =>
      refused
        ? [
            { ...four()[0], light: "yellow" as const, open_candidates: 2, suggestion: null },
            ...four().slice(1),
          ]
        : four(),
    );
    api.getMatchCandidates.mockImplementation(async (id) =>
      id === 1 && refused
        ? { ...candidatesFor(1), candidates: [openOne, openTwo] }
        : candidatesFor(id),
    );
    renderInbox();
    await ready();
    // opened by its place in the list, not by a click of hers
    expect(row(1)).toHaveAttribute("aria-current", "true");
    fireEvent.click(await confirmButton());
    expect(await screen.findByRole("alert")).toHaveTextContent(CHANGED_SENTENCE);
    await waitFor(() => expect(row(1)).toHaveClass("cc-s-choose"));
    const order = within(screen.getByRole("list", { name: "Transfers" }))
      .getAllByTestId(/^inbox-row-/)
      .map((element) => element.getAttribute("data-testid"));
    expect(order[0]).toBe("inbox-row-2");
    expect(row(1)).toHaveAttribute("aria-current", "true");
    expect(row(2)).not.toHaveAttribute("aria-current");
    expect(screen.getByRole("alert")).toHaveTextContent(CHANGED_SENTENCE);
    expect(screen.queryByRole("button", { name: "Link payment" })).toBeNull();
  });

  it("a refusal of an invoice she chose herself comes back with the invoices and none picked, not with the suggestion", async () => {
    const both = () => ({ ...candidatesFor(1), candidates: [openOne, openTwo] });
    api.getMatchCandidates.mockImplementation(async (id) =>
      id === 1 ? both() : candidatesFor(id),
    );
    api.confirm.mockRejectedValueOnce(invoiceChanged());
    renderInbox();
    await ready();
    await confirmButton();
    // the row suggests INV-000000-00001; she chooses the other one
    await chooseTable();
    fireEvent.click(within(screen.getByTestId("cc-cand-13")).getByRole("radio"));
    fireEvent.click(await confirmButton());
    expect(await screen.findByRole("alert")).toHaveTextContent(CHANGED_SENTENCE);
    expect(api.confirm.mock.calls[0][0]).toMatchObject({ invoice_id: 13 });

    // the invoices again, none picked, and nothing to confirm until she picks
    await waitFor(() =>
      expect(within(screen.getByTestId("cc-cand-13")).getByRole("radio")).not.toBeChecked(),
    );
    expect(within(screen.getByTestId("cc-cand-11")).getByRole("radio")).not.toBeChecked();
    expect(
      screen.queryByRole("button", { name: "Choose a different invoice" }),
    ).toBeNull();
    const primary = screen.queryByRole("button", { name: /^Confirm payment/ });
    expect(primary === null || (primary as HTMLButtonElement).disabled).toBe(true);
    expect(api.confirm).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("alert")).toHaveTextContent(CHANGED_SENTENCE);

    // picking the row's suggestion there is a pick like any other: the invoices stay on screen
    fireEvent.click(within(screen.getByTestId("cc-cand-11")).getByRole("radio"));
    expect(within(screen.getByTestId("cc-cand-11")).getByRole("radio")).toBeChecked();
    expect(screen.getByTestId("cc-cand-13")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Choose a different invoice" }),
    ).toBeNull();

    // she picks hers again: that invoice is the one confirmed
    fireEvent.click(within(screen.getByTestId("cc-cand-13")).getByRole("radio"));
    fireEvent.click(await confirmButton());
    await waitFor(() => expect(api.confirm).toHaveBeenCalledTimes(2));
    expect(api.confirm.mock.calls[1][0]).toMatchObject({ invoice_id: 13 });
  });

  it("when the refused transfer is not in the list read again, the first one opens and carries no notice", async () => {
    let refused = false;
    api.confirm.mockImplementationOnce(async () => {
      refused = true;
      throw invoiceChanged();
    });
    api.getReconciliationInbox.mockImplementation(async () =>
      refused ? four().slice(1) : four(),
    );
    renderInbox();
    await ready();
    fireEvent.click(await confirmButton());
    await waitFor(() => expect(screen.queryByTestId("inbox-row-1")).toBeNull());
    await waitFor(() => expect(row(2)).toHaveAttribute("aria-current", "true"));
    expect(screen.queryByText(CHANGED_SENTENCE)).toBeNull();
    expect(
      await screen.findByRole("button", { name: "Link payment" }),
    ).toBeEnabled();
  });

  it("a refusal that arrives after she moved to Done today still refreshes, and the notice waits on the transfer", async () => {
    let refuse!: () => void;
    api.confirm.mockImplementationOnce(
      () =>
        new Promise((_resolve, reject) => {
          refuse = () => reject(invoiceChanged());
        }),
    );
    renderInbox();
    await ready();
    const first = await confirmButton();
    const lists = api.getReconciliationInbox.mock.calls.length;
    fireEvent.click(first);
    await waitFor(() => expect(api.confirm).toHaveBeenCalledTimes(1));
    fireEvent.click(tab("done"));
    await waitFor(() => expect(screen.queryByTestId("cc-opened")).toBeNull());

    await act(async () => refuse());
    await waitFor(() =>
      expect(api.getReconciliationInbox.mock.calls.length).toBe(lists + 1),
    );
    expect(toast.error).toHaveBeenCalledWith("Confirm failed", CHANGED_SENTENCE);

    fireEvent.click(tab("todo"));
    expect(await screen.findByText(CHANGED_SENTENCE)).toBeInTheDocument();
    expect(row(1)).toHaveAttribute("aria-current", "true");
    expect(await confirmButton()).toBeEnabled();
  });

  it("a notice from an earlier attempt does not stay next to the next attempt's answer", async () => {
    api.confirm
      .mockRejectedValueOnce(invoiceChanged())
      .mockRejectedValueOnce(new Error("bank transaction 1 is not unmatched"));
    renderInbox();
    await ready();
    fireEvent.click(await confirmButton());
    expect(await screen.findByRole("alert")).toHaveTextContent(CHANGED_SENTENCE);
    fireEvent.click(await confirmButton());
    await waitFor(() => expect(api.confirm).toHaveBeenCalledTimes(2));
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(
        "This transfer was already handled.",
      ),
    );
  });

  it("promises nothing when the invoices cannot be read again: the notice, the panel's own retry, no confirm, and a way on", async () => {
    let down = false;
    api.getMatchCandidates.mockImplementation(async (id) => {
      if (id === 1 && down) throw new Error("no answer");
      return candidatesFor(id);
    });
    api.confirm.mockImplementationOnce(async () => {
      down = true;
      throw invoiceChanged();
    });
    renderInbox();
    await ready();
    fireEvent.click(await confirmButton());
    expect(await screen.findByText(CHANGED_SENTENCE)).toBeInTheDocument();
    expect(
      await screen.findByText("Could not load the invoices for this transfer."),
    ).toBeInTheDocument();
    const primary = screen.queryByRole("button", { name: /^Confirm payment/ });
    expect(primary === null || (primary as HTMLButtonElement).disabled).toBe(true);
    expect(api.confirm).toHaveBeenCalledTimes(1);

    down = false;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await confirmButton()).toBeEnabled();
    expect(screen.getByText(CHANGED_SENTENCE)).toBeInTheDocument();
  });

  it("when the list cannot be read again after the refusal, the invoices still are and she can decide", async () => {
    api.confirm.mockRejectedValueOnce(invoiceChanged());
    renderInbox();
    await ready();
    const first = await confirmButton();
    const reads = () =>
      api.getMatchCandidates.mock.calls.filter(([id]) => id === 1).length;
    const before = reads();
    api.getReconciliationInbox.mockRejectedValueOnce(new Error("no answer"));
    fireEvent.click(first);
    expect(await screen.findByText(CHANGED_SENTENCE)).toBeInTheDocument();
    await waitFor(() => expect(reads()).toBe(before + 1));
    expect(toast.error).toHaveBeenCalledWith(
      "Could not load your to-do list",
      "Please try again",
    );
    expect(await confirmButton()).toBeEnabled();
    expect(screen.getByText(CHANGED_SENTENCE)).toBeInTheDocument();
  });

  it.each([
    [
      "Undo of a confirmation",
      1,
      1,
      async () => {
        fireEvent.click(await confirmButton());
      },
      null,
    ],
    [
      "Reopen of a link",
      1,
      2,
      async () => {
        await openTransfer("link", "ROW RECORDED");
        fireEvent.click(await linkButton());
      },
      null,
    ],
    [
      "Put back of an ignored transfer (it touched no invoice)",
      0,
      1,
      async () => {
        fireEvent.change(await openIgnore(), { target: { value: "bank interest" } });
        fireEvent.click(screen.getByRole("button", { name: "Save" }));
      },
      null,
    ],
    [
      "Undo of a transfer set aside (it touched no invoice)",
      0,
      1,
      async () => {
        fireEvent.click(await classifyButton());
        fireEvent.click(
          await screen.findByRole("radio", { name: "Money of AGENT's clients" }),
        );
        fireEvent.click(screen.getByRole("button", { name: "Set aside for AGENT" }));
      },
      "AGENT",
    ],
  ] as const)(
    "after %s from the toast, the transfer open by then reads its candidates %i more time(s)",
    async (_, more, acted, write, label) => {
      api.getSetAsideLabel.mockResolvedValue(label);
      api.undoConfirmation.mockResolvedValue(ack);
      renderInbox();
      await ready();
      await write();
      await waitFor(() => expect(toast.toast).toHaveBeenCalled());
      const lastRead = () => {
        const calls = api.getMatchCandidates.mock.calls;
        return calls[calls.length - 1][0];
      };
      await waitFor(() => expect(lastRead()).not.toBe(acted));
      await skipButton();
      const open = lastRead();
      const reads = () =>
        api.getMatchCandidates.mock.calls.filter(([id]) => id === open).length;
      const before = reads();
      const lists = api.getReconciliationInbox.mock.calls.length;
      await act(async () => lastSlip().action.onClick());
      await waitFor(() =>
        expect(api.getReconciliationInbox.mock.calls.length).toBeGreaterThan(lists),
      );
      await waitFor(() => expect(reads()).toBe(before + more));
      await skipButton();
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 50));
      });
      expect(reads()).toBe(before + more);
    },
  );

  it("after a link the toast offers Undo and it calls reopen-transaction", async () => {
    renderInbox();
    await ready();
    await openTransfer("link", "ROW RECORDED");
    fireEvent.click(await linkButton());
    await waitFor(() => expect(toast.toast).toHaveBeenCalled());
    expect(lastSlip()).toMatchObject({ title: "Linked", action: { label: "Undo" } });
    await act(async () => lastSlip().action.onClick());
    expect(api.reopenTransaction).toHaveBeenCalledWith(2);
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Transfer reopened"));
  });

  it("after an ignore the toast offers Undo and it calls reopen-transaction", async () => {
    renderInbox();
    await ready();
    fireEvent.change(await openIgnore(), { target: { value: "bank interest" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(toast.toast).toHaveBeenCalled());
    expect(lastSlip()).toMatchObject({ title: "Ignored", action: { label: "Undo" } });
    await act(async () => lastSlip().action.onClick());
    expect(api.reopenTransaction).toHaveBeenCalledWith(1);
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Transfer reopened"));
  });

  it("an Undo from the toast that is refused says so in the words of the row's Undo", async () => {
    // The refusal reopen can give: another tab already took the transfer back.
    api.reopenTransaction.mockRejectedValueOnce(new Error("bank transaction 1 is not manual or ignored"));
    renderInbox();
    await ready();
    fireEvent.change(await openIgnore(), { target: { value: "bank interest" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(toast.toast).toHaveBeenCalled());
    await act(async () => lastSlip().action.onClick());
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Undo failed",
        "This transfer is already back in your to-do list. Reload the page to see it.",
      ),
    );
    expect(toast.success).not.toHaveBeenCalledWith("Transfer reopened");
  });

  it("a link refused with money already on the invoice says how much, an older backend keeps today's sentence", async () => {
    const refused = (extra: object) => ({
      ...recorded,
      link_allowed: false,
      link_excess_idr: 784000,
      ...extra,
    });
    api.getMatchCandidates.mockImplementation(async (id) => ({
      ...candidatesFor(id),
      recorded_candidates: id === 2 ? [refused({ link_attached_idr: 500000 })] : [],
    }));
    renderInbox();
    await ready();
    await openTransfer("link", "ROW RECORDED");
    expect(await screen.findByTestId("cc-link-refused")).toHaveTextContent(
      "This invoice already has Rp 500.000 recorded. With this transfer it would pass the allowed amount by Rp 784.000.",
    );
    expect(screen.getByRole("button", { name: "Link payment" })).toBeDisabled();
  });

  it("without link_attached_idr (older backend) or with nothing attached, today's refusal sentence stays", async () => {
    for (const extra of [{}, { link_attached_idr: 0 }]) {
      cleanup();
      api.getMatchCandidates.mockImplementation(async (id) => ({
        ...candidatesFor(id),
        recorded_candidates:
          id === 2
            ? [{ ...recorded, link_allowed: false, link_excess_idr: 784000, ...extra }]
            : [],
      }));
      renderInbox();
      await ready();
      await openTransfer("link", "ROW RECORDED");
      expect(await screen.findByTestId("cc-link-refused")).toHaveTextContent(
        "This transfer would pass the allowed amount for this invoice by Rp 784.000.",
      );
    }
  });

  it("caps the scrolling list on mobile and desktop and stacks the mobile footer", async () => {
    renderInbox();
    await ready();
    expect(screen.getByTestId("cc-work")).toHaveClass("grid-cols-1", "md:grid-cols-[344px_minmax(0,1fr)]");
    expect(screen.getByRole("list", { name: "Transfers" })).toHaveClass(
      "overflow-y-auto",
      "max-md:max-h-72",
      "cc-list",
    );
    expect(screen.getByRole("button",{name:"Not sure, skip"}).parentElement).toHaveClass("flex-col","md:flex-row");
  });
});

describe("the toast button runs once and is never swallowed", () => {
  const lastSlip = () =>
    toast.toast.mock.calls[toast.toast.mock.calls.length - 1][0];

  it("two presses with the request still pending send one undo", async () => {
    const held = deferred<typeof ack>();
    api.undoConfirmation.mockReturnValueOnce(held.promise);
    renderInbox();
    await ready();
    fireEvent.click(await confirmButton());
    await waitFor(() => expect(toast.toast).toHaveBeenCalled());
    const slip = lastSlip();
    await act(async () => slip.action.onClick());
    await act(async () => slip.action.onClick());
    expect(api.undoConfirmation).toHaveBeenCalledTimes(1);
    await act(async () => held.resolve(ack));
    await waitFor(() => expect(toast.dismiss).toHaveBeenCalled());
    expect(api.undoConfirmation).toHaveBeenCalledTimes(1);
  });

  it("Link, then open Confirm: the old toast is gone and its button does nothing", async () => {
    renderInbox();
    await ready();
    await openTransfer("link", "ROW RECORDED");
    fireEvent.click(await linkButton());
    await waitFor(() => expect(toast.toast).toHaveBeenCalled());
    const slip = lastSlip();
    expect(toast.dismiss).not.toHaveBeenCalled();
    await openTransfer("confirm", "ROW GREEN");
    fireEvent.click(await confirmButton());
    expect(toast.dismiss).toHaveBeenCalled();
    await act(async () => slip.action.onClick());
    expect(api.reopenTransaction).not.toHaveBeenCalled();
  });

  it("Link, then close nothing: Reopen works once", async () => {
    renderInbox();
    await ready();
    await openTransfer("link", "ROW RECORDED");
    fireEvent.click(await linkButton());
    await waitFor(() => expect(toast.toast).toHaveBeenCalled());
    const slip = lastSlip();
    await act(async () => slip.action.onClick());
    await act(async () => slip.action.onClick());
    expect(api.reopenTransaction).toHaveBeenCalledTimes(1);
    expect(api.reopenTransaction).toHaveBeenCalledWith(2);
  });

  it("Link, then confirm another row (a new write): the old toast is gone", async () => {
    renderInbox();
    await ready();
    await openTransfer("link", "ROW RECORDED");
    fireEvent.click(await linkButton());
    await waitFor(() => expect(toast.toast).toHaveBeenCalledTimes(1));
    const old = lastSlip();
    await openTransfer("confirm", "ROW GREEN");
    fireEvent.click(await confirmButton());
    await waitFor(() => expect(toast.toast).toHaveBeenCalledTimes(2));
    await act(async () => old.action.onClick());
    expect(api.reopenTransaction).not.toHaveBeenCalled();
  });

  it.each([
    ["cash only on the invoice", 250000, 100000, "This invoice already has Rp 250.000 recorded. With this transfer it would pass the allowed amount by Rp 100.000."],
    ["the smallest excess", 1500000, 1, "This invoice already has Rp 1.500.000 recorded. With this transfer it would pass the allowed amount by Rp 1."],
    ["attached but no excess given", 500000, null, "This invoice already has Rp 500.000 recorded. With this transfer it would pass the allowed amount."],
    ["nothing attached, withholding case", 0, 20000, "This transfer would pass the allowed amount for this invoice by Rp 20.000."],
    ["nothing attached, no excess given", null, null, "This transfer would pass the allowed amount for this invoice."],
  ])("refusal sentence: %s", async (_name, attached, excess, sentence) => {
    api.getMatchCandidates.mockImplementation(async (id) => ({
      ...candidatesFor(id),
      recorded_candidates:
        id === 2
          ? [
              {
                ...recorded,
                link_allowed: false,
                link_excess_idr: excess,
                ...(attached === null ? {} : { link_attached_idr: attached }),
              },
            ]
          : [],
    }));
    renderInbox();
    await ready();
    await openTransfer("link", "ROW RECORDED");
    expect(await screen.findByTestId("cc-link-refused")).toHaveTextContent(sentence);
    expect(screen.getByTestId("cc-link-refused").textContent).not.toMatch(/over the invoice/);
  });
});

describe("set aside for the agent", () => {
  // Set aside is offered inside Ignore's form: open it, then take the switch.
  const setAsideButton = async () => {
    fireEvent.click(await classifyButton());
    return screen.findByRole("radio", { name: "Money of AGENT's clients" });
  };
  const withLabel = () => api.getSetAsideLabel.mockResolvedValue("AGENT");

  it("has no Set aside button when the label is null", async () => {
    renderInbox();
    await ready();
    expect(screen.queryByRole("button", { name: /Set aside/ })).toBeNull();
    fireEvent.click(await classifyButton());
    await screen.findByTestId("cc-ignore-form");
    expect(screen.queryByRole("button", { name: /Set aside/ })).toBeNull();
  });

  it("with a label, Ignore's form offers Set aside instead and the foot gains no control", async () => {
    withLabel();
    renderInbox();
    await ready();
    await classifyButton();
    expect(screen.getByTestId("cc-foot")).not.toHaveTextContent(/Set aside/);
    const instead = await setAsideButton();
    const form = screen.getByTestId("cc-ignore-form");
    expect(within(form).getByRole("radio", { name: "Money of AGENT's clients" })).toBe(instead);
    expect(screen.getByRole("button",{name:"Save"})).toBeDisabled();
  });

  it("the set-aside form says where its Undo is: the agent's tab, named by its label", async () => {
    withLabel();
    renderInbox();
    await ready();
    fireEvent.click(await setAsideButton());
    const note = screen.getByTestId("cc-note");
    expect(note).toHaveTextContent("You can undo it from the AGENT tab.");
    expect(note).not.toHaveTextContent("Linked and ignored");
    expect(screen.getByRole("tab", { name: /AGENT/ })).toBeInTheDocument();
  });

  it("sends the fixed agent reason for the opened transfer", async () => {
    withLabel();
    renderInbox();
    await ready();
    fireEvent.click(await setAsideButton());
    expect(screen.queryByRole("textbox")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Set aside for AGENT" }));
    await waitFor(() => expect(api.setAsideTransaction).toHaveBeenCalledTimes(1));
    expect(api.setAsideTransaction).toHaveBeenCalledWith(1, "Client of AGENT");
    expect(api.ignoreTransaction).not.toHaveBeenCalled();
  });

  it("no tile is preselected and Back sends nothing", async () => {
    withLabel();
    renderInbox();
    await ready();
    await setAsideButton();
    expect(screen.getByRole("button",{name:"Save"})).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Back to the invoices" }));
    expect(screen.queryByTestId("cc-ignore-form")).toBeNull();
    expect(api.setAsideTransaction).not.toHaveBeenCalled();
  });

  it("on success the row leaves, the toast says where it went and Undo reopens it", async () => {
    withLabel();
    api.getReconciliationInbox
      .mockResolvedValueOnce(four())
      .mockResolvedValue(four().slice(1));
    renderInbox();
    await ready();
    fireEvent.click(await setAsideButton());
    fireEvent.click(screen.getByRole("button", { name: "Set aside for AGENT" }));
    await waitFor(() => expect(toast.toast).toHaveBeenCalled());
    await waitFor(() => expect(screen.queryByTestId("inbox-row-1")).toBeNull());
    const slip = toast.toast.mock.calls[toast.toast.mock.calls.length - 1][0];
    expect(slip).toMatchObject({
      title: "Set aside for AGENT",
      variant: "slip",
      action: { label: "Undo" },
    });
    slip.action.onClick();
    await waitFor(() => expect(api.reopenTransaction).toHaveBeenCalledWith(1));
  });

  it("a refusal shows the plain sentence and keeps the form", async () => {
    withLabel();
    api.setAsideTransaction.mockRejectedValueOnce(
      Object.assign(new Error("x"), { code: "not_set_asideable" }),
    );
    const onConfirmed = renderInbox();
    await ready();
    fireEvent.click(await setAsideButton());
    fireEvent.click(screen.getByRole("button", { name: "Set aside for AGENT" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This transfer can't be set aside: only an incoming transfer that is still open or ignored can.",
    );
    expect(onConfirmed).not.toHaveBeenCalled();
    expect(screen.getByTestId("cc-ignore-form")).toBeInTheDocument();
  });

  it("a failure logs the action without the agent's label", async () => {
    const { logger } = await import("@/lib/logger");
    vi.mocked(logger.error).mockClear();
    withLabel();
    api.setAsideTransaction.mockRejectedValueOnce(new Error("network down"));
    renderInbox();
    await ready();
    fireEvent.click(await setAsideButton());
    fireEvent.click(screen.getByRole("button", { name: "Set aside for AGENT" }));
    await screen.findByRole("alert");
    const messages = vi.mocked(logger.error).mock.calls.map((c) => String(c[0]));
    expect(messages).toContain("accounting set aside failed txn=1");
    expect(messages.join(" ")).not.toContain("AGENT");
  });

  it("the buttons that carry the label wrap instead of widening the row", async () => {
    withLabel();
    renderInbox();
    await ready();
    const open = await setAsideButton();
    expect(opened()).toHaveClass("[overflow-wrap:anywhere]");
    fireEvent.click(open);
    expect(screen.getByRole("button",{name:"Set aside for AGENT"}).className).toContain("whitespace-normal");
  });
});


describe("manual invoice search", () => {
  const field = () => screen.getByPlaceholderText("Search a client, a company or an invoice number");
  const type = (value: string) => fireEvent.change(field(), { target: { value } });
  const found = candidate({ invoice_id: 91, practice_id: 92, client_name: "Example Elm", bill_to_company: "Example Orchard" });

  it("drops an older answer and restores proposals and a safe selection on clearing", async () => {
    const slow = deferred<{ results: typeof found[]; more: number }>();
    api.searchInvoices.mockReturnValueOnce(slow.promise)
      .mockResolvedValueOnce({ results: [found], more: 3 });
    renderInbox();
    await ready();
    await chooseTable();
    type("el");
    await waitFor(() => expect(api.searchInvoices).toHaveBeenCalledWith(1, "el"));
    type("elm");
    await screen.findByRole("heading", { name: "Search results" });
    await screen.findByText("Example Orchard");
    const results = screen.getByTestId("cc-cand-91").parentElement as HTMLElement;
    expect(results).toHaveClass("max-h-[22rem]", "overflow-y-auto");
    expect(results).not.toContainElement(screen.getByText("3 more match. Type more letters."));
    expect(opened()).toHaveTextContent("3 more match. Type more letters.");
    await act(async () => slow.resolve({ results: [recorded], more: 0 }));
    expect(screen.queryByTestId("cc-cand-12")).toBeNull();
    expect(screen.queryByTestId("cc-cand-11")).toBeNull();
    fireEvent.click(screen.getByTestId("cc-cand-91"));
    type("");
    expect(screen.getByTestId("cc-cand-11")).toBeInTheDocument();
    expect(screen.queryByTestId("cc-cand-91")).toBeNull();
    expect(screen.getByRole("button", { name: /^Confirm payment/ })).toBeDisabled();
  });

  it("keeps each company's search group in its own scroll box and names the other issuer", async () => {
    const other = candidate({
      invoice_id: 93,
      issuer_company_name: "PT Example Issuer",
      other_company: true,
    });
    api.searchInvoices.mockResolvedValue({ results: [found, other], more: 0 });
    renderInbox();
    await ready();
    await chooseTable();
    type("exam");
    const ownRow = await screen.findByTestId("cc-cand-91");
    const heading = screen.getByRole("heading", {
      name: "Invoices of another company",
    });
    const otherRow = screen.getByTestId("cc-cand-93");
    expect(
      ownRow.compareDocumentPosition(heading) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      heading.compareDocumentPosition(otherRow) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(otherRow).toHaveTextContent("Invoice of PT Example Issuer");
    expect(ownRow.parentElement).not.toBe(otherRow.parentElement);
    for (const row of [ownRow, otherRow])
      expect(row.parentElement).toHaveClass("overflow-y-auto", "max-h-[13rem]");
  });

  it("confirms an invoice found from an empty no-match panel", async () => {
    api.searchInvoices.mockResolvedValue({ results: [found], more: 0 });
    renderInbox();
    await ready();
    await openTransfer("nomatch", "ROW RED");
    await screen.findByText("No open invoice fits this amount.");
    type("o");
    expect(opened()).toHaveTextContent("Type one more letter to search.");
    expect(api.searchInvoices).not.toHaveBeenCalled();
    type("orch");
    fireEvent.click(await screen.findByTestId("cc-cand-91"));
    expect(api.confirm).not.toHaveBeenCalled();
    fireEvent.click(await confirmButton());
    await waitFor(() => expect(api.confirm).toHaveBeenCalledWith({
      bank_txn_id: 4, invoice_id: 91, practice_id: 92, amount_applied_idr: 500000,
      seen_balance_idr: 500000,
      new_status: "paid", payment_method: "bank_transfer", payment_reference: "ROW RED",
      movement_date: "2026-01-05", pph_withheld_idr: 0,
    }));
  });

  it("starts another transfer with an empty search", async () => {
    api.searchInvoices.mockResolvedValue({ results: [found], more: 0 });
    renderInbox();
    await ready();
    await openTransfer("choose", "ROW YELLOW");
    await screen.findByTestId("cc-cand-11");
    type("elm");
    await screen.findByTestId("cc-cand-91");
    await openTransfer("nomatch", "ROW RED");
    await screen.findByText("No open invoice fits this amount.");
    expect(field()).toHaveValue("");
    expect(screen.queryByTestId("cc-cand-91")).toBeNull();
  });

  it("shows the empty sentence and a plain error in the choice panel", async () => {
    api.searchInvoices.mockResolvedValueOnce({ results: [], more: 0 })
      .mockRejectedValueOnce(new Error("database stack details"));
    renderInbox();
    await ready();
    await openTransfer("choose", "ROW YELLOW");
    await screen.findByTestId("cc-cand-11");
    type(" e ");
    expect(screen.getByTestId("cc-cand-11")).toBeInTheDocument();
    type(" el ");
    await screen.findByText("No open invoice matches. Check the spelling, or the invoice may already be paid.");
    expect(api.searchInvoices).toHaveBeenCalledWith(3, "el");
    type("elm");
    await screen.findByText(GENERIC_ERROR);
    expect(opened()).not.toHaveTextContent("database stack details");
  });
});

describe("a list cut at twenty says so", () => {
  const CUT_OPEN =
    "Only the 20 likeliest invoices are listed. Search by name for the others.";
  const CUT_PAID = "Only the 20 likeliest are listed.";
  const invoices = (count: number, from: number) =>
    Array.from({ length: count }, (_, i) =>
      candidate({
        invoice_id: from + i,
        practice_id: from + i + 500,
        client_name: "PT CONTOH SATU",
      }),
    );
  const mount = async (open: number, paid: number) => {
    api.getReconciliationInbox.mockResolvedValue([
      inboxItem({
        ...four()[2],
        open_candidates: open,
        recorded_candidates: paid,
      }),
    ]);
    api.getMatchCandidates.mockResolvedValue({
      ...candidatesFor(3),
      candidates: invoices(open, 1),
      recorded_candidates: invoices(paid, 100),
    });
    renderInbox();
    await screen.findAllByText("ROW YELLOW");
  };
  const expand = async () =>
    fireEvent.click(await screen.findByTestId("cc-more-open"));

  it("20 open rows, all shown after Show more: one muted line says the list may be cut", async () => {
    await mount(20, 0);
    await expand();
    const note = await screen.findByTestId("cc-cut-open");
    expect(note).toHaveTextContent(CUT_OPEN);
    expect(note.textContent).toBe(CUT_OPEN);
    expect(screen.queryByTestId("cc-more-open")).toBeNull();
    expect(screen.getAllByTestId(/^cc-cand-/)).toHaveLength(20);
  });

  it("the cut line's search sentence takes her to the search field", async () => {
    await mount(20, 0);
    await expand();
    const link = await screen.findByTestId("cc-cut-search");
    expect(link.tagName).toBe("BUTTON");
    expect(link).toHaveTextContent("Search by name for the others.");
    const field = screen.getByRole("searchbox", {
      name: "Search a client, a company or an invoice number",
    });
    expect(field).not.toHaveFocus();
    fireEvent.click(link);
    expect(field).toHaveFocus();
    expect(api.getMatchCandidates).toHaveBeenCalledTimes(1);
  });

  it("20 open rows with only five shown: no line yet", async () => {
    await mount(20, 0);
    expect(await screen.findByTestId("cc-more-open")).toHaveTextContent(
      "Show 15 more invoices",
    );
    expect(screen.queryByTestId("cc-cut-open")).toBeNull();
  });

  it("19 open rows never carry the line, collapsed or shown", async () => {
    await mount(19, 0);
    expect(screen.queryByTestId("cc-cut-open")).toBeNull();
    await expand();
    await screen.findByTestId("cc-cand-19");
    expect(screen.queryByTestId("cc-cut-open")).toBeNull();
  });

  it("20 paid rows shown: the line says so and does not send her to the search", async () => {
    await mount(1, 20);
    expect(screen.queryByTestId("cc-cut-paid")).toBeNull();
    await showPaid();
    const note = await screen.findByTestId("cc-cut-paid");
    expect(note.textContent).toBe(CUT_PAID);
    expect(note).not.toHaveTextContent(/search/i);
    expect(screen.queryByTestId("cc-cut-open")).toBeNull();
  });

  it("19 paid rows never carry the line", async () => {
    await mount(1, 19);
    await showPaid();
    await screen.findByTestId("cc-cand-118");
    expect(screen.queryByTestId("cc-cut-paid")).toBeNull();
  });

  it("the search box is labelled with the word the sentence uses", async () => {
    await mount(20, 0);
    expect(
      screen.getByRole("searchbox", {
        name: /^Search a client, a company or an invoice number$/,
      }),
    ).toBeInTheDocument();
  });

  it("a pick on the sixth row opens the whole list, a pick on the fifth does not", async () => {
    const full = invoices(20, 1);
    const mountPicked = async (at: number) => {
      api.getReconciliationInbox.mockResolvedValue([
        inboxItem({
          txn_id: 1,
          light: "green",
          description: "ROW GREEN",
          open_candidates: 20,
          suggestion: full[at],
        }),
      ]);
      api.getMatchCandidates.mockResolvedValue({
        ...candidatesFor(1),
        candidates: full,
        recorded_candidates: [],
      });
      renderInbox();
      await ready();
      await chooseTable();
    };
    await mountPicked(5);
    expect(await screen.findByTestId("cc-cand-20")).toBeInTheDocument();
    expect(screen.queryByTestId("cc-more-open")).toBeNull();
    expect(screen.getByTestId("cc-cut-open")).toHaveTextContent(CUT_OPEN);
    cleanup();
    vi.clearAllMocks();
    await mountPicked(4);
    await screen.findByTestId("cc-cand-5");
    expect(screen.queryByTestId("cc-cand-6")).toBeNull();
    expect(screen.getByTestId("cc-more-open")).toHaveTextContent(
      "Show 15 more invoices",
    );
    expect(screen.queryByTestId("cc-cut-open")).toBeNull();
  });
});

describe("promoted invoices of another company", () => {
  it("keep the suggested invoice as the default pick when they head the list", async () => {
    const promoted = [91, 92, 93].map((id) =>
      candidate({
        invoice_id: id,
        practice_id: id + 100,
        other_company: true,
        issuer_company_name: "PT Example Issuer",
        receiver_company_name: "PT Example Receiver",
      }),
    );
    api.getMatchCandidates.mockImplementation(async (id) => ({
      ...candidatesFor(id),
      candidates: id === 1 ? [...promoted, openOne] : candidatesFor(id).candidates,
    }));
    renderInbox();
    await confirmButton();
    // Confirm is enabled only with a default pick, and the pick is the suggestion, not the first row.
    expect(await confirmButton()).toBeEnabled();
  });
});

describe("the open invoices are grouped by amount, nothing hidden", () => {
  const row = (id: number, reasons: string[]) =>
    candidate({
      invoice_id: id,
      practice_id: id + 500,
      client_name: `PT CONTOH ${id}`,
      reasons,
    });
  const exact = (id: number, ...more: string[]) =>
    row(id, ["exact amount match", ...more]);
  const less = (id: number) =>
    row(id, ["possible partial payment (transfer < invoice)"]);
  const mount = async (rows: ReturnType<typeof candidate>[]) => {
    api.getReconciliationInbox.mockResolvedValue([
      inboxItem({
        ...four()[2],
        open_candidates: rows.length,
        recorded_candidates: 0,
      }),
    ]);
    api.getMatchCandidates.mockResolvedValue({
      ...candidatesFor(3),
      candidates: rows,
      recorded_candidates: [],
    });
    renderInbox();
    await screen.findAllByText("ROW YELLOW");
    await within(opened()).findAllByTestId(/^cc-cand-/);
  };
  const shown = () =>
    within(opened())
      .getAllByTestId(/^cc-cand-/)
      .map((el) => Number(el.getAttribute("data-testid")!.slice(8)));
  const heading = (name: string) =>
    within(opened()).queryByRole("heading", { name });
  const UNTOLD =
    "Nothing on the transfer points to one of these clients. Check the client before you confirm.";

  it("the invoices of the amount come first and whole; the others follow, five rows in all", async () => {
    await mount([
      less(1),
      exact(2),
      less(3),
      exact(4),
      less(5),
      less(6),
      less(7),
      less(8),
    ]);
    expect(heading("Same amount (2)")).not.toBeNull();
    expect(heading("Different amount (6)")).not.toBeNull();
    expect(shown()).toEqual([2, 4, 1, 3, 5]);
    expect(within(opened()).getByTestId("cc-same-untold").textContent).toBe(
      UNTOLD,
    );
    expect(within(opened()).queryByTestId("cc-no-same-amount")).toBeNull();
    const more = within(opened()).getByTestId("cc-more-open");
    expect(more).toHaveTextContent("Show 3 more invoices");
    fireEvent.click(more);
    expect(shown()).toEqual([2, 4, 1, 3, 5, 6, 7, 8]);
  });

  it("an invoice the transfer ties to its client leads the group, and the line stays away", async () => {
    await mount([exact(2), exact(4, "payer name ~ client (92%)"), less(1)]);
    expect(shown()).toEqual([4, 2, 1]);
    expect(within(opened()).queryByTestId("cc-same-untold")).toBeNull();
    expect(within(opened()).getByTestId("cc-reasons-4")).toHaveTextContent(
      "Same name as the payer",
    );
  });

  it("one invoice of the amount that nothing ties to its client carries the line too", async () => {
    await mount([exact(2), less(1)]);
    expect(heading("Same amount (1)")).not.toBeNull();
    expect(within(opened()).getByTestId("cc-same-untold").textContent).toBe(
      "Nothing on the transfer points to this client. Check the client before you confirm.",
    );
  });

  it("one invoice of the amount the transfer ties to its client carries no line", async () => {
    await mount([exact(2, "payer name ~ client (92%)"), less(1)]);
    expect(within(opened()).queryByTestId("cc-same-untold")).toBeNull();
  });

  const mountPaid = async (
    rows: ReturnType<typeof candidate>[],
    paid: ReturnType<typeof candidate>[],
    recordedCut?: boolean,
    recordedSameAmount?: number,
  ) => {
    api.getReconciliationInbox.mockResolvedValue([
      inboxItem({
        ...four()[2],
        open_candidates: rows.length,
        recorded_candidates: paid.length,
      }),
    ]);
    api.getMatchCandidates.mockResolvedValue({
      ...candidatesFor(3),
      candidates: rows,
      recorded_candidates: paid,
      // Absent: an older backend.
      ...(recordedCut === undefined ? {} : { recorded_cut: recordedCut }),
      ...(recordedSameAmount === undefined
        ? {}
        : { recorded_same_amount: recordedSameAmount }),
    });
    renderInbox();
    await screen.findAllByText("ROW YELLOW");
    await within(opened()).findAllByTestId(/^cc-cand-/);
  };

  const PAID_UNTOLD =
    "Nothing on the transfer points to this client. Check the client before you link.";

  it("no open invoice of the amount: the one already marked paid that has it comes first, shown, with the doubt", async () => {
    await mountPaid([less(1), less(2)], [less(41), exact(42)]);
    expect(within(opened()).getByTestId("cc-no-same-amount").textContent).toBe(
      "No open invoice has this amount. One invoice already marked paid has it:",
    );
    expect(heading("Already marked paid")).not.toBeNull();
    expect(within(opened()).getByTestId("cc-paid-untold").textContent).toBe(
      PAID_UNTOLD,
    );
    // The line is followed only by what it counts: the paid invoice of another amount waits.
    expect(shown()).toEqual([42, 1, 2]);
    const more = within(opened()).getByTestId("cc-show-paid");
    expect(more).toHaveTextContent(
      "Show other invoices already marked paid (1)",
    );
    fireEvent.click(more);
    expect(heading("Already marked paid, different amount")).not.toBeNull();
    expect(shown()).toEqual([42, 1, 2, 41]);
  });

  it("several paid invoices of the amount that nothing ties carry the doubt in the plural", async () => {
    await mountPaid([less(1)], [exact(41), exact(42)]);
    expect(within(opened()).getByTestId("cc-paid-untold").textContent).toBe(
      "Nothing on the transfer points to one of these clients. Check the client before you link.",
    );
    expect(shown()).toEqual([41, 42, 1]);
  });

  it("a paid invoice of the amount the transfer ties to its client leads, and the doubt stays away", async () => {
    await mountPaid(
      [less(1)],
      [exact(41), exact(42, "payer name ~ client (92%)")],
    );
    expect(shown()).toEqual([42, 41, 1]);
    expect(within(opened()).queryByTestId("cc-paid-untold")).toBeNull();
  });

  it("no open invoice at all: the line says what the paid group is, and the doubt is there", async () => {
    await mountPaid([], [less(41), exact(42)]);
    expect(within(opened()).getByTestId("cc-no-same-amount").textContent).toBe(
      "No open invoice has this amount. One invoice already marked paid has it:",
    );
    expect(within(opened()).getByTestId("cc-paid-untold").textContent).toBe(
      PAID_UNTOLD,
    );
    expect(shown()).toEqual([42]);
    expect(within(opened()).getByTestId("cc-show-paid")).toHaveTextContent(
      "Show other invoices already marked paid (1)",
    );
  });

  it("open invoices counted whose rows did not come keep their heading, and the paid ones of the amount follow it, shown, with the doubt", async () => {
    api.getReconciliationInbox.mockResolvedValue([
      inboxItem({
        ...four()[2],
        open_candidates: 2,
        recorded_candidates: 2,
      }),
    ]);
    api.getMatchCandidates.mockResolvedValue({
      ...candidatesFor(3),
      candidates: [],
      recorded_candidates: [less(41), exact(42)],
    });
    renderInbox();
    await screen.findAllByText("ROW YELLOW");
    await within(opened()).findAllByTestId(/^cc-cand-/);
    // A positive count never reads as "nothing fits", so no line names the paid group here.
    expect(within(opened()).queryByTestId("cc-no-same-amount")).toBeNull();
    const open = heading("Open invoices");
    const paid = heading("Already marked paid");
    expect(open).not.toBeNull();
    expect(paid).not.toBeNull();
    expect(
      open!.compareDocumentPosition(paid!) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(within(opened()).getByTestId("cc-paid-untold").textContent).toBe(
      PAID_UNTOLD,
    );
    expect(shown()).toEqual([42]);
    expect(within(opened()).getByTestId("cc-show-paid")).toHaveTextContent(
      "Show other invoices already marked paid (1)",
    );
  });

  it("a full open list with none of the amount says so of its twenty, keeps the search, and the paid ones of the amount lead", async () => {
    await mountPaid(
      Array.from({ length: 20 }, (_, i) => less(i + 1)),
      [exact(41), exact(42)],
    );
    const line = within(opened()).getByTestId("cc-no-same-amount");
    expect(line.textContent).toBe(
      "None of the 20 likeliest open invoices has this amount. Search by name for the others. 2 invoices already marked paid have it:",
    );
    const field = screen.getByRole("searchbox", {
      name: "Search a client, a company or an invoice number",
    });
    fireEvent.click(within(line).getByTestId("cc-no-same-search"));
    expect(field).toHaveFocus();
    expect(shown().slice(0, 3)).toEqual([41, 42, 1]);
  });

  it("a paid list that arrived full counts the invoices of the amount as at least", async () => {
    await mountPaid(
      [less(1)],
      [exact(41), ...Array.from({ length: 19 }, (_, i) => less(50 + i))],
    );
    expect(within(opened()).getByTestId("cc-no-same-amount").textContent).toBe(
      "No open invoice has this amount. At least one invoice already marked paid has it:",
    );
  });

  describe("the server says whether it cut the paid list", () => {
    const same = (n: number) =>
      Array.from({ length: n }, (_, i) => exact(60 + i));
    const other = (n: number) =>
      Array.from({ length: n }, (_, i) => less(80 + i));
    const COUNT_LINE = (count: string) =>
      `No open invoice has this amount. ${count} invoices already marked paid have it:`;

    it("recorded_cut true on 21 entries: at least, and the cut note", async () => {
      await mountPaid([less(1)], [...same(3), ...other(18)], true);
      expect(
        within(opened()).getByTestId("cc-no-same-amount").textContent,
      ).toBe(COUNT_LINE("At least 3"));
      fireEvent.click(within(opened()).getByTestId("cc-show-paid"));
      expect(within(opened()).getByTestId("cc-cut-paid").textContent).toBe(
        "Only the 20 likeliest are listed.",
      );
    });

    it("a panel with an open row of the amount keeps the old words under its paid block", async () => {
      await mountPaid([exact(1)], [...same(3), ...other(17)], true, 3);
      fireEvent.click(within(opened()).getByTestId("cc-show-paid"));
      expect(within(opened()).getAllByTestId("cc-cut-paid")).toHaveLength(1);
      expect(within(opened()).getByTestId("cc-cut-paid").textContent).toBe(
        "Only the 20 likeliest are listed; every one with this amount is among them.",
      );
    });

    it("recorded_cut false on 20 entries: the exact count, no cut note", async () => {
      await mountPaid([less(1)], [...same(3), ...other(17)], false);
      expect(
        within(opened()).getByTestId("cc-no-same-amount").textContent,
      ).toBe(COUNT_LINE("3"));
      fireEvent.click(within(opened()).getByTestId("cc-show-paid"));
      expect(within(opened()).queryByTestId("cc-cut-paid")).toBeNull();
    });

    it("recorded_cut false on a list beyond 20: still no cut note", async () => {
      await mountPaid([less(1)], [...same(3), ...other(20)], false);
      expect(
        within(opened()).getByTestId("cc-no-same-amount").textContent,
      ).toBe(COUNT_LINE("3"));
      fireEvent.click(within(opened()).getByTestId("cc-show-paid"));
      expect(within(opened()).queryByTestId("cc-cut-paid")).toBeNull();
    });

    it("recorded_cut absent keeps the length rule: 20 entries are a possible cut", async () => {
      await mountPaid([less(1)], [...same(3), ...other(17)]);
      expect(
        within(opened()).getByTestId("cc-no-same-amount").textContent,
      ).toBe(COUNT_LINE("At least 3"));
      fireEvent.click(within(opened()).getByTestId("cc-show-paid"));
      expect(within(opened()).getByTestId("cc-cut-paid")).toBeInTheDocument();
    });

    it("recorded_cut absent keeps the length rule: 19 entries are counted exactly", async () => {
      await mountPaid([less(1)], [...same(3), ...other(16)]);
      expect(
        within(opened()).getByTestId("cc-no-same-amount").textContent,
      ).toBe(COUNT_LINE("3"));
      fireEvent.click(within(opened()).getByTestId("cc-show-paid"));
      expect(within(opened()).queryByTestId("cc-cut-paid")).toBeNull();
    });

    it("recorded_same_amount 4 on a cut list: the exact count, never 'At least'", async () => {
      await mountPaid([less(1)], [...same(4), ...other(16)], true, 4);
      expect(
        within(opened()).getByTestId("cc-no-same-amount").textContent,
      ).toBe(COUNT_LINE("4"));
      fireEvent.click(within(opened()).getByTestId("cc-show-paid"));
      expect(within(opened()).getByTestId("cc-cut-paid").textContent).toBe(
        "Only the 20 likeliest are listed; all 4 with this amount are listed above.",
      );
    });

    it("the note closing the different-amount block says the rows of the amount are listed above", async () => {
      await mountPaid([less(1)], [...same(1), ...other(19)], true, 1);
      expect(within(opened()).getByTestId("cc-cut-paid").textContent).toBe(
        "Only the 20 likeliest are listed; every one with this amount is among them.",
      );
      fireEvent.click(within(opened()).getByTestId("cc-show-paid"));
      expect(within(opened()).getAllByTestId("cc-cut-paid")).toHaveLength(1);
      expect(within(opened()).getByTestId("cc-cut-paid").textContent).toBe(
        "Only the 20 likeliest are listed; the one with this amount is listed above.",
      );
    });

    it("two rows of the amount listed above: both", async () => {
      await mountPaid([less(1)], [...same(2), ...other(18)], true, 2);
      fireEvent.click(within(opened()).getByTestId("cc-show-paid"));
      expect(within(opened()).getByTestId("cc-cut-paid").textContent).toBe(
        "Only the 20 likeliest are listed; both with this amount are listed above.",
      );
    });

    it("recorded_same_amount 1 on a cut list: 'One invoice', never 'At least one'", async () => {
      await mountPaid([less(1)], [...same(1), ...other(19)], true, 1);
      expect(
        within(opened()).getByTestId("cc-no-same-amount").textContent,
      ).toBe(
        "No open invoice has this amount. One invoice already marked paid has it:",
      );
    });

    it("recorded_same_amount 23 with 20 listed: the count is 23 and the cut note says the rest", async () => {
      await mountPaid([less(1)], same(20), true, 23);
      expect(
        within(opened()).getByTestId("cc-no-same-amount").textContent,
      ).toBe(COUNT_LINE("23"));
      expect(within(opened()).getByTestId("cc-cut-paid").textContent).toBe(
        "Only the 20 likeliest are listed; 3 more with this amount are not.",
      );
    });

    it("recorded_same_amount one above the listed rows: 'one more', not a number", async () => {
      await mountPaid([less(1)], same(20), true, 21);
      expect(within(opened()).getByTestId("cc-cut-paid").textContent).toBe(
        "Only the 20 likeliest are listed; one more with this amount is not.",
      );
    });

    it("recorded_same_amount below the listed rows: every one is listed", async () => {
      await mountPaid([less(1)], [...same(3), ...other(17)], true, 0);
      fireEvent.click(within(opened()).getByTestId("cc-show-paid"));
      expect(within(opened()).getByTestId("cc-cut-paid").textContent).toBe(
        "Only the 20 likeliest are listed; all 3 with this amount are listed above.",
      );
    });

    describe("none of the amount is listed", () => {
      const NONE = "Only the 20 likeliest are listed; ";
      const note = () => {
        const more = within(opened()).queryByTestId("cc-show-paid");
        if (more) fireEvent.click(more);
        return within(opened()).getByTestId("cc-cut-paid").textContent;
      };

      it("no open invoice fits, count 0: no invoice already marked paid has it", async () => {
        await mountPaid([less(1)], other(20), true, 0);
        expect(note()).toBe(
          `${NONE}no invoice already marked paid has this amount.`,
        );
      });

      it("an open invoice of the amount, count 0: the same words, never 'every one'", async () => {
        await mountPaid([exact(1)], other(20), true, 0);
        expect(note()).toBe(
          `${NONE}no invoice already marked paid has this amount.`,
        );
      });

      it("none listed, count 2: says how many are not, without 'more'", async () => {
        await mountPaid([exact(1)], other(20), true, 2);
        expect(note()).toBe(`${NONE}2 with this amount are not.`);
      });

      it("none listed, count 1: 'one with this amount is not'", async () => {
        await mountPaid([exact(1)], other(20), true, 1);
        expect(note()).toBe(`${NONE}one with this amount is not.`);
      });
    });

    it("recorded_same_amount below the listed count never shrinks the line", async () => {
      await mountPaid([less(1)], [...same(3), ...other(17)], true, 0);
      expect(
        within(opened()).getByTestId("cc-no-same-amount").textContent,
      ).toBe(COUNT_LINE("3"));
    });

    it("recorded_same_amount absent keeps 'At least' on a cut list", async () => {
      await mountPaid([less(1)], [...same(3), ...other(17)], true);
      expect(
        within(opened()).getByTestId("cc-no-same-amount").textContent,
      ).toBe(COUNT_LINE("At least 3"));
    });
  });

  describe("the cut note stands whenever a paid invoice is visible", () => {
    const sameN = (n: number) =>
      Array.from({ length: n }, (_, i) => exact(60 + i));
    const otherN = (n: number) =>
      Array.from({ length: n }, (_, i) => less(90 + i));
    const mountCut = async (
      situation: "choose" | "link",
      paid: ReturnType<typeof candidate>[],
      recordedCut: boolean,
    ) => {
      const base = situation === "link" ? four()[1] : four()[2];
      api.getReconciliationInbox.mockResolvedValue([
        inboxItem({
          ...base,
          open_candidates: 0,
          recorded_candidates: paid.length,
          suggestion: null,
        }),
      ]);
      api.getMatchCandidates.mockResolvedValue({
        ...candidatesFor(base.txn_id),
        candidates: [],
        recorded_candidates: paid,
        recorded_cut: recordedCut,
      });
      renderInbox();
      await screen.findAllByText(base.description);
      await within(opened()).findAllByTestId(/^cc-cand-/);
    };
    const notes = () => within(opened()).queryAllByTestId("cc-cut-paid");

    it.each(["choose", "link"] as const)(
      "%s: 20 paid invoices of the amount, cut: at least 20, one note, no expansion",
      async (situation) => {
        await mountCut(situation, sameN(20), true);
        expect(
          within(opened()).getByTestId("cc-no-same-amount").textContent,
        ).toBe(
          "No open invoice has this amount. At least 20 invoices already marked paid have it:",
        );
        expect(notes()).toHaveLength(1);
        expect(notes()[0].textContent).toBe(
          "Only the 20 likeliest are listed.",
        );
        expect(within(opened()).queryByTestId("cc-show-paid")).toBeNull();
      },
    );

    it.each(["choose", "link"] as const)(
      "%s: the same list not cut: the exact count and no note",
      async (situation) => {
        await mountCut(situation, sameN(20), false);
        expect(
          within(opened()).getByTestId("cc-no-same-amount").textContent,
        ).toBe(
          "No open invoice has this amount. 20 invoices already marked paid have it:",
        );
        expect(notes()).toHaveLength(0);
      },
    );

    it("paid-first with invoices of another amount, cut: the note once under the first list, once at the end after opening", async () => {
      await mountCut("choose", [...sameN(3), ...otherN(17)], true);
      expect(notes()).toHaveLength(1);
      const first = within(opened()).getByRole("heading", {
        name: "Already marked paid",
      });
      expect(
        first.compareDocumentPosition(notes()[0]) &
          Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy();
      expect(
        within(opened())
          .getByTestId("cc-show-paid")
          .compareDocumentPosition(notes()[0]) &
          Node.DOCUMENT_POSITION_PRECEDING,
      ).toBeTruthy();
      fireEvent.click(within(opened()).getByTestId("cc-show-paid"));
      await within(opened()).findByRole("heading", {
        name: "Already marked paid, different amount",
      });
      expect(notes()).toHaveLength(1);
      const rest = within(opened()).getByRole("heading", {
        name: "Already marked paid, different amount",
      });
      expect(
        rest.compareDocumentPosition(notes()[0]) &
          Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy();
    });

    it("paid-first with invoices of another amount, not cut: no note before or after opening", async () => {
      await mountCut("choose", [...sameN(3), ...otherN(5)], false);
      expect(notes()).toHaveLength(0);
      fireEvent.click(within(opened()).getByTestId("cc-show-paid"));
      await within(opened()).findByRole("heading", {
        name: "Already marked paid, different amount",
      });
      expect(notes()).toHaveLength(0);
    });
  });

  it("paid invoices of other amounts stay behind their link", async () => {
    await mountPaid([less(1)], [less(41)]);
    expect(within(opened()).getByTestId("cc-no-same-amount").textContent).toBe(
      "No open invoice fits this amount.",
    );
    expect(within(opened()).getByTestId("cc-show-paid")).toHaveTextContent(
      "Show invoices already marked paid (1)",
    );
    expect(shown()).toEqual([1]);
  });

  it("no invoice of the amount: one plain line, then five of the different amounts", async () => {
    await mount([
      less(1),
      less(2),
      less(3),
      less(4),
      less(5),
      less(6),
      less(7),
    ]);
    expect(within(opened()).getByTestId("cc-no-same-amount").textContent).toBe(
      "No open invoice fits this amount.",
    );
    expect(
      within(opened()).queryByRole("heading", { name: /^Same amount/ }),
    ).toBeNull();
    expect(heading("Different amount (7)")).not.toBeNull();
    expect(shown()).toEqual([1, 2, 3, 4, 5]);
    expect(within(opened()).getByTestId("cc-more-open")).toHaveTextContent(
      "Show 2 more invoices",
    );
  });

  it("net of PPh23 and the FX band count as the amount, and each row keeps its own words", async () => {
    await mount([
      less(1),
      row(2, ["matches amount net of PPh23 (withheld ~10,000 IDR)"]),
      row(3, ["FX difference −2.900"]),
    ]);
    expect(heading("Same amount (2)")).not.toBeNull();
    expect(shown()).toEqual([2, 3, 1]);
    expect(within(opened()).getByTestId("cc-reasons-2")).toHaveTextContent(
      "Same amount less the tax the client keeps (PPh)",
    );
    expect(within(opened()).getByTestId("cc-reasons-3")).toHaveTextContent(
      "Rp 2.900 less: a small difference",
    );
    expect(within(opened()).getByTestId("cc-reasons-1")).toHaveTextContent(
      "Less than the invoice",
    );
  });

  it("six invoices of the amount are all shown; the different ones wait behind Show more", async () => {
    await mount([
      exact(1),
      exact(2),
      exact(3),
      exact(4),
      exact(5),
      exact(6),
      less(7),
      less(8),
    ]);
    expect(shown()).toEqual([1, 2, 3, 4, 5, 6]);
    expect(heading("Different amount (2)")).not.toBeNull();
    fireEvent.click(within(opened()).getByTestId("cc-more-open"));
    expect(shown()).toEqual([1, 2, 3, 4, 5, 6, 7, 8]);
  });

  it("picking an invoice of a different amount keeps it shown and checked", async () => {
    await mount([exact(1), exact(2), exact(3), exact(4), less(5), less(6)]);
    fireEvent.click(within(opened()).getByTestId("cc-more-open"));
    fireEvent.click(
      within(opened()).getByTestId("cc-cand-6").querySelector("input")!,
    );
    expect(
      within(opened()).getByTestId("cc-cand-6").querySelector("input"),
    ).toBeChecked();
    expect(shown()).toContain(6);
  });

  it("a full list of twenty with none of the amount says only what the twenty show, and points to the search", async () => {
    await mount(Array.from({ length: 20 }, (_, i) => less(i + 1)));
    const line = within(opened()).getByTestId("cc-no-same-amount");
    expect(line.textContent).toBe(
      "None of the 20 likeliest invoices has this amount. Search by name for the others.",
    );
    expect(line).not.toHaveTextContent("No open invoice fits");
    const field = screen.getByRole("searchbox", {
      name: "Search a client, a company or an invoice number",
    });
    fireEvent.click(within(line).getByTestId("cc-no-same-search"));
    expect(field).toHaveFocus();
  });

  it("nineteen with none of the amount: the server cut nothing, so none fits", async () => {
    await mount(Array.from({ length: 19 }, (_, i) => less(i + 1)));
    expect(within(opened()).getByTestId("cc-no-same-amount").textContent).toBe(
      "No open invoice fits this amount.",
    );
    expect(within(opened()).queryByTestId("cc-no-same-search")).toBeNull();
  });

  it("the matcher's eight strings: four of the amount, four that tie it to the client first", async () => {
    await mount([
      less(9),
      row(1, ["exact amount match"]),
      row(2, ["exact remaining balance (Rp 1,000,000 already paid)"]),
      row(3, ["matches amount net of PPh23 (withheld ~10,000 IDR)"]),
      row(4, ["FX difference +1.459"]),
      exact(5, "invoice number in bank memo"),
      exact(6, "payer matches the company on the invoice"),
      exact(7, "payer name ~ client (92%)"),
      exact(8, "payer paid for this client before"),
    ]);
    expect(heading("Same amount (8)")).not.toBeNull();
    expect(heading("Different amount (1)")).not.toBeNull();
    // eight of the amount fill the room: the one of another amount waits behind Show more
    expect(shown()).toEqual([5, 6, 7, 8, 1, 2, 3, 4]);
    expect(within(opened()).getByTestId("cc-more-open")).toHaveTextContent(
      "Show 1 more invoice",
    );
    expect(within(opened()).queryByTestId("cc-same-untold")).toBeNull();
  });

  it("a date that differs does not point to a client: the line still shows", async () => {
    await mount([exact(1), exact(2, "outside 60-day date window"), less(3)]);
    expect(within(opened()).getByTestId("cc-same-untold").textContent).toBe(
      UNTOLD,
    );
  });
});

describe("rows whose amount only paid invoices have", () => {
  it("are counted and listed in their own group, and the list's first row opens", async () => {
    api.getReconciliationInbox.mockResolvedValue([
      inboxItem({
        txn_id: 1,
        light: "yellow",
        description: "ROW PAID",
        open_candidates: 0,
        other_company_candidates: 0,
        recorded_candidates: 1,
      }),
      inboxItem({
        txn_id: 2,
        light: "yellow",
        description: "ROW YELLOW",
        open_candidates: 2,
      }),
      inboxItem({ txn_id: 3, light: "red", description: "ROW RED" }),
    ]);
    renderInbox();
    await screen.findAllByText("ROW YELLOW");
    const summary = screen.getByTestId("cc-todo-summary").textContent;
    expect(summary).toBe(
      "Pick the invoice (1) · Check the paid invoice (1) · Look for the invoice (1)",
    );
    expect(summary).toBe(
      ["choose", "paid", "nomatch"]
        .map((key) => screen.getByTestId(`cc-group-${key}`).textContent)
        .join(" · "),
    );
    expect(screen.getByTestId("inbox-row-2")).toHaveAttribute(
      "aria-current",
      "true",
    );
  });

  it("stay under Pick when another company's invoice is promoted or the count is absent", async () => {
    api.getReconciliationInbox.mockResolvedValue([
      inboxItem({
        txn_id: 1,
        light: "yellow",
        description: "ROW PROMOTED",
        open_candidates: 0,
        other_company_candidates: 1,
        recorded_candidates: 1,
      }),
      inboxItem({
        txn_id: 2,
        light: "yellow",
        description: "ROW OLDER BACKEND",
        open_candidates: 0,
        recorded_candidates: 1,
      }),
    ]);
    renderInbox();
    await screen.findAllByText("ROW PROMOTED");
    expect(screen.getByTestId("cc-todo-summary").textContent).toBe(
      "Pick the invoice (2)",
    );
    expect(screen.queryByTestId("cc-group-paid")).toBeNull();
  });

  it("are walked in the displayed order by Not sure, skip", async () => {
    api.getReconciliationInbox.mockResolvedValue([
      inboxItem({
        txn_id: 1,
        light: "yellow",
        description: "ROW PAID",
        open_candidates: 0,
        other_company_candidates: 0,
        recorded_candidates: 1,
      }),
      inboxItem({
        txn_id: 2,
        light: "yellow",
        description: "ROW YELLOW",
        open_candidates: 2,
      }),
      inboxItem({ txn_id: 3, light: "red", description: "ROW RED" }),
    ]);
    renderInbox();
    await screen.findAllByText("ROW YELLOW");
    const opened = () =>
      [1, 2, 3].filter(
        (id) =>
          screen.getByTestId(`inbox-row-${id}`).getAttribute("aria-current") ===
          "true",
      );
    expect(opened()).toEqual([2]);
    fireEvent.click(await skipButton());
    await waitFor(() => expect(opened()).toEqual([1]));
    fireEvent.click(await skipButton());
    await waitFor(() => expect(opened()).toEqual([3]));
  });
});
