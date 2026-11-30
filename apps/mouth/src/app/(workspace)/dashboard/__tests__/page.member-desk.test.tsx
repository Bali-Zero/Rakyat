import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import DashboardPage from "../page";

const state = vi.hoisted(() => ({ view: false }));
vi.mock("@/lib/hr/use-hr-capabilities", () => ({
  useHrCapabilities: () => ({
    capabilities: { member_desk_view: state.view },
    loaded: true,
    failed: false,
  }),
}));
vi.mock("@/lib/api", () => ({
  api: {
    getUserProfile: () => ({ email: "viewer@example.test" }),
    blog: { listArticles: vi.fn().mockResolvedValue({ articles: [] }) },
  },
}));
vi.mock("@/hooks/useDashboardData", () => ({
  dashboardQueryKey: (id: string) => ["dashboard", id],
  useDashboardData: () => ({
    user: { email: "viewer@example.test" },
    isLoading: false,
    isError: false,
    refetch: vi.fn(),
  }),
}));
vi.mock("@/lib/logger");
vi.mock("@/lib/realtime", () => ({
  useRealtime: () => ({ subscribe: () => () => {}, connect: vi.fn() }),
}));
vi.mock("@/components/hr/DeliveryBonusDesk", () => ({
  DeliveryBonusDesk: ({ member }: { member?: { id: string } }) => (
    <div data-testid="desk">{member?.id ?? "me"}</div>
  ),
}));
vi.mock("../ProofReminderBanner", () => ({
  ProofReminderBanner: ({ memberId }: { memberId?: string }) => (
    <div data-testid="reminder">{memberId ?? "me"}</div>
  ),
}));
vi.mock("../VisaOracleTestingBanner", () => ({
  VisaOracleTestingBanner: () => <div data-testid="oracle" />,
}));
vi.mock("../MemberDeskPicker", () => ({
  MemberDeskPicker: ({
    onSelect,
  }: {
    onSelect: (m: { id: string; name: string } | null) => void;
  }) => (
    <button onClick={() => onSelect({ id: "m1", name: "Abe" })}>pick</button>
  ),
}));
vi.mock("../TeamReelMonthlyHub", () => ({ TeamReelMonthlyHub: () => null }));
vi.mock("../PortalChampionsLastMonthPodium", () => ({
  PortalChampionsLastMonthPodium: () => null,
}));
vi.mock("../DashboardNewsCarousel", () => ({
  DashboardNewsCarousel: () => null,
}));

const ui = () => (
  <QueryClientProvider client={new QueryClient()}>
    <DashboardPage />
  </QueryClientProvider>
);

describe("dashboard · another member's desk", () => {
  beforeEach(() => {
    state.view = false;
  });

  it("offers no picker without the server's capability", () => {
    render(ui());
    expect(screen.queryByRole("button", { name: "pick" })).toBeNull();
    expect(screen.getByTestId("desk")).toHaveTextContent("me");
    expect(screen.getByTestId("oracle")).toBeInTheDocument();
  });

  it("shows the picked member's desk and reminder, and hides the viewer's own campaign", () => {
    state.view = true;
    render(ui());
    fireEvent.click(screen.getByRole("button", { name: "pick" }));
    expect(screen.getByTestId("desk")).toHaveTextContent("m1");
    expect(screen.getByTestId("reminder")).toHaveTextContent("m1");
    expect(screen.queryByTestId("oracle")).toBeNull();
  });
});
