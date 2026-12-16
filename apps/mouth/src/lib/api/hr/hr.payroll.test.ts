import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/logger", () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));

import { ApiError } from "@/lib/api";
import * as hr from "./hr";

const fetchMock = vi.fn();

function answer(body: unknown, status = 200): void {
  fetchMock.mockImplementation(
    async () =>
      new Response(JSON.stringify(body), {
        status,
        headers: { "content-type": "application/json" },
      }),
  );
}

/** [method, url, parsed body] of the only request made. */
function sent(): [string, string, unknown] {
  expect(fetchMock).toHaveBeenCalledTimes(1);
  const [url, init] = fetchMock.mock.calls[0];
  return [
    init.method ?? "GET",
    url,
    init.body === undefined ? undefined : JSON.parse(init.body),
  ];
}

beforeEach(() => {
  fetchMock.mockReset();
  answer({ success: true });
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

const leave = {
  leave_type_id: 2,
  start_date: "2026-11-03",
  end_date: "2026-11-04",
  total_days: 2,
};
const figures = { approved_total_idr: 300000, pending_count: 2 };

const writes: [string, () => Promise<unknown>, string, unknown][] = [
  [
    "calculates a month",
    () => hr.calculatePayroll(11, 2026),
    "/api/hr/payroll/calculate",
    { month: 11, year: 2026 },
  ],
  [
    "approves a period",
    () => hr.approvePayroll(7),
    "/api/hr/payroll/7/approve",
    {},
  ],
  [
    "marks a period paid",
    () => hr.markPayrollPaid(7),
    "/api/hr/payroll/7/mark-paid",
    {},
  ],
  [
    "approves a bonus run with the figures shown",
    () => hr.approveBonusRun("2026-11", figures),
    "/api/hr/bonus-runs/2026-11/approve",
    figures,
  ],
  [
    "marks a bonus run paid",
    () => hr.markBonusRunPaid("2026-11"),
    "/api/hr/bonus-runs/2026-11/mark-paid",
    {},
  ],
  [
    "requests leave",
    () => hr.requestLeave(leave),
    "/api/hr/leave/request",
    leave,
  ],
  ["approves leave", () => hr.approveLeave(9), "/api/hr/leave/9/approve", {}],
  [
    "rejects leave with its reason",
    () => hr.rejectLeave(9, "busy week"),
    "/api/hr/leave/9/reject",
    { reason: "busy week" },
  ],
  [
    "rejects leave without a reason",
    () => hr.rejectLeave(9),
    "/api/hr/leave/9/reject",
    {},
  ],
];

const reads: [string, () => Promise<unknown>, string][] = [
  ["payroll periods", () => hr.listPayrollPeriods(), "/api/hr/payroll/periods"],
  ["all payslips", () => hr.listPayslips(), "/api/hr/payslips"],
  [
    "one period's payslips, dropping empty filters",
    () => hr.listPayslips({ period_id: 7, employee_id: null }),
    "/api/hr/payslips?period_id=7",
  ],
  ["one payslip", () => hr.getPayslipDetail(5), "/api/hr/payslips/5"],
  ["bonus runs", () => hr.listBonusRuns(), "/api/hr/bonus-runs"],
  ["leave types", () => hr.getLeaveTypes(), "/api/hr/leave/types"],
  [
    "leave requests by status",
    () => hr.listLeaveRequests({ status: "pending" }),
    "/api/hr/leave/requests?status=pending",
  ],
  [
    "one balance",
    () => hr.getLeaveBalance({ employee_id: 3, year: 2026 }),
    "/api/hr/leave/balance?employee_id=3&year=2026",
  ],
  [
    "the team summary",
    () => hr.getTeamLeaveSummary({ year: 2026 }),
    "/api/hr/leave/team-summary?year=2026",
  ],
];

describe("payroll, bonus-run and leave client on the wire", () => {
  it.each(writes)("%s", async (_name, call, url, body) => {
    await call();
    expect(sent()).toEqual(["POST", url, body]);
  });

  it.each(reads)("reads %s", async (_name, call, url) => {
    answer({ marker: url });
    await expect(call()).resolves.toEqual({ marker: url });
    expect(sent()).toEqual(["GET", url, undefined]);
  });

  it.each([
    [
      "bonus_run_changed",
      () => hr.approveBonusRun("2026-11", figures),
      "The run moved",
    ],
    ["payroll_roster_changed", () => hr.approvePayroll(7), "The roster moved"],
  ])("surfaces a 409 %s as an ApiError", async (code, call, detail) => {
    answer({ detail, code }, 409);
    const error = await call().catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ statusCode: 409, code, message: detail });
  });
});
