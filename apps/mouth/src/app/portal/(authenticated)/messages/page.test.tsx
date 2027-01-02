import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
/**
 * MessagesPage – smoke test.
 *
 * /portal/messages re-exports the Chat page (both URLs serve the same
 * client ↔ team messaging UI). This test guards the re-export wiring and
 * pins the day-theme masthead (WS3 slice 6) so the alias route cannot drift
 * from /portal/chat.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render as rtlRender, act } from "@testing-library/react";
import React from "react";

// Mock Next.js navigation (required by portal layout providers)
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/portal/messages",
  useSearchParams: () => new URLSearchParams(),
}));

// Mock the api module
const mockGetMessages = vi.fn();
const mockSendMessage = vi.fn();
const mockMarkMessageRead = vi.fn().mockResolvedValue(undefined);
vi.mock("@/lib/api", () => ({
  api: {
    portal: {
      getMessages: mockGetMessages,
      sendMessage: mockSendMessage,
      markMessageRead: mockMarkMessageRead,
    },
  },
}));

// Mock toast
vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({
    error: vi.fn(),
    success: vi.fn(),
    warning: vi.fn(),
    info: vi.fn(),
    toast: vi.fn(),
    dismiss: vi.fn(),
    clear: vi.fn(),
  }),
}));

// Mock logger
vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), info: vi.fn(), warn: vi.fn(), debug: vi.fn() },
}));

import type { MessagesResponse } from "@/lib/api/portal/portal.types";

const EMPTY_RESPONSE: MessagesResponse = {
  messages: [],
  total: 0,
  unreadCount: 0,
};

// eslint-disable-next-line @typescript-eslint/no-explicit-any
let MessagesPage: React.ComponentType<any>;

beforeEach(async () => {
  vi.useFakeTimers();
  mockGetMessages.mockReset();
  const mod = await import("./page");
  MessagesPage = mod.default;
});

afterEach(() => {
  vi.useRealTimers();
  vi.clearAllMocks();
});

describe("MessagesPage – /portal/messages alias", () => {
  it("re-exports the Chat page: renders the same day-theme masthead", async () => {
    mockGetMessages.mockResolvedValue(EMPTY_RESPONSE);

    await act(async () => {
      render(<MessagesPage />);
    });

    await act(async () => {
      await Promise.resolve();
    });

    // Same masthead as /portal/chat (serif headline, token-driven)
    const h1 = document.querySelector("h1");
    expect(h1).not.toBeNull();
    expect(h1!.textContent).toBe("Messages");
    expect(h1!.style.fontFamily).toBe("var(--font-serif)");
    expect((h1!.closest("section") as HTMLElement).style.background).toBe(
      "var(--bz-base)",
    );
    // Initial fetch fired → the alias is wired to the real page, not a stub
    expect(mockGetMessages).toHaveBeenCalledTimes(1);
  });

  it("renders the empty state with token-driven chrome", async () => {
    mockGetMessages.mockResolvedValue(EMPTY_RESPONSE);

    const { container } = await act(async () => render(<MessagesPage />));

    await act(async () => {
      await Promise.resolve();
    });

    expect(container.textContent).toContain("No messages yet");
    // Drain guard: no legacy hardcoded dark-glass colors
    expect(container.innerHTML).not.toContain("rgba(255,255,255");
    expect(container.innerHTML).not.toContain("#0c0c0e"); // token-lint-ok: drain-guard assertion string, not a color usage
  });

  it("scopes thread and outgoing messages when ?practice_id is provided with no prior messages", async () => {
    const originalSearch = window.location.search;
    try {
      window.history.replaceState({}, "", "/portal/messages?practice_id=1791");
      mockGetMessages.mockResolvedValue(EMPTY_RESPONSE);
      mockSendMessage.mockResolvedValue({
        id: "m-1",
        content: "Hello Sari",
        direction: "client_to_team",
        sentBy: "You",
        practiceId: 1791,
        createdAt: "2027-01-02T00:00:00Z",
      });

      const { getByRole, getByPlaceholderText } = await act(async () =>
        render(<MessagesPage />),
      );
      await act(async () => {
        await Promise.resolve();
      });

      expect(getByRole("button", { name: "All" })).toBeInTheDocument();
      expect(getByRole("button", { name: "Matter #1791" })).toBeInTheDocument();

      const input = getByPlaceholderText(/message/i);
      await act(async () => {
        input.focus();
        const { fireEvent } = await import("@testing-library/react");
        fireEvent.change(input, { target: { value: "Hello Sari" } });
        fireEvent.keyDown(input, { key: "Enter", shiftKey: false });
      });

      expect(mockSendMessage).toHaveBeenCalledWith({
        content: "Hello Sari",
        practiceId: 1791,
      });
    } finally {
      mockSendMessage.mockReset();
      window.history.replaceState({}, "", `/portal/messages${originalSearch}`);
    }
  });

  it("auto-marks only active practice messages as read when ?practice_id is set", async () => {
    const originalSearch = window.location.search;
    const visibilitySpy = vi
      .spyOn(document, "visibilityState", "get")
      .mockReturnValue("visible");
    mockMarkMessageRead.mockClear();
    try {
      window.history.replaceState({}, "", "/portal/messages?practice_id=1");
      mockGetMessages.mockResolvedValue({
        messages: [
          {
            id: "101",
            content: "From practice 1",
            direction: "team_to_client",
            sentBy: "Team",
            practiceId: 1,
            createdAt: "2027-01-02T00:00:00Z",
          },
          {
            id: "102",
            content: "From practice 2",
            direction: "team_to_client",
            sentBy: "Team",
            practiceId: 2,
            createdAt: "2027-01-02T00:00:01Z",
          },
        ],
        total: 2,
        unreadCount: 2,
      });

      await act(async () => {
        render(<MessagesPage />);
      });
      await act(async () => {
        await Promise.resolve();
      });
      await act(async () => {
        vi.advanceTimersByTime(1100);
        await Promise.resolve();
      });

      expect(mockMarkMessageRead).toHaveBeenCalledWith(101);
      expect(mockMarkMessageRead).not.toHaveBeenCalledWith(102);
    } finally {
      visibilitySpy.mockRestore();
      window.history.replaceState({}, "", `/portal/messages${originalSearch}`);
    }
  });

  it("auto-marks all unread messages as read on the All thread", async () => {
    const originalSearch = window.location.search;
    const visibilitySpy = vi
      .spyOn(document, "visibilityState", "get")
      .mockReturnValue("visible");
    mockMarkMessageRead.mockClear();
    try {
      window.history.replaceState({}, "", "/portal/messages");
      mockGetMessages.mockResolvedValue({
        messages: [
          {
            id: "101",
            content: "From practice 1",
            direction: "team_to_client",
            sentBy: "Team",
            practiceId: 1,
            createdAt: "2027-01-02T00:00:00Z",
          },
          {
            id: "102",
            content: "From practice 2",
            direction: "team_to_client",
            sentBy: "Team",
            practiceId: 2,
            createdAt: "2027-01-02T00:00:01Z",
          },
        ],
        total: 2,
        unreadCount: 2,
      });

      await act(async () => {
        render(<MessagesPage />);
      });
      await act(async () => {
        await Promise.resolve();
      });
      await act(async () => {
        vi.advanceTimersByTime(1100);
        await Promise.resolve();
      });

      expect(mockMarkMessageRead).toHaveBeenCalledWith(101);
      expect(mockMarkMessageRead).toHaveBeenCalledWith(102);
    } finally {
      visibilitySpy.mockRestore();
      window.history.replaceState({}, "", `/portal/messages${originalSearch}`);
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
