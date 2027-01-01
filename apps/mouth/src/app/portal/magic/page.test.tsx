import { act, render, screen, waitFor } from "@testing-library/react";
import { afterAll, beforeEach, describe, expect, it, vi } from "vitest";

const { mockVerify, mockSearchParams } = vi.hoisted(() => ({
  mockVerify: vi.fn(),
  mockSearchParams: { current: new URLSearchParams("token=tok-1") },
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
  usePathname: () => "/portal/magic",
  useSearchParams: () => mockSearchParams.current,
}));

vi.mock("@/lib/api", () => ({
  api: { verifyMagicLink: mockVerify },
}));

import MagicVerifyPage from "./page";

const realLocation = window.location;
const replace = vi.fn();

describe("MagicVerifyPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockSearchParams.current = new URLSearchParams("token=tok-1");
    Object.defineProperty(window, "location", {
      configurable: true,
      value: { ...realLocation, search: "", replace },
    });
  });
  afterAll(() => {
    Object.defineProperty(window, "location", {
      configurable: true,
      value: realLocation,
    });
  });

  it("verifies inside the door shell", () => {
    mockVerify.mockReturnValue(new Promise(() => {}));
    const { container } = render(<MagicVerifyPage />);

    expect(container.querySelector(".r19-gate .r19-hero")).not.toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent("check your link");
  });

  it("goes to the portal at once on success", async () => {
    mockVerify.mockResolvedValue(undefined);
    render(<MagicVerifyPage />);

    await waitFor(() => expect(replace).toHaveBeenCalledWith("/portal"));
    expect(mockVerify).toHaveBeenCalledWith("tok-1");
  });

  it("does not pull back a person who left while the link was checked", async () => {
    let verified = () => {};
    mockVerify.mockReturnValue(
      new Promise<void>((resolve) => {
        verified = resolve;
      }),
    );
    const { unmount } = render(<MagicVerifyPage />);
    unmount();
    await act(async () => verified());

    expect(replace).not.toHaveBeenCalled();
  });

  it.each([
    ["a refused link", "token=tok-1"],
    ["no token", ""],
  ])("shows the email form right there for %s", async (_, query) => {
    mockSearchParams.current = new URLSearchParams(query);
    mockVerify.mockRejectedValue(new Error("401"));
    render(<MagicVerifyPage />);

    const title = await screen.findByRole("heading", {
      name: "That link no longer works.",
    });
    expect(title).toHaveFocus();
    expect(screen.getByRole("textbox", { name: "Email" })).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Email me a sign-in link" }),
    ).toBeInTheDocument();
    expect(replace).not.toHaveBeenCalled();
  });
});
