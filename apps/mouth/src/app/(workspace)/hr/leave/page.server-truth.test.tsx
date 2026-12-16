import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { LeaveBalance, LeaveRequest, TeamLeaveSummaryRow } from "@/types/hr";

const getCapabilities = vi.fn();
const listLeaveRequests = vi.fn();
const getLeaveBalance = vi.fn();
const getTeamLeaveSummary = vi.fn();
const approveLeave = vi.fn();
const rejectLeave = vi.fn();
const toastSuccess = vi.fn();
const toastError = vi.fn();

const memberCaps = {
  hr_admin: false,
  accounting_admin: false,
  has_employee_record: true,
};
const adminCaps = { ...memberCaps, hr_admin: true };

vi.mock("@/lib/api/hr/hr", () => ({
  getCapabilities: () => getCapabilities(),
  listLeaveRequests: () => listLeaveRequests(),
  getLeaveBalance: () => getLeaveBalance(),
  getTeamLeaveSummary: () => getTeamLeaveSummary(),
  approveLeave: (id: number) => approveLeave(id),
  rejectLeave: (id: number, reason?: string) => rejectLeave(id, reason),
}));
vi.mock("sonner", () => ({
  toast: {
    success: (...args: unknown[]) => toastSuccess(...args),
    error: (...args: unknown[]) => toastError(...args),
  },
}));

const baseRequest: LeaveRequest = {
  id: 1,
  employee_id: 10,
  leave_type_id: 1,
  leave_type_name: "Annual",
  start_date: "2026-12-15",
  end_date: "2026-12-16",
  total_days: 2,
  reason: null,
  status: "pending",
  requested_at: "2026-11-09T00:00:00Z",
  reviewed_by: null,
  reviewed_at: null,
  rejection_reason: null,
  employee_name: "Report One",
  employee_email: "report@example.test",
  is_mine: false,
  can_review: true,
};

const annualBalance: LeaveBalance = {
  id: 1,
  employee_id: 10,
  leave_type_id: 1,
  leave_type_name: "Annual Leave",
  code: "annual",
  is_paid: true,
  balance_year: 2026,
  allocated_days: 12,
  carried_over: 4,
  used_days: 0,
  pending_days: 0,
};

const summaryRow: TeamLeaveSummaryRow = {
  employee_name: "Report One",
  email: "report@example.test",
  employee_id: 10,
  leave_type: "annual",
  leave_type_name: "Annual Leave",
  allocated_days: 12,
  used_days: 2,
  pending_days: 0,
  carried_over: 4,
  remaining_days: 14,
};

async function renderPage() {
  const { default: LeavePage } = await import("./page");
  const result = render(<LeavePage />);
  await waitFor(() =>
    expect(screen.queryByText("Leave")).toBeInTheDocument(),
  );
  await waitFor(() =>
    expect(document.querySelector(".animate-pulse")).toBeNull(),
  );
  return result;
}

beforeEach(() => {
  vi.resetModules();
  vi.resetAllMocks();
  getCapabilities.mockResolvedValue(memberCaps);
  listLeaveRequests.mockResolvedValue({ requests: [] });
  getLeaveBalance.mockResolvedValue({ balances: [] });
  getTeamLeaveSummary.mockResolvedValue({ summary: [] });
  approveLeave.mockResolvedValue({ success: true });
  rejectLeave.mockResolvedValue({ success: true });
});

describe("failed reads surface an error with retry, not an empty list", () => {
  it("failed requests read shows an alert instead of 'No leave requests yet' and Retry restores it", async () => {
    listLeaveRequests.mockRejectedValue(new Error("500"));
    getTeamLeaveSummary.mockRejectedValue(new Error("403"));
    await renderPage();

    expect(screen.getByRole("alert")).toHaveTextContent(
      /could not load leave requests/i,
    );
    expect(screen.queryByText(/No leave requests yet/)).toBeNull();

    listLeaveRequests.mockResolvedValue({
      requests: [{ ...baseRequest, status: "approved", is_mine: true, can_review: false }],
    });
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() =>
      expect(screen.getByText("approved")).toBeInTheDocument(),
    );
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("failed balance read shows an unavailable note with Retry instead of hiding the cards", async () => {
    getLeaveBalance.mockRejectedValue(new Error("500"));
    await renderPage();

    expect(screen.getByRole("alert")).toHaveTextContent(
      /balance/i,
    );
    expect(screen.queryByText("Remaining")).toBeNull();

    getLeaveBalance.mockResolvedValue({ balances: [annualBalance] });
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() =>
      expect(screen.getByText("Remaining")).toBeInTheDocument(),
    );
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("failed team-summary read shows an alert instead of 'No team leave data' for an admin", async () => {
    getCapabilities.mockResolvedValue(adminCaps);
    getTeamLeaveSummary.mockRejectedValue(new Error("500"));
    await renderPage();

    expect(screen.getByRole("alert")).toHaveTextContent(
      /team leave balances/i,
    );
    expect(screen.queryByText("No team leave data.")).toBeNull();

    getTeamLeaveSummary.mockResolvedValue({ summary: [summaryRow] });
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() =>
      expect(screen.getByText("Report One")).toBeInTheDocument(),
    );
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("failed requests read in the admin Team tab shows an alert instead of 'No pending leave requests.'", async () => {
    getCapabilities.mockResolvedValue(adminCaps);
    listLeaveRequests.mockRejectedValue(new Error("timeout"));
    await renderPage();

    expect(screen.getByRole("alert")).toHaveTextContent(
      /could not load leave requests/i,
    );
    expect(screen.queryByText("No pending leave requests.")).toBeNull();
  });
});

describe("review buttons follow the server's can_review flag", () => {
  it("the admin Team tab offers Approve/Reject only on rows the server marks reviewable, never on the viewer's own", async () => {
    getCapabilities.mockResolvedValue(adminCaps);
    listLeaveRequests.mockResolvedValue({
      requests: [
        baseRequest,
        {
          ...baseRequest,
          id: 2,
          employee_name: "Admin Self",
          employee_email: "admin@example.test",
          is_mine: true,
          can_review: false,
        },
      ],
    });
    await renderPage();

    expect(screen.getAllByTitle("Approve")).toHaveLength(1);
    expect(screen.getAllByTitle("Reject")).toHaveLength(1);
    expect(screen.queryByText(/Admin Self/)).toBeNull();
  });
});

describe("approve and reject re-read the server state", () => {
  it("approve success refreshes requests, balances and team summary, and disables the button in flight", async () => {
    getCapabilities.mockResolvedValue(adminCaps);
    listLeaveRequests
      .mockResolvedValueOnce({ requests: [baseRequest] })
      .mockResolvedValueOnce({
        requests: [{ ...baseRequest, status: "approved", can_review: false }],
      });
    getTeamLeaveSummary.mockResolvedValue({ summary: [summaryRow] });

    let resolveApprove!: (v: unknown) => void;
    approveLeave.mockImplementation(
      () => new Promise((res) => (resolveApprove = res)),
    );

    await renderPage();
    const approveButton = screen.getByTitle("Approve");
    fireEvent.click(approveButton);

    expect(screen.getByTitle("Approve")).toBeDisabled();
    expect(approveLeave).toHaveBeenCalledWith(1);

    resolveApprove({ success: true, request: { ...baseRequest, status: "approved" } });
    await waitFor(() =>
      expect(toastSuccess).toHaveBeenCalledWith("Leave request approved"),
    );
    expect(listLeaveRequests).toHaveBeenCalledTimes(2);
    expect(getLeaveBalance).toHaveBeenCalledTimes(2);
    expect(getTeamLeaveSummary).toHaveBeenCalledTimes(2);
    await waitFor(() =>
      expect(screen.getByText("No pending leave requests.")).toBeInTheDocument(),
    );
  });

  it("approve failure on a still-pending row keeps it actionable with an error toast", async () => {
    getCapabilities.mockResolvedValue(adminCaps);
    listLeaveRequests.mockResolvedValue({ requests: [baseRequest] });
    approveLeave.mockRejectedValue(new Error("Server refused"));

    await renderPage();
    fireEvent.click(screen.getByTitle("Approve"));

    await waitFor(() =>
      expect(toastError).toHaveBeenCalledWith("Server refused"),
    );
    await waitFor(() =>
      expect(screen.getByTitle("Approve")).not.toBeDisabled(),
    );
    expect(screen.getByText("pending")).toBeInTheDocument();
  });

  it.each(["approve", "reject"])(
    "a failed %s re-reads requests and balances, so a row decided elsewhere leaves the queue",
    async (decision) => {
      getCapabilities.mockResolvedValue(adminCaps);
      listLeaveRequests
        .mockResolvedValueOnce({ requests: [baseRequest] })
        .mockResolvedValueOnce({
          requests: [{ ...baseRequest, status: "approved", can_review: false }],
        });
      approveLeave.mockRejectedValue(new Error("Request is not pending"));
      rejectLeave.mockRejectedValue(new Error("Request is not pending"));

      await renderPage();
      if (decision === "approve") {
        fireEvent.click(screen.getByTitle("Approve"));
      } else {
        fireEvent.click(screen.getByTitle("Reject"));
        fireEvent.change(screen.getByPlaceholderText("Rejection reason..."), {
          target: { value: "Schedule conflict" },
        });
        fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
      }

      await waitFor(() =>
        expect(
          screen.getByText("No pending leave requests."),
        ).toBeInTheDocument(),
      );
      expect(toastError).toHaveBeenCalledWith("Request is not pending");
      expect(getLeaveBalance).toHaveBeenCalledTimes(2);
    },
  );

  it("the approver's My Leave block shows the error, not a stale actionable row, when the re-read after approve fails", async () => {
    listLeaveRequests
      .mockResolvedValueOnce({ requests: [baseRequest] })
      .mockRejectedValueOnce(new Error("500"));

    await renderPage();
    fireEvent.click(screen.getByTitle("Approve"));

    await waitFor(() =>
      expect(toastSuccess).toHaveBeenCalledWith("Leave request approved"),
    );
    expect(screen.queryByTitle("Approve")).toBeNull();
    expect(screen.queryByTitle("Reject")).toBeNull();
    expect(
      screen.getByText(/pending requests may be waiting/),
    ).toBeInTheDocument();
  });

  it("reject with a whitespace-only reason never calls the server", async () => {
    getCapabilities.mockResolvedValue(adminCaps);
    listLeaveRequests.mockResolvedValue({ requests: [baseRequest] });

    await renderPage();
    fireEvent.click(screen.getByTitle("Reject"));
    fireEvent.change(screen.getByPlaceholderText("Rejection reason..."), {
      target: { value: "   " },
    });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));

    expect(rejectLeave).not.toHaveBeenCalled();
    expect(toastError).toHaveBeenCalledWith(
      expect.stringMatching(/reason/i),
    );
  });

  it("reject with a reason calls the server with (id, reason) and refreshes the reads", async () => {
    getCapabilities.mockResolvedValue(adminCaps);
    listLeaveRequests
      .mockResolvedValueOnce({ requests: [baseRequest] })
      .mockResolvedValueOnce({
        requests: [{ ...baseRequest, status: "rejected", can_review: false }],
      });

    await renderPage();
    fireEvent.click(screen.getByTitle("Reject"));
    fireEvent.change(screen.getByPlaceholderText("Rejection reason..."), {
      target: { value: "Schedule conflict" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));

    await waitFor(() =>
      expect(toastSuccess).toHaveBeenCalledWith("Leave request rejected"),
    );
    expect(rejectLeave).toHaveBeenCalledWith(1, "Schedule conflict");
    expect(listLeaveRequests).toHaveBeenCalledTimes(2);
    expect(getLeaveBalance).toHaveBeenCalledTimes(2);
  });
});

describe("balance bar uses the same total as the team table", () => {
  it("carried-over days count toward the total so the bar cannot exceed 100%", async () => {
    // 12 allocated + 4 carried = 16 total, 8 used: the bar must be 8/16 = 50%.
    // Dividing by allocated alone would read 67% here, and 133% when nothing
    // is used (see the next test).
    getLeaveBalance.mockResolvedValue({
      balances: [{ ...annualBalance, used_days: 8 }],
    });
    const { container } = await renderPage();

    expect(screen.getByText(/\+4 carried/)).toBeInTheDocument();
    // Remaining = 16 total - 8 used (calendar day cells can collide with the
    // figure, so pin the bold card value, not any text node).
    const remainingFigure = Array.from(
      container.querySelectorAll<HTMLElement>("div"),
    ).find(
      (el) => el.textContent === "8" && el.className.includes("font-bold"),
    );
    expect(remainingFigure).toBeTruthy();
    const fills = Array.from(
      container.querySelectorAll<HTMLElement>("div"),
    ).filter((el) => el.style.width.endsWith("%"));
    expect(fills).toHaveLength(1);
    expect(fills[0].style.width).toBe("50%");
  });

  it("with nothing used the bar reads 100% of allocated plus carried, not 133%", async () => {
    getLeaveBalance.mockResolvedValue({ balances: [annualBalance] });
    const { container } = await renderPage();

    const fills = Array.from(
      container.querySelectorAll<HTMLElement>("div"),
    ).filter((el) => el.style.width.endsWith("%"));
    expect(fills).toHaveLength(1);
    expect(fills[0].style.width).toBe("100%");
  });
});
