import type { ReactNode } from "react";
import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "@/lib/api";
import { useCrmNotifications } from "./useCrmNotifications";

vi.mock("@/lib/api", () => ({
  api: {
    crm: {
      request: vi.fn(),
      getExpiryAlerts: vi.fn(),
    },
  },
}));
vi.mock("@/lib/logger");

const expiry = (
  entityId: number,
  documentType = "passport",
  entityType = "client",
) => ({
  client_id: 900000 + entityId,
  entity_type: entityType,
  entity_id: entityId,
  entity_name: `Person ${entityId}`,
  document_type: documentType,
  expiry_date: "2027-01-01",
  days_until_expiry: 30,
  alert_color: "yellow",
});

const portal = (
  id: number,
  status = "pending",
  createdAt = "2026-06-01T10:00:00.000Z",
  message = "Uploaded",
) => ({
  id,
  client_id: 900100 + id,
  alert_type: "portal_upload",
  status,
  message,
  email_subject: null,
  created_at: createdAt,
  sent_at: null,
});

const mockedExpiry = vi.mocked(api.crm.getExpiryAlerts);
const mockedRequest = vi.mocked(api.crm.request);

const setup = () => {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  const hook = renderHook(() => useCrmNotifications({ autoRefresh: false }), {
    wrapper,
  });
  const poll = async () => {
    await act(async () => {
      vi.advanceTimersByTime(5000);
      await queryClient.refetchQueries({ queryKey: ["crm", "notifications"] });
    });
    await act(async () => {
      await Promise.resolve();
    });
  };
  return { hook, poll };
};

describe("useCrmNotifications read state across polls", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-06-15T12:00:00.000Z"));
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("shows everything unread on the first load", async () => {
    mockedExpiry.mockResolvedValue([expiry(1), expiry(2)] as never);
    mockedRequest.mockResolvedValue([portal(1)] as never);
    const { hook } = setup();
    await waitFor(() => expect(hook.result.current.unreadCount).toBe(3));
  });

  it("keeps mark-all-read across the next poll", async () => {
    mockedExpiry.mockResolvedValue([expiry(1), expiry(2)] as never);
    mockedRequest.mockResolvedValue([portal(1)] as never);
    const { hook, poll } = setup();
    await waitFor(() => expect(hook.result.current.unreadCount).toBe(3));

    act(() => hook.result.current.markAllAsRead());
    expect(hook.result.current.unreadCount).toBe(0);

    await poll();
    expect(hook.result.current.notifications).toHaveLength(3);
    expect(hook.result.current.unreadCount).toBe(0);
    expect(hook.result.current.notifications.every((n) => n.read)).toBe(true);
  });

  it("keeps an expiry alert marked read after a poll", async () => {
    mockedExpiry.mockResolvedValue([expiry(1), expiry(2)] as never);
    mockedRequest.mockResolvedValue([] as never);
    const { hook, poll } = setup();
    await waitFor(() => expect(hook.result.current.unreadCount).toBe(2));

    act(() => hook.result.current.markAsRead("expiry-client-1-passport"));
    expect(hook.result.current.unreadCount).toBe(1);

    await poll();
    expect(hook.result.current.unreadCount).toBe(1);
    const first = hook.result.current.notifications.find(
      (n) => n.id === "expiry-client-1-passport",
    );
    expect(first?.read).toBe(true);
  });

  it("keeps two entity types that share an id and a document apart", async () => {
    mockedExpiry.mockResolvedValue([
      expiry(1, "passport", "client"),
      expiry(1, "passport", "family_member"),
    ] as never);
    mockedRequest.mockResolvedValue([] as never);
    const { hook, poll } = setup();
    await waitFor(() => expect(hook.result.current.unreadCount).toBe(2));
    const ids = hook.result.current.notifications.map((n) => n.id);
    expect(new Set(ids).size).toBe(2);

    act(() => hook.result.current.markAsRead("expiry-client-1-passport"));
    expect(hook.result.current.unreadCount).toBe(1);

    await poll();
    expect(hook.result.current.unreadCount).toBe(1);
    const readById = new Map(
      hook.result.current.notifications.map((n) => [n.id, n.read]),
    );
    expect(readById.get("expiry-client-1-passport")).toBe(true);
    expect(readById.get("expiry-family_member-1-passport")).toBe(false);
  });

  it("shows exactly one unread when a poll brings one new item", async () => {
    mockedExpiry.mockResolvedValue([expiry(1)] as never);
    mockedRequest.mockResolvedValue([portal(1)] as never);
    const { hook, poll } = setup();
    await waitFor(() => expect(hook.result.current.unreadCount).toBe(2));
    act(() => hook.result.current.markAllAsRead());
    expect(hook.result.current.unreadCount).toBe(0);

    mockedExpiry.mockResolvedValue([expiry(1), expiry(3)] as never);
    await poll();
    await waitFor(() =>
      expect(hook.result.current.notifications).toHaveLength(3),
    );
    expect(hook.result.current.unreadCount).toBe(1);
  });

  it("does not count the same item twice when marked read twice", async () => {
    mockedExpiry.mockResolvedValue([expiry(1), expiry(2)] as never);
    mockedRequest.mockResolvedValue([] as never);
    const { hook } = setup();
    await waitFor(() => expect(hook.result.current.unreadCount).toBe(2));
    act(() => {
      hook.result.current.markAsRead("expiry-client-1-passport");
      hook.result.current.markAsRead("expiry-client-1-passport");
    });
    expect(hook.result.current.unreadCount).toBe(1);
  });

  it("keeps a portal item read while its createdAt is the acknowledged one", async () => {
    mockedExpiry.mockResolvedValue([] as never);
    mockedRequest.mockResolvedValue([portal(7)] as never);
    const { hook, poll } = setup();
    await waitFor(() => expect(hook.result.current.unreadCount).toBe(1));
    act(() => hook.result.current.markAsRead("portal-7"));
    expect(hook.result.current.unreadCount).toBe(0);

    await poll();
    expect(hook.result.current.unreadCount).toBe(0);
  });

  it("shows a re-armed portal item (later createdAt, new message) unread again", async () => {
    mockedExpiry.mockResolvedValue([] as never);
    mockedRequest.mockResolvedValue([portal(7)] as never);
    const { hook, poll } = setup();
    await waitFor(() => expect(hook.result.current.unreadCount).toBe(1));
    act(() => hook.result.current.markAsRead("portal-7"));
    expect(hook.result.current.unreadCount).toBe(0);

    mockedRequest.mockResolvedValue([
      portal(
        7,
        "pending",
        "2026-06-02T09:00:00.000Z",
        "Client requested a contact change: phone",
      ),
    ] as never);
    await poll();
    await waitFor(() => expect(hook.result.current.unreadCount).toBe(1));
    expect(hook.result.current.notifications[0].message).toBe(
      "Client requested a contact change: phone",
    );
  });

  it("after markAllAsRead only the re-armed item is unread", async () => {
    mockedExpiry.mockResolvedValue([expiry(1)] as never);
    mockedRequest.mockResolvedValue([portal(7), portal(8)] as never);
    const { hook, poll } = setup();
    await waitFor(() => expect(hook.result.current.unreadCount).toBe(3));
    act(() => hook.result.current.markAllAsRead());
    expect(hook.result.current.unreadCount).toBe(0);

    mockedRequest.mockResolvedValue([
      portal(7, "pending", "2026-06-02T09:00:00.000Z", "Re-armed"),
      portal(8),
    ] as never);
    await poll();
    await waitFor(() => expect(hook.result.current.unreadCount).toBe(1));
    const unread = hook.result.current.notifications.filter((n) => !n.read);
    expect(unread.map((n) => n.id)).toEqual(["portal-7"]);
  });
});

describe("useCrmNotifications fetch limit", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockedExpiry.mockResolvedValue([] as never);
    mockedRequest.mockResolvedValue([] as never);
  });

  it("requests notifications up to the server maximum of 200", async () => {
    const { hook } = setup();
    await waitFor(() => expect(mockedRequest).toHaveBeenCalled());
    expect(mockedRequest).toHaveBeenCalledWith(
      "/api/crm/notifications?limit=200",
    );
    expect(hook.result.current.notifications).toEqual([]);
  });
});

describe("useCrmNotifications bell row titles", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockedExpiry.mockResolvedValue([] as never);
  });

  it.each([
    ["portal_document_upload", "Zz Client uploaded a document"],
    ["wa_human_handoff", "Zz Client asked for a human on WhatsApp"],
    ["portal_profile_update", "Zz Client: profile change"],
  ])("titles %s truthfully", async (alertType, title) => {
    mockedRequest.mockResolvedValue([
      { ...portal(1), alert_type: alertType, client_name: "Zz Client" },
    ] as never);
    const { hook } = setup();
    await waitFor(() =>
      expect(hook.result.current.notifications[0]?.title).toBe(title),
    );
  });

  it("claims no upload for a nameless handoff without a message", async () => {
    mockedRequest.mockResolvedValue([
      { ...portal(1), alert_type: "wa_human_handoff", message: null },
    ] as never);
    const { hook } = setup();
    await waitFor(() =>
      expect(hook.result.current.notifications[0]?.title).toBe(
        "A client asked for a human on WhatsApp",
      ),
    );
    expect(hook.result.current.notifications[0].message).toBe("");
  });
});

describe("useCrmNotifications expiry order", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockedRequest.mockResolvedValue([] as never);
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("keeps the server's order when the clock ticks between rows", async () => {
    let tick = 0;
    vi.spyOn(Date.prototype, "toISOString").mockImplementation(
      () => `2026-06-15T12:00:00.${String(tick++).padStart(3, "0")}Z`,
    );
    mockedExpiry.mockResolvedValue([expiry(1), expiry(2), expiry(3)] as never);
    const { hook } = setup();
    await waitFor(() =>
      expect(hook.result.current.notifications.map((n) => n.id)).toEqual([
        "expiry-client-1-passport",
        "expiry-client-2-passport",
        "expiry-client-3-passport",
      ]),
    );
  });
});

describe("useCrmNotifications on a paper's last day", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockedRequest.mockResolvedValue([] as never);
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  // The last day is 1 Jan 2027 in Bali: from 31 Dec 16:00Z to 1 Jan 16:00Z. The
  // server counts in UTC, so its days and colour change eight hours later.
  it.each([
    [
      "passport",
      "client",
      "2026-12-31T15:59:00Z",
      1,
      "red",
      "Expires in 1 days",
      "high",
    ],
    [
      "passport",
      "client",
      "2026-12-31T16:00:00Z",
      1,
      "red",
      "Expires today",
      "high",
    ],
    [
      "passport",
      "client",
      "2027-01-01T09:00:00Z",
      0,
      "expired",
      "Expires today",
      "high",
    ],
    [
      "passport",
      "family_member",
      "2027-01-01T09:00:00Z",
      0,
      "expired",
      "Expires today",
      "high",
    ],
    [
      "passport",
      "document",
      "2027-01-01T15:59:00Z",
      0,
      "expired",
      "Expires today",
      "high",
    ],
    [
      "passport",
      "client",
      "2027-01-01T16:00:00Z",
      0,
      "expired",
      "Expired on 2027-01-01",
      "critical",
    ],
    [
      "passport",
      "client",
      "2027-01-02T09:00:00Z",
      -1,
      "expired",
      "Expired on 2027-01-01",
      "critical",
    ],
    [
      "kitas",
      "document",
      "2027-01-01T09:00:00Z",
      0,
      "expired",
      "Expired on 2027-01-01",
      "critical",
    ],
    [
      "visa",
      "family_member",
      "2027-01-01T09:00:00Z",
      0,
      "expired",
      "Expired on 2027-01-01",
      "critical",
    ],
    [
      "visa",
      "family_member",
      "2026-12-31T16:00:00Z",
      1,
      "red",
      "Expires in 1 days",
      "high",
    ],
  ])(
    "a %s (%s) at %s, server %i/%s: %s, %s",
    async (type, entity, now, days, color, message, severity) => {
      vi.useFakeTimers({ toFake: ["Date"], now: new Date(now) });
      mockedExpiry.mockResolvedValue([
        {
          ...expiry(1, type, entity),
          days_until_expiry: days,
          alert_color: color,
        },
      ] as never);
      const { hook } = setup();
      await waitFor(() =>
        expect(hook.result.current.notifications).toHaveLength(1),
      );
      expect(hook.result.current.notifications[0]).toMatchObject({
        message,
        severity,
      });
    },
  );
});

describe("WhatsApp follow-up desk", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers({ toFake: ["Date"] });
    mockedExpiry.mockResolvedValue([] as never);
  });
  afterEach(() => vi.useRealTimers());

  it("links one staff summary to the desk and rearms on a new question", async () => {
    let latest_at = "2026-12-15T02:00:00Z";
    mockedRequest.mockImplementation(async (path) =>
      path.endsWith("whatsapp?summary=true") ? { pending: 2, latest_at } : [],
    );
    const { hook, poll } = setup();
    await waitFor(() => expect(hook.result.current.unreadCount).toBe(1));
    const [item] = hook.result.current.notifications;
    expect(item.actionUrl).toBe("/bot");
    expect(item.title).toContain("2 conversations");
    act(() => hook.result.current.markAsRead(item.id));
    await poll();
    expect(hook.result.current.unreadCount).toBe(0);
    latest_at = "2026-12-15T02:04:00Z";
    await poll();
    await waitFor(() => expect(hook.result.current.unreadCount).toBe(1));
    expect(hook.result.current.notifications).toHaveLength(1);
  });

  it("keeps existing alerts if the WhatsApp summary is unavailable", async () => {
    mockedRequest.mockImplementation(async (path) => {
      if (path.endsWith("whatsapp?summary=true")) throw new Error("Offline");
      return [portal(12)];
    });
    const { hook } = setup();
    await waitFor(() =>
      expect(hook.result.current.notifications).toHaveLength(1),
    );
    expect(hook.result.current.notifications[0].actionUrl).toBe(
      "/clients/900112",
    );
    expect(hook.result.current.clientAlertsFailed).toBe(true);
  });
});
