import { act, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/error-handler";
import ReviewLayout from "./layout";

const mock = vi.hoisted(() => ({
  get: vi.fn(),
  getUserProfile: vi.fn(),
  pathname: vi.fn(),
}));

vi.mock("@/lib/api", () => ({ api: mock }));
vi.mock("next/navigation", () => ({ usePathname: mock.pathname }));

const fresh = {
  drive: "fresh",
  whatsapp: "fresh",
  dropbox: "fresh",
  book: "fresh",
};

function show() {
  return render(<ReviewLayout>Review queue</ReviewLayout>);
}

beforeEach(() => {
  vi.resetAllMocks();
  mock.pathname.mockReturnValue("/review");
  mock.getUserProfile.mockReturnValue({
    role: "admin",
    email: "a@example.invalid",
  });
});

afterEach(() => {
  vi.useRealTimers();
});

describe("Intake warnings", () => {
  it("keeps a quiet file feed distinct from a successful copy", async () => {
    mock.get.mockResolvedValue({ ...fresh, drive: "stale", book: "unknown" });
    show();
    const warning = await screen.findByRole("status");
    expect(mock.get).toHaveBeenCalledWith("/api/intake/review/health/arrivals");
    expect(warning.textContent).toContain("Drive in 24 hours");
    expect(warning.textContent).toContain("verify the client list");
    expect(warning.textContent).not.toMatch(/WhatsApp|Dropbox/);
    expect(screen.getByText("Review queue")).toBeTruthy();
  });

  it("does not poll for ordinary staff or on unrelated pages", () => {
    mock.getUserProfile.mockReturnValue({ role: "staff" });
    show().unmount();
    mock.getUserProfile.mockReturnValue({ role: "admin" });
    mock.pathname.mockReturnValue("/review/document-requests");
    show();
    expect(mock.get).not.toHaveBeenCalled();
  });

  it("hides denied reads and reports an unavailable check without hiding the queue", async () => {
    mock.get
      .mockRejectedValueOnce(new ApiError("Denied", 403))
      .mockRejectedValueOnce(new Error());
    show();
    await waitFor(() => expect(mock.get).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("status")).toBeNull();
    act(() => window.dispatchEvent(new Event("focus")));
    expect((await screen.findByRole("status")).textContent).toContain(
      "Could not check",
    );
    expect(screen.getByText("Review queue")).toBeTruthy();
  });

  it("refreshes and clears a recovered warning without a reload", async () => {
    vi.useFakeTimers();
    mock.get
      .mockResolvedValueOnce({
        ...fresh,
        whatsapp: "stale",
        dropbox: "stale",
        book: "stale",
      })
      .mockResolvedValue(fresh);
    const view = show();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(screen.getByRole("status").textContent).toMatch(
      /WhatsApp.*Dropbox.*client list/i,
    );
    await act(async () => {
      await vi.advanceTimersByTimeAsync(300_000);
    });
    expect(screen.queryByRole("status")).toBeNull();
    view.unmount();
    act(() => window.dispatchEvent(new Event("focus")));
    expect(mock.get).toHaveBeenCalledTimes(2);
  });
});
