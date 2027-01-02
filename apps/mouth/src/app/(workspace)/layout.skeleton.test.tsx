import React from "react";
import { act, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import WorkspaceLayout from "./layout";
import type { GateStatus } from "@/lib/api";

/**
 * DAI-241: while the profile and the INTAKE gate probe are pending, the
 * workspace draws a grey shell skeleton instead of a centred spinner. Spec
 * INTAKE §5 still binds that screen: nothing usable before the gate answers.
 *
 * The AppSidebar and Header mocks below deliberately render a real link and a
 * real button. If the loading branch ever mounted the shell components
 * instead of shapes, the "no <a>, no button" assertions would catch it.
 */

const {
  mockGetGateStatus,
  mockGetUserProfile,
  mockGetProfile,
  mockHasSession,
} = vi.hoisted(() => ({
  mockGetGateStatus: vi.fn(),
  mockGetUserProfile: vi.fn(),
  mockGetProfile: vi.fn(),
  mockHasSession: vi.fn().mockResolvedValue("anonymous"),
}));

vi.mock("@/lib/logger", () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  usePathname: () => "/dashboard",
}));

vi.mock("@/hooks/useClientMessageCount", () => ({
  useClientMessageCount: () => 0,
}));
vi.mock("@/hooks/usePrivacyRequestCount", () => ({
  usePrivacyRequestCount: () => 0,
}));

vi.mock("@tanstack/react-query", () => ({
  useQueryClient: () => ({ removeQueries: vi.fn() }),
}));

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
  AppSidebar: () => (
    <aside aria-label="Primary">
      <a href="/clients">Clients</a>
    </aside>
  ),
}));

vi.mock("@/components/workspace/Header", () => ({
  Header: () => (
    <header>
      <button type="button">Open menu</button>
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
  default: () => <div>Gate wall</div>,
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

vi.mock("./clients/[id]/prefetch", () => ({
  clientIdFromPath: () => null,
  prefetchClientDetail: vi.fn(),
}));

const PLACEHOLDER_PROFILE = {
  name: "Staff Placeholder",
  email: "staff-placeholder@example.test",
  role: "admin",
  team: "Placeholder Team",
};

const CHILD_TEXT = "Workspace page content";

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}

function renderLayout() {
  return render(
    <WorkspaceLayout>
      <div>{CHILD_TEXT}</div>
    </WorkspaceLayout>,
  );
}

/** Everything spec INTAKE §5 forbids on the pre-gate screen. */
function expectNothingUsable(container: HTMLElement) {
  expect(container.querySelector("a")).toBeNull();
  expect(container.querySelector("button")).toBeNull();
  expect(container.querySelector("nav")).toBeNull();
  expect(screen.queryByText(CHILD_TEXT)).not.toBeInTheDocument();
  expect(screen.queryByText("Clients")).not.toBeInTheDocument();
  expect(
    screen.queryByText(PLACEHOLDER_PROFILE.name, { exact: false }),
  ).not.toBeInTheDocument();
  expect(
    screen.queryByText(PLACEHOLDER_PROFILE.email, { exact: false }),
  ).not.toBeInTheDocument();
}

/** The loading screen's accessibility contract and the skeleton's shape. */
function expectLoadingShell(container: HTMLElement) {
  const main = container.querySelector("main#main-content");
  expect(main).not.toBeNull();
  expect(main).toHaveAttribute("aria-busy", "true");
  expect(
    screen.getByRole("status", { name: "Loading workspace" }),
  ).toBeInTheDocument();

  const skeleton = screen.getByTestId("workspace-shell-skeleton");
  expect(skeleton).toHaveAttribute("aria-hidden", "true");
  expect(skeleton.textContent).toBe("");
  // The status element is the one thing a screen reader gets; it must not sit
  // inside the aria-hidden subtree.
  expect(skeleton).not.toContainElement(screen.getByRole("status"));

  // Mobile (<md) shows only the header bar: the rail is hidden until md.
  const rail = screen.getByTestId("workspace-shell-skeleton-rail");
  expect(rail.className).toMatch(/(^|\s)hidden(\s|$)/);
  expect(rail.className).toMatch(/(^|\s)md:flex(\s|$)/);
}

describe("WorkspaceLayout shell skeleton while the gate loads (DAI-241)", () => {
  beforeEach(() => {
    mockGetUserProfile.mockReturnValue(PLACEHOLDER_PROFILE);
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it("shows the skeleton on first paint, before auth has even started", () => {
    mockGetGateStatus.mockReturnValue(new Promise<GateStatus>(() => {}));
    const { container } = renderLayout();

    expectLoadingShell(container);
    expectNothingUsable(container);
  });

  it("keeps links, buttons, user data and children out while the gate is unanswered", async () => {
    mockGetGateStatus.mockReturnValue(new Promise<GateStatus>(() => {}));
    const { container } = renderLayout();

    // Profile is known and the probe is in flight: the exact window §5 guards.
    await waitFor(() => expect(mockGetGateStatus).toHaveBeenCalled());

    expectLoadingShell(container);
    expectNothingUsable(container);
  });

  it("holds the same screen while the profile itself is still loading", async () => {
    mockGetUserProfile.mockReturnValue(null);
    mockGetProfile.mockReturnValue(new Promise(() => {}));
    const { container } = renderLayout();

    await waitFor(() => expect(mockGetProfile).toHaveBeenCalled());

    expect(mockGetGateStatus).not.toHaveBeenCalled();
    expectLoadingShell(container);
    expectNothingUsable(container);
  });

  it("swaps the skeleton for the workspace once the gate clears", async () => {
    const gate = deferred<GateStatus>();
    mockGetGateStatus.mockReturnValue(gate.promise);
    renderLayout();

    await waitFor(() => expect(mockGetGateStatus).toHaveBeenCalled());
    expect(screen.getByTestId("workspace-shell-skeleton")).toBeInTheDocument();

    await act(async () => {
      gate.resolve({
        blocked: false,
        sections: { documents: { count: 0 } },
      } as GateStatus);
    });

    await waitFor(() =>
      expect(screen.getByText(CHILD_TEXT)).toBeInTheDocument(),
    );
    expect(
      screen.queryByTestId("workspace-shell-skeleton"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("status", { name: "Loading workspace" }),
    ).not.toBeInTheDocument();
  });

  it("lets GateScreen replace the whole screen when the gate blocks", async () => {
    const gate = deferred<GateStatus>();
    mockGetGateStatus.mockReturnValue(gate.promise);
    renderLayout();

    await waitFor(() => expect(mockGetGateStatus).toHaveBeenCalled());

    await act(async () => {
      gate.resolve({ blocked: true } as GateStatus);
    });

    await waitFor(() =>
      expect(screen.getByText("Gate wall")).toBeInTheDocument(),
    );
    expect(
      screen.queryByTestId("workspace-shell-skeleton"),
    ).not.toBeInTheDocument();
    expect(screen.queryByText(CHILD_TEXT)).not.toBeInTheDocument();
  });
});
