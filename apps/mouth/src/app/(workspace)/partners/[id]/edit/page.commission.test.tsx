import React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

const api = vi.hoisted(() => ({
  getPartner: vi.fn(),
  updatePartner: vi.fn(),
}));
const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));
const push = vi.hoisted(() => vi.fn());

vi.mock("@/lib/api/partners/partners", () => api);
vi.mock("@/components/ui/toast", () => ({ useToast: () => toast }));
vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), warn: vi.fn(), info: vi.fn(), debug: vi.fn() },
}));
vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "partner-1" }),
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

import EditPartnerPage from "./page";

function partner(overrides: Record<string, unknown> = {}) {
  return {
    id: "partner-1",
    full_name: "Zz Partner",
    email: "partner@example.test",
    entity_type: "individual",
    tax_withholding_category: "tbd",
    default_commission_type: "percentage",
    default_commission_value: 10,
    onboarding_status: "active",
    ...overrides,
  };
}

/** The control under a label of the form (the labels are not tied to their inputs). */
function field(label: string): HTMLInputElement {
  const found = screen.getByText(label, { selector: "label" });
  return found.parentElement!.querySelector(
    "input, textarea, select",
  ) as HTMLInputElement;
}

function open(section: string) {
  fireEvent.click(screen.getByRole("button", { name: section }));
}

function save() {
  fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));
}

async function savedBody(): Promise<Record<string, unknown>> {
  save();
  await waitFor(() => expect(api.updatePartner).toHaveBeenCalledTimes(1));
  return api.updatePartner.mock.calls[0][1];
}

describe("EditPartnerPage commission", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.getPartner.mockResolvedValue(partner());
    api.updatePartner.mockResolvedValue(partner());
  });

  it("asks for a new value when the type changes instead of reinterpreting the old number", async () => {
    render(<EditPartnerPage />);
    await screen.findByDisplayValue("Zz Partner");

    open("Commission");
    fireEvent.change(field("Commission Type"), { target: { value: "flat" } });
    save();

    await waitFor(() =>
      expect(
        screen.getByText("Commission value is required"),
      ).toBeInTheDocument(),
    );
    expect(api.updatePartner).not.toHaveBeenCalled();
    expect(toast.success).not.toHaveBeenCalled();
  });

  it("loads a partner without a commission value as empty, not as 10", async () => {
    api.getPartner.mockResolvedValue(
      partner({ default_commission_value: null }),
    );
    render(<EditPartnerPage />);
    await screen.findByDisplayValue("Zz Partner");

    open("Commission");

    expect(field("Commission Rate (%)").value).toBe("");
  });

  it("refuses an emptied commission value", async () => {
    render(<EditPartnerPage />);
    await screen.findByDisplayValue("Zz Partner");

    open("Commission");
    fireEvent.change(field("Commission Rate (%)"), { target: { value: "" } });
    save();

    await waitFor(() =>
      expect(
        screen.getByText("Commission value is required"),
      ).toBeInTheDocument(),
    );
    expect(api.updatePartner).not.toHaveBeenCalled();
    expect(toast.success).not.toHaveBeenCalled();
  });

  it("does not rewrite a commission the operator did not touch", async () => {
    render(<EditPartnerPage />);
    await screen.findByDisplayValue("Zz Partner");

    const body = await savedBody();

    expect(body).not.toHaveProperty("default_commission_type");
    expect(body).not.toHaveProperty("default_commission_value");
    expect(toast.success).toHaveBeenCalledWith("Partner updated");
  });

  it("sends the type with the value when only the value changed", async () => {
    render(<EditPartnerPage />);
    await screen.findByDisplayValue("Zz Partner");

    open("Commission");
    fireEvent.change(field("Commission Rate (%)"), { target: { value: "15" } });
    const body = await savedBody();

    expect(body.default_commission_value).toBe(15);
    expect(body.default_commission_type).toBe("percentage");
    expect(toast.success).toHaveBeenCalledWith("Partner updated");
  });

  it("sends the new type together with the re-typed value", async () => {
    render(<EditPartnerPage />);
    await screen.findByDisplayValue("Zz Partner");

    open("Commission");
    fireEvent.change(field("Commission Type"), { target: { value: "flat" } });
    fireEvent.change(field("Commission Amount (IDR)"), {
      target: { value: "500000" },
    });
    const body = await savedBody();

    expect(body.default_commission_type).toBe("flat");
    expect(body.default_commission_value).toBe(500000);
    expect(toast.success).toHaveBeenCalledWith("Partner updated");
  });

  it("refuses a rate above 100%", async () => {
    render(<EditPartnerPage />);
    await screen.findByDisplayValue("Zz Partner");

    open("Commission");
    fireEvent.change(field("Commission Rate (%)"), {
      target: { value: "150" },
    });
    save();

    await waitFor(() =>
      expect(
        screen.getByText("Commission rate must be between 0 and 100"),
      ).toBeInTheDocument(),
    );
    expect(api.updatePartner).not.toHaveBeenCalled();
  });

  it("refuses a fractional flat amount", async () => {
    render(<EditPartnerPage />);
    await screen.findByDisplayValue("Zz Partner");

    open("Commission");
    fireEvent.change(field("Commission Type"), { target: { value: "flat" } });
    fireEvent.change(field("Commission Amount (IDR)"), {
      target: { value: "12.5" },
    });
    save();

    await waitFor(() =>
      expect(
        screen.getByText("Commission amount must be a whole number of IDR"),
      ).toBeInTheDocument(),
    );
    expect(api.updatePartner).not.toHaveBeenCalled();
  });
});
