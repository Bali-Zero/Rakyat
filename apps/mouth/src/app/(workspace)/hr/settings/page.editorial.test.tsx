import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { get, put, toast } = vi.hoisted(() => ({
  get: vi.fn(),
  put: vi.fn(),
  toast: { success: vi.fn(), error: vi.fn() },
}));
vi.mock("@/lib/api", () => ({ api: { get, put } }));
vi.mock("@/lib/api/hr/hr", () => ({
  listBonusRates: vi.fn(async () => ({ rates: [] })),
  upsertBonusRate: vi.fn(),
  listBonusPracticeTypes: vi.fn(async () => ({ practice_types: [] })),
}));
vi.mock("sonner", () => ({ toast }));

import { ApiError } from "@/lib/api/error-handler";
import HRSettingsPage from "./page";

let access = { can_contribute: false, can_review: true, can_configure: true };
let configurable = true;

beforeEach(() => {
  vi.clearAllMocks();
  access = { can_contribute: false, can_review: true, can_configure: true };
  configurable = true;
  get.mockImplementation(async (url: string) => {
    if (url.endsWith("/access")) return access;
    return {
      contributors: [
        {
          team_member_id: "member-a",
          member_name: "Contributor A",
          role_label: "Role A",
          enabled: true,
        },
        {
          team_member_id: "member-b",
          member_name: "Contributor B",
          role_label: "Role B",
          enabled: false,
        },
      ],
      rates: {
        article_approved: 5000,
        carousel_good: 50000,
        carousel_excellent: 100000,
      },
      can_configure: configurable,
    };
  });
  put.mockResolvedValue({});
});

const toggle = (name: string) =>
  screen.findByRole("switch", { name: `${name} can submit editorial entries` });
const rate = (label: string) =>
  screen.getByLabelText(`${label} rate`) as HTMLInputElement;

describe("HR settings: editorial access and rates", () => {
  it("is read-only without can_configure", async () => {
    configurable = false;
    render(<HRSettingsPage />);
    expect(await toggle("Contributor A")).toBeDisabled();
    expect(rate("Article · Approved")).toHaveAttribute("readonly");
    expect(rate("Article · Approved").value).toBe("5.000");
    expect(screen.queryByRole("button", { name: "Save Settings" })).toBeNull();
    expect(
      screen.getByText(
        /HR admins always see the Editorial Queue inside Bonuses/,
      ),
    ).toBeInTheDocument();
  });

  it("is absent for someone with neither review nor configure rights", async () => {
    access = { can_contribute: true, can_review: false, can_configure: false };
    render(<HRSettingsPage />);
    await screen.findByText("Bonus Rate Configuration");
    // The access read is issued from an effect of the child, after the heading is on screen.
    await waitFor(() => expect(get).toHaveBeenCalledTimes(1));
    await act(async () => {
      await get.mock.results[0].value;
    });
    expect(screen.queryByText("Editorial Access & Default Rates")).toBeNull();
  });

  it("saves only the changed toggle, and the rates as numbers", async () => {
    render(<HRSettingsPage />);
    const save = await screen.findByRole("button", { name: "Save Settings" });
    expect(save).toBeDisabled();
    fireEvent.click(await toggle("Contributor B"));
    fireEvent.change(rate("Carousel · Excellent"), {
      target: { value: "125000" },
    });
    fireEvent.click(save);
    await waitFor(() => expect(toast.success).toHaveBeenCalled());
    expect(put.mock.calls).toEqual([
      ["/api/hr/editorial/config/contributors/member-b", { enabled: true }],
      [
        "/api/hr/editorial/config/rates",
        {
          article_approved: 5000,
          carousel_good: 50000,
          carousel_excellent: 125000,
        },
      ],
    ]);
  });

  it("does not rewrite the rates when only a toggle changed", async () => {
    render(<HRSettingsPage />);
    fireEvent.click(await toggle("Contributor A"));
    fireEvent.click(screen.getByRole("button", { name: "Save Settings" }));
    await waitFor(() => expect(toast.success).toHaveBeenCalled());
    expect(put.mock.calls).toEqual([
      ["/api/hr/editorial/config/contributors/member-a", { enabled: false }],
    ]);
  });

  it.each(["0", "100000001", "12.5", ""])(
    "blocks saving the rate %j",
    async (value) => {
      render(<HRSettingsPage />);
      await toggle("Contributor A");
      fireEvent.change(rate("Carousel · Good"), { target: { value } });
      expect(
        screen.getByRole("button", { name: "Save Settings" }),
      ).toBeDisabled();
      expect(screen.getByRole("alert")).toHaveTextContent("whole rupiah");
    },
  );

  it("reports a refused save and shows the server's values again", async () => {
    put.mockRejectedValue(new ApiError("No HR card", 422));
    render(<HRSettingsPage />);
    fireEvent.click(await toggle("Contributor B"));
    fireEvent.click(screen.getByRole("button", { name: "Save Settings" }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("No HR card"));
    await waitFor(async () =>
      expect(await toggle("Contributor B")).toHaveAttribute(
        "aria-checked",
        "false",
      ),
    );
    expect(toast.success).not.toHaveBeenCalled();
  });

  it("reports a rate write that fails after a toggle was saved, and reloads", async () => {
    put
      .mockResolvedValueOnce({})
      .mockRejectedValueOnce(new ApiError("Rates refused", 422));
    render(<HRSettingsPage />);
    fireEvent.click(await toggle("Contributor B"));
    fireEvent.change(rate("Carousel · Good"), { target: { value: "60000" } });
    const configReads = () =>
      get.mock.calls.filter((c) => !String(c[0]).endsWith("/access")).length;
    const before = configReads();
    fireEvent.click(screen.getByRole("button", { name: "Save Settings" }));
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith("Rates refused"),
    );
    expect(toast.success).not.toHaveBeenCalled();
    expect(put).toHaveBeenCalledTimes(2);
    await waitFor(() => expect(configReads()).toBeGreaterThan(before));
  });

  it("stops at the first refused write and never says saved", async () => {
    put.mockRejectedValue(new ApiError("Toggle refused", 422));
    render(<HRSettingsPage />);
    fireEvent.click(await toggle("Contributor B"));
    fireEvent.change(rate("Carousel · Good"), { target: { value: "60000" } });
    fireEvent.click(screen.getByRole("button", { name: "Save Settings" }));
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith("Toggle refused"),
    );
    expect(put).toHaveBeenCalledTimes(1);
    expect(toast.success).not.toHaveBeenCalled();
  });

  it("shows an English fallback for a contributor without a name", async () => {
    get.mockImplementation(async (url: string) =>
      url.endsWith("/access")
        ? access
        : {
            contributors: [
              {
                team_member_id: "member-z",
                member_name: null,
                role_label: null,
                enabled: false,
              },
            ],
            rates: {
              article_approved: 5000,
              carousel_good: 50000,
              carousel_excellent: 100000,
            },
            can_configure: true,
          },
    );
    const { container } = render(<HRSettingsPage />);
    expect(await toggle("Unknown member")).toBeInTheDocument();
    expect(container.textContent).not.toMatch(/null/);
  });
});
