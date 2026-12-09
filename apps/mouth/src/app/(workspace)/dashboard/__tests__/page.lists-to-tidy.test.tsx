import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import DashboardPage from "../page";

const state = vi.hoisted(() => ({
  initial: null as { id: string; name: string } | null,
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
  DeliveryBonusDesk: () => null,
}));
vi.mock("../ProofReminderBanner", () => ({
  ProofReminderBanner: () => <div data-testid="reminder" />,
}));
vi.mock("../VisaOracleTestingBanner", () => ({
  VisaOracleTestingBanner: () => <div data-testid="oracle" />,
}));
vi.mock("../ListsToTidy", () => ({
  ListsToTidy: ({ identity }: { identity: string }) => (
    <div data-testid="tidy">{identity}</div>
  ),
}));
vi.mock("../DueThisPeriod", () => ({
  DueThisPeriod: ({ identity }: { identity: string }) => (
    <div data-testid="due">{identity}</div>
  ),
}));
vi.mock("../MemberDeskPicker", async () => {
  const react = await import("react");
  return {
    useMemberDeskView: () => {
      const [member, select] = react.useState(state.initial);
      return { canView: true, member, select };
    },
    MemberDeskPicker: ({
      onSelect,
    }: {
      onSelect: (m: { id: string; name: string } | null) => void;
    }) => (
      <>
        <button onClick={() => onSelect({ id: "m1", name: "Abe" })}>
          pick
        </button>
        <button onClick={() => onSelect(null)}>Back to my desk</button>
      </>
    ),
  };
});
vi.mock("../TeamReelMonthlyHub", () => ({
  TeamReelMonthlyHub: () => <div data-testid="reel" />,
}));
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

describe("dashboard · lists to tidy", () => {
  beforeEach(() => {
    state.initial = null;
  });

  it("mounts once with the viewer's identity, after Due this period and before the team reel", () => {
    render(ui());
    const tidy = screen.getAllByTestId("tidy");
    expect(tidy).toHaveLength(1);
    expect(tidy[0]).toHaveTextContent("viewer@example.test");
    const after = (a: HTMLElement, b: HTMLElement) =>
      a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING;
    expect(after(screen.getByTestId("due"), tidy[0])).toBeTruthy();
    expect(after(tidy[0], screen.getByTestId("reel"))).toBeTruthy();
  });

  it("steps aside while another member's desk is shown", () => {
    state.initial = { id: "m1", name: "Abe" };
    render(ui());
    expect(screen.queryByTestId("tidy")).toBeNull();
  });
});
