import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const hrApi = vi.hoisted(() => ({
  listPayrollPeriods: vi.fn(),
  listPayslips: vi.fn(),
  listBonusRuns: vi.fn(),
  setDecemberPph21: vi.fn(),
}));
const who = vi.hoisted(() => ({ payrollWrite: true }));
const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));
vi.mock("@/lib/api/hr/hr", () => hrApi);
vi.mock("sonner", () => ({ toast }));
vi.mock("@/lib/hr/use-hr-capabilities", () => ({
  useHrCapabilities: () => ({
    capabilities: { hr_admin: true, hr_payroll_write: who.payrollWrite },
    loaded: true,
  }),
}));

import PayrollPage from "../page";

const period = (change: object = {}) => ({
  id: 12,
  payroll_month: 12,
  payroll_year: 2026,
  status: "calculated",
  payslip_count: 2,
  total_net: 1000,
  ...change,
});
const slip = (employee_id: number, change: object = {}) => ({
  id: 100 + employee_id,
  employee_id,
  employee_name: `Staff ${employee_id}`,
  base_salary_idr: 6_000_000,
  net_salary_idr: 5_925_000,
  december_pph21_idr: null,
  ...change,
});

async function open(change: object = {}) {
  hrApi.listPayrollPeriods.mockImplementation(async () => ({
    periods: [period(change)],
  }));
  render(<PayrollPage />);
  await screen.findByText(/2 payslips/);
}
const field = (id: number) => screen.findByLabelText(`PPh21 Staff ${id}`);
const save = (id: number) =>
  screen.getByRole("button", { name: `Save PPh21 Staff ${id}` });

beforeEach(() => {
  vi.clearAllMocks();
  who.payrollWrite = true;
  hrApi.listBonusRuns.mockResolvedValue({ runs: [] });
  hrApi.listPayslips.mockResolvedValue({ payslips: [slip(1), slip(2)] });
  hrApi.setDecemberPph21.mockResolvedValue({});
});

describe("the December PPh21 list", () => {
  it("sends one person's figure and reads the slips again", async () => {
    await open();
    await userEvent.type(await field(1), "-40000");
    await userEvent.type(await field(2), "15000");
    hrApi.listPayslips.mockResolvedValue({
      // The recalculated slip of the same person carries another id.
      payslips: [
        slip(1, { december_pph21_idr: -40_000 }),
        slip(2, { id: 202 }),
      ],
    });
    await userEvent.click(save(1));
    expect(hrApi.setDecemberPph21).toHaveBeenCalledWith(101, -40000);
    expect(hrApi.listPayslips).toHaveBeenCalledWith({ period_id: 12 });
    expect(await screen.findByText(/1 of 2 missing/)).toBeInTheDocument();
    expect(await field(1)).toHaveValue("");
    expect(await field(2)).toHaveValue("15000");
    await userEvent.click(save(2));
    expect(hrApi.setDecemberPph21).toHaveBeenLastCalledWith(202, 15000);
  });

  it.each(["75.000", "75,000", "abc", "1e5", "-"])(
    "does not send %j",
    async (typed) => {
      await open();
      await userEvent.type(await field(1), typed);
      expect(save(1)).toBeDisabled();
    },
  );

  it("counts an entered zero as entered", async () => {
    hrApi.listPayslips.mockResolvedValue({
      payslips: [slip(1, { december_pph21_idr: 0 })],
    });
    await open();
    expect(await screen.findByText(/0 of 1 missing/)).toBeInTheDocument();
  });

  it("keeps what was typed when the server refuses", async () => {
    hrApi.setDecemberPph21.mockRejectedValue(new Error("period is approved"));
    await open();
    await userEvent.type(await field(1), "0");
    await userEvent.click(save(1));
    expect(toast.error).toHaveBeenCalledWith("period is approved");
    expect(await field(1)).toHaveValue("0");
  });

  it("says so when the slips cannot be read", async () => {
    hrApi.listPayslips.mockRejectedValue(new Error("x"));
    await open();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The December payslips could not be loaded.",
    );
  });

  it.each([
    ["an approved period", { status: "approved" }],
    ["another month", { payroll_month: 11 }],
    ["December 2025", { payroll_year: 2025 }],
  ])("is not offered for %s", async (_name, change) => {
    await open(change);
    await waitFor(() => expect(hrApi.listBonusRuns).toHaveBeenCalled());
    expect(hrApi.listPayslips).not.toHaveBeenCalled();
  });

  it("is not offered to an admin who cannot run payroll", async () => {
    who.payrollWrite = false;
    await open();
    expect(hrApi.listPayslips).not.toHaveBeenCalled();
  });
});
