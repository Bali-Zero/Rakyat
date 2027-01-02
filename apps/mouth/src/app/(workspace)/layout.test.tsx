import React from "react";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import WorkspaceLayout from "./layout";
// Resolves to the mock below, which re-exports the REAL ApiError class — so
// `instanceof` in the layout compares against the same class this test throws.
import { ApiError } from "@/lib/api";

const {
  mockGetGateStatus,
  mockGetUserProfile,
  mockGetProfile,
  mockHasSession,
  mockLocationReplace,
  mockRouterPush,
  mockLogger,
  mockPathname,
} = vi.hoisted(() => ({
  mockGetGateStatus: vi.fn(),
  mockGetUserProfile: vi.fn(),
  mockGetProfile: vi.fn(),
  // Cookie-only session probe (auth-gates-cookie-primary). Default resolves
  // "anonymous" so a test that forgets to set it fails LOUD (a redirect) —
  // never silently falls into the new "stay on the page" branch.
  mockHasSession: vi.fn().mockResolvedValue("anonymous"),
  mockLocationReplace: vi.fn(),
  mockRouterPush: vi.fn(),
  mockLogger: {
    debug: vi.fn(),
    info: vi.fn(),
    warn: vi.fn(),
    error: vi.fn(),
  },
  mockPathname: { current: "/dashboard" },
}));

// Level is the assertion, not "did it log": warn and error BOTH forward to
// Sentry, debug does not (logger.ts). A test that only checked "logged" would
// pass with the pre-cure behaviour too.
vi.mock("@/lib/logger", () => ({ logger: mockLogger }));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mockRouterPush }),
  usePathname: () => mockPathname.current,
}));

vi.mock("@/hooks/useClientMessageCount", () => ({
  useClientMessageCount: () => 4,
}));
vi.mock("@/hooks/usePrivacyRequestCount", () => ({
  usePrivacyRequestCount: () => 7,
}));

vi.mock("@tanstack/react-query", () => ({
  useQueryClient: () => ({ removeQueries: vi.fn() }),
}));

// `ApiError` is re-exported REAL, not stubbed: the layout's 401 branch does
// `error instanceof ApiError`, and a mock that omits it makes that expression
// `x instanceof undefined` — a TypeError, not a false. A stub class would be
// worse than nothing: it would pass while production compares a different
// class. Import it from the module that DEFINES it, so pulling in the real
// "@/lib/api" barrel (and its client side effects) is not required.
vi.mock("@/lib/api", async () => {
  const { ApiError } = await vi.importActual<
    typeof import("@/lib/api/error-handler")
  >("@/lib/api/error-handler");
  return {
    ApiError,
    api: {
      getUserProfile: mockGetUserProfile,
      getProfile: mockGetProfile,
      getGateStatus: mockGetGateStatus,
      hasSession: mockHasSession,
      logout: vi.fn(),
      isAdmin: () => true,
    },
  };
});

vi.mock("@/components/workspace/AppSidebar", () => ({
  AppSidebar: (props: {
    ariaLabel?: string;
    messageCount?: number;
    privacyCount?: number;
  }) => (
    <aside aria-label={props.ariaLabel}>
      {props.messageCount} messages, {props.privacyCount} data requests
    </aside>
  ),
}));

vi.mock("@/components/workspace/Header", () => ({
  Header: (props: { onMobileMenuToggle: () => void }) => (
    <header>
      <button onClick={props.onMobileMenuToggle}>Menu</button>
    </header>
  ),
}));

vi.mock("@/components/workspace/ZantaraWidget", () => ({
  ZantaraWidget: () => null,
}));

vi.mock("@/components/workspace/KitaCommandPalette", () => ({
  KitaCommandPalette: () => null,
}));

vi.mock("./GateScreen", () => ({
  default: ({ onRefresh }: { onRefresh: () => void }) => (
    <div>
      <div>Gate wall</div>
      <button onClick={onRefresh}>Refresh gate</button>
    </div>
  ),
}));

vi.mock("@/components/ui/toast", () => ({
  ToastProvider: ({ children }: { children: React.ReactNode }) => children,
}));

vi.mock("@/i18n", () => ({
  I18nProvider: ({ children }: { children: React.ReactNode }) => children,
}));

vi.mock("@/components/optimization", () => ({
  ErrorBoundary: ({ children }: { children: React.ReactNode }) => children,
}));

vi.mock("./dashboard/VisaOracleTestingGuideOverlay", () => ({
  VisaOracleTestingGuideOverlay: () => null,
}));

vi.mock("@/hooks/useDashboardData", () => ({
  removeDashboardQueries: vi.fn(),
}));

const { mockPrefetchClientDetail, mockPrefetchDashboard } = vi.hoisted(() => ({
  mockPrefetchClientDetail: vi.fn(),
  mockPrefetchDashboard: vi.fn(),
}));
vi.mock("./clients/[id]/prefetch", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./clients/[id]/prefetch")>()),
  prefetchClientDetail: mockPrefetchClientDetail,
}));
vi.mock("./dashboard/prefetch", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./dashboard/prefetch")>()),
  prefetchDashboard: mockPrefetchDashboard,
}));

describe("WorkspaceLayout CELL decommission", () => {
  const originalLocation = window.location;

  beforeEach(() => {
    mockPathname.current = "/dashboard";
    delete (window as { location?: Location }).location;
    (window as unknown as { location: Partial<Location> }).location = {
      hostname: "kita.balizero.com",
      href: "https://kita.balizero.com/dashboard",
      replace: mockLocationReplace,
    };
    mockGetUserProfile.mockReturnValue({
      name: "Zero",
      email: "zero@balizero.com",
      role: "admin",
      team: "Management",
    });
    mockGetGateStatus.mockResolvedValue({
      blocked: false,
      sections: { documents: { count: 0 } },
    });
  });

  afterEach(() => {
    delete (window as { location?: Location }).location;
    (window as unknown as { location: Location }).location = originalLocation;
    vi.clearAllMocks();
  });

  it("no longer renders the decommissioned CELL widget", async () => {
    render(
      <WorkspaceLayout>
        <div>Dashboard content</div>
      </WorkspaceLayout>,
    );

    await waitFor(() => {
      expect(screen.getByText("Dashboard content")).toBeInTheDocument();
    });
    expect(screen.queryByTitle(/^CELL/)).not.toBeInTheDocument();
  });

  it("tells both menus how many client messages wait", async () => {
    render(
      <WorkspaceLayout>
        <div>Dashboard content</div>
      </WorkspaceLayout>,
    );
    await screen.findByText("Dashboard content");
    fireEvent.click(screen.getByRole("button", { name: "Menu" }));
    for (const name of ["Primary", "Primary (mobile)"])
      expect(
        await screen.findByRole("complementary", { name }),
      ).toHaveTextContent("4 messages, 7 data requests");
  });

  it("uses a full cross-origin navigation when a client lands on kita", async () => {
    mockGetUserProfile.mockReturnValue({
      name: "Portal Client",
      email: "portal-client@example.test",
      role: "client",
      team: "Client",
    });

    render(
      <WorkspaceLayout>
        <div>Workspace must not render</div>
      </WorkspaceLayout>,
    );

    await waitFor(() => {
      expect(mockLocationReplace).toHaveBeenCalledWith(
        "https://my.balizero.com/portal",
      );
    });
    expect(mockRouterPush).not.toHaveBeenCalledWith("/portal");
    expect(mockGetGateStatus).not.toHaveBeenCalled();
  });

  // Measured 2026-08-28 on /whatsapp: every anonymous visit logged the expected
  // 401 at ERROR, which forwards to Sentry — the flood made Sentry answer 429,
  // dropping REAL events. These two tests pin the classification: an expected
  // 401 must not reach a Sentry-forwarding level, and a GENUINE failure still
  // must. Both drive the real catch block, so they also exercise
  // `error instanceof ApiError` against the real class.
  describe("profile-load failures are classified, not silenced", () => {
    beforeEach(() => {
      // Force the fallback path: no cached profile, so getProfile() is awaited.
      mockGetUserProfile.mockReturnValue(null);
    });

    it("logs an anonymous visitor's 401 at debug, never at error", async () => {
      mockGetProfile.mockRejectedValue(
        new ApiError("Authentication required", 401),
      );

      render(
        <WorkspaceLayout>
          <div>Workspace must not render</div>
        </WorkspaceLayout>,
      );

      await waitFor(() => {
        expect(mockLogger.debug).toHaveBeenCalled();
      });
      expect(mockLogger.error).not.toHaveBeenCalled();
      expect(mockLogger.warn).not.toHaveBeenCalled();
    });

    it("still logs a genuine profile failure at error", async () => {
      mockGetProfile.mockRejectedValue(new ApiError("Server exploded", 500));

      render(
        <WorkspaceLayout>
          <div>Workspace must not render</div>
        </WorkspaceLayout>,
      );

      await waitFor(() => {
        expect(mockLogger.error).toHaveBeenCalled();
      });
    });
  });

  // auth-gates-cookie-primary (spec §4 #12; round 2 spec §6-bis): the outer
  // catch used to treat ANY loadUserProfile() failure as "not logged in".
  // `/api/auth/profile` is bearer-only (HTTPBearer strict) and — measured
  // 2026-08-29 against the locked FastAPI 0.141.1 — answers **401**, not
  // 403, to a request with no Authorization header, even one carrying a
  // VALID cookie session (the §1 "403" was wrong for this version). So
  // NEITHER a 401 NOR a 403 from getProfile can be trusted as "anonymous"
  // on its own: only hasSession() can tell. The gate now asks it
  // unconditionally, on every getProfile() failure.
  describe("cookie-only session fallback (auth-gates-cookie-primary)", () => {
    beforeEach(() => {
      // Force the fallback path: no cached profile, so getProfile() is awaited.
      mockGetUserProfile.mockReturnValue(null);
    });

    it("calls getProfile with redirectOnUnauthorized: false (the outer catch decides the redirect, not getProfile's own 401 handler)", async () => {
      mockGetProfile.mockRejectedValue(new ApiError("Forbidden", 403));
      mockHasSession.mockResolvedValue("authenticated");

      render(
        <WorkspaceLayout>
          <div>Workspace content</div>
        </WorkspaceLayout>,
      );

      await waitFor(() => {
        expect(mockGetProfile).toHaveBeenCalledWith({
          redirectOnUnauthorized: false,
        });
      });
    });

    it("does not redirect a cookie-only session: getProfile() 403 + hasSession() authenticated", async () => {
      mockGetProfile.mockRejectedValue(new ApiError("Forbidden", 403));
      mockHasSession.mockResolvedValue("authenticated");

      render(
        <WorkspaceLayout>
          <div>Workspace content</div>
        </WorkspaceLayout>,
      );

      await waitFor(() => {
        expect(mockGetGateStatus).toHaveBeenCalled();
      });
      expect(window.location.href).toBe("https://kita.balizero.com/dashboard");
      await waitFor(() => {
        expect(screen.getByText("Workspace content")).toBeInTheDocument();
      });
    });

    it("still redirects when the probe itself says anonymous: getProfile() 403 + hasSession() anonymous", async () => {
      mockGetProfile.mockRejectedValue(new ApiError("Forbidden", 403));
      mockHasSession.mockResolvedValue("anonymous");

      render(
        <WorkspaceLayout>
          <div>Workspace must not render</div>
        </WorkspaceLayout>,
      );

      await waitFor(() => {
        expect(window.location.href).toEqual(expect.stringContaining("/login"));
      });
      expect(mockHasSession).toHaveBeenCalled();
      expect(mockGetGateStatus).not.toHaveBeenCalled();
    });

    // Round 2: FastAPI 0.141.1 answers 401 (not 403) to a bearer-only route
    // hit with no Authorization header — so a confirmed 401 from getProfile
    // is now ALSO not proof of anonymity. This replaces the round-1 test
    // that pinned the opposite (401 used to skip the probe entirely).
    it("still redirects on a confirmed 401 when the probe also says anonymous", async () => {
      mockGetProfile.mockRejectedValue(
        new ApiError("Authentication required", 401),
      );
      mockHasSession.mockResolvedValue("anonymous");

      render(
        <WorkspaceLayout>
          <div>Workspace must not render</div>
        </WorkspaceLayout>,
      );

      await waitFor(() => {
        expect(window.location.href).toEqual(expect.stringContaining("/login"));
      });
      expect(mockHasSession).toHaveBeenCalled();
      expect(mockGetGateStatus).not.toHaveBeenCalled();
    });

    it("does not redirect a cookie-only visitor even on a bearer-only 401: getProfile() 401 + hasSession() authenticated", async () => {
      mockGetProfile.mockRejectedValue(
        new ApiError("Authentication required", 401),
      );
      mockHasSession.mockResolvedValue("authenticated");

      render(
        <WorkspaceLayout>
          <div>Workspace content</div>
        </WorkspaceLayout>,
      );

      await waitFor(() => {
        expect(mockGetGateStatus).toHaveBeenCalled();
      });
      expect(window.location.href).toBe("https://kita.balizero.com/dashboard");
      await waitFor(() => {
        expect(screen.getByText("Workspace content")).toBeInTheDocument();
      });
    });
  });
});

describe("WorkspaceLayout early route data", () => {
  const originalLocation = window.location;

  function setPath(pathname: string) {
    delete (window as { location?: Location }).location;
    (window as unknown as { location: Partial<Location> }).location = {
      hostname: "kita.balizero.com",
      pathname,
      href: `https://kita.balizero.com${pathname}`,
      replace: mockLocationReplace,
    };
  }

  beforeEach(() => {
    mockGetUserProfile.mockReturnValue({
      name: "Zero",
      email: "zero@balizero.com",
      role: "admin",
      team: "Management",
    });
  });

  afterEach(() => {
    delete (window as { location?: Location }).location;
    (window as unknown as { location: Location }).location = originalLocation;
    vi.clearAllMocks();
  });

  it("starts a client page's data while the gate probe is still pending", async () => {
    setPath("/clients/12714");
    // The gate never answers: the page's data must not wait for it.
    mockGetGateStatus.mockReturnValue(new Promise(() => {}));

    render(
      <WorkspaceLayout>
        <div>Client page</div>
      </WorkspaceLayout>,
    );

    await waitFor(() => {
      expect(mockPrefetchClientDetail).toHaveBeenCalledWith(
        expect.anything(),
        12714,
      );
    });
    expect(mockGetGateStatus).toHaveBeenCalled();
    // ...and the gate still holds the page back until it answers.
    expect(screen.queryByText("Client page")).not.toBeInTheDocument();
  });

  it("starts nothing for a portal client, who is sent away instead", async () => {
    setPath("/clients/12714");
    mockGetUserProfile.mockReturnValue({
      name: "Portal Client",
      email: "portal-client@example.test",
      role: "client",
      team: "Client",
    });

    render(
      <WorkspaceLayout>
        <div>Workspace must not render</div>
      </WorkspaceLayout>,
    );

    await waitFor(() => expect(mockLocationReplace).toHaveBeenCalled());
    expect(mockPrefetchClientDetail).not.toHaveBeenCalled();
    expect(mockPrefetchDashboard).not.toHaveBeenCalled();
  });

  it("starts the dashboard's data while the gate probe is still pending", async () => {
    setPath("/dashboard");
    mockGetUserProfile.mockReturnValue({
      name: "Zero",
      email: " Zero@BaliZero.com ",
      role: "admin",
      team: "Management",
    });
    // The gate never answers: the dashboard's data must not wait for it.
    mockGetGateStatus.mockReturnValue(new Promise(() => {}));

    render(
      <WorkspaceLayout>
        <div>Dashboard content</div>
      </WorkspaceLayout>,
    );

    await waitFor(() => {
      expect(mockPrefetchDashboard).toHaveBeenCalledWith(
        expect.anything(),
        "zero@balizero.com",
      );
    });
    expect(mockGetGateStatus).toHaveBeenCalled();
    expect(mockPrefetchClientDetail).not.toHaveBeenCalled();
    // ...and the gate still holds the page back until it answers.
    expect(screen.queryByText("Dashboard content")).not.toBeInTheDocument();
  });

  it("does not start the dashboard's data on a client page", async () => {
    setPath("/clients/12714");
    mockGetGateStatus.mockResolvedValue({ blocked: false });

    render(
      <WorkspaceLayout>
        <div>Client page</div>
      </WorkspaceLayout>,
    );

    await waitFor(() =>
      expect(screen.getByText("Client page")).toBeInTheDocument(),
    );
    expect(mockPrefetchDashboard).not.toHaveBeenCalled();
  });

  it("starts nothing on other routes", async () => {
    setPath("/whatsapp");
    mockGetGateStatus.mockResolvedValue({ blocked: false });

    render(
      <WorkspaceLayout>
        <div>Other page</div>
      </WorkspaceLayout>,
    );

    await waitFor(() =>
      expect(screen.getByText("Other page")).toBeInTheDocument(),
    );
    expect(mockPrefetchClientDetail).not.toHaveBeenCalled();
    expect(mockPrefetchDashboard).not.toHaveBeenCalled();
  });

  it("a failing head start never sends a signed-in user to login", async () => {
    setPath("/dashboard");
    mockPrefetchDashboard.mockImplementationOnce(() => {
      throw new Error("prefetch broke");
    });
    mockGetGateStatus.mockResolvedValue({ blocked: false });

    render(
      <WorkspaceLayout>
        <div>Dashboard content</div>
      </WorkspaceLayout>,
    );

    await waitFor(() =>
      expect(screen.getByText("Dashboard content")).toBeInTheDocument(),
    );
    expect(window.location.href).toBe("https://kita.balizero.com/dashboard");
    expect(mockLogger.warn).toHaveBeenCalledWith(
      "Early route data failed to start",
      expect.objectContaining({ action: "startRouteData" }),
    );
  });
});

describe("WorkspaceLayout gate probe ordering", () => {
  function deferred<T>() {
    let resolve!: (value: T) => void;
    let reject!: (reason?: unknown) => void;
    const promise = new Promise<T>((nextResolve, nextReject) => {
      resolve = nextResolve;
      reject = nextReject;
    });
    return { promise, resolve, reject };
  }

  async function renderBlockedGate() {
    mockPathname.current = "/dashboard";
    mockGetUserProfile.mockReturnValue({
      name: "Test Admin",
      email: "test-admin@example.test",
      role: "admin",
      team: "Testing",
    });
    mockGetGateStatus.mockResolvedValueOnce({ blocked: true });
    const view = render(
      <WorkspaceLayout>
        <div>Workspace content</div>
      </WorkspaceLayout>,
    );
    await waitFor(() =>
      expect(screen.getByText("Gate wall")).toBeInTheDocument(),
    );
    return view;
  }

  beforeEach(() => {
    mockPathname.current = "/dashboard";
  });

  afterEach(() => vi.clearAllMocks());

  it("keeps the newer clear response when an older blocked refresh resolves last", async () => {
    const first = deferred<{ blocked: boolean }>();
    const second = deferred<{ blocked: boolean }>();
    const view = await renderBlockedGate();
    mockGetGateStatus
      .mockReturnValueOnce(first.promise)
      .mockReturnValueOnce(second.promise);

    fireEvent.click(screen.getByRole("button", { name: "Refresh gate" }));
    await waitFor(() => expect(mockGetGateStatus).toHaveBeenCalledTimes(2));
    mockPathname.current = "/clients";
    view.rerender(
      <WorkspaceLayout>
        <div>Workspace content</div>
      </WorkspaceLayout>,
    );
    await waitFor(() => expect(mockGetGateStatus).toHaveBeenCalledTimes(3));
    second.resolve({ blocked: false });
    await waitFor(() =>
      expect(screen.getByText("Workspace content")).toBeInTheDocument(),
    );
    first.resolve({ blocked: true });
    await waitFor(() =>
      expect(screen.getByText("Workspace content")).toBeInTheDocument(),
    );
    expect(screen.queryByText("Gate wall")).not.toBeInTheDocument();
  });

  it("keeps the newer blocked response when an older clear refresh resolves last", async () => {
    const first = deferred<{ blocked: boolean }>();
    const second = deferred<{ blocked: boolean }>();
    const view = await renderBlockedGate();
    mockGetGateStatus
      .mockReturnValueOnce(first.promise)
      .mockReturnValueOnce(second.promise);

    fireEvent.click(screen.getByRole("button", { name: "Refresh gate" }));
    await waitFor(() => expect(mockGetGateStatus).toHaveBeenCalledTimes(2));
    mockPathname.current = "/clients";
    view.rerender(
      <WorkspaceLayout>
        <div>Workspace content</div>
      </WorkspaceLayout>,
    );
    await waitFor(() => expect(mockGetGateStatus).toHaveBeenCalledTimes(3));
    second.resolve({ blocked: true });
    await waitFor(() =>
      expect(screen.getByText("Gate wall")).toBeInTheDocument(),
    );
    first.resolve({ blocked: false });
    await waitFor(() =>
      expect(screen.getByText("Gate wall")).toBeInTheDocument(),
    );
    expect(screen.queryByText("Workspace content")).not.toBeInTheDocument();
  });

  it("ignores an older refresh failure after a newer blocked response", async () => {
    const first = deferred<{ blocked: boolean }>();
    const second = deferred<{ blocked: boolean }>();
    const view = await renderBlockedGate();
    mockGetGateStatus
      .mockReturnValueOnce(first.promise)
      .mockReturnValueOnce(second.promise);

    fireEvent.click(screen.getByRole("button", { name: "Refresh gate" }));
    await waitFor(() => expect(mockGetGateStatus).toHaveBeenCalledTimes(2));
    mockPathname.current = "/clients";
    view.rerender(
      <WorkspaceLayout>
        <div>Workspace content</div>
      </WorkspaceLayout>,
    );
    await waitFor(() => expect(mockGetGateStatus).toHaveBeenCalledTimes(3));
    second.resolve({ blocked: true });
    await waitFor(() =>
      expect(screen.getByText("Gate wall")).toBeInTheDocument(),
    );
    await act(async () => {
      first.reject(new Error("synthetic older failure"));
    });
    expect(screen.getByText("Gate wall")).toBeInTheDocument();
    expect(screen.queryByText("Workspace content")).not.toBeInTheDocument();
  });

  it("keeps the review exemption and latest-probe fail-open behavior", async () => {
    const view = await renderBlockedGate();
    mockGetGateStatus.mockResolvedValueOnce({ blocked: true });
    mockPathname.current = "/review";
    view.rerender(
      <WorkspaceLayout>
        <div>Workspace content</div>
      </WorkspaceLayout>,
    );
    await waitFor(() =>
      expect(screen.getByText("Workspace content")).toBeInTheDocument(),
    );

    mockGetGateStatus.mockResolvedValueOnce({ blocked: true });
    mockPathname.current = "/dashboard";
    view.rerender(
      <WorkspaceLayout>
        <div>Workspace content</div>
      </WorkspaceLayout>,
    );
    await waitFor(() =>
      expect(screen.getByText("Gate wall")).toBeInTheDocument(),
    );

    mockGetGateStatus.mockRejectedValueOnce(
      new Error("synthetic latest failure"),
    );
    mockPathname.current = "/clients";
    view.rerender(
      <WorkspaceLayout>
        <div>Workspace content</div>
      </WorkspaceLayout>,
    );
    await waitFor(() =>
      expect(screen.getByText("Workspace content")).toBeInTheDocument(),
    );
  });
});

// The auth check used to sit behind `setTimeout(checkAuth, 100)`, which held
// the profile and the INTAKE gate probe back by 100 ms on every workspace
// load. These tests freeze the clock and never advance it: the first one
// would never see a request through a timer, and the StrictMode one pins the
// exactly-once fetch that the timer's cleanup used to give for free.
describe("WorkspaceLayout auth check runs at mount, once", () => {
  const originalLocation = window.location;
  const profile = {
    name: "Test Admin",
    email: "test-admin@example.test",
    role: "admin",
    team: "Testing",
  };

  async function flushPromises() {
    // Microtasks only: real promises resolve, fake timers stay frozen.
    for (let i = 0; i < 5; i += 1) {
      await act(async () => {});
    }
  }

  beforeEach(() => {
    vi.useFakeTimers();
    mockPathname.current = "/dashboard";
    delete (window as { location?: Location }).location;
    (window as unknown as { location: Partial<Location> }).location = {
      hostname: "kita.balizero.com",
      pathname: "/dashboard",
      href: "https://kita.balizero.com/dashboard",
      replace: mockLocationReplace,
    };
    // No cached profile on the first read, so getProfile() is the request;
    // the role read after it sees the stored profile.
    mockGetUserProfile.mockReturnValueOnce(null).mockReturnValue(profile);
    mockGetProfile.mockResolvedValue(profile);
    mockGetGateStatus.mockResolvedValue({ blocked: false });
  });

  afterEach(() => {
    vi.useRealTimers();
    delete (window as { location?: Location }).location;
    (window as unknown as { location: Location }).location = originalLocation;
    vi.clearAllMocks();
  });

  it("requests the profile during mount and the gate right after it, without a timer", async () => {
    render(
      <WorkspaceLayout>
        <div>Workspace content</div>
      </WorkspaceLayout>,
    );

    // render() flushes effects: the profile request is already out.
    expect(mockGetProfile).toHaveBeenCalledTimes(1);
    expect(mockGetProfile).toHaveBeenCalledWith({
      redirectOnUnauthorized: false,
    });

    await flushPromises();

    expect(mockGetGateStatus).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Workspace content")).toBeInTheDocument();
  });

  it("fetches the profile and the gate exactly once under StrictMode's double mount", async () => {
    render(
      <React.StrictMode>
        <WorkspaceLayout>
          <div>Workspace content</div>
        </WorkspaceLayout>
      </React.StrictMode>,
    );

    await flushPromises();

    expect(mockGetProfile).toHaveBeenCalledTimes(1);
    expect(mockGetGateStatus).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Workspace content")).toBeInTheDocument();
  });
});
