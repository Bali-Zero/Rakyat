import type React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
/**
 * PortalMessages — scroll-guard coverage.
 *
 * PR #4152 (commit ac1a3b21a, "stop client page auto-scrolling on initial
 * message load") added two guards to the scroll effect at
 * apps/mouth/src/app/(workspace)/clients/[id]/components/PortalMessages.tsx:55-68
 * and shipped with zero test files — before or after. The guards are:
 *
 *   GUARD-A  line 58  `!hasSeenData.current`          -> first data arrival never scrolls
 *   GUARD-B  line 64  `length > prevMessageCountRef`  -> only a GROWN count scrolls
 *
 * Two guards, two different bugs. Deleting either one leaves the other bug
 * open, so each guard gets a guilt test, and the feature itself gets two
 * innocence tests:
 *
 *   (a) guilt      first load must NOT scroll        -> dies if GUARD-A is removed
 *   (b) guilt      same-count poll must NOT scroll   -> dies if GUARD-B is removed
 *   (c) innocence  a new incoming message MUST scroll
 *   (d) innocence  sending your own message MUST scroll
 *
 * (c) and (d) are what stop the next reader from "simplifying" one guard
 * away because it looks redundant: with both guards gone the component still
 * scrolls on new messages, so guilt tests alone would let a change that
 * breaks the actual feature look green.
 *
 * (a) deliberately loads >= 1 message. GUARD-0 (line 56, `length === 0`)
 * returns before GUARD-A ever runs, so an empty first load would make (a)
 * pass without exercising GUARD-A at all — green while testing nothing.
 *
 * (a) turns out to cover GUARD-0 as well: deleting line 56 also kills it.
 * The initial render carries an empty `messages`, so without GUARD-0 that
 * render spends the `hasSeenData` flag, and the first real batch then falls
 * straight through to GUARD-B (2 > 0) and scrolls. GUARD-0 is what makes
 * GUARD-A land on the first DATA rather than the first RENDER — it is not
 * a decorative early-out.
 *
 * Timer pattern (fake timers + advanceTimersByTimeAsync inside act) is taken
 * from src/components/portal/PortalBottomNav.test.tsx:177-202, which polls the
 * same 30s interval. Neither test file in this directory uses timers at all,
 * so the prior art comes from a file that is already green elsewhere in the
 * repo rather than from a new style introduced by this PR.
 *
 * scrollIntoView is already stubbed globally at src/test/setup.tsx:133
 * (`Element.prototype.scrollIntoView = vi.fn()`). That stub is one vi.fn()
 * shared across files, so the handle is re-read and cleared explicitly in
 * beforeEach rather than trusting vi.clearAllMocks() alone.
 */
import {
  act,
  fireEvent,
  render as rtlRender,
  screen,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Mock } from "vitest";
import { PortalMessages } from "./PortalMessages";
import { api } from "@/lib/api";
import type { PortalMessageThread } from "@/lib/api/crm/crm.types";
import { CHAT_POLL_VISIBLE_MS } from "@/lib/chatPolling";

vi.mock("@/lib/api", () => ({
  api: {
    crm: {
      getPortalMessages: vi.fn(),
      sendPortalMessage: vi.fn(),
      markPortalMessageRead: vi.fn(),
    },
  },
}));

vi.mock("sonner", () => ({
  toast: {
    success: vi.fn(),
    error: vi.fn(),
    warning: vi.fn(),
    dismiss: vi.fn(),
  },
}));

const CLIENT_ID = 42;
const CLIENT_NAME = "Test Client";
const POLL_INTERVAL_MS = CHAT_POLL_VISIBLE_MS; // PortalMessages.tsx useVisiblePolling

// direction "team_to_client" keeps the mark-as-read branch (PortalMessages.tsx:38)
// out of the picture entirely — it only fires for unread client_to_team rows.
const makeMessage = (id: number): PortalMessageThread => ({
  id,
  content: `Portal message ${id}`,
  direction: "team_to_client",
  sent_by: "agent@balizero.com",
  read_at: "2026-08-14T02:00:00Z",
  is_read: true,
  created_at: "2026-08-14T01:00:00Z",
});

const TWO_MESSAGES = [makeMessage(1), makeMessage(2)];
const THREE_MESSAGES = [makeMessage(1), makeMessage(2), makeMessage(3)];

/**
 * Queue one response batch per call, last batch repeating.
 *
 * Each call returns a FRESH array. This is not cosmetic: the real
 * getPortalMessages parses a new JSON payload every poll, so `setMessages`
 * always receives a new object identity and the `[messages]` effect always
 * re-runs. Handing back one shared array object instead makes setMessages an
 * Object.is no-op — React skips the re-render, the effect never fires, and a
 * test for GUARD-B would pass without ever reaching GUARD-B. Measured: with a
 * shared array, deleting GUARD-B killed 0 tests; with a fresh array it kills
 * exactly the poll test.
 */
const respondWith = (...batches: PortalMessageThread[][]) => {
  let call = 0;
  vi.mocked(api.crm.getPortalMessages).mockImplementation(async () => {
    const batch = batches[Math.min(call, batches.length - 1)];
    call += 1;
    return { messages: [...batch], total: batch.length };
  });
};

/** Rendered message bodies — PortalMessages.tsx:163 renders one <p> per message. */
const renderedMessageCount = () =>
  screen.queryAllByText(/^Portal message \d+$/).length;

const advance = async (ms: number) => {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
};

const renderComponent = () =>
  render(<PortalMessages clientId={CLIENT_ID} clientName={CLIENT_NAME} />);

describe("PortalMessages scroll guards", () => {
  let scrollSpy: Mock;

  beforeEach(() => {
    // Premise check: every assertion below is meaningless if the global stub
    // is not a mock. Fail loudly here instead of silently asserting nothing.
    if (!vi.isMockFunction(Element.prototype.scrollIntoView)) {
      throw new Error(
        "premise broken: Element.prototype.scrollIntoView is not a vi.fn(). " +
          "Expected the global stub at apps/mouth/src/test/setup.tsx:133.",
      );
    }
    scrollSpy = Element.prototype.scrollIntoView as unknown as Mock;

    vi.clearAllMocks();
    scrollSpy.mockClear(); // explicit: the stub is shared across test files

    vi.mocked(api.crm.getPortalMessages).mockReset();
    vi.mocked(api.crm.sendPortalMessage).mockReset();
    vi.mocked(api.crm.markPortalMessageRead).mockReset();
    vi.mocked(api.crm.markPortalMessageRead).mockResolvedValue(undefined);

    vi.useFakeTimers({ shouldAdvanceTime: true });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("first load does not scroll", async () => {
    respondWith(TWO_MESSAGES);

    renderComponent();
    await advance(100);

    // Premise: messages actually arrived and rendered. Without this the test
    // would also pass on an empty load, where GUARD-0 short-circuits and
    // GUARD-A is never reached.
    expect(renderedMessageCount()).toBe(2);
    expect(api.crm.getPortalMessages).toHaveBeenCalledWith(CLIENT_ID);

    expect(scrollSpy).not.toHaveBeenCalled();
  });

  it("a poll returning the same count does not scroll", async () => {
    respondWith(TWO_MESSAGES);

    renderComponent();
    await advance(100);

    expect(renderedMessageCount()).toBe(2);
    const callsAfterFirstLoad = vi.mocked(api.crm.getPortalMessages).mock.calls
      .length;
    expect(callsAfterFirstLoad).toBeGreaterThanOrEqual(1);

    // The first load owns its own claim in test (a); this test owns the poll.
    scrollSpy.mockClear();

    await advance(POLL_INTERVAL_MS);

    // Premise: the poll really fired and the count really stayed the same.
    // "Did not scroll" proves nothing if nothing happened.
    expect(
      vi.mocked(api.crm.getPortalMessages).mock.calls.length,
    ).toBeGreaterThan(callsAfterFirstLoad);
    expect(renderedMessageCount()).toBe(2);

    expect(scrollSpy).not.toHaveBeenCalled();
  });

  it("a new incoming message scrolls", async () => {
    respondWith(TWO_MESSAGES, THREE_MESSAGES);

    renderComponent();
    await advance(100);

    expect(renderedMessageCount()).toBe(2);
    scrollSpy.mockClear();

    await advance(POLL_INTERVAL_MS);

    expect(renderedMessageCount()).toBe(3);
    expect(scrollSpy).toHaveBeenCalled();
  });

  it("sending your own message scrolls", async () => {
    respondWith(TWO_MESSAGES, THREE_MESSAGES);
    vi.mocked(api.crm.sendPortalMessage).mockResolvedValue(makeMessage(3));

    renderComponent();
    await advance(100);

    expect(renderedMessageCount()).toBe(2);
    scrollSpy.mockClear();

    // The Send button is disabled while newMessage is empty
    // (PortalMessages.tsx:206), and handleSend returns early on a blank input
    // (PortalMessages.tsx:71) — so the input has to be filled first. The real
    // chain runs from here: handleSend -> sendPortalMessage -> loadMessages.
    fireEvent.change(screen.getByPlaceholderText(`Message ${CLIENT_NAME}...`), {
      target: { value: "Reply from team" },
    });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await advance(100);

    expect(api.crm.sendPortalMessage).toHaveBeenCalledWith(
      CLIENT_ID,
      "Reply from team",
    );
    expect(renderedMessageCount()).toBe(3);
    expect(scrollSpy).toHaveBeenCalled();
  });
});

/**
 * PortalMessages — load-error state.
 *
 * loadMessages() used to swallow every fetch failure silently (`catch {}`),
 * so a network error, an expired session or a 500 rendered the exact same
 * "No portal messages yet" empty state a client with zero real messages
 * would produce. An operator reading that copy has no way to tell "this
 * client never wrote" from "the fetch just failed" — the fix (PortalMessages.tsx
 * loadError state) must make the two visually distinct, and a poll failure
 * after a successful load must never wipe messages already on screen.
 *
 *   (a) guilt      first-load rejection -> error state + Retry, NOT the empty state
 *   (b) innocence  first-load resolves with [] -> the empty state, NOT the error state
 *   (c)            clicking Retry after a rejection, once the mock recovers -> message
 *                  renders and the error clears
 *   (d)            a poll rejection AFTER a successful load keeps the prior message on
 *                  screen and surfaces only the small "may be out of date" notice
 */
describe("PortalMessages load error state", () => {
  let scrollSpy: Mock;

  beforeEach(() => {
    if (!vi.isMockFunction(Element.prototype.scrollIntoView)) {
      throw new Error(
        "premise broken: Element.prototype.scrollIntoView is not a vi.fn(). " +
          "Expected the global stub at apps/mouth/src/test/setup.tsx:133.",
      );
    }
    scrollSpy = Element.prototype.scrollIntoView as unknown as Mock;

    vi.clearAllMocks();
    scrollSpy.mockClear();

    vi.mocked(api.crm.getPortalMessages).mockReset();
    vi.mocked(api.crm.sendPortalMessage).mockReset();
    vi.mocked(api.crm.markPortalMessageRead).mockReset();
    vi.mocked(api.crm.markPortalMessageRead).mockResolvedValue(undefined);

    vi.useFakeTimers({ shouldAdvanceTime: true });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("a failed first load shows the error state, not the empty state", async () => {
    vi.mocked(api.crm.getPortalMessages).mockRejectedValue(
      new Error("network down"),
    );

    renderComponent();
    await advance(100);

    expect(screen.getByRole("alert")).toHaveTextContent(/could not be loaded/i);
    expect(screen.getByRole("button", { name: /retry/i })).toBeInTheDocument();
    expect(
      screen.queryByText(/no portal messages yet/i),
    ).not.toBeInTheDocument();
  });

  it("a successful load with zero messages shows the empty state, not the error state", async () => {
    respondWith([]);

    renderComponent();
    await advance(100);

    expect(screen.getByText(/no portal messages yet/i)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("retry after a failed load recovers once the next call succeeds", async () => {
    let call = 0;
    vi.mocked(api.crm.getPortalMessages).mockImplementation(async () => {
      call += 1;
      if (call === 1) throw new Error("network down");
      return { messages: [makeMessage(1)], total: 1 };
    });

    renderComponent();
    await advance(100);

    expect(screen.getByRole("alert")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /retry/i }));
    await advance(100);

    expect(renderedMessageCount()).toBe(1);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("a poll failure after a successful load keeps the prior message and does not wipe it", async () => {
    let call = 0;
    vi.mocked(api.crm.getPortalMessages).mockImplementation(async () => {
      call += 1;
      if (call === 1) return { messages: [makeMessage(1)], total: 1 };
      throw new Error("network down");
    });

    renderComponent();
    await advance(100);

    expect(renderedMessageCount()).toBe(1);

    await advance(POLL_INTERVAL_MS);

    expect(renderedMessageCount()).toBe(1);
    expect(screen.getByText(/out of date/i)).toBeInTheDocument();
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

/**
 * PortalMessages — one send per message.
 *
 * Client 10247, 6 Oct 2026: 21 identical team messages were stored within
 * 3.6 seconds (about 6 per second) — not manual typing. The Enter handler
 * called handleSend() on every keydown, and handleSend() only checked for an
 * empty input: nothing stopped a second call while the first request was in
 * flight, and the input is cleared only after the request resolves. Holding
 * Enter (key auto-repeat) or pressing it several times therefore stored one
 * copy per keydown, all visible to the client.
 *
 *   (a) guilt      repeated Enter while the first send is pending -> 1 request
 *   (b) guilt      Enter auto-repeat events never send
 *   (c) guilt      Send click while an Enter send is pending -> still 1 request
 *   (d) innocence  after the first send resolves, the next message sends
 */
describe("PortalMessages single send", () => {
  let resolveSend: (() => void) | undefined;

  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.crm.getPortalMessages).mockReset();
    vi.mocked(api.crm.sendPortalMessage).mockReset();
    vi.mocked(api.crm.markPortalMessageRead).mockResolvedValue(undefined);
    respondWith(TWO_MESSAGES);
    vi.mocked(api.crm.sendPortalMessage).mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveSend = () => resolve(makeMessage(3));
        }),
    );
    vi.useFakeTimers({ shouldAdvanceTime: true });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  const input = () => screen.getByPlaceholderText(`Message ${CLIENT_NAME}...`);
  const type = (value: string) =>
    fireEvent.change(input(), { target: { value } });

  it("repeated Enter while a send is pending sends once", async () => {
    renderComponent();
    await advance(100);
    type("Reply from team");

    for (let i = 0; i < 5; i += 1) {
      fireEvent.keyDown(input(), { key: "Enter" });
    }
    await advance(10);

    expect(api.crm.sendPortalMessage).toHaveBeenCalledTimes(1);
  });

  it("Enter auto-repeat events never send", async () => {
    renderComponent();
    await advance(100);
    type("Reply from team");

    fireEvent.keyDown(input(), { key: "Enter", repeat: true });
    fireEvent.keyDown(input(), { key: "Enter", repeat: true });
    await advance(10);

    expect(api.crm.sendPortalMessage).not.toHaveBeenCalled();
  });

  it("clicking Send while an Enter send is pending does not send again", async () => {
    renderComponent();
    await advance(100);
    type("Reply from team");

    fireEvent.keyDown(input(), { key: "Enter" });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));
    await advance(10);

    expect(api.crm.sendPortalMessage).toHaveBeenCalledTimes(1);
  });

  it("the next message sends once the first one has resolved", async () => {
    renderComponent();
    await advance(100);
    type("First reply");
    fireEvent.keyDown(input(), { key: "Enter" });
    await advance(10);

    await act(async () => {
      resolveSend?.();
    });
    await advance(100);

    type("Second reply");
    fireEvent.keyDown(input(), { key: "Enter" });
    await advance(10);

    expect(api.crm.sendPortalMessage).toHaveBeenCalledTimes(2);
    expect(api.crm.sendPortalMessage).toHaveBeenLastCalledWith(
      CLIENT_ID,
      "Second reply",
    );
  });
});

describe("PortalMessages empty state helper text", () => {
  it("uses the secondary text token, not opacity, so contrast does not drop", async () => {
    vi.mocked(api.crm.getPortalMessages).mockResolvedValue({
      messages: [],
      total: 0,
    });
    render(<PortalMessages clientId={CLIENT_ID} clientName={CLIENT_NAME} />);
    const helper = await screen.findByText(/Send a message visible on/);
    expect(helper.className).toContain("text-[var(--bz-text-2)]");
    expect(helper.className).not.toContain("opacity-60");
  });
});

describe("PortalMessages absolute time", () => {
  // 2026-08-14 13:00 WITA (UTC+8). The browser zone of the test runner is
  // irrelevant: every time and day below is read in Asia/Makassar.
  const NOW = new Date("2026-08-14T05:00:00Z");

  const at = (id: number, created_at: string): PortalMessageThread => ({
    ...makeMessage(id),
    created_at,
  });

  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.crm.getPortalMessages).mockReset();
    vi.mocked(api.crm.markPortalMessageRead).mockResolvedValue(undefined);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.setSystemTime(NOW);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("shows the WITA clock time, never a relative age", async () => {
    respondWith([
      at(1, "2026-08-13T02:00:00Z"), // yesterday 10:00 WITA
      at(2, "2026-08-14T04:58:00Z"), // 2 min ago -> was "2m ago"
      at(3, "2026-08-14T04:59:40Z"), // 20 s ago -> was "just now"
    ]);

    renderComponent();
    await advance(100);

    expect(renderedMessageCount()).toBe(3);
    expect(screen.queryByText(/\bago\b|just now/i)).not.toBeInTheDocument();
    expect(screen.getByText("10:00")).toBeInTheDocument();
    expect(screen.getByText("12:58")).toBeInTheDocument();
    expect(screen.getByText("12:59")).toBeInTheDocument();
  });

  it("separates days on the WITA calendar and names the zone", async () => {
    respondWith([
      at(1, "2026-08-10T03:00:00Z"), // Mon 10 Aug 11:00 WITA
      at(2, "2026-08-13T02:00:00Z"), // yesterday
      // 17:00Z on the 13th is already 01:00 on the 14th in Bali: today.
      at(3, "2026-08-13T17:00:00Z"),
      at(4, "2026-08-14T04:58:00Z"),
    ]);

    renderComponent();
    await advance(100);

    const separators = screen.getAllByTestId("portal-day-separator");
    expect(separators.map((s) => s.textContent)).toEqual([
      "Mon, Aug 10 · WITA",
      "Yesterday · WITA",
      "Today · WITA",
    ]);
    expect(screen.getByText("01:00")).toBeInTheDocument();
  });
});

describe("PortalMessages WhatsApp-like thread (2026-12-03)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.crm.getPortalMessages).mockReset();
    vi.mocked(api.crm.sendPortalMessage).mockReset();
    vi.mocked(api.crm.markPortalMessageRead).mockResolvedValue(undefined);
    vi.useFakeTimers({ shouldAdvanceTime: true });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("puts the newest message at the bottom even though the API answers newest-first", async () => {
    respondWith([
      { ...makeMessage(3), created_at: "2026-08-14T03:00:00Z" },
      { ...makeMessage(2), created_at: "2026-08-14T02:00:00Z" },
      { ...makeMessage(1), created_at: "2026-08-14T01:00:00Z" },
    ]);
    renderComponent();
    await advance(100);
    expect(
      screen.queryAllByText(/^Portal message \d+$/).map((p) => p.textContent),
    ).toEqual(["Portal message 1", "Portal message 2", "Portal message 3"]);
  });

  it("shows ✓ for sent and ✓✓ for read team messages", async () => {
    respondWith([
      makeMessage(1),
      { ...makeMessage(2), is_read: false, read_at: undefined },
    ]);
    renderComponent();
    await advance(100);
    expect(screen.getByRole("img", { name: "Read" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Sent" })).toBeInTheDocument();
  });

  it("renders an automatic notification as a centred event, not a bubble", async () => {
    respondWith([{ ...makeMessage(1), is_system: true }]);
    renderComponent();
    await advance(100);
    const event = screen.getByTestId("portal-system-event");
    expect(event.textContent).toContain("Portal message 1");
    expect(event.textContent).not.toContain("agent");
  });

  it("shows the reply at once with a clock, clears the box, no success toast", async () => {
    respondWith(TWO_MESSAGES);
    vi.mocked(api.crm.sendPortalMessage).mockReturnValue(new Promise(() => {}));
    renderComponent();
    await advance(100);
    const box = screen.getByPlaceholderText(`Message ${CLIENT_NAME}...`);
    expect(box.tagName).toBe("TEXTAREA");
    fireEvent.change(box, { target: { value: "Reply from team" } });
    fireEvent.keyDown(box, { key: "Enter", shiftKey: true });
    expect(api.crm.sendPortalMessage).not.toHaveBeenCalled();
    fireEvent.keyDown(box, { key: "Enter" });
    await advance(10);
    expect(screen.getByText("Reply from team")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Sending" })).toBeInTheDocument();
    expect((box as HTMLTextAreaElement).value).toBe("");
    const { toast } = await import("sonner");
    expect(toast.success).not.toHaveBeenCalled();
  });

  it("keeps a failed reply in the thread with Retry", async () => {
    respondWith(TWO_MESSAGES);
    vi.mocked(api.crm.sendPortalMessage).mockRejectedValueOnce(
      new Error("offline"),
    );
    renderComponent();
    await advance(100);
    const box = screen.getByPlaceholderText(`Message ${CLIENT_NAME}...`);
    fireEvent.change(box, { target: { value: "Reply from team" } });
    fireEvent.keyDown(box, { key: "Enter" });
    await advance(100);
    expect(screen.getByText("Reply from team")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Not sent" })).toBeInTheDocument();
    vi.mocked(api.crm.sendPortalMessage).mockReturnValue(new Promise(() => {}));
    fireEvent.click(screen.getByRole("button", { name: /retry/i }));
    expect(api.crm.sendPortalMessage).toHaveBeenCalledTimes(2);
  });
});

describe("PortalMessages adaptive poll (2026-12-03)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.crm.getPortalMessages).mockReset();
    vi.mocked(api.crm.markPortalMessageRead).mockResolvedValue(undefined);
    vi.useFakeTimers({ shouldAdvanceTime: true });
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("a client message reaches the open thread within CHAT_POLL_VISIBLE_MS", async () => {
    respondWith(TWO_MESSAGES, THREE_MESSAGES);
    renderComponent();
    await advance(100);
    expect(renderedMessageCount()).toBe(2);

    await advance(CHAT_POLL_VISIBLE_MS);
    expect(renderedMessageCount()).toBe(3);
  });

  it("does not poll while hidden and refetches once on return", async () => {
    const visibility = vi
      .spyOn(document, "visibilityState", "get")
      .mockReturnValue("hidden");
    respondWith(TWO_MESSAGES);
    renderComponent();
    await advance(30_000);
    expect(api.crm.getPortalMessages).toHaveBeenCalledTimes(1);

    visibility.mockReturnValue("visible");
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(api.crm.getPortalMessages).toHaveBeenCalledTimes(2);
  });
});
