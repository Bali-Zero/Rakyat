import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { accessMock } = vi.hoisted(() => ({ accessMock: vi.fn() }));

vi.mock("next/navigation", () => ({ usePathname: () => "/hr/me" }));
vi.mock("@/lib/api", () => ({
  api: { getProfile: vi.fn().mockResolvedValue({ email: "a@example.com" }) },
}));
vi.mock("@/lib/api/hr/hr", () => ({
  getCapabilities: vi.fn().mockResolvedValue({
    hr_admin: false,
    accounting_admin: false,
    has_employee_record: true,
    people_scope: null,
    hr_edit: false,
  }),
}));
vi.mock("@/lib/api/hr/editorial", () => ({ getEditorialAccess: accessMock }));

import HRLayout from "../layout";

const editorialLinks = () =>
  screen.queryAllByRole("link", { name: /Editorial/ });
const access = (can_contribute: boolean, can_review: boolean) => ({
  can_contribute,
  can_review,
  can_configure: true,
});

describe("HR layout: Editorial gate", () => {
  beforeEach(() => {
    accessMock.mockReset();
  });

  it("shows nothing while the access answer is pending", async () => {
    accessMock.mockReturnValue(new Promise(() => {}));
    render(<HRLayout>x</HRLayout>);
    await waitFor(() => expect(accessMock).toHaveBeenCalled());
    expect(editorialLinks()).toHaveLength(0);
  });

  it.each([
    ["a contributor", true, false],
    ["a reviewer", false, true],
  ])("links /hr/editorial for %s", async (_who, contribute, review) => {
    accessMock.mockResolvedValue(access(contribute, review));
    render(<HRLayout>x</HRLayout>);
    await waitFor(() => expect(editorialLinks().length).toBeGreaterThan(0));
    expect(editorialLinks()[0]).toHaveAttribute("href", "/hr/editorial");
  });

  it("stays hidden with neither flag, even for a settings writer", async () => {
    accessMock.mockResolvedValue(access(false, false));
    render(<HRLayout>x</HRLayout>);
    await waitFor(() => expect(accessMock).toHaveBeenCalled());
    await Promise.resolve();
    expect(editorialLinks()).toHaveLength(0);
  });

  it("stays hidden when the access read fails", async () => {
    accessMock.mockRejectedValue(new Error("404"));
    render(<HRLayout>x</HRLayout>);
    await waitFor(() => expect(accessMock).toHaveBeenCalled());
    await Promise.resolve();
    expect(editorialLinks()).toHaveLength(0);
  });
});
