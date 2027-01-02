import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import PortalHomePage from "./page";
import type { PortalDashboard } from "@/lib/api/portal/portal.types";

// Mock Data Factory - aligned with portal.types.ts
const createMockDashboard = (
  overrides?: Partial<PortalDashboard>,
): PortalDashboard => ({
  visa: {
    status: "active",
    type: "KITAS",
    expiryDate: "2025-12-31",
    daysRemaining: 365,
  },
  company: {
    status: "active",
    primaryCompanyName: "Test Co",
    totalCompanies: 1,
  },
  taxes: {
    status: "upcoming",
    nextDeadline: null,
    daysToDeadline: null,
  },
  documents: {
    total: 10,
    pending: 2,
  },
  messages: {
    unread: 0,
  },
  actions: [],
  ...overrides,
});

const createEmptyDashboard = (): PortalDashboard => ({
  visa: {
    status: "none",
    type: null,
    expiryDate: null,
    daysRemaining: null,
  },
  company: {
    status: "none",
    primaryCompanyName: null,
    totalCompanies: 0,
  },
  taxes: {
    status: "none", // No deadline tracked for empty state
    nextDeadline: null,
    daysToDeadline: null,
  },
  documents: {
    total: 0,
    pending: 0,
  },
  messages: {
    unread: 0,
  },
  actions: [],
  not_read: [],
});

// Hoisted mocks (must be defined before vi.mock)
const { mockPush, mockGetDashboard, mockGetDashboardSummary, mockGetTimeline } =
  vi.hoisted(() => ({
    mockPush: vi.fn(),
    mockGetDashboard: vi.fn(),
    mockGetDashboardSummary: vi.fn(),
    mockGetTimeline: vi.fn(),
  }));

// Mock next/navigation
vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: mockPush,
    replace: vi.fn(),
    prefetch: vi.fn(),
    back: vi.fn(),
  }),
}));

let mockLang = "en";
vi.mock("@/hooks/useLanguage", () => ({
  useLanguage: () => ({ language: mockLang }),
}));

// Mock api
vi.mock("@/lib/api", () => ({
  api: {
    // The dashboard also reads the LKPM history and keys it by identity.
    getUserProfile: () => ({ id: "test-account" }),
    getPortalImpersonation: () => null,
    get: async () => ({ success: true, items: [] }),
    portal: {
      getDashboard: mockGetDashboard,
      getDashboardSummary: mockGetDashboardSummary,
      getTimeline: mockGetTimeline,
    },
  },
}));

// QueryClient wrapper for tests
function createTestQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, retryDelay: 0 },
      mutations: { retry: false },
    },
  });
}

function renderWithQueryClient(ui: React.ReactElement) {
  const queryClient = createTestQueryClient();
  return render(
    <QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>,
  );
}

describe("PortalHomePage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockGetDashboardSummary.mockResolvedValue({
      open_actions: [],
      upcoming_deadlines: [],
      unread_messages: 0,
      not_read: [],
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("should show loading state initially", () => {
    mockGetDashboard.mockImplementation(() => new Promise(() => {})); // Never resolves
    mockGetTimeline.mockImplementation(() => new Promise(() => {}));

    renderWithQueryClient(<PortalHomePage />);

    // Should show skeleton loaders
    const skeletons = screen.getAllByRole("generic");
    expect(skeletons.length).toBeGreaterThan(0);
  });

  it("should render dashboard data when loaded", async () => {
    const mockDashboard = createMockDashboard();
    const mockTimeline = { entries: [] };

    mockGetDashboard.mockResolvedValue(mockDashboard);
    mockGetTimeline.mockResolvedValue(mockTimeline);

    renderWithQueryClient(<PortalHomePage />);

    await waitFor(() => {
      expect(screen.getByText("Welcome back.")).toBeInTheDocument();
      expect(
        screen.getByText("Here is your Bali life overview."),
      ).toBeInTheDocument();
    });
  });

  it("renders the facts-locked client recap returned by the summary API", async () => {
    mockGetDashboard.mockResolvedValue(createMockDashboard());
    mockGetTimeline.mockResolvedValue({ entries: [] });
    mockGetDashboardSummary.mockResolvedValue({
      open_actions: [],
      upcoming_deadlines: [],
      unread_messages: 0,
      not_read: [],
      recap: {
        text: "Welcome back. You have 2 unread messages.",
        polished: false,
        disclaimer:
          "Summary of your Bali Zero records — not legal advice. Always confirm with your case officer.",
      },
    });

    renderWithQueryClient(<PortalHomePage />);

    expect(await screen.findByText("Your update")).toBeInTheDocument();
    expect(
      screen.getByText("Welcome back. You have 2 unread messages."),
    ).toBeInTheDocument();
    expect(screen.getByText(/not legal advice/i)).toBeInTheDocument();
  });

  it("should render status cards for visa, company, and taxes", async () => {
    const mockDashboard = createMockDashboard();

    mockGetDashboard.mockResolvedValue(mockDashboard);
    mockGetTimeline.mockResolvedValue({ entries: [] });

    renderWithQueryClient(<PortalHomePage />);

    await waitFor(() => {
      expect(screen.getByText("Immigration")).toBeInTheDocument();
      expect(screen.getByText("Company")).toBeInTheDocument();
      expect(screen.getByText("Tax")).toBeInTheDocument();
    });
  });

  it("should show error message when API fails", async () => {
    mockGetDashboard.mockRejectedValue(new Error("API Error"));
    mockGetTimeline.mockRejectedValue(new Error("API Error"));

    renderWithQueryClient(<PortalHomePage />);

    await waitFor(() => {
      expect(screen.getByText("Unable to load dashboard")).toBeInTheDocument();
      expect(
        screen.getByText(/couldn't load all of your portal information/i),
      ).toBeInTheDocument();
      expect(screen.queryByText("API Error")).not.toBeInTheDocument();
      expect(screen.getByText("Retry")).toBeInTheDocument();
    });
  });

  it("settles a missing client as a safe account-link state with retry", async () => {
    mockGetDashboard
      .mockRejectedValueOnce(
        Object.assign(new Error("Client not found"), { statusCode: 404 }),
      )
      .mockResolvedValueOnce(createEmptyDashboard());
    mockGetTimeline.mockResolvedValue({ entries: [] });

    renderWithQueryClient(<PortalHomePage />);

    expect(
      await screen.findByText("Client profile connection needed"),
    ).toBeInTheDocument();
    expect(screen.queryByText("Client not found")).not.toBeInTheDocument();
    expect(mockGetDashboard).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    expect(await screen.findByText("Immigration")).toBeInTheDocument();
    expect(mockGetDashboard).toHaveBeenCalledTimes(2);
  });

  it("keeps a generic 403 in the authorization error path", async () => {
    mockGetDashboard.mockRejectedValue(
      Object.assign(new Error("Forbidden"), { statusCode: 403 }),
    );
    mockGetTimeline.mockResolvedValue({ entries: [] });

    renderWithQueryClient(<PortalHomePage />);

    expect(
      await screen.findByText("Unable to load dashboard"),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("Client profile connection needed"),
    ).not.toBeInTheDocument();
    expect(mockGetDashboard).toHaveBeenCalledTimes(1);
  });

  it("should render timeline when available", async () => {
    const mockDashboard = createEmptyDashboard();

    const mockTimeline = {
      entries: [
        {
          id: "1",
          type: "message",
          title: "Test Message",
          description: "Test description",
          occurredAt: new Date().toISOString(),
        },
      ],
    };

    mockGetDashboard.mockResolvedValue(mockDashboard);
    mockGetTimeline.mockResolvedValue(mockTimeline);

    renderWithQueryClient(<PortalHomePage />);

    await waitFor(() => {
      expect(screen.getByText("Recent activity")).toBeInTheDocument();
      expect(screen.getByText("Test Message")).toBeInTheDocument();
    });
  });

  it("should show empty timeline message when no entries", async () => {
    const mockDashboard = createEmptyDashboard();

    mockGetDashboard.mockResolvedValue(mockDashboard);
    mockGetTimeline.mockResolvedValue({ entries: [] });

    renderWithQueryClient(<PortalHomePage />);

    await waitFor(() => {
      expect(
        screen.getByText("No activity yet. Your journey starts here."),
      ).toBeInTheDocument();
    });
  });

  it("should navigate to visa page when visa card is clicked", async () => {
    const mockDashboard = createMockDashboard();

    mockGetDashboard.mockResolvedValue(mockDashboard);
    mockGetTimeline.mockResolvedValue({ entries: [] });

    renderWithQueryClient(<PortalHomePage />);

    await waitFor(() => {
      expect(screen.getByText("Immigration")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByLabelText("Immigration status"));

    await waitFor(() => {
      expect(mockPush).toHaveBeenCalledWith("/portal/visa");
    });
  });

  it("should use default dashboard when API fails", async () => {
    mockGetDashboard.mockRejectedValue(new Error("API Error"));
    mockGetTimeline.mockResolvedValue({ entries: [] });

    renderWithQueryClient(<PortalHomePage />);

    await waitFor(() => {
      // When dashboard API fails, error state is shown (not default cards)
      expect(screen.getByText("Unable to load dashboard")).toBeInTheDocument();
      expect(screen.getByText("Welcome back.")).toBeInTheDocument();
    });
  });

  // ── WS3 · GARUDA Day Edition (2026-07-24) ────────────────────────────
  // Day-theme token alignment: serif masthead, semantic --state-* tokens
  // for status colors, daylight copper steps for accent text.

  it("renders the day-edition serif masthead (no dark lux gradient)", async () => {
    mockGetDashboard.mockResolvedValue(createMockDashboard());
    mockGetTimeline.mockResolvedValue({ entries: [] });

    renderWithQueryClient(<PortalHomePage />);

    await waitFor(() => {
      const h1 = screen.getByRole("heading", {
        level: 1,
        name: "Welcome back.",
      });
      // Cormorant via the globally wired --font-serif token (inline style)
      expect(h1.style.fontFamily).toContain("--font-serif");
      // The white→gray lux gradient is invisible on paper — must be gone
      expect(h1.className).not.toContain("lux-text-gradient");
      expect(h1.className).toContain("text-[var(--tx-pure)]");
    });
  });

  it("status columns carry the state as an outlined word, not a fill", async () => {
    mockGetDashboard.mockResolvedValue(
      createMockDashboard({
        visa: {
          status: "active",
          type: "KITAS",
          expiryDate: "2025-12-31",
          daysRemaining: 365,
        },
        taxes: {
          status: "attention",
          nextDeadline: "2025-11-15",
          daysToDeadline: 20,
        },
      }),
    );
    mockGetTimeline.mockResolvedValue({ entries: [] });

    renderWithQueryClient(<PortalHomePage />);

    await waitFor(() => {
      // R19: the card is a hairline column; the state is an outlined WORD
      const visaCard = screen.getByLabelText("Immigration status");
      expect(within(visaCard).getByText("Active").className).toContain(
        "text-[var(--state-success)]",
      );
      expect(visaCard.className).not.toContain("crystal-stat-card");

      const taxCard = screen.getByLabelText("Tax status");
      expect(within(taxCard).getByText("Needs you").className).toContain(
        "text-[var(--bz-copper-text)]",
      );
      expect(taxCard.innerHTML).not.toContain("var(--state-danger)");
    });
  });

  it("quick-stats chips are hairline pills with a copper icon, no state fill", async () => {
    mockGetDashboard.mockResolvedValue(
      createMockDashboard({
        documents: { total: 10, pending: 2 },
        messages: { unread: 3 },
      }),
    );
    mockGetTimeline.mockResolvedValue({ entries: [] });

    renderWithQueryClient(<PortalHomePage />);

    await waitFor(() => {
      const docsChip = screen.getByRole("button", {
        name: /2 documents pending/,
      });
      expect(docsChip.className).toContain("rounded-full");
      expect(docsChip.className).toContain("border-[var(--tx-tertiary)]");
      expect(docsChip.getAttribute("style")).toBeNull();
      expect(docsChip.innerHTML).toContain("text-[var(--bz-copper)]");

      const msgsChip = screen.getByRole("button", {
        name: /3 unread messages/,
      });
      expect(msgsChip.className).toContain("rounded-full");
      expect(msgsChip.getAttribute("style")).toBeNull();
      expect(msgsChip.innerHTML).toContain("text-[var(--bz-copper)]");
    });
  });

  it("action items carry the priority as a word in an outlined pill", async () => {
    mockGetDashboard.mockResolvedValue(
      createMockDashboard({
        documents: { total: 0, pending: 0 },
        actions: [
          {
            id: "a1",
            title: "Pay invoice",
            description: "Invoice due",
            priority: "high",
            type: "billing",
            href: "/portal/billing",
          },
        ],
      }),
    );
    mockGetTimeline.mockResolvedValue({ entries: [] });

    renderWithQueryClient(<PortalHomePage />);

    await waitFor(() => {
      const actionBtn = screen.getByText("Pay invoice").closest("button");
      expect(actionBtn).not.toBeNull();
      expect(actionBtn?.className).not.toContain("var(--state-danger)");
      expect(
        within(actionBtn as HTMLElement).getByText("Needs you").className,
      ).toContain("text-[var(--bz-copper-text)]");
    });
  });
  it("renders the leading matter as the next move and the rest as an index", async () => {
    mockGetDashboard.mockResolvedValue(createEmptyDashboard());
    mockGetTimeline.mockResolvedValue({ entries: [] });
    mockGetDashboardSummary.mockResolvedValue({
      open_actions: [
        {
          id: 142,
          title: "Second Home Visa renewal",
          type: "visa_e33",
          pending_from_client: ["bank statement, last three months"],
          status: "waiting_documents",
        },
        {
          id: 98,
          title: "LKPM Q3 report",
          type: "lkpm",
          pending_from_client: [],
          status: "in_progress",
        },
      ],
      upcoming_deadlines: [],
      unread_messages: 0,
      not_read: [],
    });

    renderWithQueryClient(<PortalHomePage />);

    expect(await screen.findByText(/Your next move/)).toBeInTheDocument();
    expect(
      screen.getByText("bank statement, last three months").className,
    ).toContain("text-[var(--bz-copper-text)]");
    // the second matter is a numbered index row, not a second card
    const indexRow = screen.getByText("LKPM Q3 report").closest("button");
    expect(indexRow).not.toBeNull();
    expect(within(indexRow as HTMLElement).getByText("02")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Open matter" }));
    await waitFor(() => {
      expect(mockPush).toHaveBeenCalledWith("/portal/matters/142");
    });
  });

  it.each([
    { names: [], said: null },
    { names: ["", " "], said: null },
    { names: ["passport_scan"], said: "passport scan" },
    { names: ["passport", "bank statement"], said: "passport, bank statement" },
    {
      names: ["proof_of_address"],
      said: "proof of address",
      status: "in_progress",
    },
  ])(
    "says which documents a matter waits for, and nothing when none is named: $names",
    async ({ names, said, status = "waiting_documents" }) => {
      mockGetDashboard.mockResolvedValue(createEmptyDashboard());
      mockGetTimeline.mockResolvedValue({ entries: [] });
      const waiting = {
        type: "visa",
        pending_from_client: names,
        status,
      };
      mockGetDashboardSummary.mockResolvedValue({
        open_actions: [
          { ...waiting, id: 1, title: "First matter" },
          { ...waiting, id: 2, title: "Second matter" },
        ],
        upcoming_deadlines: [],
        unread_messages: 0,
        not_read: [],
      });

      renderWithQueryClient(<PortalHomePage />);

      const lead = (await screen.findByText("First matter")).closest("article");
      const row = screen.getByText("Second matter").closest("button");
      expect(lead).toHaveTextContent("Waiting for documents from you.");
      expect(row).toHaveTextContent("Needs you");
      if (said) {
        expect(lead).toHaveTextContent(`Still needed from you: ${said}.`);
        expect(row).toHaveTextContent(said);
      } else {
        expect(lead).not.toHaveTextContent("Still needed");
        // the row is not left blank
        expect(row).toHaveTextContent("Waiting for documents from you.");
      }
    },
  );

  it.each([true, false])(
    "says where a deadline comes from and whom to write to, only beside one: %s",
    async (some) => {
      mockGetDashboard.mockResolvedValue(createEmptyDashboard());
      mockGetTimeline.mockResolvedValue({ entries: [] });
      const due_date = new Date(Date.now() + 5 * 86_400_000).toISOString();
      mockGetDashboardSummary.mockResolvedValue({
        open_actions: [],
        upcoming_deadlines: some
          ? [{ id: "visa-1", label: "End of stay", due_date, kind: "visa" }]
          : [],
        unread_messages: 1,
        not_read: [],
      });
      renderWithQueryClient(<PortalHomePage />);

      await screen.findByText("unread from your team");
      expect(screen.queryAllByText("End of stay")).toHaveLength(some ? 1 : 0);
      expect(
        screen.queryAllByText(/These dates come from our records/),
      ).toHaveLength(some ? 1 : 0);
      if (some) {
        expect(
          screen.getByRole("link", { name: "write to your Bali Zero team" }),
        ).toHaveAttribute("href", "/portal/messages");
      }
    },
  );

  describe("a reading that failed is never told as nothing there", () => {
    const nothing = {
      open_actions: [],
      upcoming_deadlines: [],
      unread_messages: 0,
    };
    beforeEach(() => {
      mockGetDashboard.mockResolvedValue(createEmptyDashboard());
      mockGetTimeline.mockResolvedValue({ entries: [] });
    });

    it.each([
      ["upcoming_deadlines", "We could not check your deadlines."],
      ["open_actions", "We could not check what we need from you."],
      ["unread_messages", "We could not check your messages."],
      ["a_reading_of_tomorrow", "We could not check this right now."],
      ["constructor", "We could not check this right now."],
    ])("%s: says so, and Try again reads again", async (name, sentence) => {
      mockGetDashboardSummary.mockResolvedValueOnce({
        ...nothing,
        not_read: [name],
      });
      renderWithQueryClient(<PortalHomePage />);

      const notice = await screen.findByRole("alert");
      expect(notice).toHaveTextContent(sentence);
      expect(screen.queryByText("All caught up")).not.toBeInTheDocument();
      expect(screen.queryByText(/Nothing overdue/)).not.toBeInTheDocument();
      // one notice, not an empty list of matters under it
      expect(screen.queryByText(/next 30 days/)).not.toBeInTheDocument();

      let answer: (summary: unknown) => void = () => {};
      mockGetDashboardSummary.mockReturnValueOnce(
        new Promise((resolve) => (answer = resolve)),
      );
      const again = within(notice).getByRole("button", { name: "Try again" });
      fireEvent.click(again);
      await waitFor(() => expect(again).toBeDisabled());
      answer({ ...nothing, not_read: [] });
      expect(await screen.findByText("All caught up")).toBeInTheDocument();
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    });

    it("an answer that does not say what it read is not all clear", async () => {
      mockGetDashboardSummary.mockResolvedValue(nothing);
      renderWithQueryClient(<PortalHomePage />);

      expect(await screen.findByRole("alert")).toHaveTextContent(
        "We could not check your deadlines.We could not check what we need from you.We could not check your messages.",
      );
      expect(screen.queryByText("All caught up")).not.toBeInTheDocument();
    });

    it("nor are three boxes that do not say whether they were read", async () => {
      const { not_read: _, ...silent } = createEmptyDashboard();
      mockGetDashboard.mockResolvedValue({
        ...silent,
        company: {
          status: "active",
          primaryCompanyName: "PT Example",
          totalCompanies: 1,
        },
      });
      mockGetDashboardSummary.mockResolvedValue({ ...nothing, not_read: [] });
      renderWithQueryClient(<PortalHomePage />);

      // the company has something to show and shows it
      expect(await screen.findByText("PT Example")).toBeInTheDocument();
      expect(screen.getAllByText(/^We could not check this/)).toHaveLength(2);
      expect(screen.queryByText("Nothing tracked")).not.toBeInTheDocument();
    });

    it.each([
      ["visa", "Immigration status"],
      ["company", "Company status"],
      ["taxes", "Tax status"],
    ])("the %s box says it could not be checked", async (name, box) => {
      mockGetDashboard.mockResolvedValue({
        ...createEmptyDashboard(),
        not_read: [name],
      });
      mockGetDashboardSummary.mockResolvedValue({ ...nothing, not_read: [] });
      renderWithQueryClient(<PortalHomePage />);

      expect(await screen.findByLabelText(box)).toHaveTextContent(
        "We could not check this right now.",
      );
      // the other two still say what they know
      expect(screen.getAllByText("Nothing tracked")).toHaveLength(2);
    });

    it.each([
      { not_read: ["upcoming_deadlines"], read: false },
      { not_read: ["open_actions"], read: true },
    ])("beside other content, $not_read", async ({ not_read, read }) => {
      mockGetDashboardSummary.mockResolvedValue({
        ...nothing,
        unread_messages: 2,
        not_read,
      });
      renderWithQueryClient(<PortalHomePage />);

      expect(await screen.findByRole("alert")).toBeInTheDocument();
      expect(screen.getByText("unread from your team")).toBeInTheDocument();
      // no empty list and no calendar file for deadlines we could not read
      expect(screen.queryAllByText("No upcoming deadlines.")).toHaveLength(
        read ? 1 : 0,
      );
      expect(screen.queryAllByText("Export iCal")).toHaveLength(read ? 1 : 0);
    });
  });

  it("an empty status card says what will show up and offers one next step", async () => {
    mockGetDashboard.mockResolvedValue(createEmptyDashboard());
    mockGetTimeline.mockResolvedValue({ entries: [] });

    renderWithQueryClient(<PortalHomePage />);

    const cards = await Promise.all(
      ["Immigration status", "Company status", "Tax status"].map((name) =>
        screen.findByLabelText(name),
      ),
    );
    for (const card of cards) {
      expect(within(card).getByText("Nothing tracked")).toBeInTheDocument();
      expect(within(card).getByText(/^When .+ here\.$/)).toBeInTheDocument();
      const action = within(card).getByRole("link", { name: "Ask the team" });
      expect(action).toHaveAttribute("href", "/portal/messages");
      // a link inside a <button> is invalid and unreachable by keyboard
      expect(action.closest("button")).toBeNull();
    }
  });

  it.each([
    ["Immigration status", "Upload your passport"],
    ["Company status", "Upload company documents"],
    ["Tax status", "Upload your NPWP"],
  ])(
    "the empty %s card leads with one primary action, Ask the team second",
    async (cardName, primaryLabel) => {
      mockGetDashboard.mockResolvedValue(createEmptyDashboard());
      mockGetTimeline.mockResolvedValue({ entries: [] });

      renderWithQueryClient(<PortalHomePage />);

      const card = await screen.findByLabelText(cardName);
      const links = within(card).getAllByRole("link");
      expect(links.map((l) => l.textContent)).toEqual([
        primaryLabel,
        "Ask the team",
      ]);
      expect(links[0]).toHaveAttribute("href", "/portal/vault");
      // Ask the team only opens Messages; nothing is sent on its own
      expect(links[1]).toHaveAttribute("href", "/portal/messages");
      expect(links[0].closest("button")).toBeNull();
    },
  );

  it("a tracked status card keeps its click-through and adds no empty-state action", async () => {
    mockGetDashboard.mockResolvedValue(createMockDashboard());
    mockGetTimeline.mockResolvedValue({ entries: [] });

    renderWithQueryClient(<PortalHomePage />);

    const visaCard = await screen.findByLabelText("Immigration status");
    expect(visaCard.tagName).toBe("BUTTON");
    expect(
      within(visaCard).queryByRole("link", { name: "Ask the team" }),
    ).toBeNull();
    expect(screen.queryAllByRole("link", { name: "Ask the team" })).toEqual([]);
  });

  it.each(["KITAS", "KITAP", "LKPM", "NPWP", "Vault"])(
    "the dashboard explains %s with a glossary term",
    async (term) => {
      mockGetDashboard.mockResolvedValue(createEmptyDashboard());
      mockGetTimeline.mockResolvedValue({ entries: [] });

      renderWithQueryClient(<PortalHomePage />);

      const words = await screen.findByRole("region", {
        name: "Words you'll see",
      });
      const trigger = within(words).getByRole("button", { name: term });
      expect(trigger).toHaveAttribute("aria-describedby");
      fireEvent.click(trigger);
      expect(screen.getByRole("tooltip")).toBeVisible();
    },
  );

  it("renders open_practices above the daily editorial box", async () => {
    mockGetDashboard.mockResolvedValue(createEmptyDashboard());
    mockGetTimeline.mockResolvedValue({ entries: [] });
    mockGetDashboardSummary.mockResolvedValue({
      open_actions: [],
      open_practices: [
        {
          id: 1791,
          title: "New Company (PT PMA)",
          type: "company_pt_pma",
          category: "company",
          status: "inquiry",
          baton: "our_turn",
          progress: 10,
          pending_from_client: [],
          missing_docs: [],
          handler: {
            name: "Case Example",
            role: "Consultant",
            avatar_url: "/static/team/example-avatar.jpg",
          },
          next_step_code: "reviewing_request",
          next_step: "Your team is reviewing your request",
          filing: null,
          updated_at: "2027-01-02T00:00:00+00:00",
        },
      ],
      case_officer: null,
      upcoming_deadlines: [],
      unread_messages: 0,
      not_read: [],
    });

    renderWithQueryClient(<PortalHomePage />);

    const matters = await screen.findByRole("region", { name: "Your matters" });
    const editorial = screen.getByTestId("daily-editorial-box-portal");
    expect(
      matters.compareDocumentPosition(editorial) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(within(matters).getByText("Case Example")).toBeInTheDocument();
  });

  describe("Tax card sub-label (WITA day basis)", () => {
    // One day for every test, a minute before midnight in Bali.
    const NOW = new Date("2026-01-24T15:59:00Z");
    beforeEach(() => {
      vi.useFakeTimers({ toFake: ["Date"] });
      vi.setSystemTime(NOW);
    });
    afterEach(() => {
      vi.useRealTimers();
    });

    const daysFromNow = (n: number) =>
      new Date(Date.now() + n * 86400000).toISOString();

    async function taxCardText(next: string | null, days: number | null) {
      mockGetDashboard.mockResolvedValue(
        createMockDashboard({
          taxes: {
            status: "attention",
            nextDeadline: next,
            daysToDeadline: days,
          },
        }),
      );
      mockGetTimeline.mockResolvedValue({ entries: [] });
      renderWithQueryClient(<PortalHomePage />);
      const card = await screen.findByLabelText("Tax status");
      await waitFor(() =>
        expect(within(card).queryByText("None tracked")).toBeNull(),
      ).catch(() => undefined);
      return card;
    }

    it("past: N days overdue, never a negative number", async () => {
      const card = await taxCardText(daysFromNow(-3), -3);
      await waitFor(() =>
        expect(within(card).getByText("3 days overdue")).toBeInTheDocument(),
      );
      expect(card.textContent).not.toMatch(/-\d+ days/);
    });

    it("today: Due today, not None tracked (0 is not falsy-missing)", async () => {
      const card = await taxCardText(daysFromNow(0), 0);
      await waitFor(() =>
        expect(within(card).getByText("Due today")).toBeInTheDocument(),
      );
      expect(within(card).queryByText("None tracked")).toBeNull();
    });

    it("today with no date still reads Due today from the count", async () => {
      const card = await taxCardText(null, 0);
      expect(within(card).getByText("Due today")).toBeInTheDocument();
    });

    it("future: N days, singular for one", async () => {
      const card = await taxCardText(daysFromNow(3), 3);
      await waitFor(() =>
        expect(within(card).getByText("3 days")).toBeInTheDocument(),
      );
    });

    it("future by one day reads 1 day", async () => {
      const card = await taxCardText(daysFromNow(1), 1);
      await waitFor(() =>
        expect(within(card).getByText("1 day")).toBeInTheDocument(),
      );
    });

    it("no date and a negative count still reads overdue, never negative", async () => {
      const card = await taxCardText(null, -3);
      expect(within(card).getByText("3 days overdue")).toBeInTheDocument();
      expect(card.textContent).not.toMatch(/-\d/);
    });

    it("nothing tracked stays None tracked", async () => {
      const card = await taxCardText(null, null);
      expect(within(card).getByText("None tracked")).toBeInTheDocument();
    });

    it("it and id: localised date and tax copy", async () => {
      mockLang = "it";
      mockGetDashboard.mockResolvedValue(
        createMockDashboard({
          taxes: {
            status: "attention",
            nextDeadline: "2026-01-15T00:00:00+00:00",
            daysToDeadline: -9,
          },
        }),
      );
      mockGetTimeline.mockResolvedValue({ entries: [] });
      renderWithQueryClient(<PortalHomePage />);
      let card = await screen.findByLabelText("Stato tasse");
      await waitFor(() => expect(card.textContent).toMatch(/15 gen/));
      expect(card.textContent).toContain("giorni di ritardo");
      expect(card.textContent).not.toMatch(/-\d+/);

      mockLang = "id";
      document.body.innerHTML = "";
      mockGetDashboard.mockResolvedValue(
        createMockDashboard({
          taxes: {
            status: "attention",
            nextDeadline: "2026-01-15T00:00:00+00:00",
            daysToDeadline: -9,
          },
        }),
      );
      mockGetTimeline.mockResolvedValue({ entries: [] });
      renderWithQueryClient(<PortalHomePage />);
      card = await screen.findByLabelText("Status pajak");
      await waitFor(() => expect(card.textContent).toMatch(/15 Jan/));
      expect(card.textContent).toContain("terlambat");
      mockLang = "en";
    });
  });
});
