import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  accountingApi,
  type AgentChannelResponse,
} from "@/lib/api/workspace/accounting.api";
import { AgentChannelView } from "../_components/AgentChannelView";
import {
  AccountingPeriodContext,
  OCTOBER_PERIOD,
  SINCE_NOVEMBER,
} from "../_components/accountingPeriod";
import type { AccountingPeriod } from "@/lib/api/workspace/accounting.api";

const toast = vi.hoisted(() => ({ error: vi.fn(), success: vi.fn(), toast: vi.fn(), dismiss: vi.fn(), warning: vi.fn() }));
vi.mock("@/components/ui/toast", () => ({ useToast: () => toast }));
vi.mock("@/lib/logger");
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: {
    getBankTransactions: vi.fn(),
    countBankTransactions: vi.fn(),
    reopenTransaction: vi.fn(),
  },
}));

const api = vi.mocked(accountingApi);

const channel = (over: Partial<AgentChannelResponse> = {}): AgentChannelResponse => ({
  label: "AGENT",
  configured: true,
  clients_count: 2,
  invoices: [
    {
      invoice_id: 1,
      invoice_number: "INV-000000-00001",
      practice_id: 10,
      client_id: 5,
      client_name: "CLIENT A",
      issued_on: "2026-12-02",
      amount_idr: 35000000,
      paid_amount_idr: 35000000,
      paid_date: "2026-12-03",
      status: "paid",
    },
    {
      invoice_id: 2,
      invoice_number: "INV-000000-00002",
      practice_id: 11,
      client_id: 6,
      client_name: "CLIENT B",
      issued_on: "2026-12-01",
      amount_idr: 10000000,
      paid_amount_idr: 4000000,
      paid_date: "2026-12-02",
      status: "partial",
    },
    {
      invoice_id: 3,
      invoice_number: "INV-000000-00003",
      practice_id: 12,
      client_id: 7,
      client_name: "CLIENT C",
      issued_on: "2026-11-30",
      amount_idr: 2000000,
      paid_amount_idr: 0,
      paid_date: null,
      status: "unpaid",
    },
  ],
  totals: {
    invoiced_idr: 47000000,
    paid_idr: 39000000,
    set_aside_count: 2,
    set_aside_idr: 123000000,
  },
  ...over,
});

const aside = (id: number, description: string) =>
  ({
    id,
    description,
    txn_date: "2026-12-02",
    amount_idr: 1000,
    reconciled_status: "set_aside",
    ignore_note: "Client of AGENT",
    direction: "credit",
  }) as never;

const runWrite = async (fn: () => Promise<unknown>) => {
  await fn();
  return true;
};

const show = (over: Partial<Parameters<typeof AgentChannelView>[0]> = {}) => {
  const props = {
    label: "AGENT",
    data: channel(),
    status: "ok" as const,
    onRetry: vi.fn(),
    locked: false,
    exclusive: runWrite,
    onChanged: vi.fn(),
    version: 0,
    ...over,
  };
  render(<AgentChannelView {...props} />);
  return props;
};

beforeEach(() => {
  vi.resetAllMocks();
  api.getBankTransactions.mockResolvedValue([aside(7, "ROW ASIDE ONE"), aside(5, "ROW ASIDE TWO")]);
  api.reopenTransaction.mockResolvedValue({} as never);
});

describe("AgentChannelView", () => {
  it("the row's button is named Undo, never Put back", async () => {
    show();
    const row = (await screen.findByText("ROW ASIDE ONE")).closest("div.rounded-md") as HTMLElement;
    expect(within(row).getByRole("button", { name: "Undo" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Put back" })).toBeNull();
  });

  it("shows the heading, the sentence and the three figures", async () => {
    show();
    expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent("AGENT");
    expect(await screen.findByTestId("agent-figure-invoiced")).toHaveTextContent(/47\.000\.000/);
    expect(screen.getByTestId("agent-figure-paid")).toHaveTextContent(/39\.000\.000/);
    const aside = screen.getByTestId("agent-figure-set-aside");
    expect(aside).toHaveTextContent(/123\.000\.000/);
    expect(aside).toHaveTextContent("2 transfers");
    expect(screen.getByTestId("cc-agent")).toHaveTextContent(
      "Clients of AGENT's team and the transfers set aside for AGENT. Nothing here is in your daily work.",
    );
  });

  it("lists the invoices with a link and a chip per status", async () => {
    show();
    const one = await screen.findByTestId("agent-invoice-1");
    expect(within(one).getByRole("link")).toHaveAttribute("href", "/process/10");
    expect(one).toHaveTextContent("INV-000000-00001");
    expect(one).toHaveTextContent("CLIENT A");
    expect(screen.getByTestId("agent-invoice-status-1")).toHaveTextContent("Paid");
    expect(screen.getByTestId("agent-invoice-status-2")).toHaveTextContent("Partly paid");
    expect(screen.getByTestId("agent-invoice-status-3")).toHaveTextContent("Unpaid");
    expect(within(screen.getByTestId("agent-invoice-3")).getByRole("link")).toHaveAttribute("href", "/process/12");
  });

  it("says so when there is no invoice in the period", async () => {
    show({ data: channel({ invoices: [] }) });
    expect(await screen.findByText("No invoice in this period.")).toBeInTheDocument();
  });

  it("without a team set it keeps the set-aside part and replaces the invoices by one line", async () => {
    show({
      data: channel({
        configured: false,
        clients_count: 0,
        invoices: [],
        totals: { invoiced_idr: 0, paid_idr: 0, set_aside_count: 2, set_aside_idr: 123000000 },
      }),
    });
    expect(await screen.findByTestId("agent-not-configured")).toHaveTextContent(
      "The team of AGENT is not set yet, so their clients' invoices cannot be shown.",
    );
    expect(screen.queryByText("No invoice in this period.")).toBeNull();
    expect(await screen.findByText("ROW ASIDE ONE")).toBeInTheDocument();
  });

  it("lists the set-aside transfers of the period with their reason and asks for set_aside rows with the period", async () => {
    show();
    expect(await screen.findByText("ROW ASIDE ONE")).toBeInTheDocument();
    expect(screen.getAllByTestId("set-aside-reason")[0]).toHaveTextContent("Reason: Client of AGENT");
    expect(api.getBankTransactions).toHaveBeenCalledWith({ reconciledStatus: "set_aside", period: undefined, limit: 1000 });
  });

  it("Put back reopens the transfer, the row leaves and the page refreshes the figures", async () => {
    const props = show();
    const row = (await screen.findByText("ROW ASIDE ONE")).closest("div.rounded-md") as HTMLElement;
    api.getBankTransactions.mockResolvedValue([aside(5, "ROW ASIDE TWO")]);
    fireEvent.click(within(row).getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(api.reopenTransaction).toHaveBeenCalledWith(7));
    await waitFor(() => expect(screen.queryByText("ROW ASIDE ONE")).toBeNull());
    expect(screen.getByText("ROW ASIDE TWO")).toBeInTheDocument();
    expect(props.onChanged).toHaveBeenCalledTimes(1);
    expect(toast.success).toHaveBeenCalledWith("Transfer reopened");
  });

  it("a refused Put back keeps the row and says why under it", async () => {
    const props = show();
    api.reopenTransaction.mockRejectedValue(new Error("nope"));
    const row = (await screen.findByText("ROW ASIDE ONE")).closest("div.rounded-md") as HTMLElement;
    fireEvent.click(within(row).getByRole("button", { name: "Undo" }));
    const reason = (await within(row).findByRole("alert")).textContent;
    expect(reason).toBeTruthy();
    expect(toast.error).toHaveBeenCalledWith("Undo failed", reason);
    expect(screen.getByText("ROW ASIDE ONE")).toBeInTheDocument();
    expect(props.onChanged).not.toHaveBeenCalled();
  });

  it("a failed load shows the error line and Try again reloads both parts", async () => {
    const props = show({ data: null, status: "failed" });
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load AGENT's tab. Try again.");
    api.getBankTransactions.mockClear();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(props.onRetry).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(api.getBankTransactions).toHaveBeenCalledTimes(1));
  });

  it("shows the loading line while the channel loads", () => {
    show({ data: null, status: "loading" });
    expect(screen.getByText("Loading…")).toBeInTheDocument();
  });

  it("a failed refresh of the figures shows the error line even with the old figures kept", async () => {
    const props = {
      label: "AGENT",
      onRetry: vi.fn(),
      locked: false,
      exclusive: runWrite,
      onChanged: vi.fn(),
      version: 0,
    };
    const { rerender } = render(<AgentChannelView {...props} data={channel()} status="ok" />);
    await screen.findByText("ROW ASIDE ONE");
    expect(screen.queryByRole("alert")).toBeNull();
    rerender(<AgentChannelView {...props} data={channel()} status="failed" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load AGENT's tab. Try again.");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(props.onRetry).toHaveBeenCalledTimes(1);
  });

  it("a failed refresh of the list after a version bump shows the error line while a row remains", async () => {
    const props = {
      label: "AGENT",
      onRetry: vi.fn(),
      locked: false,
      exclusive: runWrite,
      onChanged: vi.fn(),
      data: channel(),
      status: "ok" as const,
    };
    const { rerender } = render(<AgentChannelView {...props} version={0} />);
    await screen.findByText("ROW ASIDE ONE");
    api.getBankTransactions.mockRejectedValue(new Error("down"));
    rerender(<AgentChannelView {...props} version={1} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load AGENT's tab. Try again.");
  });

  it("Try again after a failed first list load shows the loading line, never the empty sentence", async () => {
    api.getBankTransactions.mockRejectedValueOnce(new Error("down"));
    show();
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    api.getBankTransactions.mockImplementation(() => new Promise(() => {}));
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Loading…")).toBeInTheDocument();
    expect(screen.queryByText("No transfer set aside in this period.")).toBeNull();
  });

  it("renders an invoice without an issue date", async () => {
    const base = channel();
    show({
      data: channel({
        invoices: [{ ...base.invoices[0], invoice_id: 9, invoice_number: "INV-DRAFT", issued_on: null }, ...base.invoices],
      }),
    });
    const draft = await screen.findByTestId("agent-invoice-9");
    expect(draft).toHaveTextContent("INV-DRAFT");
    expect(draft).toHaveTextContent("CLIENT A");
    expect(draft.textContent).not.toMatch(/·\s*$/);
    expect(screen.getByTestId("agent-invoice-1")).toHaveTextContent("2 Dec");
  });

  it("wraps long labels and client names", async () => {
    show({ label: "A".repeat(80) });
    const one = await screen.findByTestId("agent-invoice-1");
    expect(one.innerHTML).toContain("[overflow-wrap:anywhere]");
    expect(screen.getByRole("heading", { level: 2 }).className).toContain("[overflow-wrap:anywhere]");
  });

  it("reloads the set-aside list exactly once per version bump", async () => {
    const props = {
      label: "AGENT",
      onRetry: vi.fn(),
      locked: false,
      exclusive: runWrite,
      onChanged: vi.fn(),
      data: channel(),
      status: "ok" as const,
    };
    const { rerender } = render(<AgentChannelView {...props} version={0} />);
    await screen.findByText("ROW ASIDE ONE");
    expect(api.getBankTransactions).toHaveBeenCalledTimes(1);
    api.getBankTransactions.mockResolvedValue([aside(5, "ROW ASIDE TWO")]);
    rerender(<AgentChannelView {...props} version={1} />);
    await waitFor(() => expect(screen.queryByText("ROW ASIDE ONE")).toBeNull());
    expect(api.getBankTransactions).toHaveBeenCalledTimes(2);
    rerender(<AgentChannelView {...props} version={1} data={channel()} />);
    await new Promise((r) => setTimeout(r, 20));
    expect(api.getBankTransactions).toHaveBeenCalledTimes(2);
  });

  it("Put back asks the page once and reloads the list once, through the version", async () => {
    const props = {
      label: "AGENT",
      onRetry: vi.fn(),
      locked: false,
      exclusive: runWrite,
      data: channel(),
      status: "ok" as const,
    };
    let version = 0;
    const onChanged = vi.fn(() => {
      version += 1;
      rerender(<AgentChannelView {...props} onChanged={onChanged} version={version} />);
    });
    const { rerender } = render(<AgentChannelView {...props} onChanged={onChanged} version={0} />);
    const row = (await screen.findByText("ROW ASIDE ONE")).closest("div.rounded-md") as HTMLElement;
    api.getBankTransactions.mockResolvedValue([aside(5, "ROW ASIDE TWO")]);
    fireEvent.click(within(row).getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(api.getBankTransactions).toHaveBeenCalledTimes(2));
    await new Promise((r) => setTimeout(r, 20));
    expect(api.getBankTransactions).toHaveBeenCalledTimes(2);
  });

  it("a stale list answer after a quick period change is discarded", async () => {
    const calls: Array<(v: unknown[]) => void> = [];
    api.getBankTransactions.mockImplementation(
      () => new Promise((res) => calls.push(res as (v: unknown[]) => void)) as never,
    );
    const props = {
      label: "AGENT",
      onRetry: vi.fn(),
      locked: false,
      exclusive: runWrite,
      onChanged: vi.fn(),
      data: channel(),
      status: "ok" as const,
      version: 0,
    };
    const tree = (p: AccountingPeriod) => (
      <AccountingPeriodContext.Provider value={p}>
        <AgentChannelView {...props} />
      </AccountingPeriodContext.Provider>
    );
    const { rerender } = render(tree(SINCE_NOVEMBER));
    await waitFor(() => expect(calls.length).toBe(1));
    rerender(tree(OCTOBER_PERIOD));
    await waitFor(() => expect(calls.length).toBe(2));
    calls[1]([aside(2, "ROW OCTOBER")]);
    await screen.findByText("ROW OCTOBER");
    calls[0]([aside(1, "ROW SINCE")]);
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByText("ROW SINCE")).toBeNull();
    expect(screen.getByText("ROW OCTOBER")).toBeInTheDocument();
  });
});

describe("AgentChannelView, an invoice list cut at the server cap", () => {
  it("a truncated list says the newest N of M and that the figures cover all of them", async () => {
    show({ data: channel({ truncated: true, invoices_count: 1342 }) });
    expect(await screen.findByTestId("agent-invoices-cut")).toHaveTextContent(
      "Showing the newest 3 of 1342 invoices. The figures above cover all of them.",
    );
  });

  it("a list the server did not cut says nothing", async () => {
    show({ data: channel({ truncated: false, invoices_count: 3 }) });
    await screen.findByTestId("agent-invoice-1");
    expect(screen.queryByTestId("agent-invoices-cut")).toBeNull();
  });

  it("an older backend, which sends neither field, shows no notice", async () => {
    show(); // channel() carries neither truncated nor invoices_count
    await screen.findByTestId("agent-invoice-1");
    expect(screen.queryByTestId("agent-invoices-cut")).toBeNull();
  });

  it("a backend that says cut but sends no count gets no notice: its figures cover the list only", async () => {
    show({ data: channel({ truncated: true }) });
    await screen.findByTestId("agent-invoice-1");
    expect(screen.queryByTestId("agent-invoices-cut")).toBeNull();
  });
});

describe("AgentChannelView, a set-aside list cut at the server limit", () => {
  const many = (count: number) =>
    Array.from({ length: count }, (_, i) => aside(100 + i, `ROW ${i}`));

  it("a full answer says so under the list", async () => {
    api.getBankTransactions.mockResolvedValue(many(1000));
    show();
    expect(await screen.findByTestId("set-aside-cut")).toHaveTextContent(
      "Showing the newest 1000. Older transfers set aside may not be listed here.",
    );
  });

  it("an answer one row short of full says nothing", async () => {
    api.getBankTransactions.mockResolvedValue(many(999));
    show();
    await screen.findByTestId("linked-row-100");
    expect(screen.queryByTestId("set-aside-cut")).toBeNull();
  });
  it("a short answer after a full one clears the notice (the cut flag is set again on every load)", async () => {
    api.getBankTransactions.mockResolvedValue(many(1000));
    const props = {
      label: "AGENT",
      locked: false,
      exclusive: runWrite,
      onChanged: vi.fn(),
      data: channel(),
      status: "ok" as const,
      onRetry: vi.fn(),
    };
    const { rerender } = render(<AgentChannelView {...props} version={0} />);
    expect(await screen.findByTestId("set-aside-cut")).toBeInTheDocument();
    api.getBankTransactions.mockResolvedValue([aside(7, "ROW AFTER UNDO")]);
    rerender(<AgentChannelView {...props} version={1} />);
    await screen.findByText("ROW AFTER UNDO");
    expect(screen.queryByTestId("set-aside-cut")).toBeNull();
  });
});

describe("AgentChannelView, Load more past the server limit", () => {
  const rowsFrom = (from: number, count: number) =>
    Array.from({ length: count }, (_, i) => aside(from + i, `ROW ${from + i}`));
  const rowCount = () => screen.getAllByTestId(/^linked-row-/).length;

  it("fetches the next page by offset, appends it once and says N of TOTAL", async () => {
    api.countBankTransactions.mockResolvedValue(1100);
    api.getBankTransactions.mockImplementation(async (opts) =>
      (opts?.offset ? rowsFrom(1090, 110) : rowsFrom(100, 1000)) as never,
    );
    show();
    expect(await screen.findByTestId("set-aside-cut")).toHaveTextContent(
      "Showing 1000 of 1100 transfers set aside.",
    );
    expect(api.countBankTransactions).toHaveBeenCalledWith({
      reconciledStatus: "set_aside",
      period: undefined,
    });
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await screen.findByText("ROW 1199");
    expect(api.getBankTransactions).toHaveBeenLastCalledWith({
      reconciledStatus: "set_aside",
      period: undefined,
      limit: 1000,
      offset: 1000,
    });
    // ids 1090..1099 were already held: they are kept once
    expect(rowCount()).toBe(1100);
    expect(screen.queryByTestId("set-aside-cut")).toBeNull();
  });

  it("a full answer that is the whole list says nothing once the count is known", async () => {
    api.countBankTransactions.mockResolvedValue(1000);
    api.getBankTransactions.mockResolvedValue(rowsFrom(100, 1000) as never);
    show();
    await screen.findByTestId("linked-row-100");
    expect(screen.queryByTestId("set-aside-cut")).toBeNull();
    expect(screen.queryByRole("button", { name: "Load more" })).toBeNull();
  });

  it("keeps the old notice, and the button, when the count cannot be read", async () => {
    api.countBankTransactions.mockRejectedValue(new Error("down"));
    api.getBankTransactions.mockImplementation(async (opts) =>
      (opts?.offset ? rowsFrom(5000, 3) : rowsFrom(100, 1000)) as never,
    );
    show();
    expect(await screen.findByTestId("set-aside-cut")).toHaveTextContent(
      "Showing the newest 1000. Older transfers set aside may not be listed here.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await screen.findByText("ROW 5002");
    expect(screen.queryByTestId("set-aside-cut")).toBeNull();
  });

  it("a page that fails says so and can be tried again", async () => {
    api.countBankTransactions.mockResolvedValue(1003);
    api.getBankTransactions.mockResolvedValueOnce(rowsFrom(100, 1000) as never);
    show();
    await screen.findByTestId("set-aside-cut");
    api.getBankTransactions.mockRejectedValueOnce(new Error("down"));
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    expect(await screen.findByText("Could not load more. Try again.")).toBeInTheDocument();
    api.getBankTransactions.mockResolvedValueOnce(rowsFrom(5000, 3) as never);
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await screen.findByText("ROW 5002");
  });

  it("a page that answers after the list reloaded is dropped", async () => {
    api.countBankTransactions.mockResolvedValue(1003);
    api.getBankTransactions.mockResolvedValueOnce(rowsFrom(100, 1000) as never);
    const props = {
      label: "AGENT",
      locked: false,
      exclusive: runWrite,
      onChanged: vi.fn(),
      data: channel(),
      status: "ok" as const,
      onRetry: vi.fn(),
    };
    const { rerender } = render(<AgentChannelView {...props} version={0} />);
    await screen.findByTestId("set-aside-cut");
    let late!: (rows: never) => void;
    api.getBankTransactions.mockReturnValueOnce(
      new Promise((resolve) => {
        late = resolve as never;
      }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    api.getBankTransactions.mockResolvedValue([aside(7, "ROW AFTER RELOAD")]);
    api.countBankTransactions.mockResolvedValue(1);
    rerender(<AgentChannelView {...props} version={1} />);
    await screen.findByText("ROW AFTER RELOAD");
    late(rowsFrom(5000, 3) as never);
    // let the late answer land: a dropped page changes nothing, a kept one would show
    await act(async () => {
      await new Promise((r) => setTimeout(r, 50));
    });
    expect(screen.queryByText("ROW 5000")).toBeNull();
    expect(rowCount()).toBe(1);
  });

  it("Load more waits for a refresh: no click during it can lose a middle page", async () => {
    api.countBankTransactions.mockResolvedValue(3000);
    api.getBankTransactions.mockImplementation(async (opts) =>
      (opts?.offset === 1000 ? rowsFrom(2000, 1000) : rowsFrom(100, 1000)) as never,
    );
    const props = {
      label: "AGENT",
      locked: false,
      exclusive: runWrite,
      onChanged: vi.fn(),
      data: channel(),
      status: "ok" as const,
      onRetry: vi.fn(),
    };
    const { rerender } = render(<AgentChannelView {...props} version={0} />);
    await screen.findByTestId("set-aside-cut");
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await screen.findByText("ROW 2999");
    expect(rowCount()).toBe(2000);
    // a refresh starts and has not answered yet
    let refreshed!: (rows: never) => void;
    api.getBankTransactions.mockReturnValueOnce(
      new Promise((resolve) => {
        refreshed = resolve as never;
      }),
    );
    rerender(<AgentChannelView {...props} version={1} />);
    const button = screen.getByRole("button", { name: "Load more" });
    expect(button).toBeDisabled();
    fireEvent.click(button);
    await act(async () => {
      refreshed(rowsFrom(100, 1000) as never);
    });
    await waitFor(() => expect(rowCount()).toBe(1000));
    // the click was refused: no page was asked from the old offset
    expect(
      api.getBankTransactions.mock.calls.some((c) => c[0]?.offset === 2000),
    ).toBe(false);
    // and the list goes on from page two, not from a hole
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await screen.findByText("ROW 2999");
    expect(rowCount()).toBe(2000);
  });

  it("focus goes to the first row the last Load more brought, never to the body", async () => {
    api.countBankTransactions.mockResolvedValue(1100);
    api.getBankTransactions.mockImplementation(async (opts) =>
      (opts?.offset ? rowsFrom(1090, 110) : rowsFrom(100, 1000)) as never,
    );
    show();
    await screen.findByTestId("set-aside-cut");
    const button = screen.getByRole("button", { name: "Load more" });
    button.focus();
    fireEvent.click(button);
    await screen.findByText("ROW 1199");
    // the button is gone with the last page; the first new row (newest first) holds focus
    expect(screen.queryByRole("button", { name: "Load more" })).toBeNull();
    expect(document.activeElement).toBe(screen.getByTestId("linked-row-1199"));
  });

  it("a final page with no new row leaves focus on the list heading, not the body", async () => {
    api.countBankTransactions.mockResolvedValue(1001);
    api.getBankTransactions.mockImplementation(async (opts) =>
      (opts?.offset ? [] : rowsFrom(100, 1000)) as never,
    );
    show();
    await screen.findByTestId("set-aside-cut");
    const button = screen.getByRole("button", { name: "Load more" });
    button.focus();
    fireEvent.click(button);
    await waitFor(() => expect(screen.queryByRole("button", { name: /^(Load more|Loading…)$/ })).toBeNull());
    await vi.waitFor(() =>
      expect(document.activeElement).toBe(
        screen.getByRole("heading", { name: "Transfers set aside" }),
      ),
    );
  });

  it("a page of rows already held leaves focus on the Load more button", async () => {
    api.countBankTransactions.mockResolvedValue(1100);
    api.getBankTransactions.mockImplementation(async (opts) =>
      (opts?.offset ? rowsFrom(100, 5) : rowsFrom(100, 1000)) as never,
    );
    show();
    await screen.findByTestId("set-aside-cut");
    const button = screen.getByRole("button", { name: "Load more" });
    fireEvent.click(button);
    await vi.waitFor(() => expect(api.getBankTransactions.mock.calls.some((c) => c[0]?.offset === 1000)).toBe(true));
    await vi.waitFor(() => expect(screen.getByRole("button", { name: "Load more" })).toBeEnabled());
    await vi.waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("button", { name: "Load more" })),
    );
  });

  it("focus the person put elsewhere is not taken by the new rows", async () => {
    api.countBankTransactions.mockResolvedValue(1100);
    let release!: (v: never) => void;
    api.getBankTransactions.mockImplementation((opts) =>
      opts?.offset
        ? (new Promise((resolve) => {
            release = resolve as never;
          }) as never)
        : (Promise.resolve(rowsFrom(100, 1000)) as never),
    );
    show();
    await screen.findByTestId("set-aside-cut");
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    const elsewhere = screen.getAllByRole("button", { name: "Undo" })[0];
    elsewhere.focus();
    await act(async () => {
      release(rowsFrom(1090, 110) as never);
    });
    await screen.findByText("ROW 1199");
    await act(async () => {});
    expect(document.activeElement).toBe(elsewhere);
  });

  it("a page that fails after the list reloaded says nothing on the new list", async () => {
    api.countBankTransactions.mockResolvedValue(1003);
    api.getBankTransactions.mockResolvedValueOnce(rowsFrom(100, 1000) as never);
    const props = {
      label: "AGENT",
      locked: false,
      exclusive: runWrite,
      onChanged: vi.fn(),
      data: channel(),
      status: "ok" as const,
      onRetry: vi.fn(),
    };
    const { rerender } = render(<AgentChannelView {...props} version={0} />);
    await screen.findByTestId("set-aside-cut");
    let fail!: (e: Error) => void;
    api.getBankTransactions.mockReturnValueOnce(
      new Promise((_, reject) => {
        fail = reject;
      }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    api.getBankTransactions.mockResolvedValue(rowsFrom(100, 1000) as never);
    rerender(<AgentChannelView {...props} version={1} />);
    // let the reload land before the old page fails
    await act(async () => {
      await new Promise((r) => setTimeout(r, 50));
    });
    await act(async () => {
      fail(new Error("down"));
    });
    expect(screen.queryByText("Could not load more. Try again.")).toBeNull();
  });
});
