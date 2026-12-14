import { describe, it, expect, vi, beforeEach } from "vitest";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ApiError } from "@/lib/api/error-handler";
import { lkpmApi } from "@/lib/api/workspace/lkpm.api";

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
const markSubmittedMock = vi.mocked(lkpmApi.markSubmitted);

const COMPANY = "PT Placeholder Mark";
const ROW = {
  id: 900201,
  client_id: 900301,
  company_name: COMPANY,
  quarter: "Q1",
  year: 2026,
  status: "approved",
  lkpm_assigned_to: null,
  realized_total: 0,
  red_alerts: 0,
  yellow_alerts: 0,
  oss_submitted: false,
  client_approved: false,
  updated_at: "2026-01-01T00:00:00Z",
} as const;

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

beforeEach(() => {
  vi.clearAllMocks();
  getBatchMock.mockResolvedValue({ count: 1, items: [ROW] });
});

describe("LKPM batch row Mark Submitted", () => {
  it("asks for a confirmation naming company and quarter; cancel sends nothing", async () => {
    const { default: LkpmBatchClient } = await import("./LkpmBatchClient");
    const user = userEvent.setup();
    render(<LkpmBatchClient taxConsultants={[]} />);
    await screen.findByText(COMPANY);

    await user.click(screen.getByRole("button", { name: "Mark Submitted" }));

    expect(
      await screen.findByText(
        new RegExp(`Mark ${COMPANY} Q[1-4] \\d{4} as submitted to OSS`),
      ),
    ).toBeInTheDocument();
    expect(markSubmittedMock).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Cancel" }));

    expect(markSubmittedMock).not.toHaveBeenCalled();
    expect(
      screen.getByRole("button", { name: "Mark Submitted" }),
    ).toBeInTheDocument();
  });

  it("sends exactly one request per confirmation, even on a double click", async () => {
    const { default: LkpmBatchClient } = await import("./LkpmBatchClient");
    const user = userEvent.setup();
    const pending = deferred<{ success: boolean }>();
    markSubmittedMock.mockReturnValueOnce(pending.promise);
    render(<LkpmBatchClient taxConsultants={[]} />);
    await screen.findByText(COMPANY);

    await user.click(screen.getByRole("button", { name: "Mark Submitted" }));
    const confirm = await screen.findByRole("button", { name: "Confirm" });
    await user.click(confirm);
    await user.click(confirm);

    expect(markSubmittedMock).toHaveBeenCalledTimes(1);
    expect(markSubmittedMock).toHaveBeenCalledWith(ROW.id);

    pending.resolve({ success: true });
    await waitFor(() => expect(toastSuccess).toHaveBeenCalled());
  });

  it("shows the server's 409 detail instead of a generic message", async () => {
    const { default: LkpmBatchClient } = await import("./LkpmBatchClient");
    const user = userEvent.setup();
    markSubmittedMock.mockRejectedValueOnce(
      new ApiError("Conflict", 409, {
        detail: "LKPM report is already submitted",
      }),
    );
    render(<LkpmBatchClient taxConsultants={[]} />);
    await screen.findByText(COMPANY);

    await user.click(screen.getByRole("button", { name: "Mark Submitted" }));
    await user.click(await screen.findByRole("button", { name: "Confirm" }));

    await waitFor(() =>
      expect(toastError).toHaveBeenCalledWith(
        "Failed to mark submitted",
        "LKPM report is already submitted",
      ),
    );
    expect(markSubmittedMock).toHaveBeenCalledTimes(1);
  });

  it("reloads the quarter and year now on screen after Mark Submitted", async () => {
    const { default: LkpmBatchClient } = await import("./LkpmBatchClient");
    const user = userEvent.setup();
    markSubmittedMock.mockResolvedValue({ success: true });
    render(<LkpmBatchClient taxConsultants={[]} />);
    await screen.findByText(COMPANY);

    const currentQ = `Q${Math.ceil((new Date().getMonth() + 1) / 3)}`;
    const other = currentQ === "Q1" ? "Q2" : "Q1";
    const year = new Date().getFullYear();
    fireEvent.change(screen.getAllByRole("combobox")[0], {
      target: { value: other },
    });
    await waitFor(() => expect(getBatchMock).toHaveBeenCalledTimes(2));
    expect(getBatchMock).toHaveBeenNthCalledWith(2, other, year);

    await user.click(screen.getByRole("button", { name: "Mark Submitted" }));
    await user.click(await screen.findByRole("button", { name: "Confirm" }));

    await waitFor(() => expect(getBatchMock).toHaveBeenCalledTimes(3));
    expect(getBatchMock).toHaveBeenNthCalledWith(3, other, year);
  });

  it("reloads the batch after a 409 so the row shows the server's status", async () => {
    const { default: LkpmBatchClient } = await import("./LkpmBatchClient");
    const user = userEvent.setup();
    getBatchMock
      .mockResolvedValueOnce({ count: 1, items: [ROW] })
      .mockResolvedValueOnce({
        count: 1,
        items: [{ ...ROW, status: "submitted" }],
      });
    markSubmittedMock.mockRejectedValueOnce(
      new ApiError("Conflict", 409, {
        detail: "LKPM report is already submitted",
      }),
    );
    render(<LkpmBatchClient taxConsultants={[]} />);
    await screen.findByText(COMPANY);

    await user.click(screen.getByRole("button", { name: "Mark Submitted" }));
    await user.click(await screen.findByRole("button", { name: "Confirm" }));

    await waitFor(() => expect(getBatchMock).toHaveBeenCalledTimes(2));
    const row = (await screen.findByText(COMPANY)).closest("tr");
    expect(row).not.toBeNull();
    await waitFor(() =>
      expect(
        within(row as HTMLElement).getByText("Submitted"),
      ).toBeInTheDocument(),
    );
  });
});
