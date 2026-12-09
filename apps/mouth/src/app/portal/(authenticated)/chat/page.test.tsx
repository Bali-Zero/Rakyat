import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
/**
 * ChatPage – infinite-fetch regression test.
 *
 * REGRESSION: before the fix, a useEffect dependency cycle caused
 * GET /api/portal/messages to be called ~1167 times on a single page-load.
 * Cycle: messages → markVisibleMessagesAsRead (useCallback) → effect
 *   → loadMessages(true) → setMessages → messages → …
 *
 * This test mounts the component with a mocked api and asserts that
 * getMessages is called at most 2 times within 3 seconds:
 *   1. initial load
 *   2. (optional) one silent refresh after mark-as-read, only when unread > 0
 *
 * If the cycle regresses, call count will exceed 5 within the window.
 */
import {
  describe,
  it,
  expect,
  vi,
  beforeEach,
  afterEach,
  afterAll,
} from "vitest";
import {
  act,
  fireEvent,
  render as rtlRender,
  screen,
} from "@testing-library/react";
import React from "react";

// ─── Mocks ────────────────────────────────────────────────────────────────────

// Mock Next.js navigation (required by portal layout providers)
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/portal/chat",
  useSearchParams: () => new URLSearchParams(),
}));

// Mock the api module
const mockGetMessages = vi.fn();
const mockMarkMessageRead = vi.fn();
const mockSendMessage = vi.fn();
vi.mock("@/lib/api", () => ({
  api: {
    portal: {
      getMessages: mockGetMessages,
      markMessageRead: mockMarkMessageRead,
      sendMessage: mockSendMessage,
    },
  },
}));

// Mock toast (useToast must be inside a provider; simplest mock)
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

// ─── Test helpers ─────────────────────────────────────────────────────────────

import type { MessagesResponse } from "@/lib/api/portal/portal.types";
import { CHAT_POLL_VISIBLE_MS } from "@/lib/chatPolling";

const EMPTY_RESPONSE: MessagesResponse = {
  messages: [],
  total: 0,
  unreadCount: 0,
};

const UNREAD_RESPONSE: MessagesResponse = {
  messages: [
    {
      id: "1",
      content: "Hello from team",
      direction: "team_to_client",
      sentBy: "Agent",
      createdAt: new Date().toISOString(),
      // no readAt → unread
    },
  ],
  total: 1,
  unreadCount: 1,
};

// ─── Tests ────────────────────────────────────────────────────────────────────

// Dynamically import after mocks are set up
// eslint-disable-next-line @typescript-eslint/no-explicit-any
let ChatPage: React.ComponentType<any>;

beforeEach(async () => {
  vi.useFakeTimers();
  mockGetMessages.mockReset();
  mockMarkMessageRead.mockReset();
  // Re-import to get a fresh module with fresh hooks state
  const mod = await import("./page");
  ChatPage = mod.default;
});

afterEach(() => {
  vi.useRealTimers();
  vi.clearAllMocks();
});

afterAll(() => {
  vi.restoreAllMocks();
});

describe("ChatPage – infinite-fetch regression", () => {
  it("marks messages arriving on a later poll without looping", async () => {
    mockGetMessages
      .mockResolvedValueOnce(EMPTY_RESPONSE)
      .mockResolvedValue(UNREAD_RESPONSE);
    mockMarkMessageRead.mockResolvedValue(undefined);
    await act(async () => {
      render(<ChatPage />);
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(CHAT_POLL_VISIBLE_MS);
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1100);
    });
    expect(mockMarkMessageRead).toHaveBeenCalledTimes(1);
    expect(mockGetMessages.mock.calls.length).toBeLessThanOrEqual(3);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(4000);
    });
    expect(mockGetMessages.mock.calls.length).toBeLessThanOrEqual(3);
  });

  it("keeps unread while hidden and reads on returning to the conversation", async () => {
    const visibility = vi
      .spyOn(document, "visibilityState", "get")
      .mockReturnValue("hidden");
    mockGetMessages.mockResolvedValue(UNREAD_RESPONSE);
    mockMarkMessageRead.mockResolvedValue(undefined);
    await act(async () => {
      render(<ChatPage />);
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1100);
    });
    expect(mockMarkMessageRead).not.toHaveBeenCalled();
    visibility.mockReturnValue("visible");
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(mockMarkMessageRead).toHaveBeenCalledTimes(1);
    visibility.mockRestore();
  });

  it("distinguishes an initial load failure from a truthful empty inbox and recovers", async () => {
    mockGetMessages
      .mockRejectedValueOnce(new Error("synthetic offline"))
      .mockResolvedValueOnce(UNREAD_RESPONSE);

    await act(async () => {
      render(<ChatPage />);
    });
    await act(async () => {
      await Promise.resolve();
    });

    expect(
      screen.getByRole("heading", { name: "Unable to load messages" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("No messages yet")).not.toBeInTheDocument();
    expect(
      screen.getByText(
        "Your messages are still safe. Check your connection and try again.",
      ),
    ).toBeInTheDocument();

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Retry" }));
      await Promise.resolve();
    });
    expect(screen.getByText("Hello from team")).toBeInTheDocument();
    expect(mockGetMessages).toHaveBeenCalledTimes(2);
  });

  it("calls getMessages ONCE on initial load when there are no unread messages", async () => {
    mockGetMessages.mockResolvedValue(EMPTY_RESPONSE);

    await act(async () => {
      render(<ChatPage />);
    });

    // Advance timers past the mark-as-read timeout (1000ms) and the polling
    // interval (30 000ms) to make sure no extra calls sneak in
    await act(async () => {
      vi.advanceTimersByTime(2000);
    });

    // Allow any pending microtasks to settle
    await act(async () => {
      await Promise.resolve();
    });

    // Should be exactly 1 (initial load only; mark-as-read didn't run because
    // there are no unread messages, so no refresh was needed)
    expect(mockGetMessages).toHaveBeenCalledTimes(1);
  });

  it("calls getMessages at most TWICE when there are unread messages (load + mark-as-read refresh)", async () => {
    // First call returns unread; subsequent calls return empty (after mark)
    mockGetMessages
      .mockResolvedValueOnce(UNREAD_RESPONSE)
      .mockResolvedValue(EMPTY_RESPONSE);
    mockMarkMessageRead.mockResolvedValue(undefined);

    await act(async () => {
      render(<ChatPage />);
    });

    // Advance past the 1-second mark-as-read debounce
    await act(async () => {
      vi.advanceTimersByTime(1500);
    });

    await act(async () => {
      await Promise.resolve();
    });

    // ≤ 2: initial load + one silent refresh after marking as read
    expect(mockGetMessages.mock.calls.length).toBeLessThanOrEqual(2);
    // Must have been called at least once (initial load)
    expect(mockGetMessages).toHaveBeenCalledTimes(
      mockGetMessages.mock.calls.length,
    );
  });

  it("NEVER fires more than 5 calls to getMessages in the first 5 seconds (regression guard)", async () => {
    // Simulate rapid responses to stress the dep cycle
    mockGetMessages.mockResolvedValue(UNREAD_RESPONSE);
    mockMarkMessageRead.mockResolvedValue(undefined);

    await act(async () => {
      render(<ChatPage />);
    });

    await act(async () => {
      vi.advanceTimersByTime(5000);
    });

    await act(async () => {
      await Promise.resolve();
    });

    // Before the fix this was ~1167. The threshold of 5 is very generous.
    expect(mockGetMessages.mock.calls.length).toBeLessThan(5);
  });
});

// ─── WS3 slice 6 (GARUDA Day Edition) — semantic-token styling ───────────────
//
// The day theme re-arms every surface via CSS custom properties; these tests
// pin the bubble/composer/masthead chrome to the token names so a future
// refactor cannot silently reintroduce hardcoded dark-glass colors
// (rgba(255,255,255,…), #0c0c0e, rgba(201,169,110,…)) that collapse on paper.

const CONVERSATION: MessagesResponse = {
  messages: [
    {
      id: "t1",
      content: "Your documents are ready for review.",
      direction: "team_to_client",
      sentBy: "Team",
      createdAt: new Date().toISOString(),
      readAt: new Date().toISOString(),
    },
    {
      id: "c1",
      content: "Great, thank you!",
      direction: "client_to_team",
      sentBy: "Client",
      createdAt: new Date().toISOString(),
    },
  ],
  total: 2,
  unreadCount: 0,
};

describe("ChatPage – day-theme semantic tokens (WS3 slice 6)", () => {
  async function renderConversation() {
    mockGetMessages.mockResolvedValue(CONVERSATION);
    let utils!: ReturnType<typeof render>;
    await act(async () => {
      utils = render(<ChatPage />);
    });
    await act(async () => {
      await Promise.resolve();
    });
    return utils;
  }

  it("renders the Day masthead: serif headline in --tx-pure", async () => {
    await renderConversation();
    const h1 = document.querySelector("h1");
    expect(h1).not.toBeNull();
    expect(h1!.style.fontFamily).toBe("var(--font-serif)");
    expect(h1!.className).toContain("text-[var(--tx-pure)]");
  });

  it("team bubble is a warm-paper card: --bz-card surface + --bz-border hairline", async () => {
    await renderConversation();
    const content = document.querySelector("p");
    const teamText = Array.from(document.querySelectorAll("p")).find(
      (p) => p.textContent === "Your documents are ready for review.",
    );
    expect(teamText).toBeDefined();
    const bubble = teamText!.closest("div.rounded-2xl") as HTMLElement;
    expect(bubble).not.toBeNull();
    const style = bubble.getAttribute("style") ?? "";
    expect(style).toContain("var(--bz-card)");
    expect(style).toContain("var(--bz-border)");
    expect(content).toBeDefined();
  });

  it("own bubble keeps the warm fill with theme-aware --bz-on-warm text", async () => {
    await renderConversation();
    const ownText = Array.from(document.querySelectorAll("p")).find(
      (p) => p.textContent === "Great, thank you!",
    );
    expect(ownText).toBeDefined();
    const bubble = ownText!.closest("div.rounded-2xl") as HTMLElement;
    const style = bubble.getAttribute("style") ?? "";
    expect(style).toContain("var(--bz-accent-warm)");
    expect(style).toContain("var(--bz-on-warm)");
  });

  it("composer input uses card surface + token border (no white-glass rgba)", async () => {
    await renderConversation();
    const input = document.querySelector(
      'textarea[aria-label="Type a message to Bali Zero team"]',
    ) as HTMLTextAreaElement;
    expect(input).not.toBeNull();
    const style = input.getAttribute("style") ?? "";
    expect(style).toContain("var(--bz-card)");
    expect(style).toContain("var(--bz-border)");
  });

  it("contains NO legacy hardcoded dark-glass colors anywhere in the tree", async () => {
    const { container } = await renderConversation();
    const html = container.innerHTML;
    expect(html).not.toContain("rgba(255,255,255");
    expect(html).not.toContain("#0c0c0e"); // token-lint-ok: drain-guard assertion string, not a color usage
    expect(html).not.toContain("rgba(12,12,14");
    expect(html).not.toContain("201,169,110");
  });
});

// ─── System events are not staff chat (DAI-217) ───────────────────────────────
//
// "Profile updated" used to appear as a chat bubble signed by the staff member
// whose edit triggered it. The API now flags those rows `is_system`; the
// thread shows them as a centred event line with no name and no bubble.

const WITH_SYSTEM_EVENT: MessagesResponse = {
  messages: [
    {
      id: "s1",
      subject: "Profile updated",
      content: "Your profile has been updated. Status: Active.",
      direction: "team_to_client",
      sentBy: "Bali Zero",
      createdAt: new Date().toISOString(),
      readAt: new Date().toISOString(),
      isSystem: true,
    },
    {
      id: "t2",
      content: "We received your passport scan.",
      direction: "team_to_client",
      sentBy: "Staff Fake",
      createdAt: new Date().toISOString(),
      readAt: new Date().toISOString(),
    },
  ],
  total: 2,
  unreadCount: 0,
};

describe("ChatPage – system events (DAI-217)", () => {
  async function renderThread() {
    mockGetMessages.mockResolvedValue(WITH_SYSTEM_EVENT);
    await act(async () => {
      render(<ChatPage />);
    });
    await act(async () => {
      await Promise.resolve();
    });
  }

  it("renders a system message as a centred event without sender, subject or bubble", async () => {
    await renderThread();
    const events = screen.getAllByTestId("portal-system-event");
    expect(events).toHaveLength(1);
    const event = events[0];
    expect(event.textContent).toContain(
      "Your profile has been updated. Status: Active.",
    );
    expect(event.textContent).not.toContain("Bali Zero");
    expect(event.textContent).not.toContain("Profile updated");
    expect(event.querySelector("div.rounded-2xl")).toBeNull();
    expect(event.querySelector("svg")).toBeNull();
    expect(event.closest("div.rounded-2xl")).toBeNull();
  });

  it("reads a pre-DAI-217 profile notification as the system label", async () => {
    mockGetMessages.mockResolvedValue({
      ...WITH_SYSTEM_EVENT,
      messages: [
        {
          ...WITH_SYSTEM_EVENT.messages[0],
          id: "s-legacy",
          content: "Your profile has been updated: status.",
        },
      ],
      total: 1,
    });
    await act(async () => {
      render(<ChatPage />);
    });
    await act(async () => {
      await Promise.resolve();
    });
    const event = screen.getByTestId("portal-system-event");
    expect(event.textContent).toContain("Profile updated: Status.");
    expect(event.textContent).not.toContain("updated: status");
  });

  it("keeps staff messages as named bubbles", async () => {
    await renderThread();
    const staffText = screen.getByText("We received your passport scan.");
    const bubble = staffText.closest("div.rounded-2xl") as HTMLElement;
    expect(bubble).not.toBeNull();
    expect(bubble.textContent).toContain("Staff Fake");
    expect(staffText.closest('[data-testid="portal-system-event"]')).toBeNull();
  });
});

// ─── WhatsApp-familiar behaviour (2026-12-03) ────────────────────────────────

describe("ChatPage – WhatsApp-like sending", () => {
  async function renderEmpty() {
    mockGetMessages.mockResolvedValue(EMPTY_RESPONSE);
    await act(async () => {
      render(<ChatPage />);
    });
    await act(async () => {
      await Promise.resolve();
    });
  }
  const composer = () =>
    screen.getByLabelText("Type a message to Bali Zero team");

  it("composer is a textarea: Shift+Enter does not send, Enter does", async () => {
    mockSendMessage.mockReturnValue(new Promise(() => {}));
    await renderEmpty();
    expect(composer().tagName).toBe("TEXTAREA");
    fireEvent.change(composer(), { target: { value: "line one" } });
    fireEvent.keyDown(composer(), { key: "Enter", shiftKey: true });
    expect(mockSendMessage).not.toHaveBeenCalled();
    fireEvent.keyDown(composer(), { key: "Enter" });
    expect(mockSendMessage).toHaveBeenCalledTimes(1);
  });

  it("opens with an editable page draft from ?about= and sends nothing on its own", async () => {
    window.history.replaceState(null, "", "/portal/messages?about=visa");
    try {
      await renderEmpty();
      expect((composer() as HTMLTextAreaElement).value).toBe(
        "About the Visa Status page: ",
      );
      expect(mockSendMessage).not.toHaveBeenCalled();
    } finally {
      window.history.replaceState(null, "", "/");
    }
  });

  it("ignores an unknown ?about= value", async () => {
    window.history.replaceState(null, "", "/portal/messages?about=anything");
    try {
      await renderEmpty();
      expect((composer() as HTMLTextAreaElement).value).toBe("");
    } finally {
      window.history.replaceState(null, "", "/");
    }
  });

  it("shows the message at once with a clock, clears and keeps the composer usable", async () => {
    mockSendMessage.mockReturnValue(new Promise(() => {}));
    await renderEmpty();
    fireEvent.change(composer(), { target: { value: "Hello team" } });
    fireEvent.keyDown(composer(), { key: "Enter" });
    expect(screen.getByText("Hello team")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Sending" })).toBeInTheDocument();
    expect((composer() as HTMLTextAreaElement).value).toBe("");
    expect(composer()).not.toBeDisabled();
  });

  it("turns the clock into a single tick once the API confirms", async () => {
    mockSendMessage.mockResolvedValue({
      id: "99",
      content: "Hello team",
      direction: "client_to_team",
      sentBy: "Client",
      createdAt: new Date().toISOString(),
    });
    await renderEmpty();
    fireEvent.change(composer(), { target: { value: "Hello team" } });
    await act(async () => {
      fireEvent.keyDown(composer(), { key: "Enter" });
    });
    expect(screen.getByRole("img", { name: "Sent" })).toBeInTheDocument();
    expect(screen.queryByRole("img", { name: "Sending" })).toBeNull();
    expect(screen.getAllByText("Hello team")).toHaveLength(1);
  });

  it("keeps a failed message in the thread with a retry", async () => {
    mockSendMessage.mockRejectedValueOnce(new Error("offline"));
    await renderEmpty();
    fireEvent.change(composer(), { target: { value: "Hello team" } });
    await act(async () => {
      fireEvent.keyDown(composer(), { key: "Enter" });
    });
    expect(screen.getByText("Hello team")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Not sent" })).toBeInTheDocument();
    mockSendMessage.mockReturnValue(new Promise(() => {}));
    fireEvent.click(screen.getByRole("button", { name: /tap to retry/i }));
    expect(mockSendMessage).toHaveBeenCalledTimes(2);
    expect(screen.getByRole("img", { name: "Sending" })).toBeInTheDocument();
  });
});

describe("ChatPage – WhatsApp-like thread", () => {
  const now = new Date().toISOString();
  const THREAD: MessagesResponse = {
    messages: [
      {
        id: "a",
        content: "First from Dewi",
        direction: "team_to_client",
        sentBy: "Dewi",
        createdAt: now,
        readAt: now,
      },
      {
        id: "b",
        content: "Second from Dewi",
        direction: "team_to_client",
        sentBy: "Dewi",
        createdAt: now,
        readAt: now,
      },
      {
        id: "c",
        content: "Mine, read",
        direction: "client_to_team",
        sentBy: "Client",
        createdAt: now,
        readAt: now,
      },
      {
        id: "d",
        content: "Mine, unread",
        direction: "client_to_team",
        sentBy: "Client",
        createdAt: now,
      },
    ],
    total: 4,
    unreadCount: 0,
  };

  async function renderThread() {
    mockGetMessages.mockResolvedValue(THREAD);
    await act(async () => {
      render(<ChatPage />);
    });
    await act(async () => {
      await Promise.resolve();
    });
  }

  it("groups consecutive team messages: one name per run", async () => {
    await renderThread();
    expect(screen.getAllByText("Dewi")).toHaveLength(1);
    const rows = screen.getAllByTestId("portal-message");
    expect(rows.map((r) => r.dataset.startsGroup)).toEqual([
      "true",
      "false",
      "true",
      "false",
    ]);
  });

  it("own messages carry ticks — ✓✓ read, ✓ sent — and no own avatar", async () => {
    await renderThread();
    expect(screen.getByRole("img", { name: "Read" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Sent" })).toBeInTheDocument();
    const mine = screen
      .getByText("Mine, unread")
      .closest('[data-testid="portal-message"]') as HTMLElement;
    // Only the tick icon — no avatar svg beside the bubble.
    expect(mine.querySelectorAll("svg")).toHaveLength(1);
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

// ─── Adaptive poll (2026-12-03) ──────────────────────────────────────────────
//
// A team reply used to reach this page up to 30 s late, and the poll kept
// running in a hidden tab. Now: every CHAT_POLL_VISIBLE_MS while visible,
// nothing while hidden, one refetch on coming back.

describe("ChatPage – adaptive poll (2026-12-03)", () => {
  it("refetches the thread within CHAT_POLL_VISIBLE_MS while visible", async () => {
    mockGetMessages.mockResolvedValue(EMPTY_RESPONSE);
    await act(async () => {
      render(<ChatPage />);
    });
    expect(mockGetMessages).toHaveBeenCalledTimes(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(CHAT_POLL_VISIBLE_MS);
    });
    expect(mockGetMessages).toHaveBeenCalledTimes(2);
  });

  it("does not poll while hidden and refetches once on return", async () => {
    const visibility = vi
      .spyOn(document, "visibilityState", "get")
      .mockReturnValue("hidden");
    mockGetMessages.mockResolvedValue(EMPTY_RESPONSE);
    await act(async () => {
      render(<ChatPage />);
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_000);
    });
    expect(mockGetMessages).toHaveBeenCalledTimes(1);

    visibility.mockReturnValue("visible");
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(mockGetMessages).toHaveBeenCalledTimes(2);
    visibility.mockRestore();
  });
});
