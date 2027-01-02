import { Suspense } from "react";
import { act, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { getPayslipDetail } = vi.hoisted(() => ({
  getPayslipDetail: vi.fn(),
}));
vi.mock("@/lib/api/hr/hr", () => ({ getPayslipDetail }));

import PayslipDetailPage from "./page";

const line = (
  id: number,
  label: string,
  amount_idr: number,
  is_employer: boolean,
) => ({ id, label, amount_idr, is_employer });

const slip = {
  full_name: "Staff A",
  email: "staff.a@example.test",
  payroll_month: 3,
  payroll_year: 2026,
  period_status: "approved",
  base_salary_idr: 5_000_000,
  bonus_total_idr: 300_000,
  allowance_total_idr: 40_000,
  thr_idr: 1_000,
  net_salary_idr: 4_900_000,
  notes: null,
  deductions: [
    line(1, "BPJS staff", 100_000, false),
    line(2, "PPh 21", 20_000, false),
    line(3, "BPJS company", 400_000, true),
    line(4, "JKK company", 7_000, true),
  ],
};

async function open(slipId: string) {
  await act(async () => {
    render(
      <Suspense fallback={null}>
        <PayslipDetailPage params={Promise.resolve({ slipId })} />
      </Suspense>,
    );
  });
}

const rowOf = (label: string) => screen.getByText(label).parentElement!;

beforeEach(() => {
  getPayslipDetail.mockReset();
  getPayslipDetail.mockResolvedValue(slip);
});

describe("payslip detail page", () => {
  it("reads the slip named in the URL and adds up gross and deductions", async () => {
    await open("5");
    expect(getPayslipDetail).toHaveBeenCalledWith(5);
    expect(rowOf("Total Bruto")).toHaveTextContent(/5\.341\.000$/);
    expect(rowOf("Total Potongan")).toHaveTextContent(/-\D*120\.000$/);
    expect(rowOf("Total Kontribusi")).toHaveTextContent(/407\.000$/);
    expect(rowOf("Gaji Bersih")).toHaveTextContent(/4\.900\.000$/);
  });

  it.each([
    [12, 2026, "Pengembalian PPh21"],
    [3, 2026, "Tunjangan"],
  ])(
    "names the allowance of %i/%i for what it is",
    async (payroll_month, payroll_year, label) => {
      getPayslipDetail.mockResolvedValue({
        ...slip,
        payroll_month,
        payroll_year,
      });
      await open("5");
      expect(rowOf(label)).toHaveTextContent(/40\.000$/);
    },
  );

  it("keeps the company's share out of the staff member's deductions", async () => {
    await open("5");
    const staff = within(screen.getByText("Potongan Karyawan").parentElement!);
    expect(staff.getByText("PPh 21")).toBeInTheDocument();
    expect(staff.queryByText("BPJS company")).toBeNull();
  });

  it.each(["abc", ""])(
    "rejects the id %j without asking the server",
    async (slipId) => {
      await open(slipId);
      expect(screen.getByText("Invalid payslip ID")).toBeInTheDocument();
      expect(getPayslipDetail).not.toHaveBeenCalled();
    },
  );

  it("today reads a partly numeric id as its leading number", async () => {
    await open("12abc");
    expect(getPayslipDetail).toHaveBeenCalledWith(12);
  });

  it("says why a slip could not be loaded and shows no figures", async () => {
    getPayslipDetail.mockRejectedValue(new Error("Access denied"));
    await open("5");
    expect(screen.getByText("Access denied")).toBeInTheDocument();
    expect(
      screen.getByText("The requested payslip could not be loaded."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Gaji Bersih")).toBeNull();
    expect(screen.queryByText(/Rp/)).toBeNull();
  });
});
