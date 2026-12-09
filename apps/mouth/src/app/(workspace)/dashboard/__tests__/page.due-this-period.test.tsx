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

describe("dashboard · Due this period", () => {
  beforeEach(() => {
    state.initial = null;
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
    state.initial = { id: "m1", name: "Abe" };
    render(ui());
    expect(screen.queryByTestId("due")).toBeNull();
  });

  it("is mounted again on the viewer's own desk", () => {
    render(ui());
    fireEvent.click(screen.getByRole("button", { name: "pick" }));
    expect(screen.queryByTestId("due")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Back to my desk" }));
    expect(screen.getAllByTestId("due")).toHaveLength(1);
  });
});
