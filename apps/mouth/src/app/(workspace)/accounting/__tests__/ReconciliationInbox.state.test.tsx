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
    getBankTransactions: vi.fn(),
    getDoneToday: vi.fn(),
    getSetAsideLabel: vi.fn(),
    getAgentChannel: vi.fn(),
    linkRecorded: vi.fn(),
    undoConfirmation: vi.fn(),
    ignoreTransaction: vi.fn(),
  },
}));
// The panel is replaced by a stand-in that keeps every set of props it is rendered with, so the
// render that comes before the page's effects is checked like any other.
vi.mock("../_components/OpenedTransfer", async (original) => {
  const real = await original<typeof import("../_components/OpenedTransfer")>();
  return {
    ...real,
    OpenedTransfer: (props: PanelProps) => {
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

  it("does nothing for a skip, a classification or an another-invoice request kept from the earlier state", async () => {
    const before = transfer({ light: "green", open_candidates: 1, suggestion: eleven });
    const after = transfer({ light: "green", open_candidates: 1, suggestion: twelve });
    const second = inboxItem({ txn_id: 2, amount_idr: 500000, light: "yellow", open_candidates: 1 });
    let reloaded = false;
    api.getReconciliationInbox.mockImplementation(async (_, period) => {
      if (period !== OCTOBER_PERIOD) return [before, second];
      reloaded = true;
      return [after, second];
    });
    api.getMatchCandidates.mockImplementation(
      async (id) => ({ ...answer(reloaded ? [twelve] : [eleven]), txn_id: id }) as never,
    );
    const tree = (period: AccountingPeriod) => (
      <AccountingPeriodContext.Provider value={period}>
        <ReconciliationInbox onConfirmed={vi.fn()} doneVersion={0} onOpenCashout={vi.fn()} onOpenOutgoings={vi.fn()} />
      </AccountingPeriodContext.Provider>
    );
    const view = render(tree(SINCE_NOVEMBER));
    await waitFor(() => expect(last()).toMatchObject({ state: stateOf(before), loading: false, pick: 11 }));
    const earlier = last().props;
    view.rerender(tree(OCTOBER_PERIOD));
    await waitFor(() => expect(last()).toMatchObject({ state: stateOf(after), loading: false, pick: 12 }));
    expect(last().props.pair).toBe(true);

    act(() => earlier.onChooseAnother());
    act(() => earlier.onSkip());
    act(() => earlier.onClassify("Bank interest or other", false));
    await act(async () => {});
    expect(last().props.item.txn_id).toBe(1);
    expect(last().props.pair).toBe(true);
    expect(api.ignoreTransaction).not.toHaveBeenCalled();

    // the same requests from the state on screen are taken
    act(() => last().props.onChooseAnother());
    expect(last().props.pair).toBe(false);
    act(() => last().props.onSkip());
    expect(last().props.item.txn_id).toBe(2);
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

  it("after a refusal that says the invoice changed: the list and the candidates are read again, the notice and her settings stay", async () => {
    api.getReconciliationInbox.mockResolvedValue([
      transfer({ light: "green", open_candidates: 1, suggestion: eleven }),
    ]);
    api.getMatchCandidates
      .mockResolvedValueOnce(answer([eleven]) as never)
      .mockResolvedValue(answer([eleven, twelve]) as never);
    render(page());
    await waitFor(() => expect(last()).toMatchObject({ loading: false, pick: 11 }));
    fireEvent.click(within(screen.getByTestId("historical-mode")).getByRole("checkbox"));
    expect(last().props.historical).toBe(true);
    act(() => last().props.onInvoiceChanged?.("The notice."));
    const after = renders().filter((row) => row.epoch !== 0);
    expect(after[0]).toMatchObject({ loading: true, candidates: null, pick: null, notice: "The notice." });
    await waitFor(() =>
      expect(last()).toMatchObject({ loading: false, candidates: [11, 12], pick: 11, notice: "The notice." }),
    );
    expect(api.getMatchCandidates).toHaveBeenCalledTimes(2);
    expect(api.getReconciliationInbox).toHaveBeenCalledTimes(2);
    expect(last().props.historical).toBe(true);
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
});
