import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import PortalHomePage from "./page";
import type { PortalDashboard } from "@/lib/api/portal/portal.types";

const { trackHelp, mockGetDashboard, mockGetTimeline } = vi.hoisted(() => ({
  trackHelp: vi.fn(),
  mockGetDashboard: vi.fn(),
  mockGetTimeline: vi.fn(),
}));

vi.mock("@/lib/portal-analytics", () => ({ trackPortalHelp: trackHelp }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
}));
vi.mock("@/lib/api", () => ({
  api: {
    getUserProfile: () => ({ id: "test-account", role: "client" }),
    getPortalImpersonation: () => null,
    get: async () => ({ success: true, items: [] }),
    portal: {
      getDashboard: mockGetDashboard,
      getDashboardSummary: async () => ({
        open_actions: [],
        upcoming_deadlines: [],
        unread_messages: 0,
        not_read: [],
      }),
      getTimeline: mockGetTimeline,
    },
  },
}));

const emptyDashboard: PortalDashboard = {
  visa: { status: "none", type: null, expiryDate: null, daysRemaining: null },
  company: { status: "none", primaryCompanyName: null, totalCompanies: 0 },
  taxes: { status: "none", nextDeadline: null, daysToDeadline: null },
  documents: { total: 0, pending: 0 },
  messages: { unread: 0 },
  actions: [],
  not_read: [],
};

function renderPage() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <PortalHomePage />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  trackHelp.mockClear();
  mockGetDashboard.mockResolvedValue(emptyDashboard);
  mockGetTimeline.mockResolvedValue({ entries: [] });
});

describe("dashboard help events", () => {
  it.each([
    ["Immigration status", "Upload your passport", "upload_passport"],
    ["Company status", "Upload company documents", "upload_company_documents"],
    ["Tax status", "Upload your NPWP", "upload_npwp"],
  ])(
    "the empty %s card sends empty_state_cta_click with a fixed action key",
    async (cardName, label, action) => {
      renderPage();
      const card = await screen.findByLabelText(cardName);
      fireEvent.click(within(card).getByRole("link", { name: label }));
      expect(trackHelp).toHaveBeenCalledTimes(1);
      expect(trackHelp.mock.calls[0][0]).toEqual({
        event: "empty_state_cta_click",
        action,
      });
      expect(trackHelp.mock.calls[0][1]()).toEqual({
        role: "client",
        impersonating: false,
      });
    },
  );

  it("Ask the team sends help_ask_team_click and still opens Messages", async () => {
    renderPage();
    const card = await screen.findByLabelText("Tax status");
    const ask = within(card).getByRole("link", { name: "Ask the team" });
    fireEvent.click(ask);
    expect(trackHelp).toHaveBeenCalledTimes(1);
    expect(trackHelp.mock.calls[0][0]).toEqual({
      event: "help_ask_team_click",
    });
    expect(ask).toHaveAttribute("href", "/portal/messages");
  });
});
