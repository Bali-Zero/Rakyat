import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import {
  render as rtlRender,
  screen,
  waitFor,
  act,
} from "@testing-library/react";
import React from "react";
import { PortalLanguageProvider, writeLanguageCookie } from "@/hooks/useLanguage";
import { PortalBottomNav } from "./PortalBottomNav";

// Hoisted mocks (must be defined before vi.mock)
const { mockUsePathname, mockGetMessages } = vi.hoisted(() => ({
  mockUsePathname: vi.fn(() => "/portal"),
  mockGetMessages: vi.fn(),
}));

// Mock next/navigation
vi.mock("next/navigation", () => ({
  usePathname: () => mockUsePathname(),
}));

vi.mock("next/link", () => ({
  default: ({
    children,
    href,
    prefetch,
    ...props
  }: React.AnchorHTMLAttributes<HTMLAnchorElement> & {
    children: React.ReactNode;
    href: string;
    prefetch?: boolean;
  }) => (
    <a
      href={href}
      data-prefetch={prefetch === false ? "false" : undefined}
      {...props}
    >
      {children}
    </a>
  ),
}));

// Mock api
vi.mock("@/lib/api", () => ({
  api: {
    getUserProfile: () => ({ id: "fixture-client" }),
    getPortalImpersonation: () => null,
    portal: {
      getMessages: mockGetMessages,
    },
  },
}));

describe("PortalBottomNav", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockUsePathname.mockReturnValue("/portal");
    // Default mock that resolves immediately
    mockGetMessages.mockResolvedValue({
      messages: [],
      total: 0,
      unreadCount: 0,
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  it("should render navigation tabs", async () => {
    render(<PortalBottomNav />);

    await waitFor(() => {
      expect(screen.getByText("Home")).toBeInTheDocument();
      expect(screen.getByText("Vault")).toBeInTheDocument();
      expect(screen.getByText("Messages")).toBeInTheDocument();
      expect(screen.getByText("Profile")).toBeInTheDocument();
    });

    for (const link of screen.getAllByRole("link")) {
      expect(link).toHaveAttribute("data-prefetch", "false");
    }
  });

  it("should highlight active tab based on pathname", async () => {
    mockUsePathname.mockReturnValue("/portal/vault");

    render(<PortalBottomNav />);

    await waitFor(() => {
      const vaultLink = screen.getByText("Vault").closest("a");
      expect(vaultLink).toHaveAttribute("href", "/portal/vault");
    });
  });

  it("renders partner-only navigation without polling client messages", async () => {
    mockUsePathname.mockReturnValue("/portal/partner/commissions");
    render(<PortalBottomNav variant="partner" />);

    expect(screen.getByRole("link", { name: "Home" })).toHaveAttribute(
      "href",
      "/portal/partner/dashboard",
    );
    expect(screen.getByRole("link", { name: "Referrals" })).toHaveAttribute(
      "href",
      "/portal/partner/referrals",
    );
    expect(screen.getByRole("link", { name: "Commissions" })).toHaveAttribute(
      "href",
      "/portal/partner/commissions",
    );
    expect(screen.getByRole("link", { name: "Profile" })).toHaveAttribute(
      "href",
      "/portal/partner/profile",
    );
    expect(
      screen.queryByRole("link", { name: "Vault" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "Messages" }),
    ).not.toBeInTheDocument();
    expect(mockGetMessages).not.toHaveBeenCalled();
  });

  it("should fetch and display unread message count", async () => {
    mockGetMessages.mockResolvedValue({
      messages: [],
      total: 0,
      unreadCount: 5,
    });

    render(<PortalBottomNav />);

    await waitFor(() => {
      expect(mockGetMessages).toHaveBeenCalledWith(1, 0);
    });

    await waitFor(() => {
      const badge = screen.getByText("5");
      expect(badge).toBeInTheDocument();
      expect(screen.getByRole("link", { name: /5 messages/i })).toBeVisible();
    });
  });

  it("should display 99+ for counts over 99", async () => {
    mockGetMessages.mockResolvedValue({
      messages: [],
      total: 0,
      unreadCount: 150,
    });

    render(<PortalBottomNav />);

    await waitFor(() => {
      const badge = screen.getByText("99+");
      expect(badge).toBeInTheDocument();
    });
  });

  it("should not show badge when unread count is 0", async () => {
    mockGetMessages.mockResolvedValue({
      messages: [],
      total: 0,
      unreadCount: 0,
    });

    const { container } = render(<PortalBottomNav />);

    // Wait for API call to complete
    await waitFor(() => {
      expect(mockGetMessages).toHaveBeenCalled();
    });

    // Badge with unread count should not exist
    // The badge element has specific classes, so we check for absence of badge content
    expect(screen.queryByText("99+")).not.toBeInTheDocument();
    // No numeric badge should be visible (checking for the badge span specifically)
    const badges = container.querySelectorAll(
      ".bg-\\[var\\(--state-danger\\)\\]",
    );
    expect(badges.length).toBe(0);
  });

  it("renders no stray 0 beside Messages when the unread count is 0", async () => {
    // Audit 9 Oct: `0 && <badge/>` rendered the number 0, so the link read
    // "0Messages" to screen readers and showed a bare 0 next to the icon.
    mockGetMessages.mockResolvedValue({
      messages: [],
      total: 0,
      unreadCount: 0,
    });

    render(<PortalBottomNav />);

    await waitFor(() => {
      expect(mockGetMessages).toHaveBeenCalledWith(1, 0);
    });
    // let the query settle so the badge branch sees the resolved 0
    await act(async () => {});

    const messages = screen.getByRole("link", { name: /messages/i });
    expect(messages.textContent).toBe("Messages");
    expect(messages.textContent).not.toContain("0");
  });

  it("should poll for unread count every 30 seconds", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    mockGetMessages.mockResolvedValue({
      messages: [],
      total: 0,
      unreadCount: 0,
    });

    render(<PortalBottomNav />);

    // Wait for initial fetches (2 calls: initial useEffect + pathname change useEffect)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(100);
    });

    const initialCallCount = mockGetMessages.mock.calls.length;
    expect(initialCallCount).toBeGreaterThanOrEqual(1);

    // Fast-forward 30 seconds for polling
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30000);
    });

    // Should have at least one more call from the polling interval
    expect(mockGetMessages.mock.calls.length).toBeGreaterThan(initialCallCount);
  });

  it("should handle API errors gracefully", async () => {
    const consoleSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    mockGetMessages.mockRejectedValue(new Error("API Error"));

    // Should not throw
    render(<PortalBottomNav />);

    await waitFor(() => {
      expect(mockGetMessages).toHaveBeenCalled();
    });

    // Component should still render
    expect(screen.getByText("Home")).toBeInTheDocument();

    consoleSpy.mockRestore();
  });

  it("should only render on mobile (md:hidden)", async () => {
    const { container } = render(<PortalBottomNav />);

    await waitFor(() => {
      expect(screen.getByText("Home")).toBeInTheDocument();
    });

    const nav = container.querySelector(".md\\:hidden");
    expect(nav).toBeInTheDocument();
  });

  it("localizes partner middle tabs in IT and RU", async () => {
    try {
      mockUsePathname.mockReturnValue("/portal/partner/dashboard");
      writeLanguageCookie("it");
      const itView = render(
        <PortalLanguageProvider>
          <PortalBottomNav variant="partner" />
        </PortalLanguageProvider>,
      );
      expect(
        await screen.findByRole("link", { name: "Segnalazioni" }),
      ).toBeInTheDocument();
      expect(
        screen.getByRole("link", { name: "Commissioni" }),
      ).toBeInTheDocument();
      itView.unmount();

      writeLanguageCookie("ru");
      render(
        <PortalLanguageProvider>
          <PortalBottomNav variant="partner" />
        </PortalLanguageProvider>,
      );
      expect(
        await screen.findByRole("link", { name: "Рефералы" }),
      ).toBeInTheDocument();
      expect(
        screen.getByRole("link", { name: "Комиссии" }),
      ).toBeInTheDocument();
    } finally {
      document.cookie = "bz_lang=; Max-Age=0; Path=/";
    }
  });
});

function render(ui: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return rtlRender(ui, {
    wrapper: ({ children }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    ),
  });
}
