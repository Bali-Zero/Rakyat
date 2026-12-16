import {
  render,
  screen,
  fireEvent,
  waitFor,
  within,
  act,
} from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import { LinkedIgnoredSection } from "../_components/LinkedIgnoredSection";
import { accountingApi } from "@/lib/api/workspace/accounting.api";

const toast = vi.hoisted(() => ({ error: vi.fn(), success: vi.fn(), toast: vi.fn(), dismiss: vi.fn(), warning: vi.fn() }));
vi.mock("@/components/ui/toast", () => ({ useToast: () => toast }));
vi.mock("@/lib/logger");
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: {
    getBankTransactions: vi.fn(),
    countBankTransactions: vi.fn(),
    reopenTransaction: vi.fn(),
    setAsideTransaction: vi.fn(),
  },
}));

const api = vi.mocked(accountingApi);
const txn = (id: number, description: string) =>
  ({
    id,
    description,
    txn_date: "2026-01-02",
    amount_idr: 1,
    reconciled_status: "manual",
    direction: "credit",
  }) as never;

const deferred = <T,>() => {
  let resolve!: (v: T) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
};

beforeEach(() => vi.clearAllMocks());

describe("LinkedIgnoredSection", () => {
  it("the row's button is named Undo, never Reopen", async () => {
    api.getBankTransactions.mockImplementation(
      async (opts) =>
        (opts?.reconciledStatus === "manual" ? [txn(1, "ROW ONE")] : []) as never,
    );
    render(
      <LinkedIgnoredSection
        version={0}
        locked={false}
        exclusive={vi.fn()}
        onReopened={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    const row = (await screen.findByText("ROW ONE")).closest(
      "div.rounded-md",
    ) as HTMLElement;
    expect(within(row).getByRole("button", { name: "Undo" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reopen" })).toBeNull();
  });

  it("an Undo tells the page whether a link was undone: true for a linked row, false for an ignored one", async () => {
    api.getBankTransactions.mockImplementation(
      async (opts) =>
        (opts?.reconciledStatus === "manual"
          ? [txn(1, "ROW LINKED")]
          : [{ ...(txn(2, "ROW IGNORED") as object), reconciled_status: "ignored" }]) as never,
    );
    api.reopenTransaction.mockResolvedValue({} as never);
    const onReopened = vi.fn();
    render(
      <LinkedIgnoredSection
        version={0}
        locked={false}
        exclusive={async (fn) => fn()}
        onReopened={onReopened}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    fireEvent.click(
      within(await screen.findByTestId("linked-row-1")).getByRole("button", { name: "Undo" }),
    );
    await waitFor(() => expect(onReopened).toHaveBeenCalledTimes(1));
    expect(api.reopenTransaction).toHaveBeenLastCalledWith(1);
    expect(onReopened).toHaveBeenLastCalledWith(true);
    expect(toast.success).toHaveBeenLastCalledWith("Transfer reopened");
    fireEvent.click(
      within(await screen.findByTestId("linked-row-2")).getByRole("button", { name: "Undo" }),
    );
    await waitFor(() => expect(onReopened).toHaveBeenCalledTimes(2));
    expect(api.reopenTransaction).toHaveBeenLastCalledWith(2);
    expect(onReopened).toHaveBeenLastCalledWith(false);
  });

  it("a refused Undo is titled Undo failed with its reason, the reason is under the row, the row stays and the page is told nothing", async () => {
    api.getBankTransactions.mockImplementation(
      async (opts) =>
        (opts?.reconciledStatus === "manual" ? [txn(1, "ROW ONE")] : []) as never,
    );
    api.reopenTransaction.mockRejectedValue(new Error("nope"));
    const onReopened = vi.fn();
    render(
      <LinkedIgnoredSection
        version={0}
        locked={false}
        exclusive={async (fn) => fn()}
        onReopened={onReopened}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    const row = await screen.findByTestId("linked-row-1");
    fireEvent.click(within(row).getByRole("button", { name: "Undo" }));
    const reason = (await within(row).findByRole("alert")).textContent;
    expect(reason).toBeTruthy();
    expect(toast.error).toHaveBeenCalledWith("Undo failed", reason);
    expect(toast.success).not.toHaveBeenCalled();
    expect(screen.getByText("ROW ONE")).toBeInTheDocument();
    expect(onReopened).not.toHaveBeenCalled();
  });

  it("G3: an older refresh answering after a newer one never replaces the list", async () => {
    const calls: Array<ReturnType<typeof deferred<unknown[]>>> = [];
    api.getBankTransactions.mockImplementation(() => {
      const d = deferred<unknown[]>();
      calls.push(d);
      return d.promise as never;
    });
    const props = { locked: false, exclusive: vi.fn(), onReopened: vi.fn() };
    const { rerender } = render(
      <LinkedIgnoredSection version={0} {...props} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    await waitFor(() => expect(calls.length).toBe(2)); // older refresh: manual + ignored
    rerender(<LinkedIgnoredSection version={1} {...props} />);
    await waitFor(() => expect(calls.length).toBe(4)); // newer refresh

    calls[2].resolve([txn(2, "ROW NEWER")]);
    calls[3].resolve([]);
    await screen.findByText("ROW NEWER");
    calls[0].resolve([txn(1, "ROW OLDER")]);
    calls[1].resolve([]);
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByText("ROW OLDER")).toBeNull();
    expect(screen.getByText("ROW NEWER")).toBeInTheDocument();
  });

  it("B3: after a reopen the row leaves at once, no Loading, and a failed refresh does not bring it back", async () => {
    api.getBankTransactions.mockImplementation(
      async (opts) =>
        (opts?.reconciledStatus === "manual"
          ? [txn(1, "ROW ONE"), txn(2, "ROW TWO")]
          : []) as never,
    );
    api.reopenTransaction.mockResolvedValue({} as never);
    const runWrite = async (fn: () => Promise<unknown>) => {
      await fn();
      return true;
    };
    const props = { locked: false, exclusive: runWrite, onReopened: vi.fn() };
    const { rerender } = render(
      <LinkedIgnoredSection version={0} {...props} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    await screen.findByText("ROW ONE");

    // the refresh that follows the reopen is held, then rejects
    let rejectRefresh!: (e: Error) => void;
    api.getBankTransactions.mockImplementation(
      () =>
        new Promise((_, rej) => {
          rejectRefresh = rej;
        }) as never,
    );
    const rowOne = screen
      .getByText("ROW ONE")
      .closest("div.rounded-md") as HTMLElement;
    fireEvent.click(within(rowOne).getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(screen.queryByText("ROW ONE")).toBeNull());
    expect(screen.getByText("ROW TWO")).toBeInTheDocument();

    rerender(<LinkedIgnoredSection version={1} {...props} />); // refresh starts
    await waitFor(() => expect(api.getBankTransactions).toHaveBeenCalled());
    expect(screen.queryByText("Loading…")).toBeNull();
    expect(screen.getByText("ROW TWO")).toBeInTheDocument();

    rejectRefresh(new Error("down"));
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
    expect(screen.queryByText("ROW ONE")).toBeNull();
    expect(screen.getByText("ROW TWO")).toBeInTheDocument();
  });

  it("F3: an older refresh answering right after a reopen never brings the row back", async () => {
    const calls: Array<ReturnType<typeof deferred<unknown[]>>> = [];
    let phase = "first";
    api.getBankTransactions.mockImplementation(async (opts) => {
      if (phase === "first")
        return (
          opts?.reconciledStatus === "manual"
            ? [txn(1, "ROW ONE"), txn(2, "ROW TWO")]
            : []
        ) as never;
      const d = deferred<unknown[]>();
      calls.push(d);
      return d.promise as never;
    });
    const reopenHeld = deferred<unknown>();
    api.reopenTransaction.mockReturnValue(reopenHeld.promise as never);
    const runWrite = async (fn: () => Promise<unknown>) => {
      await fn();
      return true;
    };
    const props = { locked: false, exclusive: runWrite, onReopened: vi.fn() };
    const { rerender } = render(
      <LinkedIgnoredSection version={0} {...props} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    await screen.findByText("ROW ONE");

    phase = "later";
    rerender(<LinkedIgnoredSection version={1} {...props} />); // the older refresh is in flight
    await waitFor(() => expect(calls.length).toBe(2));
    const rowOne = screen
      .getByText("ROW ONE")
      .closest("div.rounded-md") as HTMLElement;
    fireEvent.click(within(rowOne).getByRole("button", { name: "Undo" }));

    await act(async () => {
      reopenHeld.resolve({});
      await Promise.resolve();
      calls[0].resolve([txn(1, "ROW ONE"), txn(2, "ROW TWO")]); // older answers first
      calls[1].resolve([]);
    });
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByText("ROW ONE")).toBeNull();
  });

  it("F7: a failed first load is not an empty list; Try again loads; a successful empty load says so", async () => {
    api.getBankTransactions.mockRejectedValue(new Error("down"));
    const props = {
      locked: false,
      exclusive: async (f: () => Promise<unknown>) => {
        await f();
        return true;
      },
      onReopened: vi.fn(),
    };
    render(<LinkedIgnoredSection version={0} {...props} />);
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    expect(
      await screen.findByText("Could not load this list."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Nothing linked or ignored yet.")).toBeNull();
    api.getBankTransactions.mockResolvedValue([]);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await screen.findByText("Nothing linked or ignored yet.");
    expect(screen.queryByText("Could not load this list.")).toBeNull();
  });

  describe("N1: the empty message follows the load result", () => {
    const runWrite = async (fn: () => Promise<unknown>) => {
      await fn();
      return true;
    };
    const props = { locked: false, exclusive: runWrite, onReopened: vi.fn() };
    const lastRow = async () => {
      api.getBankTransactions.mockImplementation(
        async (o) =>
          (o?.reconciledStatus === "manual"
            ? [txn(1, "ROW ONE")]
            : []) as never,
      );
      api.reopenTransaction.mockResolvedValue({} as never);
      const view = render(<LinkedIgnoredSection version={0} {...props} />);
      fireEvent.click(
        screen.getByRole("button", { name: "Linked and ignored" }),
      );
      await screen.findByText("ROW ONE");
      return view;
    };
    const reopenLast = () =>
      fireEvent.click(screen.getByRole("button", { name: "Undo" }));

    it("last row reopened, refresh held: loading line; then empty / failure by the result", async () => {
      await lastRow();
      const calls: Array<ReturnType<typeof deferred<unknown[]>>> = [];
      api.getBankTransactions.mockImplementation(() => {
        const d = deferred<unknown[]>();
        calls.push(d);
        return d.promise as never;
      });
      reopenLast();
      await screen.findByText("Loading…");
      expect(screen.queryByText("Nothing linked or ignored yet.")).toBeNull();
      expect(screen.queryByText("Could not load this list.")).toBeNull();
      await act(async () => {
        calls[0].resolve([]);
        calls[1].resolve([]);
      });
      await screen.findByText("Nothing linked or ignored yet.");
    });

    it("the held refresh fails: failure text; a new load in flight with no rows: loading line", async () => {
      await lastRow();
      let rej!: (e: Error) => void;
      api.getBankTransactions.mockImplementation(
        () =>
          new Promise((_, r) => {
            rej = r;
          }) as never,
      );
      reopenLast();
      await screen.findByText("Loading…");
      await act(async () => {
        rej(new Error("down"));
      });
      await screen.findByText("Could not load this list.");
      api.getBankTransactions.mockImplementation(
        () => new Promise(() => {}) as never,
      );
      fireEvent.click(screen.getByRole("button", { name: "Try again" }));
      await screen.findByText("Loading…");
      expect(screen.queryByText("Could not load this list.")).toBeNull();
    });
  });
});

describe("LinkedIgnoredSection: the reason written at Ignore", () => {
  const ignoredRow = (id: number, note?: string | null) =>
    ({
      ...(txn(id, `ROW IGNORED ${id}`) as object),
      reconciled_status: "ignored",
      ...(note === undefined ? {} : { ignore_note: note }),
    }) as never;
  const props = { locked: false, exclusive: vi.fn(), onReopened: vi.fn(), version: 0 };

  const held = () => {
    const calls: Array<ReturnType<typeof deferred<unknown[]>>> = [];
    api.getBankTransactions.mockImplementation(() => {
      const d = deferred<unknown[]>();
      calls.push(d);
      return d.promise as never;
    });
    return calls;
  };
  const header = () =>
    screen.getByRole("button", { name: "Linked and ignored" });

  it("stays closed when the list arrives holding an ignored row; the first tap then opens it and shows the reason", async () => {
    const calls = held();
    render(<LinkedIgnoredSection {...props} />);
    await waitFor(() => expect(calls.length).toBe(2)); // manual + ignored
    await act(async () => {
      calls[0].resolve([]);
      calls[1].resolve([ignoredRow(5, "refund to a customer")]);
    });
    expect(header()).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("ROW IGNORED 5")).toBeNull();
    // closed, it still says an ignored row is inside
    expect(within(header()).getByTestId("ignored-count")).toHaveTextContent(
      /^1 ignored$/,
    );
    expect(header()).toHaveAccessibleDescription("1 ignored");

    fireEvent.click(header());
    // no waiting: the row had arrived before the tap, and the tap opened the list
    expect(header()).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("ROW IGNORED 5")).toBeInTheDocument();
    expect(screen.getByTestId("ignore-reason")).toHaveTextContent(
      "Reason: refund to a customer",
    );
  });

  it("a tap before the list arrives opens it, and it stays open when the ignored row arrives", async () => {
    const calls = held();
    render(<LinkedIgnoredSection {...props} />);
    expect(screen.queryByTestId("ignored-count")).toBeNull();
    fireEvent.click(header());
    expect(header()).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("Loading…")).toBeInTheDocument();
    expect(screen.queryByTestId("ignored-count")).toBeNull();
    await waitFor(() => expect(calls.length).toBe(2));
    await act(async () => {
      calls[0].resolve([]);
      calls[1].resolve([ignoredRow(5, "refund to a customer")]);
    });
    expect(header()).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("ROW IGNORED 5")).toBeInTheDocument();
  });

  it("the chevron shows closed, turns on one tap and back on the next", () => {
    held();
    render(<LinkedIgnoredSection {...props} />);
    const chevron = () => within(header()).getByTestId("linked-ignored-chevron");
    expect(chevron()).toHaveAttribute("aria-hidden", "true");
    expect(chevron()).not.toHaveClass("rotate-180");
    fireEvent.click(header());
    expect(chevron()).toHaveClass("rotate-180");
    fireEvent.click(header());
    expect(chevron()).not.toHaveClass("rotate-180");
  });

  it("the chevron adds nothing to the header's name or description", async () => {
    const calls = held();
    render(<LinkedIgnoredSection {...props} />);
    await waitFor(() => expect(calls.length).toBe(2));
    await act(async () => {
      calls[0].resolve([]);
      calls[1].resolve([ignoredRow(5, "bank fee")]);
    });
    expect(header()).toHaveAccessibleName("Linked and ignored");
    expect(header()).toHaveAccessibleDescription("1 ignored");
  });

  it("with no ignored row the name is the same and there is no description", async () => {
    const calls = held();
    render(<LinkedIgnoredSection {...props} />);
    await waitFor(() => expect(calls.length).toBe(2));
    await act(async () => {
      calls[0].resolve([]);
      calls[1].resolve([]);
    });
    expect(header()).toHaveAccessibleName("Linked and ignored");
    expect(header()).not.toHaveAccessibleDescription();
  });

  it("an open list stays open when a refresh brings no ignored row, and a closed one stays closed when a refresh brings one", async () => {
    const calls = held();
    const { rerender } = render(<LinkedIgnoredSection {...props} />);
    await waitFor(() => expect(calls.length).toBe(2));
    await act(async () => {
      calls[0].resolve([]);
      calls[1].resolve([]);
    });
    expect(header()).toHaveAttribute("aria-expanded", "false");
    rerender(<LinkedIgnoredSection {...props} version={1} />);
    await waitFor(() => expect(calls.length).toBe(4));
    await act(async () => {
      calls[2].resolve([]);
      calls[3].resolve([ignoredRow(7, "bank fee")]);
    });
    expect(header()).toHaveAttribute("aria-expanded", "false");

    fireEvent.click(header());
    expect(screen.getByText("ROW IGNORED 7")).toBeInTheDocument();
    rerender(<LinkedIgnoredSection {...props} version={2} />);
    await waitFor(() => expect(calls.length).toBe(6));
    await act(async () => {
      calls[4].resolve([txn(1, "ROW LINKED")]);
      calls[5].resolve([]);
    });
    expect(header()).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("ROW LINKED")).toBeInTheDocument();
  });

  it("the number on the header follows the list: two ignored, one reopened, one left", async () => {
    api.getBankTransactions.mockImplementation(async (opts) =>
      (opts?.reconciledStatus === "ignored"
        ? [ignoredRow(8, "a"), ignoredRow(9, "b")]
        : [txn(1, "ROW LINKED")]) as never,
    );
    api.reopenTransaction.mockResolvedValue({} as never);
    const exclusive = vi.fn(async (fn: () => Promise<unknown>) => fn());
    render(<LinkedIgnoredSection {...props} exclusive={exclusive} />);
    expect(await screen.findByTestId("ignored-count")).toHaveTextContent(
      /^2 ignored$/,
    );
    expect(header()).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(header());
    api.getBankTransactions.mockImplementation(async (opts) =>
      (opts?.reconciledStatus === "ignored"
        ? [ignoredRow(8, "a")]
        : [txn(1, "ROW LINKED")]) as never,
    );
    fireEvent.click(
      within(screen.getByTestId("linked-row-9")).getByRole("button", {
        name: "Undo",
      }),
    );
    await waitFor(() =>
      expect(screen.getByTestId("ignored-count")).toHaveTextContent(
        /^1 ignored$/,
      ),
    );
    expect(header()).toHaveAttribute("aria-expanded", "true");
  });

  it("stays closed with only linked rows, and an older backend (no note) shows no reason line", async () => {
    api.getBankTransactions.mockImplementation(async (opts) =>
      (opts?.reconciledStatus === "manual" ? [txn(1, "ROW LINKED")] : []) as never,
    );
    const { unmount } = render(<LinkedIgnoredSection {...props} />);
    await waitFor(() => expect(api.getBankTransactions).toHaveBeenCalledTimes(2));
    const button = header();
    expect(button).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("ROW LINKED")).toBeNull();
    expect(screen.queryByTestId("ignored-count")).toBeNull();
    expect(button).toHaveAccessibleDescription("1 linked");
    fireEvent.click(button);
    expect(await screen.findByText("ROW LINKED")).toBeInTheDocument();
    unmount();

    api.getBankTransactions.mockImplementation(async (opts) =>
      (opts?.reconciledStatus === "ignored" ? [ignoredRow(6)] : []) as never,
    );
    render(<LinkedIgnoredSection {...props} />);
    fireEvent.click(header());
    expect(await screen.findByText("ROW IGNORED 6")).toBeInTheDocument();
    expect(screen.queryByTestId("ignore-reason")).toBeNull();
  });

  describe("set aside", () => {
    const rowsBy = () =>
      api.getBankTransactions.mockImplementation(async (opts) => {
        const s = opts?.reconciledStatus;
        if (s === "ignored")
          return [{ ...(txn(3, "ROW IGNORED") as object), reconciled_status: "ignored", ignore_note: "refund" }] as never;
        return [] as never;
      });
    const runWrite = async (fn: () => Promise<unknown>) => {
      await fn();
      return true;
    };
    const props = { locked: false, exclusive: runWrite, onReopened: vi.fn() };

    it("no longer holds a set-aside group and never asks for set-aside rows", async () => {
      rowsBy();
      render(<LinkedIgnoredSection version={0} setAsideLabel="AGENT" {...props} />);
      fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
      await screen.findByText("ROW IGNORED");
      expect(screen.queryByTestId("set-aside-group")).toBeNull();
      expect(api.getBankTransactions.mock.calls.map((c) => c[0]?.reconciledStatus).sort()).toEqual(["ignored", "manual"]);
    });

    it("an ignored row moves to set aside after one question: the row leaves and a line names the tab", async () => {
      rowsBy();
      api.setAsideTransaction.mockImplementation(async () => {
        api.getBankTransactions.mockResolvedValue([]);
        return {} as never;
      });
      render(<LinkedIgnoredSection version={0} setAsideLabel="AGENT" {...props} />);
      fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
      const ignored = (await screen.findByText("ROW IGNORED")).closest("div.rounded-md") as HTMLElement;
      const move = within(ignored).getByRole("button", { name: "Set aside for AGENT" });
      expect(move.className).toContain("underline");
      expect(move.className).toContain("[overflow-wrap:anywhere]");
      fireEvent.click(move);
      expect(api.setAsideTransaction).not.toHaveBeenCalled();
      const ask = within(ignored).getByRole("group", { name: "Set this transfer aside for AGENT" });
      expect(ask).toHaveTextContent(
        "It moves to the AGENT tab. No money moves. Undo there puts it back in your to-do list, not in Ignored.",
      );
      fireEvent.click(within(ask).getByRole("button", { name: "Set aside" }));
      await waitFor(() => expect(api.setAsideTransaction).toHaveBeenCalledWith(3, "Client of AGENT"));
      expect(api.setAsideTransaction).toHaveBeenCalledTimes(1);
      expect(toast.success).toHaveBeenCalledWith("Set aside for AGENT");
      expect(await screen.findByTestId("moved-to-agent")).toHaveTextContent("Moved to the AGENT tab.");
      expect(screen.queryByText("ROW IGNORED")).toBeNull();
      await waitFor(() => expect(props.onReopened).toHaveBeenCalled());
      expect(props.onReopened).toHaveBeenCalledTimes(1);
      // a set-aside undoes no link
      expect(props.onReopened).toHaveBeenCalledWith(false);
    });

    it("a move that succeeds leaves the row out even when the refresh then fails", async () => {
      rowsBy();
      api.setAsideTransaction.mockImplementation(async () => {
        api.getBankTransactions.mockRejectedValue(new Error("down"));
        return {} as never;
      });
      render(<LinkedIgnoredSection version={0} setAsideLabel="AGENT" {...props} />);
      fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
      const ignored = (await screen.findByText("ROW IGNORED")).closest("div.rounded-md") as HTMLElement;
      fireEvent.click(within(ignored).getByRole("button", { name: "Set aside for AGENT" }));
      fireEvent.click(within(ignored).getByTestId("set-aside-confirm-3"));
      await waitFor(() => expect(api.setAsideTransaction).toHaveBeenCalledWith(3, "Client of AGENT"));
      expect(await screen.findByTestId("moved-to-agent")).toBeInTheDocument();
      await waitFor(() => expect(toast.error).toHaveBeenCalled());
      expect(screen.queryByText("ROW IGNORED")).toBeNull();
    });

    it("a refusal of the move shows under the row and no Moved line", async () => {
      rowsBy();
      api.setAsideTransaction.mockRejectedValue(Object.assign(new Error("x"), { code: "not_set_asideable" }));
      render(<LinkedIgnoredSection version={0} setAsideLabel="AGENT" {...props} />);
      fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
      const ignored = (await screen.findByText("ROW IGNORED")).closest("div.rounded-md") as HTMLElement;
      fireEvent.click(within(ignored).getByRole("button", { name: "Set aside for AGENT" }));
      fireEvent.click(within(ignored).getByTestId("set-aside-confirm-3"));
      expect(await within(ignored).findByRole("alert")).toHaveTextContent(
        "This transfer can't be set aside: only an incoming transfer that is still open or ignored can.",
      );
      expect(screen.queryByTestId("moved-to-agent")).toBeNull();
    });

    it("without a label there is no button and no Moved line", async () => {
      rowsBy();
      render(<LinkedIgnoredSection version={0} {...props} />);
      fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
      await screen.findByText("ROW IGNORED");
      expect(screen.queryByRole("button", { name: /Set aside/ })).toBeNull();
      expect(screen.queryByTestId("moved-to-agent")).toBeNull();
    });
  });

});

describe("LinkedIgnoredSection: header counts both kinds", () => {
  const ignoredRow = (id: number) =>
    ({
      ...(txn(id, `ROW IGNORED ${id}`) as object),
      reconciled_status: "ignored",
    }) as never;
  const props = {
    locked: false,
    exclusive: vi.fn(),
    onReopened: vi.fn(),
    version: 0,
  };
  const header = () =>
    screen.getByRole("button", { name: "Linked and ignored" });
  const load = (linked: unknown[], ignored: unknown[]) =>
    api.getBankTransactions.mockImplementation(
      async (opts) =>
        (opts?.reconciledStatus === "ignored" ? ignored : linked) as never,
    );

  it("says both kinds, and the header description holds both", async () => {
    load([txn(1, "A"), txn(2, "B")], [ignoredRow(3)]);
    render(<LinkedIgnoredSection {...props} />);
    expect(await screen.findByTestId("linked-count")).toHaveTextContent(
      /^2 linked$/,
    );
    expect(screen.getByTestId("ignored-count")).toHaveTextContent(
      /^1 ignored$/,
    );
    expect(header()).toHaveAccessibleDescription(/2 linked/);
    expect(header()).toHaveAccessibleDescription(/1 ignored/);
  });

  it("with only ignored rows there is no linked count", async () => {
    load([], [ignoredRow(3)]);
    render(<LinkedIgnoredSection {...props} />);
    expect(await screen.findByTestId("ignored-count")).toHaveTextContent(
      "1 ignored",
    );
    expect(screen.queryByTestId("linked-count")).toBeNull();
    expect(header()).toHaveAccessibleDescription("1 ignored");
  });

  it("with only linked rows there is no ignored count", async () => {
    load([txn(1, "A")], []);
    render(<LinkedIgnoredSection {...props} />);
    expect(await screen.findByTestId("linked-count")).toHaveTextContent(
      "1 linked",
    );
    expect(screen.queryByTestId("ignored-count")).toBeNull();
    expect(header()).toHaveAccessibleDescription("1 linked");
  });
});

describe("LinkedIgnoredSection: the set-aside control is quiet", () => {
  const props = {
    locked: false,
    exclusive: async (fn: () => Promise<unknown>) => fn(),
    onReopened: vi.fn(),
  };
  const ignored = () =>
    api.getBankTransactions.mockImplementation(
      async (opts) =>
        (opts?.reconciledStatus === "ignored"
          ? [
              {
                ...(txn(3, "ROW IGNORED") as object),
                reconciled_status: "ignored",
                ignore_note: "refund",
              },
            ]
          : []) as never,
    );

  it("sits on its own line after the reason, away from Undo, and still writes", async () => {
    ignored();
    api.setAsideTransaction.mockResolvedValue({} as never);
    render(
      <LinkedIgnoredSection version={0} setAsideLabel="AGENT" {...props} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    const row = await screen.findByTestId("linked-row-3");
    const undo = within(row).getByRole("button", { name: "Undo" });
    const move = within(row).getByRole("button", {
      name: "Set aside for AGENT",
    });
    expect(undo.parentElement?.contains(move)).toBe(false);
    const reason = within(row).getByTestId("ignore-reason");
    expect(
      reason.compareDocumentPosition(move) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    fireEvent.click(move);
    fireEvent.click(within(row).getByTestId("set-aside-confirm-3"));
    await waitFor(() =>
      expect(api.setAsideTransaction).toHaveBeenCalledWith(
        3,
        "Client of AGENT",
      ),
    );
  });

  it("with no label there is no set-aside control", async () => {
    ignored();
    render(<LinkedIgnoredSection version={0} {...props} />);
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    await screen.findByTestId("linked-row-3");
    expect(screen.queryByRole("button", { name: /Set aside/ })).toBeNull();
  });
});

describe("LinkedIgnoredSection narrow-row leftovers", () => {
  const baseProps = {
    locked: false,
    exclusive: vi.fn(),
    onReopened: vi.fn(),
  };
  const loadIgnored = () =>
    api.getBankTransactions.mockImplementation(
      async (opts) =>
        (opts?.reconciledStatus === "ignored"
          ? [{ ...(txn(3, "ROW IGNORED") as object), reconciled_status: "ignored" }]
          : []) as never,
    );

  it("shows Set aside only for an ignored row when a label is given", async () => {
    api.getBankTransactions.mockImplementation(
      async (opts) =>
        (opts?.reconciledStatus === "ignored"
          ? [{ ...(txn(3, "ROW IGNORED") as object), reconciled_status: "ignored" }]
          : [{ ...(txn(4, "ROW LINKED") as object), reconciled_status: "manual" }]) as never,
    );
    render(<LinkedIgnoredSection version={0} setAsideLabel="AGENT" {...baseProps} />);
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    const ignored = await screen.findByTestId("linked-row-3");
    const linked = await screen.findByTestId("linked-row-4");
    expect(within(ignored).getByRole("button", { name: "Set aside for AGENT" })).toBeTruthy();
    expect(within(linked).queryByRole("button", { name: /Set aside/ })).toBeNull();
  });

  it("disables Set aside while locked", async () => {
    loadIgnored();
    render(<LinkedIgnoredSection version={0} setAsideLabel="AGENT" {...baseProps} locked />);
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    expect(await screen.findByRole("button", { name: "Set aside for AGENT" })).toBeDisabled();
  });

  it("Keep it closes the question, sends nothing and brings the control back", async () => {
    loadIgnored();
    render(<LinkedIgnoredSection version={0} setAsideLabel="AGENT" {...baseProps} />);
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    const row = await screen.findByTestId("linked-row-3");
    fireEvent.click(within(row).getByRole("button", { name: "Set aside for AGENT" }));
    const ask = within(row).getByRole("group", { name: "Set this transfer aside for AGENT" });
    // the row's Undo stays where it was, outside the question
    expect(ask.contains(within(row).getByRole("button", { name: "Undo" }))).toBe(false);
    fireEvent.click(within(ask).getByRole("button", { name: "Keep it" }));
    expect(within(row).queryByRole("group")).toBeNull();
    expect(within(row).getByRole("button", { name: "Set aside for AGENT" })).toBeEnabled();
    expect(api.setAsideTransaction).not.toHaveBeenCalled();
    expect(baseProps.exclusive).not.toHaveBeenCalled();
  });

  it("one question at a time: asking on another row closes the first, which writes nothing", async () => {
    api.getBankTransactions.mockImplementation(
      async (opts) =>
        (opts?.reconciledStatus === "ignored"
          ? [
              { ...(txn(3, "ROW THREE") as object), reconciled_status: "ignored" },
              { ...(txn(4, "ROW FOUR") as object), reconciled_status: "ignored" },
            ]
          : []) as never,
    );
    render(<LinkedIgnoredSection version={0} setAsideLabel="AGENT" {...baseProps} />);
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    const three = await screen.findByTestId("linked-row-3");
    const four = await screen.findByTestId("linked-row-4");
    fireEvent.click(within(three).getByRole("button", { name: "Set aside for AGENT" }));
    fireEvent.click(within(four).getByRole("button", { name: "Set aside for AGENT" }));
    expect(within(three).queryByRole("group")).toBeNull();
    expect(within(three).getByRole("button", { name: "Set aside for AGENT" })).toBeEnabled();
    expect(within(four).getByRole("group", { name: "Set this transfer aside for AGENT" })).toBeTruthy();
    expect(api.setAsideTransaction).not.toHaveBeenCalled();
  });

  it("the row's Undo closes its open question, so it never comes back open", async () => {
    loadIgnored();
    api.reopenTransaction.mockResolvedValue({} as never);
    const run = vi.fn(async (fn: () => Promise<unknown>) => fn());
    render(
      <LinkedIgnoredSection version={0} setAsideLabel="AGENT" {...baseProps} exclusive={run} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    const row = await screen.findByTestId("linked-row-3");
    fireEvent.click(within(row).getByRole("button", { name: "Set aside for AGENT" }));
    fireEvent.click(within(row).getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(api.reopenTransaction).toHaveBeenCalledWith(3));
    // a later reload brings the same transfer back as ignored: its control, not an open question
    const back = await screen.findByTestId("linked-row-3");
    expect(within(back).queryByRole("group")).toBeNull();
    expect(within(back).getByRole("button", { name: "Set aside for AGENT" })).toBeTruthy();
    expect(api.setAsideTransaction).not.toHaveBeenCalled();
  });

  it("the question's Set aside is disabled while another write runs", async () => {
    loadIgnored();
    const { rerender } = render(
      <LinkedIgnoredSection version={0} setAsideLabel="AGENT" {...baseProps} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    const row = await screen.findByTestId("linked-row-3");
    fireEvent.click(within(row).getByRole("button", { name: "Set aside for AGENT" }));
    rerender(<LinkedIgnoredSection version={0} setAsideLabel="AGENT" {...baseProps} locked />);
    expect(within(row).getByTestId("set-aside-confirm-3")).toBeDisabled();
    expect(within(row).getByRole("button", { name: "Keep it" })).toBeEnabled();
  });

  it("keeps the Undo wrapper at the right on a wrapped row", async () => {
    loadIgnored();
    render(<LinkedIgnoredSection version={0} {...baseProps} />);
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    expect((await screen.findByRole("button", { name: "Undo" })).parentElement?.className).toContain("ml-auto");
  });

  it("keeps each header count together without forcing no-wrap", async () => {
    api.getBankTransactions.mockImplementation(
      async (opts) =>
        (opts?.reconciledStatus === "ignored"
          ? [{ ...(txn(3, "ROW IGNORED") as object), reconciled_status: "ignored" }]
          : [{ ...(txn(4, "ROW LINKED") as object), reconciled_status: "manual" }]) as never,
    );
    render(<LinkedIgnoredSection version={0} {...baseProps} />);
    fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
    await screen.findByTestId("linked-row-3");
    expect(screen.getByTestId("linked-count").className).toContain("inline-block");
    expect(screen.getByTestId("ignored-count").className).toContain("inline-block");
  });
});

describe("LinkedIgnoredSection, a list cut at the server limit", () => {
  const many = (count: number, status: "manual" | "ignored", from: number) =>
    Array.from({ length: count }, (_, i) => ({
      ...(txn(from + i, `ROW ${from + i}`) as object),
      reconciled_status: status,
    }));
  const show = (linked: number, ignored: number) => {
    api.getBankTransactions.mockImplementation(
      async (opts) =>
        (opts?.reconciledStatus === "manual"
          ? many(linked, "manual", 1)
          : many(ignored, "ignored", 5000)) as never,
    );
    render(
      <LinkedIgnoredSection version={0} locked={false} exclusive={vi.fn()} onReopened={vi.fn()} />,
    );
    fireEvent.click(screen.getByText("Linked and ignored"));
  };

  it("asks for the most the server gives, per status", async () => {
    show(1, 1);
    await screen.findByTestId("linked-row-1");
    for (const reconciledStatus of ["manual", "ignored"]) {
      expect(api.getBankTransactions).toHaveBeenCalledWith({
        reconciledStatus,
        period: undefined,
        limit: 1000,
      });
    }
  });

  it("a full ignored answer says so under the list and counts it as the newest only", async () => {
    show(1, 1000);
    expect(await screen.findByTestId("linked-cut")).toHaveTextContent(
      "Showing the newest 1000 ignored transfers. Older ones may not be listed here, and the search does not reach them.",
    );
    expect(screen.getByTestId("ignored-count")).toHaveTextContent("newest 1000 ignored");
    expect(screen.getByTestId("linked-count").textContent).toBe("1 linked");
  });

  it("two full answers name both", async () => {
    show(1000, 1000);
    expect(await screen.findByTestId("linked-cut")).toHaveTextContent(
      "Showing the newest 1000 linked and the newest 1000 ignored transfers.",
    );
    expect(screen.getByTestId("linked-count")).toHaveTextContent("newest 1000 linked");
  });

  it("answers one row short of full say nothing", async () => {
    show(999, 999);
    await screen.findByTestId("linked-row-1");
    expect(screen.queryByTestId("linked-cut")).toBeNull();
    expect(screen.getByTestId("linked-count").textContent).toBe("999 linked");
    expect(screen.getByTestId("ignored-count").textContent).toBe("999 ignored");
  });

  it("an Undo reload with a short answer clears the notice", async () => {
    api.getBankTransactions.mockImplementation(
      async (opts) =>
        (opts?.reconciledStatus === "ignored"
          ? many(1000, "ignored", 5000)
          : []) as never,
    );
    api.reopenTransaction.mockResolvedValue({} as never);
    render(
      <LinkedIgnoredSection
        version={0}
        locked={false}
        exclusive={async (fn) => fn()}
        onReopened={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByText("Linked and ignored"));
    expect(await screen.findByTestId("linked-cut")).toHaveTextContent(
      "Showing the newest 1000 ignored transfers.",
    );
    expect(screen.getByTestId("ignored-count")).toHaveTextContent(
      "newest 1000 ignored",
    );

    api.getBankTransactions.mockImplementation(
      async (opts) =>
        (opts?.reconciledStatus === "ignored"
          ? many(3, "ignored", 5000)
          : []) as never,
    );
    fireEvent.click(
      within(screen.getByTestId("linked-row-5000")).getByRole("button", {
        name: "Undo",
      }),
    );
    await waitFor(() => expect(screen.queryByTestId("linked-cut")).toBeNull());
    expect(screen.getByTestId("ignored-count")).toHaveTextContent(
      /^3 ignored$/,
    );
  });
});

describe("LinkedIgnoredSection, Load more past the server limit", () => {
  const kind = (status: "manual" | "ignored", from: number, count: number) =>
    Array.from({ length: count }, (_, i) => ({
      ...(txn(from + i, `ROW ${from + i}`) as object),
      reconciled_status: status,
    }));
  const open = (version = 0) => {
    const props = {
      locked: false,
      exclusive: vi.fn(),
      onReopened: vi.fn(),
    };
    const view = render(<LinkedIgnoredSection version={version} {...props} />);
    fireEvent.click(screen.getByText("Linked and ignored"));
    return { view, props };
  };

  it("fetches only the kind with older rows, by offset, and says N of TOTAL", async () => {
    api.countBankTransactions.mockImplementation(
      async (opts) => (opts?.reconciledStatus === "ignored" ? 1002 : 1) as never,
    );
    api.getBankTransactions.mockImplementation(async (opts) => {
      if (opts?.reconciledStatus === "manual") return kind("manual", 1, 1) as never;
      return (opts?.offset ? kind("ignored", 7000, 2) : kind("ignored", 5000, 1000)) as never;
    });
    open();
    expect(await screen.findByTestId("linked-cut")).toHaveTextContent(
      "Showing 1000 of 1002 ignored transfers.",
    );
    expect(screen.getByTestId("ignored-count")).toHaveTextContent("1000 of 1002 ignored");
    api.getBankTransactions.mockClear();
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await screen.findByTestId("linked-row-7001");
    // the linked list was whole: it is not asked again
    expect(api.getBankTransactions).toHaveBeenCalledTimes(1);
    expect(api.getBankTransactions).toHaveBeenCalledWith({
      reconciledStatus: "ignored",
      period: undefined,
      limit: 1000,
      offset: 1000,
    });
    expect(screen.queryByTestId("linked-cut")).toBeNull();
    expect(screen.getByTestId("ignored-count").textContent).toBe("1002 ignored");
  });

  it("an overlapping page keeps each transfer once", async () => {
    api.countBankTransactions.mockResolvedValue(1002 as never);
    api.getBankTransactions.mockImplementation(async (opts) => {
      if (opts?.reconciledStatus === "manual") return [] as never;
      return (opts?.offset ? kind("ignored", 5999, 3) : kind("ignored", 5000, 1000)) as never;
    });
    open();
    await screen.findByTestId("linked-cut");
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await screen.findByTestId("linked-row-6001");
    expect(screen.getAllByTestId("linked-row-5999")).toHaveLength(1);
  });

  it("keeps the old notice, and the button, when the count cannot be read", async () => {
    api.countBankTransactions.mockRejectedValue(new Error("down"));
    api.getBankTransactions.mockImplementation(async (opts) => {
      if (opts?.reconciledStatus === "manual") return [] as never;
      return (opts?.offset ? kind("ignored", 7000, 2) : kind("ignored", 5000, 1000)) as never;
    });
    open();
    expect(await screen.findByTestId("linked-cut")).toHaveTextContent(
      "Showing the newest 1000 ignored transfers. Older ones may not be listed here, and the search does not reach them.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await screen.findByTestId("linked-row-7001");
    expect(screen.queryByTestId("linked-cut")).toBeNull();
  });

  it("a page that answers after the list reloaded is dropped", async () => {
    api.countBankTransactions.mockResolvedValue(1002 as never);
    api.getBankTransactions.mockImplementation(async (opts) =>
      (opts?.reconciledStatus === "manual" ? [] : kind("ignored", 5000, 1000)) as never,
    );
    const { view, props } = open();
    await screen.findByTestId("linked-cut");
    const late = deferred<never>();
    api.getBankTransactions.mockReturnValueOnce(late.promise as never);
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    api.getBankTransactions.mockImplementation(async (opts) =>
      (opts?.reconciledStatus === "manual" ? [] : kind("ignored", 9000, 1)) as never,
    );
    api.countBankTransactions.mockResolvedValue(1 as never);
    view.rerender(<LinkedIgnoredSection version={1} {...props} />);
    await screen.findByTestId("linked-row-9000");
    late.resolve(kind("ignored", 7000, 2) as never);
    // let the late answer land: a dropped page changes nothing, a kept one would show
    await act(async () => {
      await new Promise((r) => setTimeout(r, 50));
    });
    expect(screen.queryByTestId("linked-row-7000")).toBeNull();
  });

  it("Load more waits for a refresh: no click during it can lose a middle page", async () => {
    api.countBankTransactions.mockImplementation(
      async (opts) => (opts?.reconciledStatus === "ignored" ? 3000 : 0) as never,
    );
    let gate: ReturnType<typeof deferred<never>> | null = null;
    api.getBankTransactions.mockImplementation(async (opts) => {
      if (opts?.reconciledStatus === "manual") return [] as never;
      if (opts?.offset === 1000) return kind("ignored", 7000, 1000) as never;
      if (opts?.offset) return kind("ignored", 9000, 1000) as never;
      return (gate ? gate.promise : kind("ignored", 5000, 1000)) as never;
    });
    const { view, props } = open();
    await screen.findByTestId("linked-cut");
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await screen.findByTestId("linked-row-7999");
    // a refresh starts and has not answered yet
    gate = deferred<never>();
    view.rerender(<LinkedIgnoredSection version={1} {...props} />);
    const button = screen.getByRole("button", { name: "Load more" });
    expect(button).toBeDisabled();
    fireEvent.click(button);
    await act(async () => {
      gate!.resolve(kind("ignored", 5000, 1000) as never);
    });
    await waitFor(() => expect(screen.queryByTestId("linked-row-7999")).toBeNull());
    // the click was refused: no page was asked from the old offset
    expect(
      api.getBankTransactions.mock.calls.some((c) => c[0]?.offset === 2000),
    ).toBe(false);
    // and the list goes on from page two, not from a hole
    gate = null;
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await screen.findByTestId("linked-row-7999");
    expect(screen.getAllByTestId(/^linked-row-/)).toHaveLength(2000);
  });

  it("focus goes to the first row the last Load more brought, never to the body", async () => {
    api.countBankTransactions.mockImplementation(
      async (opts) => (opts?.reconciledStatus === "ignored" ? 1002 : 0) as never,
    );
    api.getBankTransactions.mockImplementation(async (opts) => {
      if (opts?.reconciledStatus === "manual") return [] as never;
      return (opts?.offset ? kind("ignored", 7000, 2) : kind("ignored", 5000, 1000)) as never;
    });
    open();
    await screen.findByTestId("linked-cut");
    const button = screen.getByRole("button", { name: "Load more" });
    button.focus();
    fireEvent.click(button);
    await screen.findByTestId("linked-row-7001");
    expect(screen.queryByRole("button", { name: "Load more" })).toBeNull();
    // newest first: the two new rows share a date, the later entry (7001) comes first
    expect(document.activeElement).toBe(screen.getByTestId("linked-row-7001"));
  });

  it("focus has already moved when the new rows reach the page", async () => {
    api.countBankTransactions.mockImplementation(
      async (opts) => (opts?.reconciledStatus === "ignored" ? 1002 : 0) as never,
    );
    api.getBankTransactions.mockImplementation(async (opts) => {
      if (opts?.reconciledStatus === "manual") return [] as never;
      return (opts?.offset ? kind("ignored", 7000, 2) : kind("ignored", 5000, 1000)) as never;
    });
    open();
    await screen.findByTestId("linked-cut");
    const focused: (string | null)[] = [];
    const firstSight = new MutationObserver(() => {
      if (focused.length || !screen.queryByTestId("linked-row-7001")) return;
      focused.push(document.activeElement?.getAttribute("data-testid") ?? null);
    });
    firstSight.observe(document.body, { childList: true, subtree: true });
    const button = screen.getByRole("button", { name: "Load more" });
    button.focus();
    fireEvent.click(button);
    await screen.findByTestId("linked-row-7001");
    firstSight.disconnect();
    expect(focused).toEqual(["linked-row-7001"]);
  });

  it("focus skips a new row the search hides and lands on the first one it shows", async () => {
    api.countBankTransactions.mockImplementation(
      async (opts) => (opts?.reconciledStatus === "ignored" ? 1002 : 0) as never,
    );
    api.getBankTransactions.mockImplementation(async (opts) => {
      if (opts?.reconciledStatus === "manual") return [] as never;
      return (opts?.offset ? kind("ignored", 7000, 2) : kind("ignored", 5000, 1000)) as never;
    });
    open();
    await screen.findByTestId("linked-cut");
    // 7001 is the first new row, but the search only shows 7000 of the two
    fireEvent.change(screen.getByTestId("linked-find"), { target: { value: "row 7000" } });
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await screen.findByTestId("linked-row-7000");
    expect(screen.queryByTestId("linked-row-7001")).toBeNull();
    expect(document.activeElement).toBe(screen.getByTestId("linked-row-7000"));
  });

  describe("where focus goes after Load more", () => {
    const setup = () => {
      api.countBankTransactions.mockImplementation(
        async (opts) => (opts?.reconciledStatus === "ignored" ? 1002 : 0) as never,
      );
    };
    const first = (opts?: { reconciledStatus?: string }) =>
      (opts?.reconciledStatus === "manual" ? [] : kind("ignored", 5000, 1000)) as never;

    it("a final page the search hides leaves focus on the search field, not the body", async () => {
      setup();
      api.getBankTransactions.mockImplementation(async (opts) =>
        opts?.offset ? (kind("ignored", 7000, 2) as never) : first(opts),
      );
      open();
      await screen.findByTestId("linked-cut");
      fireEvent.change(screen.getByTestId("linked-find"), { target: { value: "row 5" } });
      const button = screen.getByRole("button", { name: "Load more" });
      button.focus();
      fireEvent.click(button);
      await waitFor(() => expect(screen.queryByRole("button", { name: /^(Load more|Loading…)$/ })).toBeNull());
      expect(screen.queryByTestId("linked-row-7000")).toBeNull();
      await waitFor(() => expect(document.activeElement).toBe(screen.getByTestId("linked-find")));
    });

    it("a page the search hides leaves focus on the Load more button while there is one", async () => {
      api.countBankTransactions.mockImplementation(
        async (opts) => (opts?.reconciledStatus === "ignored" ? 1500 : 0) as never,
      );
      api.getBankTransactions.mockImplementation(async (opts) =>
        opts?.offset ? (kind("ignored", 7000, 2) as never) : first(opts),
      );
      open();
      await screen.findByTestId("linked-cut");
      fireEvent.change(screen.getByTestId("linked-find"), { target: { value: "row 5" } });
      // focus is on the page body, as after a tap that moved it nowhere
      const button = screen.getByRole("button", { name: "Load more" });
      fireEvent.click(button);
      await waitFor(() => expect(button).toBeEnabled());
      await waitFor(() => expect(document.activeElement).toBe(button));
    });

    it("a search changed while the page was on its way keeps focus in the search field", async () => {
      setup();
      const gate = deferred<never>();
      api.getBankTransactions.mockImplementation(async (opts) =>
        opts?.offset ? gate.promise : first(opts),
      );
      const { view, props } = open();
      await screen.findByTestId("linked-cut");
      const find = screen.getByTestId("linked-find");
      // at the click the search shows the rows the page will bring
      fireEvent.click(screen.getByRole("button", { name: "Load more" }));
      find.focus();
      fireEvent.change(find, { target: { value: "row 5" } });
      await act(async () => {
        gate.resolve(kind("ignored", 7000, 2) as never);
      });
      await waitFor(() => expect(screen.queryByRole("button", { name: /^(Load more|Loading…)$/ })).toBeNull());
      await act(async () => {});
      expect(document.activeElement).toBe(find);
      // clearing the search shows the new rows; focus stays where the person has it
      fireEvent.change(find, { target: { value: "" } });
      await screen.findByTestId("linked-row-7001");
      expect(document.activeElement).toBe(find);
      // a refresh that brings the rows again does not move it either
      view.rerender(<LinkedIgnoredSection version={1} {...props} />);
      await waitFor(() => expect(api.getBankTransactions.mock.calls.length).toBeGreaterThan(4));
      await act(async () => {});
      expect(document.activeElement).toBe(find);
    });

    it("a new row the search shows does not take focus from the search field", async () => {
      setup();
      const gate = deferred<never>();
      api.getBankTransactions.mockImplementation(async (opts) =>
        opts?.offset ? gate.promise : first(opts),
      );
      open();
      await screen.findByTestId("linked-cut");
      const find = screen.getByTestId("linked-find");
      fireEvent.click(screen.getByRole("button", { name: "Load more" }));
      find.focus();
      await act(async () => {
        gate.resolve(kind("ignored", 7000, 2) as never);
      });
      await screen.findByTestId("linked-row-7001");
      await act(async () => {});
      expect(document.activeElement).toBe(find);
    });

    it("the target is picked under the search as it is when the page lands", async () => {
      setup();
      const gate = deferred<never>();
      api.getBankTransactions.mockImplementation(async (opts) =>
        opts?.offset ? gate.promise : first(opts),
      );
      open();
      await screen.findByTestId("linked-cut");
      const find = screen.getByTestId("linked-find");
      // at the click the search hides both new rows
      fireEvent.change(find, { target: { value: "row 5" } });
      const button = screen.getByRole("button", { name: "Load more" });
      button.focus();
      fireEvent.click(button);
      fireEvent.change(find, { target: { value: "row 7000" } });
      await act(async () => {
        gate.resolve(kind("ignored", 7000, 2) as never);
      });
      await screen.findByTestId("linked-row-7000");
      await waitFor(() => expect(document.activeElement).toBe(screen.getByTestId("linked-row-7000")));
    });

    it("focus is placed once: a later render or search change does not move it again", async () => {
      setup();
      api.getBankTransactions.mockImplementation(async (opts) =>
        opts?.offset ? (kind("ignored", 7000, 2) as never) : first(opts),
      );
      const { view, props } = open();
      await screen.findByTestId("linked-cut");
      const button = screen.getByRole("button", { name: "Load more" });
      button.focus();
      fireEvent.click(button);
      await screen.findByTestId("linked-row-7001");
      await waitFor(() => expect(document.activeElement).toBe(screen.getByTestId("linked-row-7001")));
      (document.activeElement as HTMLElement).blur();
      fireEvent.change(screen.getByTestId("linked-find"), { target: { value: "row 7" } });
      view.rerender(<LinkedIgnoredSection version={0} {...props} locked />);
      await act(async () => {});
      expect(document.activeElement).toBe(document.body);
    });
  });

  it("a page that fails after the list reloaded says nothing on the new list", async () => {
    api.countBankTransactions.mockResolvedValue(1002 as never);
    api.getBankTransactions.mockImplementation(async (opts) =>
      (opts?.reconciledStatus === "manual" ? [] : kind("ignored", 5000, 1000)) as never,
    );
    const { view, props } = open();
    await screen.findByTestId("linked-cut");
    let fail!: (e: Error) => void;
    api.getBankTransactions.mockReturnValueOnce(
      new Promise((_, reject) => {
        fail = reject;
      }) as never,
    );
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    view.rerender(<LinkedIgnoredSection version={1} {...props} />);
    // let the reload land before the old page fails
    await act(async () => {
      await new Promise((r) => setTimeout(r, 50));
    });
    // the old page fails now, on a list it was not asked for
    await act(async () => {
      fail(new Error("down"));
    });
    expect(screen.queryByText("Could not load more. Try again.")).toBeNull();
  });
});
