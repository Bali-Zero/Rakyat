import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { accountingApi, type MatchCandidate } from "@/lib/api/workspace/accounting.api";
import { ReconciliationInbox } from "../_components/ReconciliationInbox";
import type { OpenedTransfer } from "../_components/OpenedTransfer";
import { AccountingPeriodContext, SINCE_NOVEMBER } from "../_components/accountingPeriod";
import { candidate, inboxItem } from "./fixtures";

// An Undo in the Linked and ignored list that answers when she is already back on To do: the
// invoices of the open transfer were read before it. The list is the real one; the panel is a
// stand-in that keeps what the page hands it.
type PanelProps = Parameters<typeof OpenedTransfer>[0];
type Seen = { epoch: number; candidates: number[] | null; loading: boolean };
const seen = vi.hoisted(() => ({ renders: [] as unknown[] }));
const renders = () => seen.renders as Seen[];
const last = () => renders()[renders().length - 1];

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
  },
}));
vi.mock("../_components/OpenedTransfer", async (original) => {
  const real = await original<typeof import("../_components/OpenedTransfer")>();
  return {
    ...real,
    OpenedTransfer: (props: PanelProps) => {
      seen.renders.push({
        epoch: props.epoch ?? 0,
        candidates: props.candidates
          ? [...props.candidates.candidates, ...props.candidates.recorded_candidates].map(
              (row) => row.invoice_id,
            )
          : null,
        loading: props.loading,
      });
      return <div data-testid="cc-opened" />;
    },
  };
});

const api = vi.mocked(accountingApi);
const eleven = candidate({ invoice_id: 11, invoice_number: "INV-000000-00011", invoice_amount_idr: 500000 });
const twelve = candidate({ invoice_id: 12, invoice_number: "INV-000000-00012", invoice_amount_idr: 500000 });
const answer = (open: MatchCandidate[]) => ({
  txn_id: 1,
  transfer_amount_idr: 500000,
  candidates: open,
  recorded_candidates: [],
});
const LINKED = 76;
const IGNORED = 77;
const bankRow = (id: number, status: "manual" | "ignored") => ({
  id,
  description: `ROW ${id}`,
  txn_date: "2026-12-02",
  amount_idr: 500000,
  reconciled_status: status,
  direction: "credit",
});

beforeEach(() => {
  vi.resetAllMocks();
  seen.renders.length = 0;
  api.getReconciliationInbox.mockResolvedValue([
    inboxItem({ txn_id: 1, amount_idr: 500000, light: "yellow", open_candidates: 2 }),
  ]);
  api.getBankTransactions.mockImplementation(
    async (opts) =>
      (opts?.reconciledStatus === "manual"
        ? [bankRow(LINKED, "manual")]
        : opts?.reconciledStatus === "ignored"
          ? [bankRow(IGNORED, "ignored")]
          : []) as never,
  );
  api.getDoneToday.mockResolvedValue({
    day: "2026-12-02",
    timezone: "Asia/Makassar",
    counts: { confirmed: 0, linked: 0, ignored: 0, total: 0 },
    items: [],
    truncated: false,
  } as never);
  api.getSetAsideLabel.mockResolvedValue(null);
});

/**
 * She taps Undo on a row of the list, goes back to To do, the open transfer's invoices are read
 * (invoice 11 only), and only then the Undo answers. From then on a read would also bring 12.
 */
const undoThatAnswersBackOnToDo = async (rowId: number) => {
  let answerUndo!: () => void;
  api.reopenTransaction.mockImplementation(
    () =>
      new Promise((resolve) => {
        answerUndo = () => resolve({} as never);
      }) as never,
  );
  api.getMatchCandidates.mockResolvedValue(answer([eleven]) as never);
  render(
    <AccountingPeriodContext.Provider value={SINCE_NOVEMBER}>
      <ReconciliationInbox onConfirmed={vi.fn()} doneVersion={0} onOpenCashout={vi.fn()} onOpenOutgoings={vi.fn()} />
    </AccountingPeriodContext.Provider>,
  );
  await waitFor(() => expect(last()).toMatchObject({ loading: false, candidates: [11], epoch: 0 }));

  fireEvent.click(await screen.findByTestId("cc-tab-done"));
  fireEvent.click(screen.getByRole("button", { name: "Linked and ignored" }));
  fireEvent.click(
    within(await screen.findByTestId(`linked-row-${rowId}`)).getByRole("button", { name: "Undo" }),
  );
  expect(api.reopenTransaction).toHaveBeenCalledWith(rowId);

  const back = renders().length;
  fireEvent.click(screen.getByTestId("cc-tab-todo"));
  await waitFor(() => {
    expect(renders().length).toBeGreaterThan(back);
    expect(last()).toMatchObject({ loading: false, candidates: [11], epoch: 0 });
  });
  expect(api.getMatchCandidates).toHaveBeenCalledTimes(2);

  api.getMatchCandidates.mockResolvedValue(answer([eleven, twelve]) as never);
  const listReads = api.getReconciliationInbox.mock.calls.length;
  await act(async () => {
    answerUndo();
  });
  // either way the page refreshes its list
  await waitFor(() =>
    expect(api.getReconciliationInbox.mock.calls.length).toBeGreaterThan(listReads),
  );
  await act(async () => {});
};

describe("an Undo in Linked and ignored that answers when she is back on To do", () => {
  it("of a linked row: the open transfer starts again and its invoices are read again", async () => {
    await undoThatAnswersBackOnToDo(LINKED);
    await waitFor(() =>
      expect(last()).toMatchObject({ loading: false, candidates: [11, 12], epoch: 1 }),
    );
    expect(api.getMatchCandidates).toHaveBeenCalledTimes(3);
  });

  it("of an ignored row: no invoice changed, the invoices on screen stay and are not read again", async () => {
    await undoThatAnswersBackOnToDo(IGNORED);
    expect(last()).toMatchObject({ loading: false, candidates: [11], epoch: 0 });
    expect(api.getMatchCandidates).toHaveBeenCalledTimes(2);
  });
});
