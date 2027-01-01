import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const {
  mockIsPortalSuperuser,
  mockLogin,
  mockLoggerError,
  mockLoggerInfo,
  mockRouterReplace,
} = vi.hoisted(() => ({
  mockIsPortalSuperuser: vi.fn(),
  mockLogin: vi.fn(),
  mockLoggerError: vi.fn(),
  mockLoggerInfo: vi.fn(),
  mockRouterReplace: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: vi.fn(),
    replace: mockRouterReplace,
    prefetch: vi.fn(),
    back: vi.fn(),
  }),
}));

vi.mock("@/lib/api/public-auth", () => ({
  publicAuth: { login: mockLogin, isPortalSuperuser: mockIsPortalSuperuser },
}));

vi.mock("@/lib/logger", () => ({
  logger: {
    error: mockLoggerError,
    info: mockLoggerInfo,
    warn: vi.fn(),
    debug: vi.fn(),
  },
}));

import UpgradedLoginPage from "./page";

const METHOD_KEY = "bz.portal.door.method";
const fetchMock = vi.fn();

const emailBox = () => screen.getByRole("textbox", { name: "Email" });

function fillPinForm(address: string, pinValue = "1234") {
  fireEvent.click(screen.getByRole("button", { name: "Use my PIN instead" }));
  fireEvent.change(emailBox(), { target: { value: address } });
  const pin = screen.getByLabelText("PIN");
  fireEvent.change(pin, { target: { value: pinValue } });
  return pin;
}

function askForLink(address: string) {
  fireEvent.change(emailBox(), { target: { value: address } });
  fireEvent.submit(emailBox().closest("form")!);
}

describe("UpgradedLoginPage (one door)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
    fetchMock.mockResolvedValue({ ok: true, status: 200 });
    vi.stubGlobal("fetch", fetchMock);
    mockIsPortalSuperuser.mockResolvedValue(false);
    window.history.replaceState({}, "", "/portal/login-upgraded");
  });

  it("renders the split gate and no illustration survives", () => {
    const { container } = render(<UpgradedLoginPage />);

    expect(container.querySelector(".r19-gate")).not.toBeNull();
    expect(container.querySelector(".r19-hero")).not.toBeNull();
    // The candi-bentar gate scene, its starfield and its re-light class are gone.
    expect(container.querySelector(".gate-scene")).toBeNull();
    expect(container.querySelector("svg circle")).toBeNull();
  });

  it("the forest panel carries the brand mark and the hero sentence", () => {
    const { container } = render(<UpgradedLoginPage />);

    const hero = container.querySelector(".r19-hero");
    expect(hero).not.toBeNull();
    // The logo asset carries the wordmark; the hero does not repeat it in text.
    expect(hero?.textContent).not.toContain("Bali Zero");
    expect(hero?.textContent).toContain("Client portal");
    expect(hero?.querySelector("h2")?.textContent).toBe(
      "Your Bali file, kept in order.",
    );
    // Zero's order: the real logo, never cropped into a circle.
    const mark = hero?.querySelector("img");
    expect(mark).not.toBeNull();
    expect(mark?.getAttribute("alt")).toBe("Bali Zero");
    expect(mark?.className ?? "").not.toContain("rounded-full");
  });

  it("is one screen: one email field and the link as the main button", () => {
    const { container } = render(<UpgradedLoginPage />);

    expect(emailBox().className).toContain("r19-input");
    expect(emailBox()).toHaveAttribute("name", "email");
    expect(emailBox()).toHaveAttribute("autocomplete", "username");
    expect(screen.queryByLabelText("PIN")).toBeNull();
    expect(
      screen.getByRole("button", { name: "Email me a sign-in link" }),
    ).toHaveClass("r19-btn");
    expect(container.textContent).not.toMatch(
      /step \d|Corporate Email|Verify Identity/i,
    );
    expect(
      screen.getByRole("link", { name: "Need help? Write to us" }),
    ).toHaveAttribute("href", "mailto:zantara@balizero.com");
  });

  it("reveals the PIN in the same form, with password-manager semantics", () => {
    render(<UpgradedLoginPage />);
    fireEvent.change(emailBox(), {
      target: { value: "client@example.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Use my PIN instead" }));

    const pin = screen.getByLabelText("PIN");
    expect(pin.closest("form")).toBe(emailBox().closest("form"));
    expect(emailBox()).toHaveAttribute("autocomplete", "username");
    expect(pin).toHaveAttribute("name", "password");
    expect(pin).toHaveAttribute("autocomplete", "current-password");
    expect(pin).toHaveAttribute("minlength", "4");
    expect(pin).toHaveAttribute("maxlength", "8");
    expect(pin).toHaveFocus();
  });

  it("asks for a link, then offers to send it again after 30 s", async () => {
    vi.useFakeTimers();
    try {
      render(<UpgradedLoginPage />);
      await act(async () => askForLink("  client@example.com "));

      expect(fetchMock).toHaveBeenCalledWith("/api/auth/request-magic-link", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: "client@example.com" }),
        credentials: "include",
      });
      const title = screen.getByRole("heading", { name: "Check your inbox." });
      expect(title).toHaveFocus();
      expect(document.body.textContent).toContain(
        "If client@example.com opens a client portal",
      );
      expect(document.body.textContent).toContain("expires in 15 minutes");
      expect(
        screen.getByRole("button", { name: "Send it again in 30 s" }),
      ).toBeDisabled();

      for (let second = 0; second < 30; second += 1) {
        act(() => vi.advanceTimersByTime(1000));
      }
      await act(async () => {
        fireEvent.click(screen.getByRole("button", { name: "Send it again" }));
      });
      expect(fetchMock).toHaveBeenCalledTimes(2);
      expect(window.localStorage.getItem(METHOD_KEY)).toBe("link");
    } finally {
      vi.useRealTimers();
    }
  });

  it("offers the PIN to a partner who was sent no link, and keeps the address", async () => {
    render(<UpgradedLoginPage />);
    askForLink("partner@example.com");
    await screen.findByText(/Partners and team members sign in with their PIN/);
    fireEvent.click(screen.getByRole("button", { name: "Use my PIN instead" }));

    expect(emailBox()).toHaveValue("partner@example.com");
    expect(screen.getByLabelText("PIN")).toHaveFocus();
  });

  it("goes back to an empty form for another email", async () => {
    render(<UpgradedLoginPage />);
    askForLink("client@example.com");
    fireEvent.click(
      await screen.findByRole("button", { name: "Use another email" }),
    );

    expect(emailBox()).toHaveValue("");
    expect(emailBox()).toHaveFocus();
  });

  it.each([
    [500, "We couldn’t send the link. Please try again."],
    [429, "Too many requests. Wait a minute, then try again."],
  ])("says inline why no link was sent (%s)", async (status, message) => {
    fetchMock.mockResolvedValue({ ok: false, status });
    render(<UpgradedLoginPage />);
    askForLink("client@example.com");

    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(emailBox()).toHaveAttribute("aria-invalid", "true");
    expect(screen.queryByText("Check your inbox.")).toBeNull();
  });

  it("validates the address before anything is sent", () => {
    render(<UpgradedLoginPage />);
    askForLink("not-an-address");

    expect(screen.getByRole("alert")).toHaveTextContent(
      "Enter your email address.",
    );
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("remembers the method only, never the address", async () => {
    mockLogin.mockResolvedValue({
      user: { role: "client" },
      redirectTo: "/portal",
    });
    render(<UpgradedLoginPage />);
    fireEvent.submit(fillPinForm("client@example.com").closest("form")!);

    await waitFor(() => expect(mockRouterReplace).toHaveBeenCalled());
    expect(window.localStorage.getItem(METHOD_KEY)).toBe("pin");
    expect(JSON.stringify({ ...window.localStorage })).not.toContain(
      "client@example.com",
    );
  });

  it("opens on the PIN form for a person who used the PIN last", () => {
    window.localStorage.setItem(METHOD_KEY, "pin");
    render(<UpgradedLoginPage />);

    expect(screen.getByLabelText("PIN")).toBeInTheDocument();
  });

  it("still works when localStorage throws", async () => {
    const blocked = () => {
      throw new Error("SecurityError");
    };
    const real = Object.getOwnPropertyDescriptor(window, "localStorage")!;
    Object.defineProperty(window, "localStorage", {
      configurable: true,
      get: blocked,
    });
    try {
      render(<UpgradedLoginPage />);
      askForLink("client@example.com");

      expect(
        await screen.findByRole("heading", { name: "Check your inbox." }),
      ).toBeInTheDocument();
    } finally {
      Object.defineProperty(window, "localStorage", real);
    }
  });

  it.each([
    ["/portal/matters?tab=open", "/portal/matters?tab=open"],
    ["https://attacker.example/collect", "/portal"],
    ["//attacker.example/collect", "/portal"],
  ])(
    "routes redirect %s only through the allowlisted same-origin sanitizer",
    async (redirect, expected) => {
      window.history.replaceState(
        {},
        "",
        `/portal/login-upgraded?redirect=${encodeURIComponent(redirect)}`,
      );
      mockLogin.mockResolvedValue({
        access_token: "synthetic-token",
        token_type: "Bearer",
        user: {
          id: "client-1",
          email: "synthetic.user@example.test",
          name: "Synthetic Client",
          role: "client",
        },
        redirectTo: "/portal",
      });
      render(<UpgradedLoginPage />);
      const pin = fillPinForm("synthetic.user@example.test");

      await act(async () => {
        const form = pin.closest("form")!;
        fireEvent.submit(form);
        fireEvent.submit(form);
      });

      expect(mockLogin).toHaveBeenCalledTimes(1);
      expect(mockLogin).toHaveBeenCalledWith(
        "synthetic.user@example.test",
        "1234",
      );
      expect(mockRouterReplace).toHaveBeenCalledWith(expected);
    },
  );

  it("does not pull back a person who left while the PIN was checked", async () => {
    let answered = (_: unknown) => {};
    mockLogin.mockReturnValue(
      new Promise((resolve) => {
        answered = resolve;
      }),
    );
    const { unmount } = render(<UpgradedLoginPage />);
    fireEvent.submit(fillPinForm("client@example.com").closest("form")!);
    await waitFor(() => expect(mockLogin).toHaveBeenCalled());
    unmount();
    await act(async () =>
      answered({ user: { role: "client" }, redirectTo: null }),
    );

    expect(mockRouterReplace).not.toHaveBeenCalled();
  });

  it("routes a partner to the dedicated portal and rejects a client-only redirect", async () => {
    window.history.replaceState(
      {},
      "",
      "/portal/login-upgraded?redirect=%2Fportal%2Fbilling",
    );
    mockLogin.mockResolvedValue({
      access_token: "synthetic-token",
      token_type: "Bearer",
      user: {
        id: "partner-user-1",
        email: "synthetic.partner@example.test",
        name: "Synthetic Partner",
        role: "partner",
      },
      redirectTo: "/portal/partner/dashboard",
    });
    render(<UpgradedLoginPage />);
    const pin = fillPinForm("synthetic.partner@example.test");
    await act(async () => {
      fireEvent.submit(pin.closest("form")!);
    });

    expect(mockRouterReplace).toHaveBeenCalledWith("/portal/partner/dashboard");
  });

  const staffLogin = async (opts: { superuser: boolean; search?: string }) => {
    window.history.replaceState(
      {},
      "",
      `/portal/login-upgraded${opts.search ?? ""}`,
    );
    mockIsPortalSuperuser.mockResolvedValue(opts.superuser);
    mockLogin.mockResolvedValue({
      access_token: "synthetic-token",
      token_type: "Bearer",
      user: {
        id: "staff-user-1",
        email: "synthetic.staff@example.test",
        name: "Synthetic Staff",
        role: "Founder",
      },
      redirectTo: "/dashboard",
    });
    render(<UpgradedLoginPage />);
    const pin = fillPinForm("synthetic.staff@example.test");
    await act(async () => {
      fireEvent.submit(pin.closest("form")!);
    });
  };

  it("sends a portal superuser to the portal instead of the dashboard bounce", async () => {
    await staffLogin({ superuser: true });

    expect(mockIsPortalSuperuser).toHaveBeenCalledTimes(1);
    expect(mockRouterReplace).toHaveBeenCalledWith("/portal");
  });

  it("keeps a superuser's requested portal page", async () => {
    await staffLogin({ superuser: true, search: "?redirect=%2Fportal%2Fvisa" });

    expect(mockRouterReplace).toHaveBeenCalledWith("/portal/visa");
  });

  it("never sends a superuser to a partner page", async () => {
    await staffLogin({
      superuser: true,
      search: "?redirect=%2Fportal%2Fpartner%2Fdashboard",
    });

    expect(mockRouterReplace).toHaveBeenCalledWith("/portal");
  });

  it("never sends a superuser to the bare partner root either", async () => {
    await staffLogin({
      superuser: true,
      search: "?redirect=%2Fportal%2Fpartner",
    });

    expect(mockRouterReplace).toHaveBeenCalledWith("/portal");
  });

  it("keeps the backend destination for staff who cannot use the portal", async () => {
    await staffLogin({ superuser: false, search: "?redirect=%2Fportal" });

    expect(mockRouterReplace).toHaveBeenCalledWith("/dashboard");
  });

  it("never forwards credentials, email, current URL, or raw auth errors to telemetry", async () => {
    const rawError = Object.assign(new Error("synthetic auth failure"), {
      response: {
        status: 401,
        config: {
          data: {
            email: "synthetic.user@example.test",
            pin: "1234",
          },
        },
      },
    });
    mockLogin.mockRejectedValue(rawError);
    render(<UpgradedLoginPage />);
    fireEvent.submit(
      fillPinForm("synthetic.user@example.test").closest("form")!,
    );

    await waitFor(() => {
      expect(mockLoggerInfo).toHaveBeenCalledWith("Login denied", {
        component: "UpgradedLoginPage",
        action: "handleLogin",
        code: 401,
        reason: "portal.login.errors.invalid_credentials",
      });
    });
    expect(mockLoggerInfo).toHaveBeenCalledWith("Login process started", {
      component: "UpgradedLoginPage",
      action: "handleLogin",
    });

    const telemetryPayload = JSON.stringify([
      mockLoggerInfo.mock.calls,
      mockLoggerError.mock.calls,
    ]);
    expect(telemetryPayload).not.toContain("synthetic.user@example.test");
    expect(telemetryPayload).not.toContain("1234");
    expect(telemetryPayload).not.toContain("currentUrl");
    expect(telemetryPayload).not.toContain("config");
  });

  it("renders a generic portal-unavailable denial for an eligible-credential 403", async () => {
    const rawError = Object.assign(
      new Error("private portal eligibility state"),
      { status: 403 },
    );
    mockLogin.mockRejectedValue(rawError);
    render(<UpgradedLoginPage />);
    fireEvent.submit(
      fillPinForm("synthetic.disabled@example.test").closest("form")!,
    );

    const denial = await screen.findByRole("alert");
    expect(denial).toHaveTextContent(
      "Portal access is not available for this account. Contact team@balizero.com.",
    );
    expect(denial).not.toHaveTextContent("private portal eligibility state");
    expect(mockRouterReplace).not.toHaveBeenCalled();
    expect(screen.getByLabelText("PIN")).toHaveAttribute(
      "aria-invalid",
      "true",
    );
    await waitFor(() => expect(screen.getByLabelText("PIN")).toHaveFocus());
    expect(mockLoggerInfo).toHaveBeenCalledWith("Login denied", {
      component: "UpgradedLoginPage",
      action: "handleLogin",
      code: 403,
      reason: "portal.login.errors.portal_unavailable",
    });
  });

  it("drain guard: no forced-dark UI utilities or gold hexes outside the scene", () => {
    const { container } = render(<UpgradedLoginPage />);
    const html = container.innerHTML;

    expect(html).not.toContain("text-white");
    expect(html).not.toContain("bg-white/5");
    expect(html).not.toContain("bg-white/10");
    expect(html).not.toContain("from-[#d9bd7a]"); // token-lint-ok: drain-guard assertion string, not a color use
    expect(html).not.toContain("to-[#a07838]"); // token-lint-ok: drain-guard assertion string, not a color use
    expect(html).not.toContain("text-[#f0ece4]"); // token-lint-ok: drain-guard assertion string, not a color use
    expect(html).not.toContain("text-[#f8e89a]"); // token-lint-ok: drain-guard assertion string, not a color use
    expect(html).not.toContain("accent-gold-muted");
    expect(html).not.toContain("starDrift");
    expect(html).not.toContain("passageGlow");
  });
});
