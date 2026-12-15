/**
 * Guard — when the same-name warning names an existing company, staff can link
 * the client to it instead of creating another record with that name.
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
const sameName = (ids: number[]) =>
  new ApiError("same name", 409, {
    detail: {
      error: "possible_duplicate_name",
      message: "A company with the same name already exists.",
      existing_company_ids: ids,
    },
  });

const create = () =>
  userEvent.click(screen.getByRole("button", { name: /create company/i }));
const linkButtons = () =>
  screen.queryAllByRole("button", { name: /link to existing/i });

describe("AddCompanyModal — link to the existing company", () => {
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
  });

  it("links the client to the named company and creates nothing", async () => {
    createCompany.mockRejectedValueOnce(sameName([8]));
    await userEvent.type(screen.getByPlaceholderText("e.g. 51"), "40");
    await create();
    await waitFor(() => expect(linkButtons()).toHaveLength(1));

    await userEvent.click(linkButtons()[0]);

    await waitFor(() => expect(linkClientToCompany).toHaveBeenCalledTimes(1));
    expect(linkClientToCompany).toHaveBeenCalledWith(
      1,
      8,
      expect.objectContaining({ role: "Director", ownership_percentage: 40 }),
    );
    expect(createCompany).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(onSuccess).toHaveBeenCalledTimes(1));
  });

  it("offers one link per company the warning names", async () => {
    createCompany.mockRejectedValueOnce(sameName([3, 9, 12]));
    await create();
    await waitFor(() => expect(linkButtons()).toHaveLength(3));
    await userEvent.click(linkButtons()[1]);
    await waitFor(() =>
      expect(linkClientToCompany).toHaveBeenCalledWith(
        1,
        9,
        expect.any(Object),
      ),
    );
    expect(createCompany).toHaveBeenCalledTimes(1);
  });

  it("still creates a new company on request", async () => {
    createCompany
      .mockRejectedValueOnce(sameName([8]))
      .mockResolvedValueOnce({ id: 77 });
    await create();
    await waitFor(() => expect(linkButtons()).toHaveLength(1));
    await userEvent.click(
      screen.getByRole("button", { name: /create new anyway/i }),
    );
    await waitFor(() => expect(createCompany).toHaveBeenCalledTimes(2));
    expect(createCompany.mock.calls[1][0]).toMatchObject({
      confirm_duplicate_name: true,
    });
    await waitFor(() =>
      expect(linkClientToCompany).toHaveBeenCalledWith(
        1,
        77,
        expect.any(Object),
      ),
    );
  });

  it("drops the link choice once the name changes", async () => {
    createCompany.mockRejectedValueOnce(sameName([8]));
    await create();
    await waitFor(() => expect(linkButtons()).toHaveLength(1));
    await userEvent.type(
      screen.getByPlaceholderText("e.g. PT Bali Investment Mandiri"),
      " Dua",
    );
    expect(linkButtons()).toHaveLength(0);
  });

  it("keeps the dialog open when the link is refused", async () => {
    createCompany.mockRejectedValueOnce(sameName([8]));
    linkClientToCompany.mockRejectedValueOnce(
      new ApiError("already", 400, {
        detail: "Client is already linked to this company",
      }),
    );
    await create();
    await waitFor(() => expect(linkButtons()).toHaveLength(1));
    await userEvent.click(linkButtons()[0]);
    await waitFor(() => expect(linkClientToCompany).toHaveBeenCalledTimes(1));
    expect(onSuccess).not.toHaveBeenCalled();
    expect(createCompany).toHaveBeenCalledTimes(1);
  });
});
