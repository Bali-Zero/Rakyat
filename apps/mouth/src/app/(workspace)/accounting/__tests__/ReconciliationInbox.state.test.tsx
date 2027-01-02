import { Suspense } from "react";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  accountingApi,
  type AccountingPeriod,
  type MatchCandidate,
  type ReconciliationInboxItem,
} from "@/lib/api/workspace/accounting.api";
import { ReconciliationInbox } from "../_components/ReconciliationInbox";
import type { OpenedTransfer } from "../_components/OpenedTransfer";
import {
  AccountingPeriodContext,
  OCTOBER_PERIOD,
  SINCE_NOVEMBER,
} from "../_components/accountingPeriod";
import { candidate, inboxItem } from "./fixtures";

type PanelProps = Parameters<typeof OpenedTransfer>[0];
type Seen = {
  state: string;
  pick: number | null;
  group: string | null;
  candidates: number[] | null;
  loading: boolean;
  failed: boolean;
  epoch: number;
  notice: string | null;
  props: PanelProps;
};
const seen = vi.hoisted(() => ({
  renders: [] as unknown[],
  duringRender: null as null | ((props: unknown) => void),
  afterCommit: null as null | ((props: unknown) => void),
}));
const renders = () => seen.renders as Seen[];
const last = () => renders()[renders().length - 1];
const stateOf = (item: ReconciliationInboxItem) =>
  `${item.light}:${item.suggestion?.invoice_id ?? ""}:${item.applied_idr ?? 0}`;

const toast = vi.hoisted(() => ({ error: vi.fn(), success: vi.fn(), toast: vi.fn(), dismiss: vi.fn(), warning: vi.fn() }));
vi.mock("@/components/ui/toast", () => ({ useToast: () => toast }));
vi.mock("@/lib/logger");
vi.mock("@/lib/api/workspace/accounting.api", () => ({
  accountingApi: {
    getReconciliationInbox: vi.fn(),
    getMatchCandidates: vi.fn(),
    confirm: vi.fn(),
    getBankTransactions: vi.fn(),
    getDoneToday: vi.fn(),
    getSetAsideLabel: vi.fn(),
    getAgentChannel: vi.fn(),
    linkRecorded: vi.fn(),
    undoConfirmation: vi.fn(),
    ignoreTransaction: vi.fn(),
    setAsideTransaction: vi.fn(),
  },
}));
// The panel is replaced by a stand-in that keeps every set of props it is rendered with, so the
// render that comes before the page's effects is checked like any other.
vi.mock("../_components/OpenedTransfer", async (original) => {
  const real = await original<typeof import("../_components/OpenedTransfer")>();
  const { useEffect } = await import("react");
  return {
    ...real,
    OpenedTransfer: (props: PanelProps) => {
      // A child's effect runs after the page's layout effect and before the page's own effects:
      // the first moment a handler kept from the earlier state could be called in the new one.
      useEffect(() => {
        seen.afterCommit?.(props);
      });
      seen.renders.push({
        state: `${props.item.light}:${props.item.suggestion?.invoice_id ?? ""}:${props.item.applied_idr ?? 0}`,
        pick: props.pick?.candidate.invoice_id ?? null,
        group: props.pick?.group ?? null,
        candidates: props.candidates
          ? [...props.candidates.candidates, ...props.candidates.recorded_candidates].map(
              (row) => row.invoice_id,
            )
          : null,
        loading: props.loading,
        failed: props.failed,
        epoch: props.epoch ?? 0,
        notice: props.rowError,
        props,
      });
      seen.duringRender?.(props);
      return <div data-testid="cc-opened" />;
    },
  };
});

/** While set, the boundary around the page shows its fallback and React hides the page. */
const gate = { blocked: null as Promise<void> | null };
function Gate() {
  if (gate.blocked) throw gate.blocked;
  return null;
}

const api = vi.mocked(accountingApi);
const eleven = candidate({ invoice_id: 11, invoice_number: "INV-000000-00011", invoice_amount_idr: 500000 });
const twelve = candidate({ invoice_id: 12, invoice_number: "INV-000000-00012", invoice_amount_idr: 500000 });
const transfer = (over: Partial<ReconciliationInboxItem>) =>
  inboxItem({ txn_id: 1, amount_idr: 500000, ...over });
const answer = (open: MatchCandidate[], recorded: MatchCandidate[] = []) => ({
  txn_id: 1,
  transfer_amount_idr: 500000,
  candidates: open,
  recorded_candidates: recorded,
});

beforeEach(() => {
  vi.resetAllMocks();
  seen.renders.length = 0;
  seen.duringRender = null;
  seen.afterCommit = null;
  gate.blocked = null;
  api.getBankTransactions.mockResolvedValue([]);
  api.getDoneToday.mockResolvedValue({
    day: "2026-12-02",
    timezone: "Asia/Makassar",
    counts: { confirmed: 0, linked: 0, ignored: 0, total: 0 },
    items: [],
    truncated: false,
  } as never);
  api.getSetAsideLabel.mockResolvedValue(null);
});

/** Renders the page on `before`, then reloads it into `after`: same transfer, another state or the same. */
const reloadInto = async (
  before: ReconciliationInboxItem,
  after: ReconciliationInboxItem,
  first: ReturnType<typeof answer>,
  second: ReturnType<typeof answer>,
  settledPick: number | null,
) => {
  api.getReconciliationInbox.mockImplementation(async (_, period) =>
    period === OCTOBER_PERIOD ? [after] : [before],
  );
  api.getMatchCandidates.mockResolvedValueOnce(first as never).mockResolvedValue(second as never);
  const tree = (period: AccountingPeriod) => (
    <AccountingPeriodContext.Provider value={period}>
      <ReconciliationInbox
        onConfirmed={vi.fn()}
        doneVersion={0}
        onOpenCashout={vi.fn()}
        onOpenOutgoings={vi.fn()}
      />
    </AccountingPeriodContext.Provider>
  );
  const view = render(tree(SINCE_NOVEMBER));
  await waitFor(() => {
    const settled = last();
    expect(settled).toMatchObject({ state: stateOf(before), loading: false, pick: settledPick });
    expect(settled?.candidates).not.toBeNull();
  });
  const from = renders().length;
  view.rerender(tree(OCTOBER_PERIOD));
  await waitFor(() => expect(api.getReconciliationInbox).toHaveBeenCalledTimes(2));
  await act(async () => {});
  return { since: () => renders().slice(from) };
};

describe("the open transfer and the state its answer belongs to", () => {
  it.each([
    {
      name: "a ready transfer that now needs a choice",
      before: transfer({ light: "green", open_candidates: 1, suggestion: eleven }),
      after: transfer({ light: "yellow", open_candidates: 2 }),
      first: answer([eleven]),
      second: answer([eleven, twelve]),
      settled: 11,
      end: { pick: null, group: null, candidates: [11, 12] },
    },
    {
      name: "a suggested invoice that was marked paid by hand",
      before: transfer({ light: "green", open_candidates: 1, suggestion: eleven }),
      after: transfer({ light: "recorded", recorded_candidates: 1, suggestion: eleven }),
      first: answer([eleven]),
      second: answer([], [eleven]),
      settled: 11,
      end: { pick: 11, group: "recorded", candidates: [11] },
    },
    {
      name: "another suggested invoice",
      before: transfer({ light: "green", open_candidates: 1, suggestion: eleven }),
      after: transfer({ light: "green", open_candidates: 1, suggestion: twelve }),
      first: answer([eleven, twelve]),
      second: answer([twelve]),
      settled: 11,
      end: { pick: 12, group: "open", candidates: [12] },
    },
    {
      name: "a part of the transfer applied elsewhere",
      before: transfer({ light: "green", open_candidates: 1, suggestion: eleven, applied_idr: 0 }),
      after: transfer({ light: "green", open_candidates: 1, suggestion: eleven, applied_idr: 200000 }),
      first: answer([eleven]),
      second: answer([eleven, twelve]),
      settled: 11,
      end: { pick: 11, group: "open", candidates: [11, 12] },
    },
  ])("starts again on $name, and no render pairs the new state with the earlier answer", async ({ before, after, first, second, settled, end }) => {
    const { since } = await reloadInto(before, after, first, second, settled);
    await waitFor(() =>
      expect(last()).toMatchObject({ state: stateOf(after), loading: false, ...end }),
    );
    expect(api.getMatchCandidates).toHaveBeenCalledTimes(2);
    const inNewState = since().filter((row) => row.state === stateOf(after));
    expect(inNewState[0]).toMatchObject({ pick: null, candidates: null, loading: true, failed: false });
    const waiting = inNewState.slice(0, inNewState.findIndex((row) => !row.loading));
    expect(waiting.length).toBeGreaterThan(0);
    for (const row of waiting) expect(row).toMatchObject({ pick: null, candidates: null });
    for (const row of inNewState.filter((one) => !one.loading))
      expect(row.candidates).toEqual(end.candidates);
  });

  it("changes nothing when a reload brings the same state: no request, no reset, a hand pick kept", async () => {
    const same = () => transfer({ light: "yellow", open_candidates: 2 });
    const { since } = await reloadInto(same(), same(), answer([eleven, twelve]), answer([]), null);
    expect(api.getMatchCandidates).toHaveBeenCalledTimes(1);
    for (const row of since())
      expect(row).toMatchObject({ loading: false, candidates: [11, 12], pick: null });
    // a reload that is no undo of this tab moves no epoch
    expect(new Set(renders().map((row) => row.epoch))).toEqual(new Set([0]));
    const panel = last().props;
    act(() => panel.onPick({ txnId: 1, group: "open", candidate: twelve }));
    expect(last()).toMatchObject({ pick: 12, group: "open" });
  });

  it("keeps a hand pick across a reload of the same state and drops it when the state changes", async () => {
    const before = transfer({ light: "yellow", open_candidates: 2 });
    api.getReconciliationInbox.mockImplementation(async (_, period) =>
      period === OCTOBER_PERIOD
        ? [transfer({ light: "yellow", open_candidates: 2, applied_idr: 100000 })]
        : [before],
    );
    api.getMatchCandidates.mockResolvedValue(answer([eleven, twelve]) as never);
    const tree = (period: AccountingPeriod) => (
      <AccountingPeriodContext.Provider value={period}>
        <ReconciliationInbox onConfirmed={vi.fn()} doneVersion={0} onOpenCashout={vi.fn()} onOpenOutgoings={vi.fn()} />
      </AccountingPeriodContext.Provider>
    );
    const view = render(tree(SINCE_NOVEMBER));
    await waitFor(() => expect(last()).toMatchObject({ loading: false, candidates: [11, 12] }));
    act(() => last().props.onPick({ txnId: 1, group: "open", candidate: twelve }));
    expect(last()).toMatchObject({ pick: 12 });
    view.rerender(tree(SINCE_NOVEMBER));
    expect(last()).toMatchObject({ pick: 12, loading: false });
    view.rerender(tree(OCTOBER_PERIOD));
    await waitFor(() =>
      expect(last()).toMatchObject({ state: "yellow::100000", loading: false, pick: null, candidates: [11, 12] }),
    );
    expect(api.getMatchCandidates).toHaveBeenCalledTimes(2);
  });

  it("does nothing for a pick or a retry kept from the earlier state", async () => {
    const before = transfer({ light: "green", open_candidates: 1, suggestion: eleven });
    await reloadInto(
      before,
      transfer({ light: "yellow", open_candidates: 2 }),
      answer([eleven]),
      answer([eleven, twelve]),
      11,
    );
    await waitFor(() =>
      expect(last()).toMatchObject({ state: "yellow::0", loading: false, pick: null }),
    );
    const earlier = renders().find((row) => row.state === stateOf(before) && row.pick === 11)!.props;
    act(() => earlier.onPick({ txnId: 1, group: "open", candidate: eleven }));
    act(() => earlier.onRetry());
    await act(async () => {});
    expect(last()).toMatchObject({ state: "yellow::0", loading: false, pick: null, candidates: [11, 12] });
    expect(api.getMatchCandidates).toHaveBeenCalledTimes(2);
  });

  it("does not carry a failed read into the new state", async () => {
    const before = transfer({ light: "yellow", open_candidates: 1 });
    const after = transfer({ light: "green", open_candidates: 1, suggestion: eleven });
    api.getReconciliationInbox.mockImplementation(async (_, period) =>
      period === OCTOBER_PERIOD ? [after] : [before],
    );
    api.getMatchCandidates.mockRejectedValueOnce(new Error("no answer")).mockResolvedValue(answer([eleven]) as never);
    const tree = (period: AccountingPeriod) => (
      <AccountingPeriodContext.Provider value={period}>
        <ReconciliationInbox onConfirmed={vi.fn()} doneVersion={0} onOpenCashout={vi.fn()} onOpenOutgoings={vi.fn()} />
      </AccountingPeriodContext.Provider>
    );
    const view = render(tree(SINCE_NOVEMBER));
    await waitFor(() => expect(last()).toMatchObject({ failed: true, loading: false }));
    const from = renders().length;
    view.rerender(tree(OCTOBER_PERIOD));
    await waitFor(() =>
      expect(last()).toMatchObject({ state: stateOf(after), loading: false, pick: 11, failed: false }),
    );
    const inNewState = renders().slice(from).filter((row) => row.state === stateOf(after));
    expect(inNewState[0]).toMatchObject({ failed: false, loading: true, pick: null, candidates: null });
  });

  it("shows loading from the first render when the accountant comes back from Done today", async () => {
    api.getReconciliationInbox.mockResolvedValue([
      transfer({ light: "green", open_candidates: 1, suggestion: eleven }),
    ]);
    api.getMatchCandidates.mockResolvedValue(answer([eleven]) as never);
    render(
      <AccountingPeriodContext.Provider value={SINCE_NOVEMBER}>
        <ReconciliationInbox onConfirmed={vi.fn()} doneVersion={0} onOpenCashout={vi.fn()} onOpenOutgoings={vi.fn()} />
      </AccountingPeriodContext.Provider>,
    );
    await waitFor(() => expect(last()).toMatchObject({ loading: false, pick: 11 }));
    fireEvent.click(await screen.findByTestId("cc-tab-done"));
    const from = renders().length;
    fireEvent.click(screen.getByTestId("cc-tab-todo"));
    expect(renders()[from]).toMatchObject({ loading: true, pick: null, candidates: null });
    await waitFor(() => expect(last()).toMatchObject({ loading: false, pick: 11, candidates: [11] }));
    expect(api.getMatchCandidates).toHaveBeenCalledTimes(2);
  });

  // What the page hands the panel. A function it starts something with is bound to the state
  // it was rendered for; the rest is declared here with its reason.
  const STARTS = [
    "exclusive",
    "onChooseAnother",
    "onClassify",
    "onLink",
    "onPick",
    "onRetry",
    "onSkip",
  ] as const;
  const NOT_BOUND = [
    "isFree", // reads the write lock, starts nothing
    "onConfirmed", // reports the end of a write that started in its own state
    "onInvoiceChanged", // reports its refusal: the page refreshes whatever state is on screen
    "onUndo", // the toast's way back: it outlives the panel's state by design
  ];
  const second = () =>
    inboxItem({ txn_id: 2, amount_idr: 500000, light: "yellow", open_candidates: 1 });
  const startsOf = (panel: PanelProps, write: () => Promise<unknown>) => ({
    exclusive: () => panel.exclusive(write),
    onChooseAnother: () => panel.onChooseAnother(),
    onClassify: () => panel.onClassify("Bank interest or other", false),
    onLink: () => panel.onLink(),
    onPick: () => panel.onPick({ txnId: 1, group: "open", candidate: eleven }),
    onRetry: () => panel.onRetry(),
    onSkip: () => panel.onSkip(),
  });
  const tree = (period: AccountingPeriod) => (
    <AccountingPeriodContext.Provider value={period}>
      <ReconciliationInbox onConfirmed={vi.fn()} doneVersion={0} onOpenCashout={vi.fn()} onOpenOutgoings={vi.fn()} />
    </AccountingPeriodContext.Provider>
  );
  const row = (group: "open" | "recorded", suggestion: MatchCandidate) =>
    group === "open"
      ? transfer({ light: "green", open_candidates: 1, suggestion })
      : transfer({ light: "recorded", recorded_candidates: 1, suggestion });
  const read = (group: "open" | "recorded", rows: MatchCandidate[]) =>
    group === "open" ? answer(rows) : answer([], rows);

  it("every function the page hands the panel is a start bound to its state or a declared exception", async () => {
    api.getReconciliationInbox.mockResolvedValue([row("open", eleven)]);
    api.getMatchCandidates.mockResolvedValue(answer([eleven]) as never);
    render(tree(SINCE_NOVEMBER));
    await waitFor(() => expect(last()).toMatchObject({ loading: false, pick: 11 }));
    const functions = Object.entries(last().props)
      .filter(([, value]) => typeof value === "function")
      .map(([name]) => name)
      .sort();
    expect(functions).toEqual([...STARTS, ...NOT_BOUND].sort());
  });

  it.each(["open", "recorded"] as const)(
    "a start kept from the earlier state does nothing, in the commit of the new state and after it (%s pick)",
    async (group) => {
      const before = row(group, eleven);
      const after = row(group, twelve);
      let reloaded = false;
      api.getReconciliationInbox.mockImplementation(async (_, period) => {
        if (period !== OCTOBER_PERIOD) return [before, second()];
        reloaded = true;
        return [after, second()];
      });
      api.getMatchCandidates.mockImplementation(
        async (id) => ({ ...read(group, reloaded ? [twelve] : [eleven]), txn_id: id }) as never,
      );
      const write = vi.fn(async () => undefined);
      let kept: PanelProps | null = null;
      const early: unknown[] = [];
      seen.afterCommit = (props) => {
        const panel = props as PanelProps;
        if (!kept || early.length || stateOf(panel.item) !== stateOf(after)) return;
        const starts = startsOf(kept, write);
        for (const name of STARTS) early.push(starts[name]());
      };
      const view = render(tree(SINCE_NOVEMBER));
      await waitFor(() =>
        expect(last()).toMatchObject({ state: stateOf(before), loading: false, pick: 11, group }),
      );
      kept = last().props;
      view.rerender(tree(OCTOBER_PERIOD));
      await waitFor(() =>
        expect(last()).toMatchObject({ state: stateOf(after), loading: false, pick: 12, group }),
      );
      expect(early).toHaveLength(STARTS.length);
      const shownPick = last().props.pick;
      const starts = startsOf(kept, write);
      const late = STARTS.map((name) => starts[name]());
      await act(async () => {
        await Promise.all([...early, ...late]);
      });

      expect(write).not.toHaveBeenCalled();
      expect(api.linkRecorded).not.toHaveBeenCalled();
      expect(api.ignoreTransaction).not.toHaveBeenCalled();
      expect(api.getMatchCandidates.mock.calls.filter(([id]) => id === 1)).toHaveLength(2);
      expect(last()).toMatchObject({
        state: stateOf(after),
        loading: false,
        failed: false,
        pick: 12,
        group,
      });
      expect(last().props.item.txn_id).toBe(1);
      expect(last().props.pair).toBe(true);
      expect(last().props.pick).toBe(shownPick);
    },
  );

  const settled = (state: string, pick: number, group: string) =>
    waitFor(() => expect(last()).toMatchObject({ state, loading: false, pick, group }));
  /** Every start `kept` holds, called now. */
  const callAll = (kept: PanelProps, write: () => Promise<unknown>) => {
    const starts = startsOf(kept, write);
    return STARTS.map((name) => starts[name]());
  };
  const nothingStarted = (write: () => Promise<unknown>, readsOfTheTransfer: number) => {
    expect(write).not.toHaveBeenCalled();
    expect(api.linkRecorded).not.toHaveBeenCalled();
    expect(api.ignoreTransaction).not.toHaveBeenCalled();
    expect(api.getMatchCandidates.mock.calls.filter(([id]) => id === 1)).toHaveLength(
      readsOfTheTransfer,
    );
  };

  it.each(["open", "recorded"] as const)(
    "a start kept from an earlier visit does nothing when the same state is shown again (%s pick)",
    async (group) => {
      const before = row(group, eleven);
      const after = row(group, twelve);
      let shown: "before" | "after" = "before";
      api.getReconciliationInbox.mockImplementation(async (_, period) => {
        shown = period === OCTOBER_PERIOD ? "after" : "before";
        return [shown === "after" ? after : before, second()];
      });
      // every read answers with objects of its own, as the server does
      api.getMatchCandidates.mockImplementation(
        async (id) =>
          ({ ...read(group, [shown === "after" ? { ...twelve } : { ...eleven }]), txn_id: id }) as never,
      );
      const write = vi.fn(async () => undefined);
      const view = render(tree(SINCE_NOVEMBER));
      await settled(stateOf(before), 11, group);
      const kept = last().props;
      view.rerender(tree(OCTOBER_PERIOD));
      await settled(stateOf(after), 12, group);

      const early: unknown[] = [];
      seen.afterCommit = (props) => {
        const panel = props as PanelProps;
        if (early.length || stateOf(panel.item) !== stateOf(before)) return;
        early.push(...callAll(kept, write));
      };
      view.rerender(tree(SINCE_NOVEMBER));
      await settled(stateOf(before), 11, group);
      expect(early).toHaveLength(STARTS.length);
      const shownPick = last().props.pick;
      const late = callAll(kept, write);
      await act(async () => {
        await Promise.all([...early, ...late]);
      });

      nothingStarted(write, 3);
      expect(last()).toMatchObject({ state: stateOf(before), loading: false, pick: 11, group });
      expect(last().props.item.txn_id).toBe(1);
      expect(last().props.pair).toBe(true);
      expect(last().props.pick).toBe(shownPick);
    },
  );

  it.each(["open", "recorded"] as const)(
    "a start kept from before Done today does nothing there, and nothing after she comes back (%s pick)",
    async (group) => {
      const item = row(group, eleven);
      api.getReconciliationInbox.mockResolvedValue([item, second()]);
      api.getMatchCandidates.mockImplementation(
        async (id) => ({ ...read(group, [{ ...eleven }]), txn_id: id }) as never,
      );
      const write = vi.fn(async () => undefined);
      render(tree(SINCE_NOVEMBER));
      await settled(stateOf(item), 11, group);
      const kept = last().props;

      fireEvent.click(await screen.findByTestId("cc-tab-done"));
      expect(screen.queryByTestId("cc-opened")).toBeNull();
      const away = callAll(kept, write);
      await act(async () => {
        await Promise.all(away);
      });
      nothingStarted(write, 1);
      expect(screen.queryByTestId("cc-opened")).toBeNull();

      fireEvent.click(screen.getByTestId("cc-tab-todo"));
      await settled(stateOf(item), 11, group);
      const shownPick = last().props.pick;
      const back = callAll(kept, write);
      await act(async () => {
        await Promise.all(back);
      });
      nothingStarted(write, 2);
      expect(last().props.item.txn_id).toBe(1);
      expect(last().props.pair).toBe(true);
      expect(last().props.pick).toBe(shownPick);
    },
  );

  it.each(["open", "recorded"] as const)(
    "a start kept from a page that left the screen does nothing (%s pick)",
    async (group) => {
      const item = row(group, eleven);
      api.getReconciliationInbox.mockResolvedValue([item, second()]);
      api.getMatchCandidates.mockImplementation(
        async (id) => ({ ...read(group, [eleven]), txn_id: id }) as never,
      );
      const write = vi.fn(async () => undefined);
      const view = render(tree(SINCE_NOVEMBER));
      await settled(stateOf(item), 11, group);
      const kept = last().props;
      view.unmount();
      const gone = callAll(kept, write);
      await act(async () => {
        await Promise.all(gone);
      });
      nothingStarted(write, 1);
    },
  );

  it.each(["open", "recorded"] as const)(
    "a start kept from before React hid the page does nothing while it is hidden, and nothing after it is shown again (%s pick)",
    async (group) => {
      const item = row(group, eleven);
      api.getReconciliationInbox.mockResolvedValue([item, second()]);
      api.getMatchCandidates.mockImplementation(
        async (id) => ({ ...read(group, [eleven]), txn_id: id }) as never,
      );
      const write = vi.fn(async () => undefined);
      const hidable = () => (
        <Suspense fallback={<i data-testid="hidden" />}>
          {tree(SINCE_NOVEMBER)}
          <Gate />
        </Suspense>
      );
      const view = render(hidable());
      await settled(stateOf(item), 11, group);
      const kept = last().props;

      let release = () => {};
      gate.blocked = new Promise<void>((resolve) => {
        release = resolve;
      });
      view.rerender(hidable());
      expect(screen.getByTestId("hidden")).toBeInTheDocument();
      const away = callAll(kept, write);
      await act(async () => {
        await Promise.all(away);
      });
      nothingStarted(write, 1);

      gate.blocked = null;
      await act(async () => {
        release();
      });
      expect(screen.queryByTestId("hidden")).toBeNull();
      await settled(stateOf(item), 11, group);
      const shownPick = last().props.pick;
      const back = callAll(kept, write);
      await act(async () => {
        await Promise.all(back);
      });
      nothingStarted(write, 1);
      expect(last().props.item.txn_id).toBe(1);
      expect(last().props.pair).toBe(true);
      expect(last().props.pick).toBe(shownPick);

      // and the page shown again takes what its own panel asks
      act(() => last().props.onChooseAnother());
      expect(last().props.pair).toBe(false);
      act(() => last().props.onSkip());
      expect(last().props.item.txn_id).toBe(2);
      await waitFor(() => expect(last()).toMatchObject({ loading: false }));
    },
  );

  it("control: each start asked from the state on screen is taken", async () => {
    api.getReconciliationInbox.mockResolvedValue([row("open", eleven), second()]);
    api.getMatchCandidates.mockImplementation(
      async (id) => ({ ...answer([eleven, twelve]), txn_id: id }) as never,
    );
    api.ignoreTransaction.mockResolvedValue({} as never);
    render(tree(SINCE_NOVEMBER));
    await waitFor(() => expect(last()).toMatchObject({ loading: false, pick: 11 }));

    const write = vi.fn(async () => undefined);
    await act(async () => {
      await last().props.exclusive(write);
    });
    expect(write).toHaveBeenCalledTimes(1);

    act(() => last().props.onPick({ txnId: 1, group: "open", candidate: twelve }));
    expect(last()).toMatchObject({ pick: 12 });

    act(() => last().props.onRetry());
    await waitFor(() =>
      expect(api.getMatchCandidates.mock.calls.filter(([id]) => id === 1)).toHaveLength(2),
    );
    await waitFor(() => expect(last()).toMatchObject({ loading: false, pick: 11 }));

    expect(last().props.pair).toBe(true);
    act(() => last().props.onChooseAnother());
    expect(last().props.pair).toBe(false);

    act(() => last().props.onSkip());
    expect(last().props.item.txn_id).toBe(2);
    await waitFor(() => expect(last()).toMatchObject({ loading: false }));

    await act(async () => {
      last().props.onClassify("Bank interest or other", false);
    });
    await waitFor(() =>
      expect(api.ignoreTransaction).toHaveBeenCalledWith({
        bank_txn_id: 2,
        reason: "Bank interest or other",
      }),
    );
  });

  it("control: a link asked from the state on screen is taken", async () => {
    api.getReconciliationInbox.mockResolvedValue([row("recorded", eleven), second()]);
    api.getMatchCandidates.mockImplementation(
      async (id) => ({ ...answer([], [eleven]), txn_id: id }) as never,
    );
    api.linkRecorded.mockResolvedValue({} as never);
    render(tree(SINCE_NOVEMBER));
    await waitFor(() =>
      expect(last()).toMatchObject({ loading: false, pick: 11, group: "recorded" }),
    );
    await act(async () => {
      last().props.onLink();
    });
    await waitFor(() =>
      expect(api.linkRecorded).toHaveBeenCalledWith({
        bank_txn_id: 1,
        practice_id: eleven.practice_id,
        invoice_id: 11,
      }),
    );
  });

  it.each([true, false])(
    "a link answered %s sends that answer to the 'payment received' question",
    async (reply) => {
      api.getReconciliationInbox.mockResolvedValue([row("recorded", eleven), second()]);
      api.getMatchCandidates.mockImplementation(
        async (id) => ({ ...answer([], [eleven]), txn_id: id }) as never,
      );
      api.linkRecorded.mockResolvedValue({} as never);
      render(tree(SINCE_NOVEMBER));
      await waitFor(() =>
        expect(last()).toMatchObject({ loading: false, pick: 11, group: "recorded" }),
      );
      await act(async () => {
        last().props.onLink(reply);
      });
      await waitFor(() =>
        expect(api.linkRecorded).toHaveBeenCalledWith({
          bank_txn_id: 1,
          practice_id: eleven.practice_id,
          invoice_id: 11,
          send_emails: reply,
        }),
      );
    },
  );

  const page = () => (
    <AccountingPeriodContext.Provider value={SINCE_NOVEMBER}>
      <ReconciliationInbox onConfirmed={vi.fn()} doneVersion={0} onOpenCashout={vi.fn()} onOpenOutgoings={vi.fn()} />
    </AccountingPeriodContext.Provider>
  );

  it("starts the open transfer again after an Undo in this tab: no candidates and no pick in its first render, and a write kept from before is refused", async () => {
    api.getReconciliationInbox.mockResolvedValue([transfer({ light: "yellow", open_candidates: 2 })]);
    api.getMatchCandidates
      .mockResolvedValueOnce(answer([eleven]) as never)
      .mockResolvedValue(answer([eleven, twelve]) as never);
    api.undoConfirmation.mockResolvedValue({} as never);
    render(page());
    await waitFor(() => expect(last()).toMatchObject({ loading: false, candidates: [11] }));
    act(() => last().props.onPick({ txnId: 1, group: "open", candidate: eleven }));
    expect(last()).toMatchObject({ pick: 11, epoch: 0 });
    const earlier = last().props;
    await act(async () => {
      await earlier.onUndo?.();
    });
    expect(api.undoConfirmation).toHaveBeenCalledWith(1);
    const after = renders().filter((row) => row.epoch !== 0);
    expect(after[0]).toMatchObject({ state: "yellow::0", loading: true, candidates: null, pick: null });
    await waitFor(() =>
      expect(last()).toMatchObject({ loading: false, candidates: [11, 12], pick: null }),
    );
    expect(api.getMatchCandidates).toHaveBeenCalledTimes(2);
    const write = vi.fn(async () => undefined);
    expect(await earlier.exclusive(write)).toBe(false);
    expect(write).not.toHaveBeenCalled();
  });

  it("after a refusal that says the invoice changed: the list and the candidates are read again, and the notice stays", async () => {
    api.getReconciliationInbox.mockResolvedValue([
      transfer({ light: "green", open_candidates: 1, suggestion: eleven }),
    ]);
    api.getMatchCandidates
      .mockResolvedValueOnce(answer([eleven]) as never)
      .mockResolvedValue(answer([eleven, twelve]) as never);
    render(page());
    await waitFor(() => expect(last()).toMatchObject({ loading: false, pick: 11 }));
    act(() => last().props.onInvoiceChanged?.("The notice.", 11));
    const after = renders().filter((row) => row.epoch !== 0);
    expect(after[0]).toMatchObject({ loading: true, candidates: null, pick: null, notice: "The notice." });
    await waitFor(() =>
      expect(last()).toMatchObject({ loading: false, candidates: [11, 12], pick: 11, notice: "The notice." }),
    );
    // the refused confirmation was for the row's own suggestion: it is offered again as before
    expect(last().props.pair).toBe(true);
    expect(api.getMatchCandidates).toHaveBeenCalledTimes(2);
    expect(api.getReconciliationInbox).toHaveBeenCalledTimes(2);
  });

  it("after a refusal of an invoice she chose herself, the row's suggestion is not picked in its place", async () => {
    api.getReconciliationInbox.mockResolvedValue([
      transfer({ light: "green", open_candidates: 2, suggestion: eleven }),
    ]);
    api.getMatchCandidates.mockResolvedValue(answer([eleven, twelve]) as never);
    render(page());
    await waitFor(() => expect(last()).toMatchObject({ loading: false, pick: 11 }));
    expect(last().props.pair).toBe(true);
    act(() => last().props.onPick({ txnId: 1, group: "open", candidate: twelve }));
    expect(last()).toMatchObject({ pick: 12 });

    act(() => last().props.onInvoiceChanged?.("The notice.", 12));
    await waitFor(() =>
      expect(last()).toMatchObject({ loading: false, candidates: [11, 12], notice: "The notice." }),
    );
    // the invoices are shown with none picked: no write can go out until she picks
    expect(last()).toMatchObject({ pick: null });
    expect(last().props.pair).toBe(false);
    const write = vi.fn(async () => undefined);
    expect(await last().props.exclusive(write)).toBe(false);
    expect(write).not.toHaveBeenCalled();

    // a later read of the same transfer's candidates keeps it so
    act(() => last().props.onRetry());
    await waitFor(() => expect(api.getMatchCandidates).toHaveBeenCalledTimes(3));
    await waitFor(() => expect(last()).toMatchObject({ loading: false, pick: null }));
    expect(last().props.pair).toBe(false);

    // her own pick is taken as any pick is
    act(() => last().props.onPick({ txnId: 1, group: "open", candidate: twelve }));
    expect(last()).toMatchObject({ pick: 12, notice: null });

    // once a write on the transfer goes through, the mark ends: applied in part, the transfer
    // comes back in another state and its suggestion is picked as on any row
    api.getReconciliationInbox.mockResolvedValue([
      transfer({ light: "green", open_candidates: 2, suggestion: eleven, applied_idr: 100000 }),
    ]);
    await act(async () => {
      await last().props.exclusive(write);
      last().props.onConfirmed();
    });
    expect(write).toHaveBeenCalledTimes(1);
    await waitFor(() =>
      expect(last()).toMatchObject({ state: "green:11:100000", loading: false, pick: 11 }),
    );
    expect(last().props.pair).toBe(true);
  });

  it.each([
    {
      name: "another invoice to confirm",
      after: transfer({ light: "green", open_candidates: 2, suggestion: twelve }),
      second: answer([eleven, twelve]),
      hers: { txnId: 1, group: "open" as const, candidate: twelve },
    },
    {
      name: "the same invoice, now marked paid by hand, to link",
      after: transfer({ light: "recorded", open_candidates: 1, recorded_candidates: 1, suggestion: eleven }),
      second: answer([twelve], [eleven]),
      hers: { txnId: 1, group: "recorded" as const, candidate: eleven },
    },
  ])(
    "after a refusal of the row's own suggestion, a row that comes back suggesting $name has none picked",
    async ({ after, second, hers }) => {
      api.getReconciliationInbox
        .mockResolvedValueOnce([transfer({ light: "green", open_candidates: 2, suggestion: eleven })])
        .mockResolvedValue([after]);
      api.getMatchCandidates
        .mockResolvedValueOnce(answer([eleven, twelve]) as never)
        .mockResolvedValue(second as never);
      render(page());
      await waitFor(() => expect(last()).toMatchObject({ loading: false, pick: 11 }));

      act(() => last().props.onInvoiceChanged?.("The notice.", 11));
      await waitFor(() =>
        expect(last()).toMatchObject({
          state: `${after.light}:${after.suggestion?.invoice_id}:0`,
          loading: false,
          notice: "The notice.",
        }),
      );
      expect(last()?.candidates).not.toBeNull();
      expect(last()).toMatchObject({ pick: null });
      expect(last().props.pair).toBe(false);
      const write = vi.fn(async () => undefined);
      expect(await last().props.exclusive(write)).toBe(false);
      expect(write).not.toHaveBeenCalled();

      // she picks what the row now suggests: her pick, and the invoices stay on screen
      act(() => last().props.onPick(hers));
      expect(last()).toMatchObject({ pick: hers.candidate.invoice_id, group: hers.group });
      expect(last().props.pair).toBe(false);
    },
  );

  it("after a refusal of an invoice she chose, a row that comes back suggesting that invoice has it picked", async () => {
    api.getReconciliationInbox
      .mockResolvedValueOnce([transfer({ light: "green", open_candidates: 2, suggestion: eleven })])
      .mockResolvedValue([transfer({ light: "green", open_candidates: 2, suggestion: twelve })]);
    api.getMatchCandidates.mockResolvedValue(answer([eleven, twelve]) as never);
    render(page());
    await waitFor(() => expect(last()).toMatchObject({ loading: false, pick: 11 }));
    act(() => last().props.onPick({ txnId: 1, group: "open", candidate: twelve }));

    act(() => last().props.onInvoiceChanged?.("The notice.", 12));
    await waitFor(() =>
      expect(last()).toMatchObject({ state: "green:12:0", loading: false, pick: 12 }),
    );
    expect(last().props.pair).toBe(true);
  });

  describe("two transfers, the first refused for an invoice she chose herself", () => {
    const first = transfer({ light: "green", open_candidates: 2, suggestion: eleven });
    const second = transfer({ txn_id: 2, light: "green", open_candidates: 2, suggestion: eleven });
    /** She chooses twelve on the first transfer, it is refused, and she skips to the second. */
    const refusedThenSkipped = async () => {
      api.getReconciliationInbox.mockResolvedValue([first, second]);
      api.getMatchCandidates.mockImplementation(
        async (id) => ({ ...answer([eleven, twelve]), txn_id: id }) as never,
      );
      render(page());
      await waitFor(() => expect(last()).toMatchObject({ loading: false, pick: 11 }));
      act(() => last().props.onPick({ txnId: 1, group: "open", candidate: twelve }));
      act(() => last().props.onInvoiceChanged?.("The notice.", 12));
      await waitFor(() => expect(api.getMatchCandidates).toHaveBeenCalledTimes(2));
      await waitFor(() => expect(last()).toMatchObject({ loading: false, pick: null }));
      act(() => last().props.onSkip());
      await waitFor(() => expect(api.getMatchCandidates).toHaveBeenCalledTimes(3));
      await waitFor(() => expect(last()).toMatchObject({ loading: false, pick: 11 }));
      expect(last().props.item.txn_id).toBe(2);
    };
    const backOnTheFirst = async (reads: number) => {
      await waitFor(() => expect(api.getMatchCandidates).toHaveBeenCalledTimes(reads));
      await waitFor(() => expect(last()).toMatchObject({ loading: false, candidates: [11, 12] }));
      expect(last().props.item.txn_id).toBe(1);
    };

    it.each([
      { name: "of an invoice she chose there too", refused: 12, left: null },
      { name: "of that transfer's own suggestion", refused: 11, left: 11 },
    ])(
      "a refusal on the second, $name, does not bring the suggestion back on the first",
      async ({ refused, left }) => {
        await refusedThenSkipped();
        if (refused === 12)
          act(() => last().props.onPick({ txnId: 2, group: "open", candidate: twelve }));
        act(() => last().props.onInvoiceChanged?.("The notice.", refused));
        await waitFor(() => expect(api.getMatchCandidates).toHaveBeenCalledTimes(4));
        await waitFor(() => expect(last()).toMatchObject({ loading: false, pick: left }));
        expect(last().props.item.txn_id).toBe(2);

        act(() => last().props.onSkip());
        await backOnTheFirst(5);
        expect(last()).toMatchObject({ pick: null });
        expect(last().props.pair).toBe(false);
      },
    );

    it("a write on the second leaves the first as it was; the suggestion she then picks herself comes back picked when refused", async () => {
      await refusedThenSkipped();
      api.getReconciliationInbox.mockResolvedValue([first]);
      const write = vi.fn(async () => undefined);
      await act(async () => {
        await last().props.exclusive(write);
        last().props.onConfirmed();
      });
      expect(write).toHaveBeenCalledTimes(1);
      await backOnTheFirst(4);
      expect(last()).toMatchObject({ pick: null });
      expect(last().props.pair).toBe(false);

      // she picks the suggestion herself, in the table that stays open, and that confirmation is
      // refused too: the refused invoice is the row's suggestion, so it is offered again
      act(() => last().props.onPick({ txnId: 1, group: "open", candidate: eleven }));
      expect(last()).toMatchObject({ pick: 11 });
      expect(last().props.pair).toBe(false);
      act(() => last().props.onInvoiceChanged?.("The notice.", 11));
      await backOnTheFirst(5);
      expect(last()).toMatchObject({ pick: 11 });
      expect(last().props.pair).toBe(true);
    });
  });

  it("an attempt the write lock refuses does not clear the notice an earlier one left", async () => {
    api.getReconciliationInbox.mockResolvedValue([
      transfer({ light: "green", open_candidates: 1, suggestion: eleven }),
    ]);
    api.getMatchCandidates.mockResolvedValue(answer([eleven]) as never);
    // another write of this tab holds the lock: an undo that has not answered yet
    api.undoConfirmation.mockImplementation(() => new Promise(() => {}));
    render(page());
    await waitFor(() => expect(last()).toMatchObject({ loading: false, pick: 11 }));
    act(() => last().props.onInvoiceChanged?.("The notice.", 11));
    await waitFor(() =>
      expect(last()).toMatchObject({ loading: false, pick: 11, notice: "The notice." }),
    );
    const panel = last().props;
    const write = vi.fn(async () => undefined);
    let taken: unknown;
    await act(async () => {
      void panel.onUndo?.();
      taken = await panel.exclusive(write);
    });
    expect(api.undoConfirmation).toHaveBeenCalledWith(1);
    expect(taken).toBe(false);
    expect(write).not.toHaveBeenCalled();
    expect(last()).toMatchObject({ notice: "The notice." });
  });

  it("refuses a confirmation started from the render that still holds the earlier pick", async () => {
    const write = vi.fn(async () => undefined);
    const results: Promise<unknown>[] = [];
    const after = transfer({ light: "yellow", open_candidates: 2 });
    seen.duringRender = (props) => {
      const panel = props as PanelProps;
      if (stateOf(panel.item) === stateOf(after) && results.length === 0)
        results.push(panel.exclusive(write));
    };
    await reloadInto(
      transfer({ light: "green", open_candidates: 1, suggestion: eleven }),
      after,
      answer([eleven]),
      answer([eleven, twelve]),
      11,
    );
    await waitFor(() => expect(results).toHaveLength(1));
    expect(await results[0]).toBe(false);
    expect(write).not.toHaveBeenCalled();
  });

  it("refuses a link started from the render that still holds the earlier recorded pick", async () => {
    let asked = false;
    const after = transfer({ light: "recorded", recorded_candidates: 1, suggestion: twelve });
    seen.duringRender = (props) => {
      const panel = props as PanelProps;
      if (stateOf(panel.item) === stateOf(after) && !asked) {
        asked = true;
        panel.onLink();
      }
    };
    await reloadInto(
      transfer({ light: "recorded", recorded_candidates: 1, suggestion: eleven }),
      after,
      answer([], [eleven]),
      answer([], [twelve]),
      11,
    );
    await waitFor(() => expect(last()).toMatchObject({ pick: 12, group: "recorded", loading: false }));
    expect(asked).toBe(true);
    expect(api.linkRecorded).not.toHaveBeenCalled();
  });
  describe("the refused invoice, kept for its transfer until a write on it goes through", () => {
    const thirteen = candidate({ invoice_id: 13, invoice_number: "INV-000000-00013", invoice_amount_idr: 500000 });
    const green = (over: Partial<ReconciliationInboxItem> = {}) =>
      transfer({ light: "green", open_candidates: 2, suggestion: eleven, ...over });
    const toLink = () => transfer({ light: "recorded", open_candidates: 1, recorded_candidates: 1, suggestion: eleven });
    /** Opens the green row, picks twelve and has its confirmation refused because the invoice changed. */
    const refuseTwelve = async () => {
      render(page());
      await waitFor(() => expect(last()).toMatchObject({ loading: false, pick: 11 }));
      act(() => last().props.onPick({ txnId: 1, group: "open", candidate: twelve }));
      act(() => last().props.onInvoiceChanged?.("N.", 12));
      await waitFor(() => expect(last()).toMatchObject({ epoch: 1, loading: false, notice: "N.", pick: null }));
    };

    it("a row with no suggestion, her pick refused, comes back suggesting another invoice: none is picked", async () => {
      api.getReconciliationInbox
        .mockResolvedValueOnce([transfer({ light: "yellow", open_candidates: 2 })])
        .mockResolvedValue([green()]);
      api.getMatchCandidates.mockResolvedValue(answer([eleven, twelve]) as never);
      render(page());
      await waitFor(() => expect(last()).toMatchObject({ loading: false, candidates: [11, 12], pick: null }));
      act(() => last().props.onPick({ txnId: 1, group: "open", candidate: twelve }));
      expect(last()).toMatchObject({ pick: 12 });
      act(() => last().props.onInvoiceChanged?.("N.", 12));
      await waitFor(() =>
        expect(last()).toMatchObject({ state: "green:11:0", loading: false, candidates: [11, 12], notice: "N." }),
      );
      expect(last()).toMatchObject({ pick: null });
      expect(last().props.pair).toBe(false);
      const write = vi.fn(async () => undefined);
      expect(await last().props.exclusive(write)).toBe(false);
      expect(write).not.toHaveBeenCalled();
      act(() => last().props.onPick({ txnId: 1, group: "open", candidate: eleven }));
      expect(last()).toMatchObject({ pick: 11 });
      expect(last().props.pair).toBe(false);
    });

    it("a refusal that starts on a row to link: none is picked and nothing is linked until she picks", async () => {
      api.getReconciliationInbox.mockResolvedValue([toLink()]);
      api.getMatchCandidates.mockResolvedValue(answer([twelve], [eleven]) as never);
      render(page());
      await waitFor(() => expect(last()).toMatchObject({ loading: false, pick: 11, group: "recorded" }));
      expect(last().props.pair).toBe(true);
      act(() => last().props.onChooseAnother());
      act(() => last().props.onPick({ txnId: 1, group: "open", candidate: twelve }));
      expect(last()).toMatchObject({ pick: 12, group: "open" });
      act(() => last().props.onInvoiceChanged?.("N.", 12));
      await waitFor(() => expect(last()).toMatchObject({ epoch: 1, loading: false, notice: "N.", candidates: [12, 11] }));
      await act(async () => {});
      expect(last()).toMatchObject({ pick: null });
      expect(last().props.pair).toBe(false);
      await act(async () => {
        last().props.onLink();
      });
      expect(api.linkRecorded).not.toHaveBeenCalled();
      act(() => last().props.onPick({ txnId: 1, group: "recorded", candidate: eleven }));
      expect(last()).toMatchObject({ pick: 11, group: "recorded" });
      expect(last().props.pair).toBe(false);
    });

    it("a refusal that lands while she is on Done today: back on To do, the transfer opens with none picked", async () => {
      api.getReconciliationInbox.mockResolvedValue([green()]);
      api.getMatchCandidates.mockResolvedValue(answer([eleven, twelve]) as never);
      render(page());
      await waitFor(() => expect(last()).toMatchObject({ loading: false, pick: 11 }));
      act(() => last().props.onPick({ txnId: 1, group: "open", candidate: twelve }));
      const kept = last().props;
      fireEvent.click(await screen.findByTestId("cc-tab-done"));
      expect(screen.queryByTestId("cc-opened")).toBeNull();
      act(() => kept.onInvoiceChanged?.("N.", 12));
      await waitFor(() => expect(api.getReconciliationInbox).toHaveBeenCalledTimes(2));
      await act(async () => {});
      expect(screen.queryByTestId("cc-opened")).toBeNull();
      fireEvent.click(screen.getByTestId("cc-tab-todo"));
      await waitFor(() => expect(last()).toMatchObject({ loading: false, candidates: [11, 12], notice: "N." }));
      expect(last()).toMatchObject({ pick: null });
      expect(last().props.pair).toBe(false);
    });

    it("the row read again three times: an invoice is picked only when the row suggests the refused one to confirm", async () => {
      api.getReconciliationInbox
        .mockResolvedValueOnce([transfer({ light: "green", open_candidates: 3, suggestion: eleven })])
        .mockResolvedValueOnce([transfer({ light: "green", open_candidates: 3, suggestion: thirteen })])
        .mockResolvedValueOnce([transfer({ light: "recorded", open_candidates: 2, recorded_candidates: 1, suggestion: eleven })])
        .mockResolvedValue([transfer({ light: "green", open_candidates: 3, suggestion: twelve })]);
      api.getMatchCandidates.mockResolvedValue(answer([eleven, twelve, thirteen], [eleven]) as never);
      api.undoConfirmation.mockResolvedValue({} as never);
      render(page());
      await waitFor(() => expect(last()).toMatchObject({ state: "green:11:0", loading: false, pick: 11 }));
      act(() => last().props.onPick({ txnId: 1, group: "open", candidate: twelve }));
      act(() => last().props.onInvoiceChanged?.("N.", 12));
      await waitFor(() => expect(last()).toMatchObject({ state: "green:13:0", loading: false }));
      await act(async () => {});
      expect(last()).toMatchObject({ pick: null });
      expect(last().props.pair).toBe(false);
      await act(async () => {
        await last().props.onUndo?.();
      });
      await waitFor(() => expect(last()).toMatchObject({ state: "recorded:11:0", loading: false }));
      await act(async () => {});
      expect(last()).toMatchObject({ pick: null });
      expect(last().props.pair).toBe(false);
      await act(async () => {
        await last().props.onUndo?.();
      });
      await waitFor(() => expect(last()).toMatchObject({ state: "green:12:0", loading: false }));
      await act(async () => {});
      expect(last()).toMatchObject({ pick: 12, group: "open" });
      expect(last().props.pair).toBe(true);
    });

    it("the table held open for one transfer does not reach the next: it opens on its suggestion", async () => {
      api.getReconciliationInbox.mockResolvedValue([green(), green({ txn_id: 2 })]);
      api.getMatchCandidates.mockImplementation(async (id) => ({ ...answer([eleven, twelve]), txn_id: id }) as never);
      await refuseTwelve();
      await act(async () => {});
      expect(last().props.pair).toBe(false);
      act(() => last().props.onSkip());
      await waitFor(() => expect(last()).toMatchObject({ loading: false, pick: 11 }));
      expect(last().props.item.txn_id).toBe(2);
      expect(last().props.pair).toBe(true);
    });

    it.each([
      { write: "an ignore", setAside: false, call: () => api.ignoreTransaction },
      { write: "a set aside", setAside: true, call: () => api.setAsideTransaction },
    ])("$write that goes through ends the entry: the transfer listed again has its suggestion picked", async ({ setAside, call }) => {
      api.getSetAsideLabel.mockResolvedValue("Example Desk" as never);
      api.getReconciliationInbox.mockResolvedValue([green()]);
      api.getMatchCandidates.mockResolvedValue(answer([eleven, twelve]) as never);
      call().mockResolvedValue({} as never);
      await refuseTwelve();
      // listed again in another state, as after an Undo: its candidates are read again
      api.getReconciliationInbox.mockResolvedValue([green({ applied_idr: 100000 })]);
      await act(async () => {
        last().props.onClassify("Bank interest or other", setAside);
      });
      await waitFor(() => expect(call()).toHaveBeenCalledTimes(1));
      await waitFor(() => expect(last()).toMatchObject({ state: "green:11:100000", loading: false }));
      await act(async () => {});
      expect(last()).toMatchObject({ pick: 11 });
      expect(last().props.pair).toBe(true);
    });

    it("a link that goes through ends the entry", async () => {
      api.getReconciliationInbox.mockResolvedValue([toLink()]);
      api.getMatchCandidates.mockResolvedValue(answer([twelve], [eleven]) as never);
      api.linkRecorded.mockResolvedValue({} as never);
      render(page());
      await waitFor(() => expect(last()).toMatchObject({ loading: false, pick: 11, group: "recorded" }));
      act(() => last().props.onPick({ txnId: 1, group: "open", candidate: twelve }));
      act(() => last().props.onInvoiceChanged?.("N.", 12));
      await waitFor(() => expect(last()).toMatchObject({ epoch: 1, loading: false, notice: "N.", pick: null }));
      act(() => last().props.onPick({ txnId: 1, group: "recorded", candidate: eleven }));
      expect(last().props.pair).toBe(false);
      api.getReconciliationInbox.mockResolvedValue([{ ...toLink(), applied_idr: 100000 }]);
      await act(async () => {
        last().props.onLink();
      });
      await waitFor(() => expect(api.linkRecorded).toHaveBeenCalledTimes(1));
      await waitFor(() => expect(last()).toMatchObject({ state: "recorded:11:100000", loading: false }));
      await act(async () => {});
      expect(last()).toMatchObject({ pick: 11, group: "recorded" });
      expect(last().props.pair).toBe(true);
    });

    it.each([
      { write: "an ignore", setAside: false, call: () => api.ignoreTransaction },
      { write: "a set aside", setAside: true, call: () => api.setAsideTransaction },
    ])("$write that fails keeps the entry: read again, none is picked", async ({ setAside, call }) => {
      api.getSetAsideLabel.mockResolvedValue("Example Desk" as never);
      api.getReconciliationInbox.mockResolvedValue([green()]);
      api.getMatchCandidates.mockResolvedValue(answer([eleven, twelve]) as never);
      call().mockRejectedValue(new Error("down"));
      await refuseTwelve();
      await act(async () => {
        last().props.onClassify("Bank interest or other", setAside);
      });
      await waitFor(() => expect(call()).toHaveBeenCalledTimes(1));
      await act(async () => {});
      act(() => last().props.onRetry());
      await waitFor(() => expect(api.getMatchCandidates).toHaveBeenCalledTimes(3));
      await waitFor(() => expect(last()).toMatchObject({ loading: false }));
      await act(async () => {});
      expect(last()).toMatchObject({ pick: null });
      expect(last().props.pair).toBe(false);
    });

    it("a confirmation that fails for another reason keeps the entry", async () => {
      api.getReconciliationInbox.mockResolvedValue([green()]);
      api.getMatchCandidates.mockResolvedValue(answer([eleven, twelve]) as never);
      await refuseTwelve();
      act(() => last().props.onPick({ txnId: 1, group: "open", candidate: twelve }));
      // the panel's own write caught its failure: no onConfirmed, no refusal
      const write = vi.fn(async () => undefined);
      await act(async () => {
        await last().props.exclusive(write);
      });
      expect(write).toHaveBeenCalledTimes(1);
      act(() => last().props.onRetry());
      await waitFor(() => expect(api.getMatchCandidates).toHaveBeenCalledTimes(3));
      await waitFor(() => expect(last()).toMatchObject({ loading: false }));
      await act(async () => {});
      expect(last()).toMatchObject({ pick: null });
      expect(last().props.pair).toBe(false);
    });
  });
});

describe("a temporary error reading invoices", () => {
  function show() {
    api.getReconciliationInbox.mockResolvedValue([transfer({ light: "yellow" })]);
    return render(
      <ReconciliationInbox
        onConfirmed={vi.fn()}
        doneVersion={0}
        onOpenCashout={vi.fn()}
        onOpenOutgoings={vi.fn()}
      />,
    );
  }

  it("recovers one failed read without selecting an invoice or writing", async () => {
    api.getMatchCandidates.mockRejectedValueOnce({ statusCode: 500 }).mockResolvedValue(answer([eleven]) as never);
    show();
    await waitFor(() => expect(last()).toMatchObject({ loading: false, failed: false, candidates: [11], pick: null }));
    expect(api.getMatchCandidates.mock.calls).toEqual([[1], [1]]);
    expect(api.confirm).not.toHaveBeenCalled();
    expect(api.linkRecorded).not.toHaveBeenCalled();
    expect(toast.error).not.toHaveBeenCalled();
  });

  it.each([401, 403, 404, 422, 429, 500, 502, 503, 504])("stops and offers a manual retry for %i", async (statusCode) => {
    api.getMatchCandidates.mockRejectedValue({ statusCode });
    show();
    await waitFor(() => expect(last()).toMatchObject({ loading: false, failed: true, pick: null }));
    expect(api.getMatchCandidates).toHaveBeenCalledTimes(statusCode >= 500 ? 2 : 1);
    expect(toast.error).toHaveBeenCalledTimes(1);
  });

  it("does not repeat a failed read after switching to a new transfer", async () => {
    api.getReconciliationInbox.mockResolvedValue([
      transfer({ txn_id: 1, light: "yellow" }),
      transfer({ txn_id: 2, light: "yellow" }),
    ]);
    api.getMatchCandidates
      .mockRejectedValueOnce({ statusCode: 500 })
      .mockResolvedValue({ ...answer([twelve]), txn_id: 2 } as never);
    render(
      <ReconciliationInbox onConfirmed={vi.fn()} doneVersion={0} onOpenCashout={vi.fn()} onOpenOutgoings={vi.fn()} />,
    );
    await waitFor(() => expect(api.getMatchCandidates).toHaveBeenCalledWith(1));
    fireEvent.click(screen.getByTestId("inbox-row-2"));
    await waitFor(() => expect(last()).toMatchObject({ loading: false, failed: false, candidates: [12] }));
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 500)); });
    expect(api.getMatchCandidates.mock.calls).toEqual([[1], [2]]);
    expect(toast.error).not.toHaveBeenCalled();
  });

  it("does not retry after the reader leaves during the delay", async () => {
    api.getMatchCandidates.mockRejectedValue({ statusCode: 500 });
    const view = show();
    await waitFor(() => expect(api.getMatchCandidates).toHaveBeenCalledTimes(1));
    view.unmount();
    await new Promise((resolve) => setTimeout(resolve, 500));
    expect(api.getMatchCandidates).toHaveBeenCalledTimes(1);
    expect(toast.error).not.toHaveBeenCalled();
  });
});
