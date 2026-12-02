/**
 * Guard — a company named like an existing one is created only after staff
 * saw the warning and submitted the same name again. Staff cannot delete a
 * company, so the question comes before the write (POST answers 409).
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError } from "@/lib/api/error-handler";
import { AddCompanyModal } from "./AddCompanyModal";

const { createCompany, linkClientToCompany } = vi.hoisted(() => ({
  createCompany: vi.fn(),
  linkClientToCompany: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  api: { post: vi.fn(), crm: { createCompany, linkClientToCompany } },
}));
vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn() },
}));

const NAME = "PT Synthetic Contoh";
const sameName = () =>
  new ApiError("same name", 409, {
    detail: {
      error: "possible_duplicate_name",
      message: "A company with the same name already exists (company #8).",
      existing_company_ids: [8],
    },
  });

const nameInput = () =>
  screen.getByPlaceholderText("e.g. PT Bali Investment Mandiri");
const create = () =>
  userEvent.click(screen.getByRole("button", { name: /create company/i }));

describe("AddCompanyModal — same-name warning", () => {
  beforeEach(async () => {
    createCompany.mockReset().mockResolvedValue({ id: 77 });
    linkClientToCompany.mockReset().mockResolvedValue({});
    render(
      <AddCompanyModal clientId={1} onClose={vi.fn()} onSuccess={vi.fn()} />,
    );
    await userEvent.type(nameInput(), NAME);
  });

  it("shows the warning and links nothing", async () => {
    createCompany.mockRejectedValueOnce(sameName());
    await create();
    expect((await screen.findByRole("alert")).textContent).toContain(
      "company #8",
    );
    expect(createCompany.mock.calls[0][0]).not.toHaveProperty(
      "confirm_duplicate_name",
    );
    expect(linkClientToCompany).not.toHaveBeenCalled();
  });

  it("creates it when the same name is submitted again", async () => {
    createCompany.mockRejectedValueOnce(sameName());
    await create();
    await screen.findByRole("alert");
    await create();
    await waitFor(() => expect(linkClientToCompany).toHaveBeenCalled());
    expect(createCompany.mock.calls[1][0]).toMatchObject({
      confirm_duplicate_name: true,
    });
  });

  it("asks again when the name changed after the warning", async () => {
    createCompany.mockRejectedValueOnce(sameName());
    await create();
    await screen.findByRole("alert");
    await userEvent.type(nameInput(), " Dua");
    await create();
    await waitFor(() => expect(createCompany).toHaveBeenCalledTimes(2));
    expect(createCompany.mock.calls[1][0]).not.toHaveProperty(
      "confirm_duplicate_name",
    );
  });

  it("a duplicate NIB cannot be confirmed away", async () => {
    const nib = () =>
      new ApiError("nib", 409, {
        detail: { error: "duplicate_nib", message: "used by company #8" },
      });
    createCompany.mockRejectedValueOnce(nib()).mockRejectedValueOnce(nib());
    await create();
    await screen.findByRole("alert");
    await create();
    await waitFor(() => expect(createCompany).toHaveBeenCalledTimes(2));
    expect(createCompany.mock.calls[1][0]).not.toHaveProperty(
      "confirm_duplicate_name",
    );
  });
});
