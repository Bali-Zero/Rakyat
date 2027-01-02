import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import WorkspaceLayout from "./layout";

// Real GateScreen: only the network layer, navigation and heavy children are
// replaced, so the clicks below go through the actual buttons.
const { mockGetGateStatus, mockGetUserProfile, mockPathname, mockPush } =
  vi.hoisted(() => ({
    mockGetGateStatus: vi.fn(),
    mockGetUserProfile: vi.fn(),
    mockPathname: { value: "/dashboard" },
    mockPush: vi.fn(),
  }));

vi.mock("@/lib/api", async () => {
  const { ApiError } = await vi.importActual<
    typeof import("@/lib/api/error-handler")
  >("@/lib/api/error-handler");
  return {
    ApiError,
    api: {
      getUserProfile: mockGetUserProfile,
      getProfile: vi.fn(),
      getGateStatus: mockGetGateStatus,
      resolveMyLateIncident: vi.fn(),
      acknowledgeComplianceAlert: vi.fn(),
      listMyComplianceAlerts: vi.fn(),
      hasSession: vi.fn().mockResolvedValue("authenticated"),
      logout: vi.fn(),
      isAdmin: () => false,
    },
  };
});
vi.mock("@/lib/logger", () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mockPush }),
  usePathname: () => mockPathname.value,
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
vi.mock("@/components/workspace/AppSidebar", () => ({
  AppSidebar: () => <aside aria-label="Primary" />,
}));
vi.mock("@/components/workspace/Header", () => ({ Header: () => <header /> }));
vi.mock("@/components/workspace/ZantaraWidget", () => ({
  ZantaraWidget: () => null,
}));
vi.mock("@/components/workspace/KitaCommandPalette", () => ({
  KitaCommandPalette: () => null,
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

const gate = (documents: number) => ({
  blocked: true,
  sections: {
    documents: { count: documents, blocking: documents > 0 },
    late_note: { count: 0, blocking: false },
    deadlines: { count: 0, blocking: false },
  },
  as_of: "2026-11-23T00:00:00Z",
});

const OVERRIDE = /admin override/i;
const ENTER = /^enter workspace/i;

function mountAs(role: string, status = gate(1)) {
  mockGetGateStatus.mockResolvedValue(status);
  mockGetUserProfile.mockReturnValue({
    name: "Synthetic Member",
    email: "member@example.test",
    role,
    team: "Management",
  });
  render(
    <WorkspaceLayout>
      <div>Dashboard content</div>
    </WorkspaceLayout>,
  );
}

describe("WorkspaceLayout gate Enter and override through the real GateScreen", () => {
  const originalLocation = window.location;

  beforeEach(() => {
    mockPathname.value = "/dashboard";
    delete (window as { location?: Location }).location;
    (window as unknown as { location: Partial<Location> }).location = {
      hostname: "kita.balizero.com",
      pathname: "/dashboard",
      href: "https://kita.balizero.com/dashboard",
      replace: vi.fn(),
    };
  });

  afterEach(() => {
    delete (window as { location?: Location }).location;
    (window as unknown as { location: Location }).location = originalLocation;
    vi.clearAllMocks();
  });

  it("admin: the override is clicked and the workspace replaces the gate", async () => {
    const user = userEvent.setup();
    mountAs("admin");

    const override = await screen.findByRole("button", { name: OVERRIDE });
    expect(screen.queryByText("Dashboard content")).not.toBeInTheDocument();
    // documents are still pending, so this is not the all-clear path
    expect(screen.queryByRole("button", { name: ENTER })).toBeNull();

    await user.click(override);

    expect(await screen.findByText("Dashboard content")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: OVERRIDE })).toBeNull();
    expect(
      screen.queryByRole("heading", { name: /clear your queues/i }),
    ).toBeNull();
    // the override is a pure client bypass: it re-probes nothing and calls no API
    expect(mockGetGateStatus).toHaveBeenCalledTimes(1);
    expect(mockPush).not.toHaveBeenCalled();
  });

  it("staff: no override control and the workspace stays hidden", async () => {
    mountAs("staff");

    expect(
      await screen.findByRole("heading", { name: /clear your queues/i }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: OVERRIDE })).toBeNull();
    expect(screen.queryByRole("button", { name: ENTER })).toBeNull();
    expect(screen.queryByText("Dashboard content")).not.toBeInTheDocument();
  });

  it("all-clear: Enter workspace is clicked and the workspace renders", async () => {
    const user = userEvent.setup();
    mountAs("staff", gate(0));

    const enter = await screen.findByRole("button", { name: ENTER });
    expect(screen.queryByText("Dashboard content")).not.toBeInTheDocument();

    await user.click(enter);

    expect(await screen.findByText("Dashboard content")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: ENTER })).toBeNull();
  });

  it("/review behind a blocking gate renders children with no click", async () => {
    mockPathname.value = "/review";
    mountAs("staff");

    expect(await screen.findByText("Dashboard content")).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: /clear your queues/i }),
    ).toBeNull();
  });
});
