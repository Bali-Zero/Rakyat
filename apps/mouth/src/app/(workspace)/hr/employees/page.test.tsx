/**
 * Defect 1 (2026-08-19 audit): the Add-Employee "Team Member" select used the
 * raw useTeamMembers() feed with zero role filtering — a client OR a service
 * account (e.g. the "monitoring" login-healthcheck probe) could be picked and
 * an admin could create an HR/payroll record for a machine.
 *
 * Guilt: neither a client nor a service-account role may appear in the select.
 * Innocence: a real, free-text team-role title still appears.
 */
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import EmployeesPage from "./page";

const hrApiMock = vi.hoisted(() => ({
  listEmployees: vi.fn(),
  upsertEmployee: vi.fn(),
}));

vi.mock("@/lib/api/hr/hr", () => hrApiMock);

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

const useTeamMembersMock = vi.hoisted(() => vi.fn());
const capsState = vi.hoisted(() => ({ write: true }));
vi.mock("@/lib/hr/use-hr-capabilities", () => ({
  useHrCapabilities: () => ({
    capabilities: { hr_card_write: capsState.write },
    loaded: true,
    failed: false,
  }),
}));

vi.mock("@/hooks/useTeamMembers", async () => {
  const actual = await vi.importActual<typeof import("@/hooks/useTeamMembers")>(
    "@/hooks/useTeamMembers",
  );
  return {
    ...actual,
    useTeamMembers: useTeamMembersMock,
  };
});

const TEAM_MEMBERS = [
  {
    id: "human-1",
    email: "reception@balizero.com",
    full_name: "Dea",
    name: "Dea",
    role: "Reception",
    avatar_url: null,
    avatar: null,
  },
  {
    id: "client-1",
    email: "client@example.com",
    full_name: "Client Example",
    name: "Client",
    role: "client",
    avatar_url: null,
    avatar: null,
  },
  {
    id: "probe-1",
    email: "probe@balizero.com",
    full_name: "Login Healthcheck Probe",
    name: "Probe",
    role: "monitoring",
    avatar_url: null,
    avatar: null,
  },
];

beforeEach(() => {
  vi.clearAllMocks();
  capsState.write = true;
  hrApiMock.listEmployees.mockResolvedValue({ employees: [] });
  useTeamMembersMock.mockReturnValue({ data: TEAM_MEMBERS, isLoading: false });
});

async function openForm() {
  const user = userEvent.setup();
  await user.click(
    await screen.findByRole("button", { name: /add employee/i }),
  );
}

describe("EmployeesPage table", () => {
  it("renders active people only, even when the list carries an inactive row", async () => {
    hrApiMock.listEmployees.mockResolvedValue({
      employees: [
        {
          id: 1,
          team_member_id: "a",
          full_name: "Active Person",
          email: "active@example.test",
          role: "Consultant",
          is_active: true,
        },
        {
          id: 2,
          team_member_id: "b",
          full_name: "Inactive Person",
          email: "inactive@example.test",
          role: "Consultant",
          is_active: false,
        },
      ],
    });
    render(<EmployeesPage />);
    expect(await screen.findByText("active@example.test")).toBeTruthy();
    expect(screen.queryByText("inactive@example.test")).toBeNull();
  });
});

describe("EmployeesPage team-member select", () => {
  it("excludes clients and service accounts from the Team Member dropdown", async () => {
    render(<EmployeesPage />);
    await openForm();

    const select = await screen.findByRole("combobox", {
      name: /team member/i,
    });
    const optionLabels = Array.from(select.querySelectorAll("option")).map(
      (o) => o.textContent,
    );

    expect(optionLabels.some((label) => label?.includes("Dea"))).toBe(true);
    expect(
      optionLabels.some((label) => label?.includes("Client Example")),
    ).toBe(false);
    expect(
      optionLabels.some((label) => label?.includes("Login Healthcheck Probe")),
    ).toBe(false);
  });

  it("still offers a real human team member (innocence)", async () => {
    render(<EmployeesPage />);
    await openForm();

    const select = await screen.findByRole("combobox", {
      name: /team member/i,
    });
    await waitFor(() => {
      expect(select.querySelectorAll("option")).toHaveLength(2); // placeholder + Dea
    });
  });
});

describe("EmployeesPage team-member select for a department-scoped writer", () => {
  // /api/team/members answers the accountant with their own department only.
  const record = (over: Record<string, unknown>) => ({
    id: 1,
    team_member_id: "other-dept",
    full_name: "Other Department",
    email: "other@example.test",
    role: "Consultant",
    is_active: true,
    hire_date: "2026-01-05",
    base_salary_idr: 1_234_000,
    ptkp_status: "K/1",
    ...over,
  });

  async function optionValues() {
    const select = await screen.findByRole("combobox", {
      name: /team member/i,
    });
    return Array.from(select.querySelectorAll("option")).map((o) => o.value);
  }

  it("offers active recorded people the roster left out, and fills their form", async () => {
    hrApiMock.listEmployees.mockResolvedValue({ employees: [record({})] });
    render(<EmployeesPage />);
    await openForm();
    expect(await optionValues()).toEqual(["", "human-1", "other-dept"]);

    await userEvent.selectOptions(
      screen.getByRole("combobox", { name: /team member/i }),
      "other-dept",
    );
    expect(screen.getByDisplayValue("1234000")).toBeTruthy();
    expect(screen.getByDisplayValue("K/1")).toBeTruthy();
  });

  it("lists nobody twice and adds no inactive, client or service-account record", async () => {
    hrApiMock.listEmployees.mockResolvedValue({
      employees: [
        record({ id: 1, team_member_id: "human-1" }),
        record({ id: 2, team_member_id: "gone", is_active: false }),
        record({ id: 3, team_member_id: "client-2", role: "client" }),
        record({ id: 4, team_member_id: "probe-2", role: "monitoring" }),
      ],
    });
    render(<EmployeesPage />);
    await openForm();
    expect(await optionValues()).toEqual(["", "human-1"]);
  });
});

describe("EmployeesPage write controls", () => {
  it("hides Add Employee from an HR admin who may not write cards", async () => {
    capsState.write = false;
    render(<EmployeesPage />);
    await screen.findByText(/total/);
    expect(screen.queryByRole("button", { name: /add employee/i })).toBeNull();
  });
});
