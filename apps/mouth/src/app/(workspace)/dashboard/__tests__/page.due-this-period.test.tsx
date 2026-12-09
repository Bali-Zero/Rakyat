import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import DashboardPage from "../page";

const state = vi.hoisted(() => ({
  member: null as { id: string; name: string } | null,
  select: (() => {}) as (m: { id: string; name: string } | null) => void,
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
vi.mock("../DueThisPeriod", () => ({
  DueThisPeriod: ({ identity }: { identity: string }) => (
    <div data-testid="due">{identity}</div>
  ),
}));
vi.mock("../MemberDeskPicker", () => ({
  useMemberDeskView: () => ({
    canView: true,
    member: state.member,
    select: state.select,
  }),
  MemberDeskPicker: ({
    onSelect,
  }: {
    onSelect: (m: { id: string; name: string } | null) => void;
  }) => (
    <button onClick={() => onSelect({ id: "m1", name: "Abe" })}>pick</button>
  ),
}));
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

describe("dashboard · Due this period", () => {
  beforeEach(() => {
    state.member = null;
    state.select = vi.fn();
  });

  it("mounts once with the viewer's identity, after the banners and before the team reel", () => {
    render(ui());
    const due = screen.getAllByTestId("due");
    expect(due).toHaveLength(1);
    expect(due[0]).toHaveTextContent("viewer@example.test");
    const after = (a: HTMLElement, b: HTMLElement) =>
      a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING;
    expect(after(screen.getByTestId("reminder"), due[0])).toBeTruthy();
    expect(after(screen.getByTestId("oracle"), due[0])).toBeTruthy();
    expect(after(due[0], screen.getByTestId("reel"))).toBeTruthy();
  });

  it("steps aside while another member's desk is shown", () => {
    state.member = { id: "m1", name: "Abe" };
    render(ui());
    expect(screen.queryByTestId("due")).toBeNull();
  });

  it("is mounted again on the viewer's own desk", () => {
    const view = render(ui());
    fireEvent.click(screen.getByRole("button", { name: "pick" }));
    expect(state.select).toHaveBeenCalledWith({ id: "m1", name: "Abe" });
    state.member = { id: "m1", name: "Abe" };
    view.rerender(ui());
    expect(screen.queryByTestId("due")).toBeNull();
    state.member = null;
    view.rerender(ui());
    expect(screen.getAllByTestId("due")).toHaveLength(1);
  });
});
