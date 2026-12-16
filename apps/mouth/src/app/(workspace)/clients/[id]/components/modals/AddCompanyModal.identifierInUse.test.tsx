/**
 * Guard — when the NIB (or NPWP) the form sends already belongs to another
 * company, the backend answers 409 and no confirm flag overrides it. Staff can
 * link the client to that company instead of being left with an error.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError } from "@/lib/api/error-handler";
import { AddCompanyModal } from "./AddCompanyModal";

const { createCompany, linkClientToCompany, getCompany } = vi.hoisted(() => ({
  createCompany: vi.fn(),
  linkClientToCompany: vi.fn(),
  getCompany: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  api: {
    post: vi.fn(),
    crm: { createCompany, linkClientToCompany, getCompany },
  },
}));
vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn() },
}));

const NAME = "PT Synthetic Contoh";
const NIB = "9000000000001";
const inUse = (field: "nib" | "npwp_company", id: number | null) =>
  new ApiError("in use", 409, {
    detail: {
      error: `duplicate_${field}`,
      field,
      message: `This ${field === "nib" ? "NIB" : "NPWP"} is already used by company #${id}. Open that company instead of creating a new one.`,
      existing_company_id: id,
    },
  });

const create = () =>
  userEvent.click(screen.getByRole("button", { name: /create company/i }));
const linkButton = () =>
  screen.queryByRole("button", { name: /link that company instead/i });
const nibInput = () => screen.getByPlaceholderText("Nomor Induk Berusaha");

describe("AddCompanyModal — NIB/NPWP already used by another company", () => {
  let onSuccess: ReturnType<typeof vi.fn<() => void>>;

  beforeEach(async () => {
    createCompany.mockReset();
    linkClientToCompany.mockReset().mockResolvedValue({ link_id: 5 });
    getCompany
      .mockReset()
      .mockImplementation(async (id: number) => ({ id, company_name: NAME }));
    onSuccess = vi.fn<() => void>();
    render(
      <AddCompanyModal clientId={1} onClose={vi.fn()} onSuccess={onSuccess} />,
    );
    await userEvent.type(
      screen.getByPlaceholderText("e.g. PT Bali Investment Mandiri"),
      NAME,
    );
    await userEvent.type(nibInput(), NIB);
  });

  it("links the client to the company that holds the NIB", async () => {
    createCompany.mockRejectedValueOnce(inUse("nib", 42));
    await userEvent.type(screen.getByPlaceholderText("e.g. 51"), "40");
    await create();
    await waitFor(() => expect(linkButton()).not.toBeNull());
    expect(screen.getByText(/belongs to company\s+#42/)).toBeTruthy();

    await userEvent.click(linkButton()!);

    await waitFor(() => expect(linkClientToCompany).toHaveBeenCalledTimes(1));
    expect(linkClientToCompany).toHaveBeenCalledWith(
      1,
      42,
      expect.objectContaining({ role: "Director", ownership_percentage: 40 }),
    );
    expect(createCompany).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(onSuccess).toHaveBeenCalledTimes(1));
  });

  it("does the same for an NPWP in use", async () => {
    createCompany.mockRejectedValueOnce(inUse("npwp_company", 7));
    await create();
    await waitFor(() => expect(linkButton()).not.toBeNull());
    await userEvent.click(linkButton()!);
    await waitFor(() =>
      expect(linkClientToCompany).toHaveBeenCalledWith(
        1,
        7,
        expect.any(Object),
      ),
    );
  });

  it("offers no create-anyway, which the backend would refuse again", async () => {
    createCompany.mockRejectedValueOnce(inUse("nib", 42));
    await create();
    await waitFor(() => expect(linkButton()).not.toBeNull());
    expect(
      screen.queryByRole("button", { name: /create new anyway/i }),
    ).toBeNull();
  });

  it("drops the link once the NIB changes", async () => {
    createCompany.mockRejectedValueOnce(inUse("nib", 42));
    await create();
    await waitFor(() => expect(linkButton()).not.toBeNull());
    await userEvent.type(nibInput(), "2");
    expect(linkButton()).toBeNull();
  });

  it("offers no link when the backend could not name the company", async () => {
    createCompany.mockRejectedValueOnce(inUse("nib", null));
    await create();
    await waitFor(() => expect(createCompany).toHaveBeenCalledTimes(1));
    expect(linkButton()).toBeNull();
    expect(linkClientToCompany).not.toHaveBeenCalled();
  });
});
