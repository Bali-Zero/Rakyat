/**
 * PortalInviteOption — which offer a consultant sees in the new-case form.
 *
 * Each wrong branch has a real cost: offering to invite a client who can
 * already sign in sends a confusing second email; offering it on a failed
 * status read can invite someone twice; offering it with no email is a
 * guaranteed failure. The tests check structure (which control exists and
 * what it reports), not wording.
 */

import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PortalInviteOption } from "./PortalInviteOption";
import { api } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    crm: {
      getPortalStatus: vi.fn(),
    },
  },
}));

const getStatus = vi.mocked(api.crm.getPortalStatus);

function status(
  overrides: Partial<Awaited<ReturnType<typeof getStatus>>> = {},
) {
  return {
    has_portal_access: false,
    portal_user_id: null,
    portal_email: null,
    last_login: null,
    pending_invite: false,
    invite_expires_at: null,
    ...overrides,
  };
}

function setup(email: string | null, checked = true) {
  const onCheckedChange = vi.fn();
  const onEligibleChange = vi.fn();
  render(
    <PortalInviteOption
      clientId={7}
      clientEmail={email}
      checked={checked}
      onCheckedChange={onCheckedChange}
      onEligibleChange={onEligibleChange}
    />,
  );
  return { onCheckedChange, onEligibleChange };
}

afterEach(() => {
  vi.clearAllMocks();
});

describe("PortalInviteOption", () => {
  it("offers a checked invitation for a client with email and no portal account", async () => {
    getStatus.mockResolvedValue(status());
    const { onEligibleChange, onCheckedChange } = setup("client@example.test");

    const box = await screen.findByRole("checkbox");
    expect(box).toBeChecked();
    expect(getStatus).toHaveBeenCalledWith(7);
    await waitFor(() =>
      expect(onEligibleChange).toHaveBeenLastCalledWith(true),
    );

    await userEvent.click(box);
    expect(onCheckedChange).toHaveBeenCalledWith(false);
  });

  it("still offers it when an older invitation is pending", async () => {
    getStatus.mockResolvedValue(status({ pending_invite: true }));
    const { onEligibleChange } = setup("client@example.test");

    expect(await screen.findByRole("checkbox")).toBeInTheDocument();
    await waitFor(() =>
      expect(onEligibleChange).toHaveBeenLastCalledWith(true),
    );
  });

  it("offers nothing when the client can already sign in", async () => {
    getStatus.mockResolvedValue(status({ has_portal_access: true }));
    const { onEligibleChange } = setup("client@example.test");

    await waitFor(() => expect(getStatus).toHaveBeenCalled());
    await waitFor(() =>
      expect(onEligibleChange).toHaveBeenLastCalledWith(false),
    );
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
  });

  it("offers nothing when the status read fails", async () => {
    getStatus.mockRejectedValue(new Error("status unavailable"));
    const { onEligibleChange } = setup("client@example.test");

    await waitFor(() => expect(getStatus).toHaveBeenCalled());
    await waitFor(() =>
      expect(onEligibleChange).toHaveBeenLastCalledWith(false),
    );
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    expect(
      screen.queryByTestId("portal-invite-no-email"),
    ).not.toBeInTheDocument();
  });

  it("shows the missing-email note instead of a checkbox when there is no email", async () => {
    getStatus.mockResolvedValue(status());
    const { onEligibleChange } = setup(null);

    expect(
      await screen.findByTestId("portal-invite-no-email"),
    ).toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    expect(onEligibleChange).not.toHaveBeenCalledWith(true);
  });
});
