import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { formatIDR } from "@balizero/core/utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import PayrollPage from "./page";
import { ApiError } from "@/lib/api/error-handler";

const hrApiMock = vi.hoisted(() => ({
  listPayrollPeriods: vi.fn(),
  listPayslips: vi.fn(),
  listBonusRuns: vi.fn(),
  approveBonusRun: vi.fn(),
  markBonusRunPaid: vi.fn(),
  calculatePayroll: vi.fn(),
  approvePayroll: vi.fn(),
  markPayrollPaid: vi.fn(),
}));
const toastMock = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));
vi.mock("@/lib/api/hr/hr", () => hrApiMock);
vi.mock("sonner", () => ({ toast: toastMock }));
const capsState = vi.hoisted(() => ({ payrollWrite: true }));
vi.mock("@/lib/hr/use-hr-capabilities", () => ({
  useHrCapabilities: () => ({
    capabilities: { hr_admin: true, hr_payroll_write: capsState.payrollWrite },
    loaded: true,
  }),
}));

describe("payroll approve", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    capsState.payrollWrite = true;
    hrApiMock.listBonusRuns.mockResolvedValue({ runs: [] });
    hrApiMock.listPayrollPeriods.mockResolvedValue({
      periods: [
        {
          id: 4,
          payroll_month: 11,
          payroll_year: 2026,
          status: "calculated",
          payslip_count: 1,
          total_net: 1000,
        },
      ],
    });
  });

  it("shows the server's roster-changed message the way it shows the bonus-drift one", async () => {
    const msg =
      "The team changed since this payroll was calculated: calculate again";
    hrApiMock.approvePayroll.mockRejectedValue(new Error(msg));
    render(<PayrollPage />);
    await userEvent.click(
      await screen.findByRole("button", { name: /Approve/ }),
    );
    await waitFor(() => expect(toastMock.error).toHaveBeenCalledWith(msg));
  });

  it("hides Calculate, Approve and Mark Paid from an admin who is not an HR writer", async () => {
    capsState.payrollWrite = false;
    hrApiMock.listPayrollPeriods.mockResolvedValue({
      periods: [
        {
          id: 4,
          payroll_month: 11,
          payroll_year: 2026,
          status: "calculated",
          payslip_count: 1,
          total_net: 1000,
        },
        {
          id: 5,
          payroll_month: 10,
          payroll_year: 2026,
          status: "approved",
          payslip_count: 1,
          total_net: 1000,
        },
      ],
    });
    render(<PayrollPage />);
    expect(await screen.findByText("11/2026")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Calculate/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Approve/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Mark Paid/ })).toBeNull();
  });

  it("shows the three actions to an HR writer", async () => {
    hrApiMock.listPayrollPeriods.mockResolvedValue({
      periods: [
        {
          id: 4,
          payroll_month: 11,
          payroll_year: 2026,
          status: "calculated",
          payslip_count: 1,
          total_net: 1,
        },
        {
          id: 5,
          payroll_month: 10,
          payroll_year: 2026,
          status: "approved",
          payslip_count: 1,
          total_net: 1,
        },
      ],
    });
    render(<PayrollPage />);
    expect(
      await screen.findByRole("button", { name: /Calculate/ }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Approve/ })).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Mark Paid/ }),
    ).toBeInTheDocument();
  });
});

describe("payroll page bonus runs", () => {
  const bonusRun = {
    bonus_month: "2026-11-01",
    status: "open",
    ended: false,
    opens_on: "2026-12-06",
    proofs_until: "2026-12-05",
    due: false,
    can_approve: false,
    approved_at: null,
    approved_by: null,
    paid_at: null,
    approved_total_idr: 0,
    approved_count: 0,
    pending_count: 0,
    pending_total_idr: 0,
    held_count: 0,
    held_total_idr: 0,
    expected_payday: null,
    payday_salary_month: "2026-12-01",
  };

  beforeEach(() => {
    vi.clearAllMocks();
    capsState.payrollWrite = true;
    hrApiMock.listPayrollPeriods.mockResolvedValue({ periods: [] });
  });

  it("lists the bonus months below the periods, with no payday and a disabled Approve before 1 Dec", async () => {
    hrApiMock.listBonusRuns.mockResolvedValue({ runs: [bonusRun] });
    render(<PayrollPage />);
    expect(await screen.findByText("November 2026")).toBeVisible();
    expect(screen.getByText("Payday known once the month ends")).toBeVisible();
    expect(screen.getByRole("button", { name: /Approve run/ })).toBeDisabled();
  });

  it("shows no Approve run or Mark paid to an HR admin who is not a payroll writer", async () => {
    capsState.payrollWrite = false;
    hrApiMock.listBonusRuns.mockResolvedValue({
      runs: [
        { ...bonusRun, status: "approved", ended: true },
        {
          ...bonusRun,
          bonus_month: "2026-12-01",
          ended: true,
          can_approve: true,
        },
      ],
    });
    render(<PayrollPage />);
    expect(await screen.findByText("December 2026")).toBeVisible();
    expect(screen.queryByRole("button", { name: /Approve run/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Mark paid/ })).toBeNull();
  });

  it("reloads the runs after an approval", async () => {
    vi.mocked(window.confirm).mockReturnValue(true);
    hrApiMock.approveBonusRun.mockResolvedValue({ success: true });
    hrApiMock.listBonusRuns.mockResolvedValue({
      runs: [{ ...bonusRun, ended: true, can_approve: true }],
    });
    render(<PayrollPage />);
    await userEvent.click(
      await screen.findByRole("button", { name: /Approve run/ }),
    );
    await waitFor(() => expect(hrApiMock.approveBonusRun).toHaveBeenCalled());
    await waitFor(() =>
      expect(hrApiMock.listBonusRuns).toHaveBeenCalledTimes(2),
    );
  });

  it("says the runs could not be loaded and still shows the periods when listBonusRuns fails", async () => {
    hrApiMock.listBonusRuns.mockRejectedValue(new Error("down"));
    render(<PayrollPage />);
    expect(
      await screen.findByText("The bonus runs could not be loaded."),
    ).toBeVisible();
    expect(
      screen.getByText("No payroll periods yet.", { exact: false }),
    ).toBeVisible();
  });
});

describe("payroll period actions", () => {
  const row = (status: string) => ({
    id: 4,
    payroll_month: 11,
    payroll_year: 2026,
    status,
    payslip_count: 1,
    total_net: 1000,
  });
  // The answer of approve and mark-paid: the period row, without the list's totals.
  const saved = (status: string) => ({
    success: true,
    period: { id: 4, payroll_month: 11, payroll_year: 2026, status },
  });
  const button = (name: string) => screen.findByRole("button", { name });
  const holding = (status: string) =>
    hrApiMock.listPayrollPeriods.mockResolvedValue({ periods: [row(status)] });
  const unanswered = (call: ReturnType<typeof vi.fn>) => {
    let answer: (value: unknown) => void = () => {};
    call.mockReturnValue(new Promise((resolve) => (answer = resolve)));
    return (value: unknown) => act(async () => answer(value));
  };
  const clickTwiceAtOnce = (element: HTMLElement) =>
    act(async () => {
      fireEvent.click(element);
      fireEvent.click(element);
    });

  const ACTIONS = [
    ["Approve", "calculated", "approvePayroll", "approved"],
    ["Mark Paid", "approved", "markPayrollPaid", "paid"],
  ] as const;

  beforeEach(() => {
    vi.clearAllMocks();
    capsState.payrollWrite = true;
    vi.mocked(window.confirm).mockReturnValue(true);
    hrApiMock.listBonusRuns.mockResolvedValue({ runs: [] });
  });

  it.each(ACTIONS)(
    "%s asks first, naming the period and the total, and Cancel sends nothing",
    async (label, status, call) => {
      holding(status);
      vi.mocked(window.confirm).mockReturnValue(false);
      render(<PayrollPage />);

      await userEvent.click(await button(label));

      expect(window.confirm).toHaveBeenCalledWith(
        expect.stringContaining("11/2026"),
      );
      expect(window.confirm).toHaveBeenCalledWith(
        expect.stringContaining(formatIDR(1000)),
      );
      expect(hrApiMock[call]).not.toHaveBeenCalled();
      expect(screen.getByRole("button", { name: label })).toBeEnabled();
    },
  );

  it.each(ACTIONS)(
    "%s sends one request for two clicks and changes nothing until the answer",
    async (label, status, call, next) => {
      holding(status);
      const answer = unanswered(hrApiMock[call]);
      render(<PayrollPage />);
      const action = await button(label);

      await clickTwiceAtOnce(action);

      expect(hrApiMock[call]).toHaveBeenCalledTimes(1);
      expect(hrApiMock[call]).toHaveBeenCalledWith(4);
      expect(window.confirm).toHaveBeenCalledTimes(1);
      expect(action).toBeDisabled();
      expect(screen.getByText(status)).toBeInTheDocument();
      expect(toastMock.success).not.toHaveBeenCalled();

      await answer(saved(next));

      expect(screen.getByText(next)).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: label })).toBeNull();
      expect(screen.getByText(/1 payslips/)).toHaveTextContent(
        formatIDR(1000).replace(/\s/g, " "),
      );
      expect(toastMock.success).toHaveBeenCalledTimes(1);
      expect(toastMock.error).not.toHaveBeenCalled();
      expect(hrApiMock[call]).toHaveBeenCalledTimes(1);
    },
  );

  it.each(ACTIONS)(
    "%s shows the status the server returns, not the one it expected",
    async (label, status, call) => {
      holding(status);
      hrApiMock[call].mockResolvedValue(saved("draft"));
      render(<PayrollPage />);

      await userEvent.click(await button(label));

      expect(await screen.findByText("draft")).toBeInTheDocument();
    },
  );

  it.each(ACTIONS)(
    "%s refused: the error is shown, the status stays, and it can be tried again",
    async (label, status, call) => {
      holding(status);
      hrApiMock[call].mockRejectedValue(new Error("Refused"));
      render(<PayrollPage />);

      await userEvent.click(await button(label));

      await waitFor(() =>
        expect(toastMock.error).toHaveBeenCalledWith("Refused"),
      );
      expect(toastMock.success).not.toHaveBeenCalled();
      expect(screen.getByText(status)).toBeInTheDocument();
      await waitFor(() =>
        expect(screen.getByRole("button", { name: label })).toBeEnabled(),
      );
      await userEvent.click(screen.getByRole("button", { name: label }));
      expect(hrApiMock[call]).toHaveBeenCalledTimes(2);
    },
  );

  it.each(ACTIONS)(
    "%s refused because the period moved on: the list is read again",
    async (label, status, call, next) => {
      hrApiMock.listPayrollPeriods
        .mockResolvedValueOnce({ periods: [row(status)] })
        .mockResolvedValueOnce({ periods: [row(next)] });
      hrApiMock[call].mockRejectedValue(new Error("Not in that status"));
      render(<PayrollPage />);

      await userEvent.click(await button(label));

      expect(await screen.findByText(next)).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: label })).toBeNull();
    },
  );

  describe("a stale period of a past month", () => {
    beforeEach(() => {
      vi.useFakeTimers({ toFake: ["Date"] });
      vi.setSystemTime(new Date("2026-12-14T04:00:00Z"));
      holding("calculated");
    });
    afterEach(() => {
      vi.useRealTimers();
    });

    it("is recalculated for its own month, after Approve is refused as stale", async () => {
      hrApiMock.approvePayroll.mockRejectedValue(
        new ApiError(
          "Bonuses changed since this payroll was calculated; recalculate before approving",
          409,
        ),
      );
      hrApiMock.calculatePayroll.mockResolvedValue({ success: true });
      render(<PayrollPage />);
      await userEvent.click(await button("Approve"));
      await waitFor(() => expect(toastMock.error).toHaveBeenCalledTimes(1));

      await userEvent.click(await button("Recalculate"));

      await waitFor(() =>
        expect(toastMock.success).toHaveBeenCalledWith("Payroll calculated"),
      );
      expect(hrApiMock.calculatePayroll).toHaveBeenCalledTimes(1);
      expect(hrApiMock.calculatePayroll).toHaveBeenCalledWith(11, 2026);
      expect(hrApiMock.listPayrollPeriods).toHaveBeenCalledTimes(3);
    });

    it("sends one recalculation for two clicks and holds Approve meanwhile", async () => {
      const answer = unanswered(hrApiMock.calculatePayroll);
      render(<PayrollPage />);
      const recalculate = await button("Recalculate");

      await clickTwiceAtOnce(recalculate);

      expect(hrApiMock.calculatePayroll).toHaveBeenCalledTimes(1);
      expect(recalculate).toBeDisabled();
      expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
      await answer({ success: true });
      expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled();
    });

    it("asks first, naming the month and what changes, and Cancel sends nothing", async () => {
      vi.mocked(window.confirm).mockReturnValue(false);
      render(<PayrollPage />);

      await userEvent.click(await button("Recalculate"));

      expect(window.confirm).toHaveBeenCalledWith(
        expect.stringContaining("11/2026"),
      );
      expect(window.confirm).toHaveBeenCalledWith(
        expect.stringContaining(
          "today's base salaries and today's payroll roster",
        ),
      );
      expect(hrApiMock.calculatePayroll).not.toHaveBeenCalled();
      expect(screen.getByRole("button", { name: "Recalculate" })).toBeEnabled();
    });

    it("sends one calculation for that month once confirmed", async () => {
      hrApiMock.calculatePayroll.mockResolvedValue({ success: true });
      render(<PayrollPage />);

      await userEvent.click(await button("Recalculate"));

      expect(window.confirm).toHaveBeenCalledTimes(1);
      expect(hrApiMock.calculatePayroll).toHaveBeenCalledTimes(1);
      expect(hrApiMock.calculatePayroll).toHaveBeenCalledWith(11, 2026);
    });

    it("does not ask for the current month in Bali", async () => {
      vi.setSystemTime(new Date("2026-11-30T15:00:00Z"));
      hrApiMock.calculatePayroll.mockResolvedValue({ success: true });
      render(<PayrollPage />);

      await userEvent.click(await button("Recalculate"));

      expect(window.confirm).not.toHaveBeenCalled();
      expect(hrApiMock.calculatePayroll).toHaveBeenCalledTimes(1);
      expect(hrApiMock.calculatePayroll).toHaveBeenCalledWith(11, 2026);
    });

    it("shows the server's refusal and reads the list again", async () => {
      hrApiMock.listPayrollPeriods
        .mockResolvedValueOnce({ periods: [row("calculated")] })
        .mockResolvedValueOnce({ periods: [row("approved")] });
      hrApiMock.calculatePayroll.mockRejectedValue(
        new ApiError("This payroll period is closed", 409),
      );
      render(<PayrollPage />);

      await userEvent.click(await button("Recalculate"));

      expect(await screen.findByText("approved")).toBeInTheDocument();
      expect(toastMock.error).toHaveBeenCalledWith(
        "This payroll period is closed",
      );
      expect(screen.queryByRole("button", { name: "Recalculate" })).toBeNull();
    });
  });

  it.each([
    ["approved", true],
    ["paid", true],
    ["calculated", false],
  ])(
    "offers no Recalculate on a period that is %s (payroll writer: %s)",
    async (status, writer) => {
      capsState.payrollWrite = writer;
      holding(status);
      render(<PayrollPage />);

      expect(await screen.findByText("11/2026")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Recalculate" })).toBeNull();
    },
  );
});
