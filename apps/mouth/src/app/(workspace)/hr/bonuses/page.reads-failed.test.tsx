/**
 * The off-payroll filter comes from the roster read, not from the ledger. A failed
 * roster read must not count as "nobody is off payroll": the CSV is what gets paid.
 * Invented values only.
 */
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/error-handler";
import BonusesPage from "./page";

const hrApiMock = vi.hoisted(() => ({
  listBonuses: vi.fn(),
  listBonusHistorical: vi.fn(),
  approveBonus: vi.fn(),
  rejectBonus: vi.fn(),
  deleteBonus: vi.fn(),
  createManualBonus: vi.fn(),
  listEmployees: vi.fn(),
  listBonusPracticeTypes: vi.fn(),
  getCapabilities: vi.fn(),
}));
vi.mock("@/lib/api/hr/hr", () => hrApiMock);
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

const ROSTER = [
  {
    id: 1,
    full_name: "Fake Paid",
    email: "fake.paid@example.com",
    department: "setup",
  },
  {
    id: 2,
    full_name: "Fake Offroll",
    email: "fake.offroll@example.com",
    department: "office",
    on_payroll: false,
  },
];

const row = (id: number, employee: number, name: string, amount: number) => ({
  id,
  practice_id: 10,
  employee_id: employee,
  payroll_period_id: null,
  bonus_rate_id: null,
  practice_type_code: "visa_fake",
  amount_idr: amount,
  status: "approved",
  awarded_at: "2026-07-10T02:00:00.000Z",
  awarded_by: null,
  approved_by: null,
  approved_at: null,
  employee_name: name,
  employee_email: `fake.${employee}@example.com`,
  practice_status: "completed",
  client_name: null,
  notes: null,
  source: "practice",
});

const CSV =
  "month,employee_id,employee_name,employee_email,bonus_count,pending_idr,approved_idr,paid_idr,total_idr\n" +
  "2026-07,1,Fake Paid,fake.1@example.com,1,0,600000,0,600000\n";

const csvButton = () => screen.getByRole("button", { name: /CSV/ });

let blobs: Blob[];
const createObjectURL = URL.createObjectURL;
const revokeObjectURL = URL.revokeObjectURL;

const textOf = (blob: Blob) =>
  new Promise<string>((resolve) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.readAsText(blob);
  });

beforeEach(() => {
  vi.clearAllMocks();
  blobs = [];
  URL.createObjectURL = vi.fn((b: Blob) => {
    blobs.push(b);
    return "blob:fake";
  });
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  hrApiMock.listBonuses.mockResolvedValue({
    bonuses: [
      row(1, 1, "Fake Paid", 600_000),
      row(2, 2, "Fake Offroll", 77_000),
    ],
    count: 2,
  });
  hrApiMock.listBonusHistorical.mockResolvedValue({ records: [], count: 0 });
  hrApiMock.listEmployees.mockResolvedValue({ employees: ROSTER, count: 2 });
  hrApiMock.listBonusPracticeTypes.mockResolvedValue({
    practice_types: [],
    count: 0,
  });
  hrApiMock.getCapabilities.mockResolvedValue({
    hr_admin: true,
    accounting_admin: false,
    has_employee_record: true,
    people_scope: "all",
    hr_edit: true,
  });
});

afterEach(() => {
  URL.createObjectURL = createObjectURL;
  URL.revokeObjectURL = revokeObjectURL;
  vi.restoreAllMocks();
});

describe("BonusesPage payment CSV", () => {
  it("is unchanged when every read succeeds, with no alert", async () => {
    const user = userEvent.setup();
    render(<BonusesPage />);
    await screen.findByRole("table");
    expect(screen.queryByRole("alert")).toBeNull();
    await user.click(csvButton());
    expect(await textOf(blobs[0])).toBe(CSV);
  });

  it.each([
    ["a server error", () => Promise.reject(new ApiError("boom", 500))],
    ["a timeout", () => Promise.reject(new Error("timeout"))],
    ["an answer without a list", () => Promise.resolve({})],
  ])(
    "is blocked, with the reason, when the employees read fails (%s)",
    async (_label, answer) => {
      hrApiMock.listEmployees.mockImplementation(answer);
      const user = userEvent.setup();
      render(<BonusesPage />);
      const alert = await screen.findByRole("alert");
      expect(alert).toHaveTextContent("The employee list could not be loaded");
      expect(alert).toHaveTextContent("CSV export");
      expect(csvButton()).toBeDisabled();
      await user.click(csvButton());
      expect(blobs).toHaveLength(0);
      // No member total: it would count the off-payroll person.
      expect(screen.queryByRole("table")).toBeNull();
    },
  );

  it("comes back whole on Retry", async () => {
    hrApiMock.listEmployees.mockRejectedValueOnce(new Error("503"));
    const user = userEvent.setup();
    render(<BonusesPage />);
    await screen.findByRole("alert");

    await user.click(screen.getByRole("button", { name: "Retry" }));

    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    const table = screen.getByRole("table");
    expect(within(table).queryByText(/Fake Offroll/)).toBeNull();
    expect(within(table).getByText(/Fake Paid/)).toBeInTheDocument();
    await user.click(csvButton());
    expect(await textOf(blobs[0])).toBe(CSV);
  });

  it.each([
    ["a server error", () => Promise.reject(new ApiError("boom", 500))],
    ["an answer without a list", () => Promise.resolve({})],
  ])(
    "says the PDF recap is missing (%s), keeps the CSV, and Retry clears it",
    async (_label, answer) => {
      hrApiMock.listBonusHistorical.mockImplementationOnce(answer);
      const user = userEvent.setup();
      render(<BonusesPage />);
      const alert = await screen.findByRole("alert");
      expect(alert).toHaveTextContent("The PDF recap could not be loaded");
      await user.click(csvButton());
      expect(await textOf(blobs[0])).toBe(CSV);

      await user.click(screen.getByRole("button", { name: "Retry" }));

      await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
      expect(hrApiMock.listBonusHistorical).toHaveBeenCalledTimes(2);
    },
  );

  it("is not blocked for a team member, who gets 403 on both admin reads", async () => {
    const refused = new ApiError("HR admin access required", 403);
    hrApiMock.listEmployees.mockRejectedValue(refused);
    hrApiMock.listBonusHistorical.mockRejectedValue(refused);
    render(<BonusesPage />);
    await screen.findByText("July 2026");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(csvButton()).toBeEnabled();
  });
});
