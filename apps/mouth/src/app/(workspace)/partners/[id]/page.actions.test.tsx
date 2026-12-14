import React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

const partners = vi.hoisted(() => ({
  getPartner: vi.fn(),
  listReferrals: vi.fn(),
  listCommissions: vi.fn(),
  listAuditLog: vi.fn(),
  activatePartner: vi.fn(),
  deactivatePartner: vi.fn(),
  reassignPartner: vi.fn(),
}));
const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));
const admin = vi.hoisted(() => ({ isAdmin: vi.fn(() => false) }));

vi.mock("@/lib/api/partners/partners", () => partners);
vi.mock("@/lib/api", () => ({ api: { isAdmin: admin.isAdmin } }));
vi.mock("@/components/ui/toast", () => ({ useToast: () => toast }));
vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), warn: vi.fn(), info: vi.fn(), debug: vi.fn() },
}));
vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "aaaaaaaa-0000-0000-0000-000000000001" }),
  useRouter: () => ({ push: vi.fn(), back: vi.fn(), replace: vi.fn() }),
}));
vi.mock("next/link", () => ({
  default: ({
    children,
    href,
  }: {
    children: React.ReactNode;
    href: string;
  }) => <a href={href}>{children}</a>,
}));

import PartnerDetailPage from "./page";

const PARTNER_ID = "aaaaaaaa-0000-0000-0000-000000000001";
const BASE = {
  id: PARTNER_ID,
  full_name: "Zz Partner",
  email: "partner@example.test",
  entity_type: "individual",
  tax_withholding_category: "pph23",
  created_at: "2026-02-01T08:00:00Z",
};
const PENDING = { ...BASE, onboarding_status: "pending_approval" };
const ACTIVE = { ...BASE, onboarding_status: "active" };

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

async function renderLoaded(partner: typeof BASE) {
  partners.getPartner.mockResolvedValue(partner);
  render(<PartnerDetailPage />);
  await screen.findByText("Full Name");
}

beforeEach(() => {
  vi.clearAllMocks();
  admin.isAdmin.mockReturnValue(false);
  partners.activatePartner.mockResolvedValue({ success: true });
  partners.deactivatePartner.mockResolvedValue({ success: true });
  partners.reassignPartner.mockResolvedValue({ success: true });
});

describe("the status actions of a partner", () => {
  it("offers Activate while approval is pending, and not Deactivate", async () => {
    await renderLoaded(PENDING);

    expect(screen.getByRole("button", { name: "Activate" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: "Deactivate" })).toBeNull();
  });

  it("offers Deactivate while the partner is active, and not Activate", async () => {
    await renderLoaded(ACTIVE);

    expect(screen.getByRole("button", { name: "Deactivate" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: "Activate" })).toBeNull();
  });

  it("activates once, says the welcome email is queued, and reloads", async () => {
    await renderLoaded(PENDING);
    fireEvent.click(screen.getByRole("button", { name: "Activate" }));

    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith(
        "Partner activated — welcome email queued",
      ),
    );
    expect(partners.activatePartner).toHaveBeenCalledTimes(1);
    expect(partners.activatePartner).toHaveBeenCalledWith(PARTNER_ID);
    expect(partners.getPartner).toHaveBeenCalledTimes(2);
    expect(toast.error).not.toHaveBeenCalled();
  });

  it("claims nothing while the activate route is pending, and sends no second request", async () => {
    const user = userEvent.setup();
    const pending = deferred<{ success: boolean }>();
    partners.activatePartner.mockReturnValue(pending.promise);
    await renderLoaded(PENDING);

    await user.click(screen.getByRole("button", { name: "Activate" }));
    expect(partners.activatePartner).toHaveBeenCalledTimes(1);
    expect(toast.success).not.toHaveBeenCalled();
    expect(partners.getPartner).toHaveBeenCalledTimes(1);

    const button = screen.getByRole("button", { name: "Activate" });
    expect(button).toBeDisabled();
    await user.click(button);
    expect(partners.activatePartner).toHaveBeenCalledTimes(1);

    pending.resolve({ success: true });
    await waitFor(() => expect(toast.success).toHaveBeenCalled());
  });

  it("shows the error when activate fails, and the partner stays pending", async () => {
    partners.activatePartner.mockRejectedValue(new Error("500"));
    await renderLoaded(PENDING);
    fireEvent.click(screen.getByRole("button", { name: "Activate" }));

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith("Failed to activate partner"),
    );
    expect(toast.success).not.toHaveBeenCalled();
    expect(partners.getPartner).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "Activate" })).toBeEnabled();
  });

  it("deactivates once, confirms, and reloads", async () => {
    await renderLoaded(ACTIVE);
    fireEvent.click(screen.getByRole("button", { name: "Deactivate" }));

    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith("Partner deactivated"),
    );
    expect(partners.deactivatePartner).toHaveBeenCalledTimes(1);
    expect(partners.deactivatePartner).toHaveBeenCalledWith(PARTNER_ID);
    expect(partners.getPartner).toHaveBeenCalledTimes(2);
    expect(toast.error).not.toHaveBeenCalled();
  });

  it("claims nothing while the deactivate route is pending, and sends no second request", async () => {
    const user = userEvent.setup();
    const pending = deferred<{ success: boolean }>();
    partners.deactivatePartner.mockReturnValue(pending.promise);
    await renderLoaded(ACTIVE);

    await user.click(screen.getByRole("button", { name: "Deactivate" }));
    expect(partners.deactivatePartner).toHaveBeenCalledTimes(1);
    expect(toast.success).not.toHaveBeenCalled();
    expect(partners.getPartner).toHaveBeenCalledTimes(1);

    const button = screen.getByRole("button", { name: "Deactivate" });
    expect(button).toBeDisabled();
    await user.click(button);
    expect(partners.deactivatePartner).toHaveBeenCalledTimes(1);

    pending.resolve({ success: true });
    await waitFor(() => expect(toast.success).toHaveBeenCalled());
  });

  it("shows the error when deactivate fails, and the partner stays active", async () => {
    partners.deactivatePartner.mockRejectedValue(new Error("500"));
    await renderLoaded(ACTIVE);
    fireEvent.click(screen.getByRole("button", { name: "Deactivate" }));

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith("Failed to deactivate partner"),
    );
    expect(toast.success).not.toHaveBeenCalled();
    expect(partners.getPartner).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "Deactivate" })).toBeEnabled();
  });
});

describe("reassigning a partner", () => {
  it("is not offered to a non-admin", async () => {
    await renderLoaded(ACTIVE);

    expect(screen.queryByRole("button", { name: "Reassign" })).toBeNull();
    expect(partners.reassignPartner).not.toHaveBeenCalled();
  });

  it("sends the team member id and the reason the operator types", async () => {
    admin.isAdmin.mockReturnValue(true);
    const prompt = vi
      .spyOn(window, "prompt")
      .mockReturnValueOnce("team-member-2")
      .mockReturnValueOnce("Coverage change");
    await renderLoaded(ACTIVE);
    fireEvent.click(screen.getByRole("button", { name: "Reassign" }));

    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith("Partner reassigned"),
    );
    expect(partners.reassignPartner).toHaveBeenCalledTimes(1);
    expect(partners.reassignPartner).toHaveBeenCalledWith(PARTNER_ID, {
      new_user_id: "team-member-2",
      reason: "Coverage change",
    });
    expect(partners.getPartner).toHaveBeenCalledTimes(2);
    prompt.mockRestore();
  });

  it("sends nothing when the operator cancels the first prompt", async () => {
    admin.isAdmin.mockReturnValue(true);
    const prompt = vi.spyOn(window, "prompt").mockReturnValueOnce(null);
    await renderLoaded(ACTIVE);
    fireEvent.click(screen.getByRole("button", { name: "Reassign" }));

    expect(partners.reassignPartner).not.toHaveBeenCalled();
    expect(toast.success).not.toHaveBeenCalled();
    prompt.mockRestore();
  });

  it("sends nothing when the operator cancels the reason prompt", async () => {
    admin.isAdmin.mockReturnValue(true);
    const prompt = vi
      .spyOn(window, "prompt")
      .mockReturnValueOnce("team-member-2")
      .mockReturnValueOnce(null);
    await renderLoaded(ACTIVE);
    fireEvent.click(screen.getByRole("button", { name: "Reassign" }));

    expect(partners.reassignPartner).not.toHaveBeenCalled();
    expect(toast.success).not.toHaveBeenCalled();
    prompt.mockRestore();
  });

  it("sends nothing when the reason is only blanks", async () => {
    admin.isAdmin.mockReturnValue(true);
    const prompt = vi
      .spyOn(window, "prompt")
      .mockReturnValueOnce("team-member-2")
      .mockReturnValueOnce("   ");
    await renderLoaded(ACTIVE);
    fireEvent.click(screen.getByRole("button", { name: "Reassign" }));

    expect(partners.reassignPartner).not.toHaveBeenCalled();
    expect(toast.success).not.toHaveBeenCalled();
    prompt.mockRestore();
  });

  it("claims nothing while the reassign route is pending, and sends no second request", async () => {
    admin.isAdmin.mockReturnValue(true);
    const user = userEvent.setup();
    const pending = deferred<{ success: boolean }>();
    partners.reassignPartner.mockReturnValue(pending.promise);
    const prompt = vi
      .spyOn(window, "prompt")
      .mockReturnValueOnce("team-member-2")
      .mockReturnValueOnce("Coverage change");
    await renderLoaded(ACTIVE);

    await user.click(screen.getByRole("button", { name: "Reassign" }));
    expect(partners.reassignPartner).toHaveBeenCalledTimes(1);
    expect(toast.success).not.toHaveBeenCalled();
    expect(partners.getPartner).toHaveBeenCalledTimes(1);

    const button = screen.getByRole("button", { name: "Reassign" });
    expect(button).toBeDisabled();
    await user.click(button);
    expect(partners.reassignPartner).toHaveBeenCalledTimes(1);

    pending.resolve({ success: true });
    await waitFor(() => expect(toast.success).toHaveBeenCalled());
    prompt.mockRestore();
  });

  it("shows the error when reassign fails, and confirms nothing", async () => {
    admin.isAdmin.mockReturnValue(true);
    const prompt = vi
      .spyOn(window, "prompt")
      .mockReturnValueOnce("team-member-2")
      .mockReturnValueOnce("Coverage change");
    partners.reassignPartner.mockRejectedValue(new Error("500"));
    await renderLoaded(ACTIVE);
    fireEvent.click(screen.getByRole("button", { name: "Reassign" }));

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith("Failed to reassign partner"),
    );
    expect(toast.success).not.toHaveBeenCalled();
    expect(partners.getPartner).toHaveBeenCalledTimes(1);
    prompt.mockRestore();
  });
});
