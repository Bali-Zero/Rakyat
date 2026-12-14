import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { lkpmApi } from "@/lib/api/workspace/lkpm.api";
import type { LKPMBatchItem } from "@/lib/api/portal/portal.types";

const toastError = vi.hoisted(() => vi.fn());
const toastSuccess = vi.hoisted(() => vi.fn());

vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ error: toastError, success: toastSuccess }),
}));
vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), info: vi.fn() },
}));
vi.mock("@/lib/api/workspace/lkpm.api", () => ({
  lkpmApi: {
    getBatch: vi.fn(),
    getDeadlines: vi.fn().mockResolvedValue([]),
    markSubmitted: vi.fn(),
    validateDraft: vi.fn(),
    assignReport: vi.fn(),
    getCredentials: vi.fn(),
  },
}));

const getBatchMock = vi.mocked(lkpmApi.getBatch);
const getDeadlinesMock = vi.mocked(lkpmApi.getDeadlines);
const markSubmittedMock = vi.mocked(lkpmApi.markSubmitted);

const makeRow = (id: number, company: string, status: string) =>
  ({
    id,
    client_id: 900400 + id,
    company_name: company,
    quarter: "Q1",
    year: 2026,
    status,
    lkpm_assigned_to: null,
    realized_total: 0,
    red_alerts: 0,
    yellow_alerts: 0,
    oss_submitted: false,
    client_approved: false,
    updated_at: "2026-01-01T00:00:00Z",
  }) as unknown as LKPMBatchItem;

const FIRST = "PT Placeholder First";
const RETRIED = "PT Placeholder Retried";
const STALE = "PT Placeholder Stale";
const FRESH = "PT Placeholder Fresh";

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function quarterSelect() {
  return screen.getAllByRole("combobox")[0] as HTMLSelectElement;
}

function otherQuarter() {
  const current = `Q${Math.ceil((new Date().getMonth() + 1) / 3)}`;
  return current === "Q1" ? "Q2" : "Q1";
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe("LKPM batch load failure and stale responses", () => {
  it("clears the previous quarter rows on a failed load and offers a Retry", async () => {
    const { default: LkpmBatchClient } = await import("./LkpmBatchClient");
    getBatchMock
      .mockResolvedValueOnce({
        count: 1,
        items: [makeRow(1, FIRST, "draft")],
      })
      .mockRejectedValueOnce(new Error("500"));
    render(<LkpmBatchClient taxConsultants={[]} />);
    await screen.findByText(FIRST);

    fireEvent.change(quarterSelect(), { target: { value: otherQuarter() } });

    await screen.findByRole("button", { name: "Retry" });
    expect(screen.queryByText(FIRST)).not.toBeInTheDocument();
    expect(screen.getByText(/failed to load/i)).toBeInTheDocument();
    expect(toastError).toHaveBeenCalled();

    getBatchMock.mockResolvedValueOnce({
      count: 1,
      items: [makeRow(2, RETRIED, "draft")],
    });
    await userEvent
      .setup()
      .click(screen.getByRole("button", { name: "Retry" }));

    await screen.findByText(RETRIED);
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  });

  it("ignores a late response when a newer request already landed", async () => {
    const { default: LkpmBatchClient } = await import("./LkpmBatchClient");
    const user = userEvent.setup();
    const staleBatch = deferred<{ count: number; items: LKPMBatchItem[] }>();
    const freshBatch = deferred<{ count: number; items: LKPMBatchItem[] }>();
    const submitted = deferred<{ success: boolean }>();
    getBatchMock
      .mockResolvedValueOnce({
        count: 1,
        items: [makeRow(3, FIRST, "approved")],
      })
      .mockReturnValueOnce(staleBatch.promise)
      .mockReturnValueOnce(freshBatch.promise);
    markSubmittedMock.mockReturnValueOnce(submitted.promise);
    render(<LkpmBatchClient taxConsultants={[]} />);
    await screen.findByText(FIRST);

    // A mark-submitted POST hangs while the user switches quarter; the
    // quarter-change request (stale) and the post-mark reload (fresh) race.
    await user.click(screen.getByRole("button", { name: "Mark Submitted" }));
    await user.click(await screen.findByRole("button", { name: "Confirm" }));
    fireEvent.change(quarterSelect(), { target: { value: otherQuarter() } });
    await waitFor(() => expect(getBatchMock).toHaveBeenCalledTimes(2));

    submitted.resolve({ success: true });
    await waitFor(() => expect(getBatchMock).toHaveBeenCalledTimes(3));
    // The reload after Mark Submitted asks for the quarter now on screen.
    expect(getBatchMock).toHaveBeenNthCalledWith(
      3,
      otherQuarter(),
      new Date().getFullYear(),
    );
    freshBatch.resolve({ count: 1, items: [makeRow(4, FRESH, "submitted")] });
    await screen.findByText(FRESH);

    staleBatch.resolve({ count: 1, items: [makeRow(5, STALE, "approved")] });
    await waitFor(() => expect(getBatchMock).toHaveBeenCalledTimes(3));
    expect(screen.queryByText(STALE)).not.toBeInTheDocument();
    expect(screen.getByText(FRESH)).toBeInTheDocument();
  });

  it("keeps the loaded batch when only the deadlines request fails", async () => {
    const { default: LkpmBatchClient } = await import("./LkpmBatchClient");
    getBatchMock.mockResolvedValueOnce({
      count: 1,
      items: [makeRow(6, FIRST, "draft")],
    });
    getDeadlinesMock.mockRejectedValueOnce(new Error("deadlines down"));
    render(<LkpmBatchClient taxConsultants={[]} />);

    await screen.findByText(FIRST);

    expect(
      screen.getByText(/deadlines could not be loaded/i),
    ).toBeInTheDocument();
    expect(screen.queryByText(/failed to load reports/i)).toBeNull();
    expect(toastError).not.toHaveBeenCalled();
  });

  it("a failed load followed by an empty success shows the empty state, not the error", async () => {
    const { default: LkpmBatchClient } = await import("./LkpmBatchClient");
    const user = userEvent.setup();
    getBatchMock
      .mockResolvedValueOnce({ count: 1, items: [makeRow(7, FIRST, "draft")] })
      .mockRejectedValueOnce(new Error("500"))
      .mockResolvedValueOnce({ count: 0, items: [] });
    render(<LkpmBatchClient taxConsultants={[]} />);
    await screen.findByText(FIRST);

    fireEvent.change(quarterSelect(), { target: { value: otherQuarter() } });
    await screen.findByRole("button", { name: "Retry" });
    expect(screen.queryByText(FIRST)).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Retry" }));

    await screen.findByText(/No reports found for/);
    expect(screen.queryByText(/failed to load reports/i)).toBeNull();
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  });
});
