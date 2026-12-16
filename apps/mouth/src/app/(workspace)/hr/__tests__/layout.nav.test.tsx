import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { getCapabilitiesMock, getProfileMock } = vi.hoisted(() => ({
  getCapabilitiesMock: vi.fn(),
  getProfileMock: vi.fn(),
}));

vi.mock("next/navigation", () => ({ usePathname: () => "/hr" }));
vi.mock("@/lib/api", () => ({ api: { getProfile: getProfileMock } }));
vi.mock("@/lib/api/hr/hr", () => ({ getCapabilities: getCapabilitiesMock }));

import HRLayout from "../layout";

const HIDDEN_FROM_A_MEMBER = [
  "Team overview",
  "Employees",
  "Bonuses",
  "Payroll",
  "Leave",
  "Accounting",
];

function hrefs(): string[] {
  return screen
    .getAllByRole("link")
    .map((a) => a.getAttribute("href") ?? "")
    .filter((h, i, all) => all.indexOf(h) === i);
}

describe("HR layout navigation", () => {
  beforeEach(() => {
    getCapabilitiesMock.mockReset();
    getProfileMock.mockReset();
    getProfileMock.mockResolvedValue({ email: "member@balizero.com" });
  });

  it("shows the private link only with an explicit server grant", async () => {
    getCapabilitiesMock.mockResolvedValue({ impact_view: true });
    render(<HRLayout>x</HRLayout>);
    await waitFor(() => expect(hrefs()).toEqual(["/hr/me", "/hr/impact"]));
  });

  it("shows a member only their own HR pages", async () => {
    getCapabilitiesMock.mockResolvedValue({
      hr_admin: false,
      accounting_admin: false,
      has_employee_record: true,
      people_scope: null,
      hr_edit: false,
    });
    render(<HRLayout>x</HRLayout>);
    await waitFor(() => expect(getCapabilitiesMock).toHaveBeenCalled());
    expect(hrefs()).toEqual(["/hr/me"]);
    expect(screen.getAllByText("My HR").length).toBeGreaterThan(0);
    for (const label of HIDDEN_FROM_A_MEMBER) {
      expect(screen.queryByText(label)).not.toBeInTheDocument();
    }
  });

  it("keeps Accounting for an accounting admin who is not an HR admin", async () => {
    getCapabilitiesMock.mockResolvedValue({
      hr_admin: false,
      accounting_admin: true,
      has_employee_record: true,
      people_scope: null,
      hr_edit: false,
    });
    render(<HRLayout>x</HRLayout>);
    await waitFor(() => expect(hrefs()).toContain("/accounting"));
    expect(hrefs()).toEqual(["/hr/me", "/accounting"]);
  });

  it("adds the admin pages for an HR admin, without accounting", async () => {
    getCapabilitiesMock.mockResolvedValue({
      hr_admin: true,
      accounting_admin: false,
      has_employee_record: true,
      people_scope: "all",
      hr_edit: true,
    });
    render(<HRLayout>x</HRLayout>);
    await waitFor(() => expect(hrefs()).toContain("/hr/settings"));
    expect(hrefs()).toEqual([
      "/hr/me",
      "/hr/bonuses",
      "/hr/payroll",
      "/hr/leave",
      "/hr/settings",
    ]);
    expect(screen.queryByText("People")).not.toBeInTheDocument();
    expect(screen.queryByText("Team overview")).not.toBeInTheDocument();
    expect(screen.queryByText("Employees")).not.toBeInTheDocument();
    expect(hrefs()).not.toContain("/accounting");
    expect(hrefs()).not.toContain("/hr/owner-cashout");
  });

  it("shows a scoped viewer only My HR", async () => {
    getCapabilitiesMock.mockResolvedValue({
      hr_admin: false,
      accounting_admin: false,
      has_employee_record: true,
      people_scope: "scoped",
      hr_edit: false,
    });
    render(<HRLayout>x</HRLayout>);
    await waitFor(() => expect(getCapabilitiesMock).toHaveBeenCalled());
    expect(hrefs()).toEqual(["/hr/me"]);
  });

  it("links accounting for an accounting admin", async () => {
    getCapabilitiesMock.mockResolvedValue({
      hr_admin: true,
      accounting_admin: true,
      has_employee_record: true,
      people_scope: "all",
      hr_edit: true,
    });
    render(<HRLayout>x</HRLayout>);
    await waitFor(() => expect(hrefs()).toContain("/accounting"));
  });

  it("shows Agent margin to the owner only", async () => {
    getCapabilitiesMock.mockResolvedValue({
      hr_admin: true,
      accounting_admin: false,
      has_employee_record: true,
      people_scope: "all",
      hr_edit: true,
    });
    getProfileMock.mockResolvedValue({ email: "zero@balizero.com" });
    const { unmount } = render(<HRLayout>x</HRLayout>);
    await waitFor(() => expect(hrefs()).toContain("/hr/owner-cashout/agent"));
    unmount();
    getProfileMock.mockResolvedValue({ email: "member@balizero.com" });
    render(<HRLayout>x</HRLayout>);
    await waitFor(() => expect(getCapabilitiesMock).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(hrefs()).toContain("/hr/me"));
    expect(hrefs()).not.toContain("/hr/owner-cashout/agent");
  });
});
