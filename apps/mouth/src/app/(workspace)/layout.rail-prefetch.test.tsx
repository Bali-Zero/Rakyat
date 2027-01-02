import React from "react";
import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import WorkspaceLayout from "./layout";

// The rail's intent prefetch is handed over by the layout. These tests pin
// WHEN: never while the gate is unanswered or blocking, and once it has
// cleared, wired to router.prefetch. The rail itself is replaced by a stub
// that records the props it was rendered with.
const { mockGetGateStatus, mockPrefetch, mockPathname, railProps } = vi.hoisted(
  () => ({
    mockGetGateStatus: vi.fn(),
    mockPrefetch: vi.fn(),
    mockPathname: { current: "/dashboard" },
    railProps: [] as { prefetchRoute?: (href: string) => void }[],
  }),
);

vi.mock("./GateScreen", () => ({
  GateScreen: () => <div>gate wall</div>,
  default: () => <div>gate wall</div>,
}));
vi.mock("@/lib/api", async () => {
  const { ApiError } = await vi.importActual<
    typeof import("@/lib/api/error-handler")
  >("@/lib/api/error-handler");
  return {
    ApiError,
    api: {
      getUserProfile: () => ({
        name: "Synthetic Member",
        email: "member@example.test",
        role: "staff",
        team: "Team",
      }),
      getProfile: vi.fn(),
      getGateStatus: mockGetGateStatus,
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
  useRouter: () => ({ push: vi.fn(), prefetch: mockPrefetch }),
  usePathname: () => mockPathname.current,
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
  AppSidebar: (props: { prefetchRoute?: (href: string) => void }) => {
    railProps.push(props);
    return <aside aria-label="Primary" />;
  },
}));
vi.mock("@/components/workspace/Header", () => ({ Header: () => <header /> }));
vi.mock("@/components/workspace/ZantaraWidget", () => ({
  ZantaraWidget: () => null,
}));
vi.mock("@/components/workspace/KitaCommandPalette", () => ({
  KitaCommandPalette: () => null,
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

const SECTIONS = {
  documents: { count: 1, blocking: true },
  late_note: { count: 0, blocking: false },
  deadlines: { count: 0, blocking: false },
};

describe("WorkspaceLayout rail intent prefetch", () => {
  const originalLocation = window.location;

  beforeEach(() => {
    railProps.length = 0;
    mockPathname.current = "/dashboard";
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

  it("renders no rail, so nothing can be prefetched, while the gate is unanswered", async () => {
    mockGetGateStatus.mockReturnValue(new Promise(() => undefined));
    render(
      <WorkspaceLayout>
        <div>Dashboard content</div>
      </WorkspaceLayout>,
    );
    expect(
      await screen.findByRole("status", { name: "Loading workspace" }),
    ).toBeInTheDocument();
    await Promise.resolve();
    expect(railProps).toHaveLength(0);
    expect(mockPrefetch).not.toHaveBeenCalled();
  });

  it("renders no rail behind a blocking gate", async () => {
    mockGetGateStatus.mockResolvedValue({
      blocked: true,
      sections: SECTIONS,
      as_of: "2026-12-03T00:00:00Z",
    });
    render(
      <WorkspaceLayout>
        <div>Dashboard content</div>
      </WorkspaceLayout>,
    );
    expect(await screen.findByText("gate wall")).toBeInTheDocument();
    expect(railProps).toHaveLength(0);
    expect(mockPrefetch).not.toHaveBeenCalled();
  });

  it("hands the rail router.prefetch once the gate has cleared", async () => {
    mockGetGateStatus.mockResolvedValue({
      blocked: false,
      sections: { ...SECTIONS, documents: { count: 0, blocking: false } },
      as_of: "2026-12-03T00:00:00Z",
    });
    render(
      <WorkspaceLayout>
        <div>Dashboard content</div>
      </WorkspaceLayout>,
    );
    expect(await screen.findByText("Dashboard content")).toBeInTheDocument();
    const last = railProps[railProps.length - 1];
    expect(typeof last?.prefetchRoute).toBe("function");
    expect(mockPrefetch).not.toHaveBeenCalled();
    last.prefetchRoute!("/clients");
    expect(mockPrefetch).toHaveBeenCalledTimes(1);
    expect(mockPrefetch).toHaveBeenCalledWith("/clients");
  });

  it("on /review behind a blocking gate the rail is shown but given no prefetch", async () => {
    mockPathname.current = "/review";
    mockGetGateStatus.mockResolvedValue({
      blocked: true,
      sections: SECTIONS,
      as_of: "2026-12-03T00:00:00Z",
    });
    render(
      <WorkspaceLayout>
        <div>Review content</div>
      </WorkspaceLayout>,
    );
    expect(await screen.findByText("Review content")).toBeInTheDocument();
    expect(railProps.length).toBeGreaterThan(0);
    for (const props of railProps) expect(props.prefetchRoute).toBeUndefined();
  });
});
