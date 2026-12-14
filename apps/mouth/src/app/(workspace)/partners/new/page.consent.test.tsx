import React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@/lib/api/error-handler";

const api = vi.hoisted(() => ({ createPartner: vi.fn() }));
const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));
const push = vi.hoisted(() => vi.fn());

vi.mock("@/lib/api/partners/partners", () => api);
vi.mock("@/components/ui/toast", () => ({ useToast: () => toast }));
vi.mock("@/hooks/useTeamMembers", () => ({
  useTeamMemberOptions: () => ({ options: [], isLoading: false }),
}));
vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), warn: vi.fn(), info: vi.fn(), debug: vi.fn() },
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, back: vi.fn(), replace: vi.fn() }),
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

import NewPartnerPage from "./page";

function field(label: string): HTMLInputElement {
  const found = screen.getByText(label, { selector: "label" });
  return found.parentElement!.querySelector(
    "input, textarea, select",
  ) as HTMLInputElement;
}

function fillRequired({ consent }: { consent: boolean }) {
  fireEvent.change(field("Full Name *"), { target: { value: "Zz Partner" } });
  fireEvent.change(field("Email *"), {
    target: { value: "partner@example.test" },
  });
  if (consent) fireEvent.click(screen.getByRole("checkbox"));
}

function goToCommission() {
  for (let step = 0; step < 3; step += 1) {
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
  }
}

function submit() {
  fireEvent.click(screen.getByRole("button", { name: "Create Partner" }));
}

describe("NewPartnerPage consent and duplicate email", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.createPartner.mockResolvedValue({
      id: "partner-1",
      full_name: "Zz Partner",
    });
  });

  it("refuses to submit while the consent box is unticked", async () => {
    render(<NewPartnerPage />);
    fillRequired({ consent: false });
    goToCommission();
    submit();

    await waitFor(() =>
      expect(screen.getByText("PDP consent is required")).toBeInTheDocument(),
    );
    expect(api.createPartner).not.toHaveBeenCalled();
    expect(toast.error).toHaveBeenCalledWith(
      "Please fix the form errors before submitting",
    );
    expect(toast.success).not.toHaveBeenCalled();
  });

  it("stamps the consent version in the request when the box is ticked", async () => {
    render(<NewPartnerPage />);
    fillRequired({ consent: true });
    goToCommission();
    submit();

    await waitFor(() => expect(api.createPartner).toHaveBeenCalledTimes(1));
    expect(api.createPartner.mock.calls[0][0].pdp_consent_version).toBe(
      "2026-04-20-v1",
    );
  });

  it("names a duplicate email on the email field when the server answers 409", async () => {
    api.createPartner.mockRejectedValue(
      new ApiError("email already in use: 'partner@example.test'", 409),
    );
    render(<NewPartnerPage />);
    fillRequired({ consent: true });
    goToCommission();
    submit();

    await waitFor(() =>
      expect(
        screen.getByText("A partner with this email already exists."),
      ).toBeInTheDocument(),
    );
    expect(toast.error).toHaveBeenCalledWith(
      "A partner with this email already exists",
    );
    expect(toast.error).not.toHaveBeenCalledWith(
      "Failed to create partner. Please try again.",
    );
    // The form jumps back to the profile step, where the email field lives.
    expect(
      screen.getByText("Full Name *", { selector: "label" }),
    ).toBeInTheDocument();
    expect(api.createPartner).toHaveBeenCalledTimes(1);
    expect(toast.success).not.toHaveBeenCalled();
    expect(push).not.toHaveBeenCalled();
  });

  it("keeps the generic failure message for any other error", async () => {
    api.createPartner.mockRejectedValue(
      new ApiError("Internal server error", 500),
    );
    render(<NewPartnerPage />);
    fillRequired({ consent: true });
    goToCommission();
    submit();

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Failed to create partner. Please try again.",
      ),
    );
    expect(
      screen.queryByText("A partner with this email already exists."),
    ).toBeNull();
    expect(toast.success).not.toHaveBeenCalled();
  });
});
