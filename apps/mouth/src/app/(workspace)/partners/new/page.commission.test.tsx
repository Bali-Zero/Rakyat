import React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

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

function fillRequired() {
  fireEvent.change(field("Full Name *"), { target: { value: "Zz Partner" } });
  fireEvent.change(field("Email *"), {
    target: { value: "partner@example.test" },
  });
  fireEvent.click(screen.getByRole("checkbox"));
}

function goToCommission() {
  for (let step = 0; step < 3; step += 1) {
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
  }
}

function submit() {
  fireEvent.click(screen.getByRole("button", { name: "Create Partner" }));
}

async function expectRefused(message: string) {
  submit();
  await waitFor(() => expect(screen.getByText(message)).toBeInTheDocument());
  expect(api.createPartner).not.toHaveBeenCalled();
  expect(toast.success).not.toHaveBeenCalled();
}

describe("NewPartnerPage commission", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.createPartner.mockResolvedValue({
      id: "partner-1",
      full_name: "Zz Partner",
    });
  });

  it("sends the default percentage commission shown in the form", async () => {
    render(<NewPartnerPage />);
    fillRequired();
    goToCommission();
    submit();

    await waitFor(() => expect(api.createPartner).toHaveBeenCalledTimes(1));
    const body = api.createPartner.mock.calls[0][0];
    expect(body.default_commission_type).toBe("percentage");
    expect(body.default_commission_value).toBe(10);
  });

  it("sends the flat commission the operator typed", async () => {
    render(<NewPartnerPage />);
    fillRequired();
    goToCommission();
    fireEvent.change(field("Commission Type"), { target: { value: "flat" } });
    expect(field("Commission Amount (IDR)").value).toBe("");
    fireEvent.change(field("Commission Amount (IDR)"), {
      target: { value: "500000" },
    });
    submit();

    await waitFor(() => expect(api.createPartner).toHaveBeenCalledTimes(1));
    const body = api.createPartner.mock.calls[0][0];
    expect(body.default_commission_type).toBe("flat");
    expect(body.default_commission_value).toBe(500000);
  });

  it("asks for a new value when the type changes instead of saving the prefilled number", async () => {
    render(<NewPartnerPage />);
    fillRequired();
    goToCommission();
    fireEvent.change(field("Commission Type"), { target: { value: "flat" } });

    await expectRefused("Commission value is required");

    fireEvent.change(field("Commission Type"), {
      target: { value: "percentage" },
    });
    expect(
      screen.queryByText("Commission value is required"),
    ).not.toBeInTheDocument();
  });

  it("does not carry a flat amount over into a percentage", async () => {
    render(<NewPartnerPage />);
    fillRequired();
    goToCommission();
    fireEvent.change(field("Commission Type"), { target: { value: "flat" } });
    fireEvent.change(field("Commission Amount (IDR)"), {
      target: { value: "500000" },
    });
    fireEvent.change(field("Commission Type"), {
      target: { value: "percentage" },
    });
    submit();

    await waitFor(() => expect(api.createPartner).toHaveBeenCalledTimes(1));
    const body = api.createPartner.mock.calls[0][0];
    expect(body.default_commission_type).toBe("percentage");
    expect(body.default_commission_value).toBe(10);
  });

  it("refuses a rate above 100%", async () => {
    render(<NewPartnerPage />);
    fillRequired();
    goToCommission();
    fireEvent.change(field("Commission Rate (%)"), {
      target: { value: "120" },
    });

    await expectRefused("Commission rate must be between 0 and 100");
  });

  it("refuses a negative commission value", async () => {
    render(<NewPartnerPage />);
    fillRequired();
    goToCommission();
    fireEvent.change(field("Commission Rate (%)"), { target: { value: "-5" } });

    await expectRefused("Commission value must not be negative");
  });

  it("refuses a fractional flat amount", async () => {
    render(<NewPartnerPage />);
    fillRequired();
    goToCommission();
    fireEvent.change(field("Commission Type"), { target: { value: "flat" } });
    fireEvent.change(field("Commission Amount (IDR)"), {
      target: { value: "12.5" },
    });

    await expectRefused("Commission amount must be a whole number of IDR");
  });

  it("refuses an emptied commission value instead of letting the server default it", async () => {
    render(<NewPartnerPage />);
    fillRequired();
    goToCommission();
    fireEvent.change(field("Commission Rate (%)"), { target: { value: "" } });

    await expectRefused("Commission value is required");
  });
});
