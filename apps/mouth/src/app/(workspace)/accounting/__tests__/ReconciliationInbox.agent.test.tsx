import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  accountingApi,
  type AccountingPeriod,
  type AgentChannelResponse,
} from "@/lib/api/workspace/accounting.api";
import { ReconciliationInbox } from "../_components/ReconciliationInbox";
import {
  AccountingPeriodContext,
  OCTOBER_PERIOD,
  SINCE_NOVEMBER,
} from "../_components/accountingPeriod";
import { candidate, classifyButton, inboxItem } from "./fixtures";

const toast = vi.hoisted(() => ({ error: vi.fn(), success: vi.fn(), toast: vi.fn(), dismiss: vi.fn(), warning: vi.fn() }));
vi.mock("@/components/ui/toast", () => ({ useToast: () => toast }));
vi.mock("@/lib/logger");
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: {
    getReconciliationInbox: vi.fn(),
    getMatchCandidates: vi.fn(),
    getBankTransactions: vi.fn(),
    getDoneToday: vi.fn(),
    getSetAsideLabel: vi.fn(),
    getAgentChannel: vi.fn(),
    reopenTransaction: vi.fn(),
    searchInvoices: vi.fn(),
    setAsideTransaction: vi.fn(),
    undoConfirmation: vi.fn(),
  },
}));

const api = vi.mocked(accountingApi);

const channel = (): AgentChannelResponse => ({
  label: "AGENT",
  configured: true,
  clients_count: 1,
  invoices: [
    {
      invoice_id: 1,
      invoice_number: "INV-000000-00001",
      practice_id: 10,
      client_id: 5,
      client_name: "CLIENT A",
      issued_on: "2026-12-02",
      amount_idr: 1000,
      paid_amount_idr: 0,
      paid_date: null,
      status: "unpaid",
    },
  ],
  totals: { invoiced_idr: 1000, paid_idr: 0, set_aside_count: 4, set_aside_idr: 9000 },
});

const done = {
  day: "2026-12-02",
  timezone: "Asia/Makassar",
  counts: { confirmed: 0, linked: 0, ignored: 0, total: 0 },
  items: [],
  truncated: false,
};

beforeEach(() => {
  vi.resetAllMocks();
  api.getReconciliationInbox.mockResolvedValue([
    inboxItem({ txn_id: 1, light: "red", description: "ROW RED" }),
  ]);
  api.getMatchCandidates.mockResolvedValue({
    txn_id: 1,
    transfer_amount_idr: 500000,
    candidates: [],
    recorded_candidates: [],
  } as never);
  api.getBankTransactions.mockResolvedValue([]);
  api.getDoneToday.mockResolvedValue(done);
  api.getSetAsideLabel.mockResolvedValue(null);
  api.getAgentChannel.mockResolvedValue(channel());
});

const renderInbox = (period?: AccountingPeriod) => {
  const tree = (p?: AccountingPeriod) => (
    <AccountingPeriodContext.Provider value={p}>
      <ReconciliationInbox
        onConfirmed={vi.fn()}
        doneVersion={0}
        onOpenCashout={vi.fn()}
        onOpenOutgoings={vi.fn()}
      />
    </AccountingPeriodContext.Provider>
  );
  const view = render(tree(period));
  return { ...view, again: (p?: AccountingPeriod) => view.rerender(tree(p)) };
};

describe("the agent's tab on the accounting page", () => {
  it("is hidden without a label and nothing is fetched", async () => {
    renderInbox();
    await screen.findAllByText("ROW RED");
    expect(screen.queryByTestId("cc-tab-agent")).toBeNull();
    expect(api.getAgentChannel).not.toHaveBeenCalled();
  });

  it("is shown with the label and a badge of set-aside transfers plus invoices", async () => {
    api.getSetAsideLabel.mockResolvedValue("AGENT");
    renderInbox();
    const tab = await screen.findByTestId("cc-tab-agent");
    expect(tab).toHaveTextContent("AGENT");
    expect(tab).toHaveAttribute("role", "tab");
    expect(await screen.findByTestId("cc-count-agent")).toHaveTextContent("5");
  });

  it("shows no badge until the channel has loaded", async () => {
    api.getSetAsideLabel.mockResolvedValue("AGENT");
    api.getAgentChannel.mockImplementation(() => new Promise(() => {}));
    renderInbox();
    await screen.findByTestId("cc-tab-agent");
    expect(screen.queryByTestId("cc-count-agent")).toBeNull();
  });

  it("the badge counts every invoice of the window when the backend sends invoices_count", async () => {
    api.getSetAsideLabel.mockResolvedValue("AGENT");
    // the list was cut at the cap: 1 invoice is listed, 7 belong to the window
    api.getAgentChannel.mockResolvedValue({
      ...channel(),
      invoices_count: 7,
      truncated: true,
    });
    renderInbox();
    expect(await screen.findByTestId("cc-count-agent")).toHaveTextContent(/^11$/);
  });

  it("the badge falls back to the listed invoices when invoices_count is absent", async () => {
    api.getSetAsideLabel.mockResolvedValue("AGENT");
    renderInbox();
    // 4 set aside + the 1 listed invoice, as before the field existed
    expect(await screen.findByTestId("cc-count-agent")).toHaveTextContent(/^5$/);
  });

  it("selecting it renders the view", async () => {
    api.getSetAsideLabel.mockResolvedValue("AGENT");
    renderInbox();
    fireEvent.click(await screen.findByTestId("cc-tab-agent"));
    expect(await screen.findByTestId("cc-agent")).toBeInTheDocument();
    expect(screen.getByTestId("cc-tab-agent")).toHaveAttribute("aria-selected", "true");
    expect(await screen.findByTestId("agent-invoice-1")).toBeInTheDocument();
  });

  it.each(["done", "agent"])("returns from %s to the same open transfer", async (tab) => {
    api.getSetAsideLabel.mockResolvedValue("AGENT");
    api.getReconciliationInbox.mockResolvedValue([
      inboxItem({ txn_id: 7 }), inboxItem({ txn_id: 8 }),
    ]);
    renderInbox();
    fireEvent.click(await screen.findByTestId("inbox-row-8"));
    fireEvent.click(await screen.findByTestId(`cc-tab-${tab}`));
    expect(await screen.findByTestId(`cc-${tab}`)).toBeVisible();
    expect(screen.queryByTestId("cc-todo-summary")).toBeNull();
    fireEvent.click(screen.getByTestId("cc-tab-todo"));
    expect(screen.getByTestId("inbox-row-8")).toHaveAttribute("aria-current", "true");
    expect(screen.getByTestId("cc-todo-summary")).toHaveTextContent(/^Pick the invoice \(2\)$/);
  });

  it("keeps the transfer that opened by itself when an undo in Done today brings back an earlier row", async () => {
    const waiting = inboxItem({ txn_id: 7 });
    const back = inboxItem({ txn_id: 5, light: "green" });
    api.getReconciliationInbox.mockResolvedValueOnce([waiting]).mockResolvedValue([back, waiting]);
    api.getDoneToday.mockResolvedValue({
      ...done,
      counts: { confirmed: 1, linked: 0, ignored: 0, total: 1 },
      items: [
        {
          txn_id: 5,
          action: "confirmed",
          done_at: "2026-12-02T10:00:00+08:00",
          txn_date: "2026-12-02",
          amount_idr: 1000,
          description: "TRF CONTOH",
          invoice_number: "INV-000000-00001",
          client_name: "CLIENT A",
        },
      ],
    } as never);
    api.undoConfirmation.mockResolvedValue({} as never);
    renderInbox();
    expect(await screen.findByTestId("inbox-row-7")).toHaveAttribute("aria-current", "true");
    fireEvent.click(screen.getByTestId("cc-tab-done"));
    fireEvent.click(await screen.findByTestId("done-today-undo-5"));
    fireEvent.click(screen.getByTestId("done-today-undo-confirm-5"));
    await waitFor(() => expect(api.undoConfirmation).toHaveBeenCalledWith(5));
    await waitFor(() => expect(screen.getByTestId("cc-count-todo")).toHaveTextContent(/^2$/));
    fireEvent.click(screen.getByTestId("cc-tab-todo"));
    expect(screen.getByTestId("inbox-row-5")).toBeInTheDocument();
    expect(screen.getByTestId("inbox-row-7")).toHaveAttribute("aria-current", "true");
  });

  it("keeps the transfer that opened by itself across the agent's tab when a reload brings an earlier row", async () => {
    api.getSetAsideLabel.mockResolvedValue("AGENT");
    const waiting = inboxItem({ txn_id: 7 });
    const earlier = inboxItem({ txn_id: 5, light: "green" });
    api.getReconciliationInbox.mockImplementation(async (_, period) =>
      period === OCTOBER_PERIOD ? [earlier, waiting] : [waiting],
    );
    const { again } = renderInbox(SINCE_NOVEMBER);
    expect(await screen.findByTestId("inbox-row-7")).toHaveAttribute("aria-current", "true");
    fireEvent.click(await screen.findByTestId("cc-tab-agent"));
    expect(await screen.findByTestId("cc-agent")).toBeVisible();
    again(OCTOBER_PERIOD);
    await waitFor(() => expect(screen.getByTestId("cc-count-todo")).toHaveTextContent(/^2$/));
    fireEvent.click(screen.getByTestId("cc-tab-todo"));
    expect(screen.getByTestId("inbox-row-5")).toBeInTheDocument();
    expect(screen.getByTestId("inbox-row-7")).toHaveAttribute("aria-current", "true");
  });

  it("reads the candidates again when a reload changes the open transfer's light, and drops the earlier pick", async () => {
    const suggested = candidate({
      invoice_id: 11,
      invoice_number: "INV-000000-00011",
      invoice_amount_idr: 500000,
    });
    const green = inboxItem({ txn_id: 1, amount_idr: 500000, light: "green", open_candidates: 1, suggestion: suggested });
    const yellow = inboxItem({ txn_id: 1, amount_idr: 500000, light: "yellow", open_candidates: 2 });
    api.getReconciliationInbox.mockImplementation(async (_, period) =>
      period === OCTOBER_PERIOD ? [yellow] : [green],
    );
    api.getMatchCandidates.mockImplementation(async (txn_id) => ({
      txn_id, transfer_amount_idr: 500000, candidates: [suggested], recorded_candidates: [],
    }));
    const { again } = renderInbox(SINCE_NOVEMBER);
    await waitFor(() => expect(screen.getByRole("button", { name: /^Confirm payment/ })).toBeEnabled());
    expect(screen.getByTestId("cc-opened")).toHaveClass("cc-s-confirm");
    expect(api.getMatchCandidates).toHaveBeenCalledTimes(1);
    again(OCTOBER_PERIOD);
    await waitFor(() => expect(screen.getByTestId("cc-opened")).toHaveClass("cc-s-choose"));
    await waitFor(() => expect(api.getMatchCandidates).toHaveBeenCalledTimes(2));
    await waitFor(() => {
      const radios = screen.getAllByRole("radio");
      for (const radio of radios) expect(radio).not.toBeChecked();
      expect(screen.getByRole("button", { name: /^Confirm payment/ })).toBeDisabled();
    });
  });

  it("follows the suggestion when a reload gives the open transfer another one", async () => {
    const before = candidate({ invoice_id: 11, invoice_number: "INV-000000-00011", invoice_amount_idr: 500000 });
    const after = candidate({ invoice_id: 12, invoice_number: "INV-000000-00012", invoice_amount_idr: 500000 });
    const row = (suggestion: typeof before) =>
      inboxItem({ txn_id: 1, amount_idr: 500000, light: "green", open_candidates: 1, suggestion });
    api.getReconciliationInbox.mockImplementation(async (_, period) =>
      period === OCTOBER_PERIOD ? [row(after)] : [row(before)],
    );
    api.getMatchCandidates.mockImplementation(async (txn_id) => ({
      txn_id, transfer_amount_idr: 500000, candidates: [before, after], recorded_candidates: [],
    }));
    const { again } = renderInbox(SINCE_NOVEMBER);
    const panel = await screen.findByTestId("cc-opened");
    await waitFor(() => expect(panel).toHaveTextContent("INV-000000-00011"));
    expect(panel).not.toHaveTextContent("INV-000000-00012");
    again(OCTOBER_PERIOD);
    await waitFor(() => expect(api.getMatchCandidates).toHaveBeenCalledTimes(2));
    await waitFor(() => {
      const fresh = screen.getByTestId("cc-opened");
      expect(fresh).toHaveTextContent("INV-000000-00012");
      expect(fresh).not.toHaveTextContent("INV-000000-00011");
    });
    expect(screen.getByRole("button", { name: /^Confirm payment/ })).toBeEnabled();
  });

  it("turns a suggested payment into a link when a reload finds its invoice already marked paid", async () => {
    const invoice = candidate({ invoice_id: 11, invoice_number: "INV-000000-00011", invoice_amount_idr: 500000 });
    const row = (light: "green" | "recorded") =>
      inboxItem({
        txn_id: 1,
        amount_idr: 500000,
        light,
        open_candidates: light === "green" ? 1 : 0,
        recorded_candidates: light === "recorded" ? 1 : 0,
        suggestion: invoice,
      });
    api.getReconciliationInbox.mockImplementation(async (_, period) =>
      period === OCTOBER_PERIOD ? [row("recorded")] : [row("green")],
    );
    api.getMatchCandidates
      .mockResolvedValueOnce({ txn_id: 1, transfer_amount_idr: 500000, candidates: [invoice], recorded_candidates: [] } as never)
      .mockResolvedValue({ txn_id: 1, transfer_amount_idr: 500000, candidates: [], recorded_candidates: [invoice] } as never);
    const { again } = renderInbox(SINCE_NOVEMBER);
    await waitFor(() => expect(screen.getByRole("button", { name: /^Confirm payment/ })).toBeEnabled());
    again(OCTOBER_PERIOD);
    await waitFor(() => expect(api.getMatchCandidates).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.getByRole("button", { name: "Link payment" })).toBeEnabled());
    expect(screen.queryByRole("button", { name: /^Confirm payment/ })).toBeNull();
    expect(screen.getByTestId("cc-opened")).toHaveClass("cc-s-link");
  });

  it("starts the panel again when a reload makes a searched transfer a ready one", async () => {
    const invoice = candidate({ invoice_id: 11, invoice_number: "INV-000000-00011", invoice_amount_idr: 500000 });
    api.getReconciliationInbox.mockImplementation(async (_, period) =>
      period === OCTOBER_PERIOD
        ? [inboxItem({ txn_id: 1, amount_idr: 500000, light: "green", open_candidates: 1, suggestion: invoice })]
        : [inboxItem({ txn_id: 1, amount_idr: 500000, light: "yellow", open_candidates: 2 })],
    );
    api.getMatchCandidates.mockImplementation(async (txn_id) => ({
      txn_id, transfer_amount_idr: 500000, candidates: [invoice], recorded_candidates: [],
    }));
    api.searchInvoices.mockResolvedValue({ results: [], more: 0 } as never);
    const { again } = renderInbox(SINCE_NOVEMBER);
    fireEvent.change(await screen.findByPlaceholderText(/^Search a client/), { target: { value: "zz" } });
    expect(await screen.findByText(/^No open invoice matches\./)).toBeVisible();
    again(OCTOBER_PERIOD);
    await waitFor(() => expect(screen.getByRole("button", { name: /^Confirm payment/ })).toBeEnabled());
    expect(screen.queryByText(/^No open invoice matches\./)).toBeNull();
    expect(screen.queryByPlaceholderText(/^Search a client/)).toBeNull();
    expect(screen.getByTestId("cc-opened")).toHaveTextContent("INV-000000-00011");
    expect(screen.getByRole("button", { name: "Choose a different invoice" })).toBeVisible();
  });

  it("closes a half-filled classification when a reload changes the transfer's state", async () => {
    const invoice = candidate({ invoice_id: 11, invoice_number: "INV-000000-00011", invoice_amount_idr: 500000 });
    api.getReconciliationInbox.mockImplementation(async (_, period) =>
      period === OCTOBER_PERIOD
        ? [inboxItem({ txn_id: 1, amount_idr: 500000, light: "yellow", open_candidates: 1, applied_idr: 100000 })]
        : [inboxItem({ txn_id: 1, amount_idr: 500000, light: "yellow", open_candidates: 1 })],
    );
    api.getMatchCandidates.mockImplementation(async (txn_id) => ({
      txn_id, transfer_amount_idr: 500000, candidates: [invoice], recorded_candidates: [],
    }));
    const { again } = renderInbox(SINCE_NOVEMBER);
    fireEvent.click(await classifyButton());
    fireEvent.click(await screen.findByRole("radio", { name: "Bank interest or other" }));
    expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
    again(OCTOBER_PERIOD);
    await waitFor(() => expect(api.getMatchCandidates).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.getByRole("button", { name: /^Confirm payment/ })).toBeDisabled());
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    expect(screen.queryByRole("radio", { name: "Bank interest or other" })).toBeNull();
    expect(screen.getAllByRole("radio").length).toBeGreaterThan(0);
  });

  it("opens the first row when the only transfer was answered and comes back behind another", async () => {
    api.getSetAsideLabel.mockResolvedValue("AGENT");
    const only = inboxItem({ txn_id: 7, light: "red" });
    const first = inboxItem({ txn_id: 5, light: "red" });
    api.getReconciliationInbox.mockResolvedValueOnce([only]).mockResolvedValue([first, only]);
    api.getMatchCandidates.mockImplementation(async (txn_id) => ({
      txn_id, transfer_amount_idr: 500000, candidates: [], recorded_candidates: [],
    }));
    api.setAsideTransaction.mockResolvedValue({} as never);
    renderInbox();
    fireEvent.click(await screen.findByRole("radio", { name: "Money of AGENT's clients" }));
    fireEvent.click(screen.getByRole("button", { name: "Set aside for AGENT" }));
    await waitFor(() => expect(api.setAsideTransaction).toHaveBeenCalledWith(7, "Client of AGENT"));
    expect(await screen.findByTestId("inbox-row-5")).toHaveAttribute("aria-current", "true");
    expect(screen.getByTestId("inbox-row-7")).not.toHaveAttribute("aria-current", "true");
  });

  it("opens the row that follows in the list as it stands when the write ends", async () => {
    api.getSetAsideLabel.mockResolvedValue("AGENT");
    const red = (txn_id: number) => inboxItem({ txn_id, light: "red" });
    let landReload!: (rows: ReturnType<typeof inboxItem>[]) => void;
    const heldReload = new Promise<ReturnType<typeof inboxItem>[]>((resolve) => {
      landReload = resolve;
    });
    let endWrite!: () => void;
    const heldWrite = new Promise<never>((resolve) => {
      endWrite = () => resolve({} as never);
    });
    api.getReconciliationInbox
      .mockResolvedValueOnce([red(6), red(7), red(8)])
      .mockReturnValueOnce(heldReload)
      .mockResolvedValue([red(9), red(8)]);
    api.getMatchCandidates.mockImplementation(async (txn_id) => ({
      txn_id, transfer_amount_idr: 500000, candidates: [], recorded_candidates: [],
    }));
    api.setAsideTransaction.mockResolvedValueOnce({} as never).mockReturnValueOnce(heldWrite);
    renderInbox();
    fireEvent.click(await screen.findByRole("radio", { name: "Money of AGENT's clients" }));
    fireEvent.click(screen.getByRole("button", { name: "Set aside for AGENT" }));
    await waitFor(() => expect(screen.getByTestId("inbox-row-7")).toHaveAttribute("aria-current", "true"));
    fireEvent.click(await screen.findByRole("radio", { name: "Money of AGENT's clients" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Set aside for AGENT" })).toBeEnabled(), {
      timeout: 3000,
    });
    fireEvent.click(screen.getByRole("button", { name: "Set aside for AGENT" }));
    await waitFor(() => expect(api.setAsideTransaction).toHaveBeenCalledTimes(2));
    await act(async () => landReload([red(7), red(9), red(8)]));
    expect(screen.getByTestId("inbox-row-9")).toBeInTheDocument();
    await act(async () => endWrite());
    await waitFor(() => expect(screen.queryByTestId("inbox-row-7")).toBeNull());
    expect(screen.getByTestId("inbox-row-9")).toHaveAttribute("aria-current", "true");
  });

  it("opens the following transfer after setting aside a middle row", async () => {
    api.getSetAsideLabel.mockResolvedValue("AGENT");
    const rows = [6, 7, 8].map((txn_id) => inboxItem({ txn_id, light: "red" }));
    api.getReconciliationInbox.mockResolvedValueOnce(rows).mockResolvedValue([rows[0], rows[2]]);
    api.getMatchCandidates.mockImplementation(async (txn_id) => ({
      txn_id, transfer_amount_idr: 500000, candidates: [], recorded_candidates: [],
    }));
    api.setAsideTransaction.mockResolvedValue({} as never);
    renderInbox();
    fireEvent.click(await screen.findByTestId("inbox-row-7"));
    fireEvent.click(await screen.findByRole("radio", { name: "Money of AGENT's clients" }));
    fireEvent.click(screen.getByRole("button", { name: "Set aside for AGENT" }));
    await waitFor(() => expect(screen.queryByTestId("inbox-row-7")).toBeNull());
    expect(api.setAsideTransaction).toHaveBeenCalledWith(7, "Client of AGENT");
    expect(screen.getByTestId("inbox-row-8")).toHaveAttribute("aria-current", "true");
  });

  it("counts only the open transfers returned for the selected period", async () => {
    const green = inboxItem({ txn_id: 1, light: "green" });
    const red = inboxItem({ txn_id: 2, light: "red" });
    api.getReconciliationInbox.mockImplementation(async (_, period) =>
      period === OCTOBER_PERIOD ? [red] : [green, red],
    );
    const { again } = renderInbox(SINCE_NOVEMBER);
    expect(await screen.findByTestId("cc-todo-summary")).toHaveTextContent(/^Ready \(1\) · Look for the invoice \(1\)$/);
    again(OCTOBER_PERIOD);
    await waitFor(() => expect(screen.queryByTestId("inbox-row-1")).toBeNull());
    expect(screen.getByTestId("cc-count-todo")).toHaveTextContent(/^1$/);
    expect(screen.getByTestId("cc-todo-summary")).toHaveTextContent(/^Look for the invoice \(1\)$/);
  });

  it("a period change refetches the channel and the list with the period", async () => {
    api.getSetAsideLabel.mockResolvedValue("AGENT");
    const { again } = renderInbox(SINCE_NOVEMBER);
    await waitFor(() => expect(api.getAgentChannel).toHaveBeenCalledWith(SINCE_NOVEMBER));
    fireEvent.click(await screen.findByTestId("cc-tab-agent"));
    await waitFor(() =>
      expect(api.getBankTransactions).toHaveBeenCalledWith({ reconciledStatus: "set_aside", period: SINCE_NOVEMBER, limit: 1000 }),
    );
    again(OCTOBER_PERIOD);
    await waitFor(() => expect(api.getAgentChannel).toHaveBeenCalledWith(OCTOBER_PERIOD));
    await waitFor(() =>
      expect(api.getBankTransactions).toHaveBeenCalledWith({ reconciledStatus: "set_aside", period: OCTOBER_PERIOD, limit: 1000 }),
    );
    again(undefined);
    await waitFor(() => expect(api.getAgentChannel).toHaveBeenLastCalledWith(undefined));
  });

  it("Put back in the tab refreshes the channel", async () => {
    api.getSetAsideLabel.mockResolvedValue("AGENT");
    api.getBankTransactions.mockResolvedValue([
      {
        id: 7,
        description: "ROW ASIDE",
        txn_date: "2026-12-02",
        amount_idr: 1,
        reconciled_status: "set_aside",
        ignore_note: "Client of AGENT",
        direction: "credit",
      } as never,
    ]);
    api.reopenTransaction.mockResolvedValue({} as never);
    renderInbox();
    fireEvent.click(await screen.findByTestId("cc-tab-agent"));
    await screen.findByText("ROW ASIDE");
    const before = api.getAgentChannel.mock.calls.length;
    api.getBankTransactions.mockResolvedValue([]);
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(api.reopenTransaction).toHaveBeenCalledWith(7));
    await waitFor(() => expect(api.getAgentChannel.mock.calls.length).toBeGreaterThan(before));
    await waitFor(() => expect(screen.queryByText("ROW ASIDE")).toBeNull());
  });

  it("Undo confirmation in Done today refetches the agent channel", async () => {
    api.getSetAsideLabel.mockResolvedValue("AGENT");
    api.getDoneToday.mockResolvedValue({
      ...done,
      counts: { confirmed: 1, linked: 0, ignored: 0, total: 1 },
      items: [
        {
          txn_id: 5,
          action: "confirmed",
          done_at: "2026-12-02T10:00:00+08:00",
          txn_date: "2026-12-02",
          amount_idr: 1000,
          description: "TRF CONTOH",
          invoice_number: "INV-000000-00001",
          client_name: "CLIENT A",
        },
      ],
    } as never);
    api.undoConfirmation.mockResolvedValue({} as never);
    renderInbox();
    await screen.findByTestId("cc-count-agent");
    fireEvent.click(screen.getByTestId("cc-tab-done"));
    fireEvent.click(await screen.findByTestId("done-today-undo-5"));
    const before = api.getAgentChannel.mock.calls.length;
    fireEvent.click(screen.getByTestId("done-today-undo-confirm-5"));
    await waitFor(() => expect(api.undoConfirmation).toHaveBeenCalledWith(5));
    await waitFor(() => expect(api.getAgentChannel.mock.calls.length).toBeGreaterThan(before));
  });

  it("Reopen from Linked and ignored refetches the agent channel", async () => {
    api.getSetAsideLabel.mockResolvedValue("AGENT");
    api.getBankTransactions.mockImplementation(async (o) =>
      (o?.reconciledStatus === "manual"
        ? [
            {
              id: 8,
              description: "ROW LINKED",
              txn_date: "2026-12-02",
              amount_idr: 1,
              reconciled_status: "manual",
              direction: "credit",
            },
          ]
        : []) as never,
    );
    api.reopenTransaction.mockResolvedValue({} as never);
    renderInbox();
    await screen.findByTestId("cc-count-agent");
    fireEvent.click(screen.getByTestId("cc-tab-done"));
    fireEvent.click(await screen.findByRole("button", { name: "Linked and ignored" }));
    await screen.findByText("ROW LINKED");
    const before = api.getAgentChannel.mock.calls.length;
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(api.reopenTransaction).toHaveBeenCalledWith(8));
    await waitFor(() => expect(api.getAgentChannel.mock.calls.length).toBeGreaterThan(before));
  });

  it("Set aside from the classification panel, open the agent tab, Undo from the toast: the transfer leaves the tab's list", async () => {
    api.getSetAsideLabel.mockResolvedValue("AGENT");
    api.setAsideTransaction.mockResolvedValue({} as never);
    api.reopenTransaction.mockResolvedValue({} as never);
    const aside = {
      id: 1,
      description: "ROW ASIDE",
      txn_date: "2026-12-02",
      amount_idr: 1,
      reconciled_status: "set_aside",
      ignore_note: "Client of AGENT",
      direction: "credit",
    } as never;
    let asideRows: unknown[] = [];
    api.getBankTransactions.mockImplementation(async (o) =>
      (o?.reconciledStatus === "set_aside" ? asideRows : []) as never,
    );
    renderInbox();
    await screen.findAllByText("ROW RED");
    fireEvent.click(await screen.findByRole("radio", { name: "Money of AGENT's clients" }));
    fireEvent.click(screen.getByRole("button", { name: "Set aside for AGENT" }));
    await waitFor(() => expect(api.setAsideTransaction).toHaveBeenCalledWith(1, "Client of AGENT"));
    asideRows = [aside];
    fireEvent.click(await screen.findByTestId("cc-tab-agent"));
    await screen.findByText("ROW ASIDE");
    const slip = toast.toast.mock.calls[toast.toast.mock.calls.length - 1][0] as {
      action: { onClick: () => void };
    };
    asideRows = [];
    await act(async () => slip.action.onClick());
    await waitFor(() => expect(api.reopenTransaction).toHaveBeenCalledWith(1));
    await waitFor(() => expect(screen.queryByText("ROW ASIDE")).toBeNull());
  });

  it("dayone with a label shows the agent tab and opening it shows the view", async () => {
    api.getSetAsideLabel.mockResolvedValue("AGENT");
    api.getReconciliationInbox.mockResolvedValue([]);
    renderInbox();
    const tab = await screen.findByTestId("cc-tab-agent");
    expect(screen.getByTestId("cc-dayone")).toBeInTheDocument();
    fireEvent.click(tab);
    expect(await screen.findByTestId("cc-agent")).toBeInTheDocument();
    expect(screen.queryByTestId("cc-dayone")).toBeNull();
  });

  it("dayone without a label has no tab bar, as on main", async () => {
    api.getReconciliationInbox.mockResolvedValue([]);
    renderInbox();
    await screen.findByTestId("cc-dayone");
    expect(screen.queryByRole("tablist")).toBeNull();
  });
});
