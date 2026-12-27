import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import NotificationsDashboardPage from "./page";
import { logger } from "@/lib/logger";

const requestMock = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({
  api: { crm: { request: requestMock } },
}));

vi.mock("@/lib/logger", () => ({
  logger: {
    error: vi.fn(),
    warn: vi.fn(),
    info: vi.fn(),
    debug: vi.fn(),
  },
}));

const successMock = vi.hoisted(() => vi.fn());
const errorMock = vi.hoisted(() => vi.fn());
vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({
    success: successMock,
    error: errorMock,
  }),
}));

const toastMock = vi.hoisted(() =>
  Object.assign(vi.fn(), { dismiss: vi.fn() }),
);
vi.mock("sonner", () => ({
  toast: toastMock,
}));

const ALERT = {
  id: 501,
  client_id: 42,
  client_name: "Fixture Client Alpha",
  client_email: "alpha@example.test",
  alert_type: "passport_warning",
  status: "pending",
  email_subject: "Passport expiring soon",
  created_at: "2026-09-01T00:00:00Z",
  sent_at: null,
  error_message: null,
};

const DASHBOARD_RESPONSE = {
  stats: {
    total_alerts_24h: 1,
    total_alerts_7d: 1,
    total_alerts_30d: 1,
    pending_count: 1,
    sent_count_24h: 0,
    failed_count_24h: 0,
    alerts_by_type: {},
    alerts_by_status: {},
    top_clients: [],
  },
  system_status: "healthy",
};

const DASHBOARD_URL = "/api/admin/notifications/dashboard";
const ALERTS_URL = "/api/admin/notifications/alerts";

type Row = Omit<
  typeof ALERT,
  "error_message" | "sent_at" | "client_email" | "email_subject"
> & {
  error_message: string | null;
  sent_at: string | null;
  client_email: string | null;
  email_subject: string | null;
};

/**
 * The two routes the page reads. The alerts route honours the filters the page
 * sends, as the server does, so a test sees what a reader would.
 */
function serve(rows: Row[] = [ALERT], extra?: (url: string) => unknown) {
  requestMock.mockImplementation((url: string) => {
    const hit = extra?.(url);
    if (hit !== undefined) return hit;
    if (url === DASHBOARD_URL) return Promise.resolve(DASHBOARD_RESPONSE);
    if (url.startsWith(`${ALERTS_URL}?`)) {
      const q = new URL(url, "http://x").searchParams;
      const needle = (q.get("search") ?? "").toLowerCase();
      const out = rows.filter(
        (r) =>
          (!q.get("status") || r.status === q.get("status")) &&
          (!q.get("alert_type") || r.alert_type === q.get("alert_type")) &&
          (!needle ||
            r.client_name.toLowerCase().includes(needle) ||
            (r.client_email ?? "").toLowerCase().includes(needle) ||
            (r.email_subject ?? "").toLowerCase().includes(needle)),
      );
      return Promise.resolve({
        alerts: out,
        total: out.length,
        has_more: false,
      });
    }
    return Promise.resolve({});
  });
}

function callsTo(prefix: string) {
  return requestMock.mock.calls.filter(([url]) =>
    String(url).startsWith(prefix),
  );
}

describe("NotificationsDashboardPage — dashboard request ordering", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  function pendingDashboard() {
    const reads: Array<{
      resolve: (value: typeof DASHBOARD_RESPONSE) => void;
      reject: (error: Error) => void;
    }> = [];
    serve([ALERT], (url) => {
      if (url === DASHBOARD_URL) {
        return new Promise<typeof DASHBOARD_RESPONSE>((resolve, reject) =>
          reads.push({ resolve, reject }),
        );
      }
    });
    return reads;
  }

  it.each(["Refresh", "Retry", "Pause"])(
    "keeps the newer stats and status when a poll arrives after %s",
    async (action) => {
      const reads = pendingDashboard();
      const old = {
        stats: { ...DASHBOARD_RESPONSE.stats, failed_count_24h: 3 },
        system_status: "degraded",
      };
      render(<NotificationsDashboardPage />);
      await act(async () => reads[0].resolve(old));
      await act(async () => vi.advanceTimersByTimeAsync(30_000));
      expect(reads).toHaveLength(2);
      expect(callsTo(`${ALERTS_URL}?`)).toHaveLength(1);

      await act(async () => {
        if (action === "Pause") {
          screen.getAllByRole("button", { name: /Cancel waiting/ })[0].click();
          await toastMock.mock.calls[0][1].action.onClick();
        } else {
          const name = action === "Retry" ? /Retry failed/ : "Refresh";
          screen.getByRole("button", { name }).click();
        }
      });
      expect(reads).toHaveLength(3);
      expect(callsTo(`${ALERTS_URL}?`)).toHaveLength(2);
      await act(async () => reads[2].resolve(DASHBOARD_RESPONSE));
      await act(async () => reads[1].resolve(old));

      expect(screen.getByText("All systems operational.")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /Retry failed/ })).toBeNull();
    },
  );

  it("ignores a stale failure and keeps loading until the latest dashboard settles", async () => {
    const reads = pendingDashboard();
    const { container } = render(<NotificationsDashboardPage />);
    await act(async () => vi.advanceTimersByTimeAsync(30_000));
    await act(async () => reads[0].reject(new Error("late failure")));

    expect(container.querySelector("svg.animate-spin")).toBeInTheDocument();
    expect(errorMock).not.toHaveBeenCalled();
    expect(logger.error).not.toHaveBeenCalled();
    await act(async () => reads[1].resolve(DASHBOARD_RESPONSE));
    expect(screen.getByText("All systems operational.")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Notification for Fixture/ }),
    ).toBeInTheDocument();
  });

  it("does not report a dashboard failure after leaving the page", async () => {
    const reads = pendingDashboard();
    const { unmount } = render(<NotificationsDashboardPage />);
    unmount();
    await act(async () => reads[0].reject(new Error("late failure")));
    expect(errorMock).not.toHaveBeenCalled();
    expect(logger.error).not.toHaveBeenCalled();
  });
});

describe("NotificationsDashboardPage — keyboard activation (K2c CONFIRM 4)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    serve();
  });

  it("Enter on the Pause control runs the pause path and does not toggle the row", async () => {
    const user = userEvent.setup();
    render(<NotificationsDashboardPage />);

    const row = await screen.findByRole("button", {
      name: "Notification for Fixture Client Alpha",
    });
    expect(row).toHaveAttribute("aria-expanded", "false");

    // Two Pause buttons render for the same row (a `touchAction` 44px
    // fallback and a hover/focus `actions` control, per HairlineRow) — both
    // must stop propagation identically, so either one proves the cure.
    const [pauseButton] = screen.getAllByRole("button", {
      name: "Cancel waiting e-mail reminders for Fixture Client Alpha",
    });

    pauseButton.focus();
    await user.keyboard("{Enter}");

    // The pause path ran (the confirm toast fired)...
    expect(toastMock).toHaveBeenCalledWith(
      expect.stringContaining("New alerts are not paused"),
      expect.objectContaining({
        action: expect.objectContaining({ label: "Cancel reminders" }),
      }),
    );

    // ...and the row itself did NOT toggle open, which is what would happen
    // if the keydown had bubbled to the row's own onKeyDown.
    expect(row).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("Email subject")).not.toBeInTheDocument();
  });

  it("says the button cancels only waiting e-mail reminders, in the confirmation and in the done message", async () => {
    const user = userEvent.setup();
    render(<NotificationsDashboardPage />);

    const [pauseButton] = await screen.findAllByRole("button", {
      name: "Cancel waiting e-mail reminders for Fixture Client Alpha",
    });
    await user.click(pauseButton);

    const [message, options] = toastMock.mock.calls[0];
    expect(message).toBe(
      "Cancel this client's e-mail reminders still waiting from the last 24 hours? Older reminders, bell alerts and new alerts are not affected. New alerts are not paused.",
    );
    expect(options.action.label).toBe("Cancel reminders");

    await act(async () => {
      await options.action.onClick();
    });
    expect(requestMock).toHaveBeenCalledWith(
      "/api/admin/notifications/pause-client?client_id=42",
      { method: "POST" },
    );
    expect(callsTo(DASHBOARD_URL)).toHaveLength(2);
    expect(callsTo(`${ALERTS_URL}?`)).toHaveLength(2);
    expect(successMock).toHaveBeenCalledWith(
      "Cancel request done",
      "Waiting e-mail reminders from the last 24 hours were cancelled, if there were any. New alerts are not paused.",
    );
    const shown = JSON.stringify(successMock.mock.calls);
    expect(shown).not.toContain("paused for 24 hours");
  });

  it("labels the dismiss 'Keep them' and dismissing does not call the endpoint", async () => {
    const user = userEvent.setup();
    render(<NotificationsDashboardPage />);

    const [pauseButton] = await screen.findAllByRole("button", {
      name: "Cancel waiting e-mail reminders for Fixture Client Alpha",
    });
    await user.click(pauseButton);

    const [, options] = toastMock.mock.calls[0];
    expect(options.cancel.label).toBe("Keep them");
    const callsBefore = requestMock.mock.calls.length;
    options.cancel.onClick();
    expect(toastMock.dismiss).toHaveBeenCalled();
    expect(requestMock.mock.calls.length).toBe(callsBefore);
    expect(
      requestMock.mock.calls.some(([url]) =>
        String(url).includes("pause-client"),
      ),
    ).toBe(false);
  });

  it("words the failure without 'pause'", async () => {
    serve([ALERT], (url) =>
      url.includes("pause-client")
        ? Promise.reject(new Error("boom"))
        : undefined,
    );
    const user = userEvent.setup();
    render(<NotificationsDashboardPage />);
    const [pauseButton] = await screen.findAllByRole("button", {
      name: "Cancel waiting e-mail reminders for Fixture Client Alpha",
    });
    await user.click(pauseButton);
    await toastMock.mock.calls[0][1].action.onClick();
    expect(errorMock).toHaveBeenCalledWith(
      "Could not cancel the waiting reminders",
      "Please try again",
    );
  });

  it("shows a suppressed row as Cancelled, not the raw word", async () => {
    serve([{ ...ALERT, status: "suppressed" }]);
    render(<NotificationsDashboardPage />);
    await screen.findByRole("button", {
      name: "Notification for Fixture Client Alpha",
    });
    expect(screen.getAllByText("Cancelled").length).toBeGreaterThan(0);
    expect(screen.queryByText("suppressed")).not.toBeInTheDocument();
  });

  it("Enter on the row itself still toggles it open", async () => {
    const user = userEvent.setup();
    render(<NotificationsDashboardPage />);

    const row = await screen.findByRole("button", {
      name: "Notification for Fixture Client Alpha",
    });
    row.focus();
    await user.keyboard("{Enter}");

    await waitFor(() => expect(row).toHaveAttribute("aria-expanded", "true"));
    expect(screen.getByText("Email subject")).toBeVisible();
  });

  it("opens and searches when an alert has no subject and its client has no e-mail", async () => {
    const user = userEvent.setup();
    serve([
      ALERT,
      {
        ...ALERT,
        id: 502,
        client_name: "Fixture Client Beta",
        client_email: null,
        email_subject: null,
      },
    ]);
    render(<NotificationsDashboardPage />);
    await screen.findByRole("button", {
      name: "Notification for Fixture Client Beta",
    });

    // Before the search: Beta is still on the page, so a "null" here would
    // be a real defect. After the search Beta is gone and the check proves
    // nothing.
    expect(screen.queryByText("null")).not.toBeInTheDocument();

    await user.type(screen.getByPlaceholderText("Search clients…"), "alpha");

    await waitFor(() =>
      expect(
        screen.queryByRole("button", {
          name: "Notification for Fixture Client Beta",
        }),
      ).not.toBeInTheDocument(),
    );
    expect(
      await screen.findByRole("button", {
        name: "Notification for Fixture Client Alpha",
      }),
    ).toBeInTheDocument();
  });

  describe("alerts held by the e-mail switch", () => {
    const REASON = "Client expiry emails are switched off";
    const HELD_NOTICE =
      "Automatic expiry e-mails to clients are switched off. These alerts were not sent.";
    const held = {
      ...ALERT,
      id: 601,
      client_name: "Fixture Client Held",
      status: "suppressed",
      error_message: REASON,
    };
    const cancelled = {
      ...ALERT,
      id: 602,
      client_name: "Fixture Client Cancelled",
      status: "suppressed",
      error_message: null,
    };

    it("labels a held alert apart from a cancelled one", async () => {
      serve([held, cancelled]);
      render(<NotificationsDashboardPage />);
      await screen.findByRole("button", {
        name: "Notification for Fixture Client Held",
      });
      // jsdom applies no CSS, so each pill shows twice (phone line and grid
      // column); the point is that only the held row says "Not sent".
      expect(screen.getAllByText("Not sent: e-mails are off")).toHaveLength(2);
      expect(screen.getAllByText("Cancelled")).toHaveLength(2);
    });

    it("puts the reason of a held alert under Reason, a failure under Error", async () => {
      const user = userEvent.setup();
      serve([
        held,
        { ...ALERT, id: 603, status: "failed", error_message: "boom" },
      ]);
      render(<NotificationsDashboardPage />);
      await user.click(
        await screen.findByRole("button", {
          name: "Notification for Fixture Client Held",
        }),
      );
      expect(screen.getByText("Reason")).toBeInTheDocument();
      expect(screen.getByText(REASON)).toBeInTheDocument();
      expect(screen.queryByText("Error")).not.toBeInTheDocument();
      await user.click(
        screen.getByRole("button", {
          name: "Notification for Fixture Client Alpha",
        }),
      );
      expect(screen.getByText("Error")).toBeInTheDocument();
    });

    it("the Not sent filter keeps the suppressed alerts and drops the rest", async () => {
      const user = userEvent.setup();
      serve([ALERT, held, cancelled]);
      render(<NotificationsDashboardPage />);
      await screen.findByRole("button", {
        name: "Notification for Fixture Client Alpha",
      });
      const pill = screen.getByRole("button", { name: /Not sent$/ });
      pill.focus();
      await user.keyboard("{Enter}");
      expect(pill).toHaveAttribute("aria-pressed", "true");
      expect(
        screen.queryByRole("button", {
          name: "Notification for Fixture Client Alpha",
        }),
      ).not.toBeInTheDocument();
      expect(
        screen.getByRole("button", {
          name: "Notification for Fixture Client Held",
        }),
      ).toBeInTheDocument();
      expect(
        screen.getByRole("button", {
          name: "Notification for Fixture Client Cancelled",
        }),
      ).toBeInTheDocument();
    });

    it("shows the plain line only while a held alert is in hand", async () => {
      serve([held]);
      const { unmount } = render(<NotificationsDashboardPage />);
      expect(await screen.findByText(HELD_NOTICE)).toBeInTheDocument();
      expect(screen.getByText(/All systems operational/)).toBeInTheDocument();
      unmount();

      serve([ALERT, cancelled]);
      render(<NotificationsDashboardPage />);
      await screen.findByRole("button", {
        name: "Notification for Fixture Client Alpha",
      });
      expect(screen.queryByText(HELD_NOTICE)).not.toBeInTheDocument();
    });
  });
});

describe("NotificationsDashboardPage — the list reaches every alert", () => {
  const row = (id: number, patch: Partial<Row> = {}): Row => ({
    ...ALERT,
    id,
    client_id: id,
    client_name: `Fixture Client ${id}`,
    client_email: `client-${id}@example.test`,
    email_subject: `Fixture alert ${id}`,
    ...patch,
  });

  beforeEach(() => {
    vi.clearAllMocks();
  });

  function lastAlertsQuery() {
    const calls = callsTo(`${ALERTS_URL}?`);
    return new URL(String(calls[calls.length - 1][0]), "http://x").searchParams;
  }

  it("keeps the compact filters until the desk can fit the Not sent button", async () => {
    serve([row(1)]);
    render(<NotificationsDashboardPage />);
    const picker = await screen.findByRole("combobox", {
      name: "Filter by status",
    });
    const last = screen.getByRole("button", { name: "Not sent" });
    // jsdom cannot measure clipping. The controls must switch together at
    // 64rem of available desk width, while the columns already fit at 48rem.
    expect(picker).toHaveClass("@5xl:hidden");
    expect(last.parentElement).toHaveClass("@5xl:flex");
    expect(
      screen.getByRole("group", { name: "Filter" }).parentElement,
    ).toHaveClass("@max-5xl:grid");
    expect(screen.getByRole("searchbox")).toHaveClass("@5xl:w-48");
    expect(
      screen.getByRole("combobox", { name: "Filter by type" }),
    ).toHaveClass("@5xl:max-w-none");
    expect(screen.getByText("Subject")).toHaveClass("@max-3xl:hidden");
  });

  it("keeps the compact status focus outline inside the clipped filter group", async () => {
    serve([row(1)]);
    render(<NotificationsDashboardPage />);
    const picker = await screen.findByRole("combobox", {
      name: "Filter by status",
    });
    picker.focus();
    expect(picker).toHaveFocus();
    expect(picker).toHaveClass(
      "focus-visible:outline-2",
      "focus-visible:outline-offset-[-3px]!",
      "focus-visible:outline-[var(--bz-focus-ring)]",
    );
  });

  it("reads the list from the alerts route, 100 at a time over 30 days, and not from the dashboard", async () => {
    serve([row(1)]);
    render(<NotificationsDashboardPage />);
    await screen.findByRole("button", {
      name: "Notification for Fixture Client 1",
    });

    const q = lastAlertsQuery();
    expect(q.get("limit")).toBe("100");
    expect(q.get("days")).toBe("30");
    expect(q.get("offset")).toBe("0");
    expect(q.has("status")).toBe(false);
    expect(q.has("alert_type")).toBe(false);
    expect(q.has("search")).toBe(false);
  });

  it("sends the status and the type to the server and starts again from the first page", async () => {
    const user = userEvent.setup();
    serve([row(1, { status: "failed", alert_type: "visa_critical" }), row(2)]);
    render(<NotificationsDashboardPage />);
    await screen.findByRole("button", {
      name: "Notification for Fixture Client 2",
    });

    await user.click(screen.getByRole("button", { name: "Failed" }));
    await user.selectOptions(
      screen.getByRole("combobox", { name: "Filter by type" }),
      "visa_critical",
    );

    await waitFor(() => {
      const q = lastAlertsQuery();
      expect(q.get("status")).toBe("failed");
      expect(q.get("alert_type")).toBe("visa_critical");
      expect(q.get("offset")).toBe("0");
    });
    await screen.findByRole("button", {
      name: "Notification for Fixture Client 1",
    });
    expect(
      screen.queryByRole("button", {
        name: "Notification for Fixture Client 2",
      }),
    ).not.toBeInTheDocument();
  });

  it("offers each expiry type and sends the selected value to the server", async () => {
    const user = userEvent.setup();
    serve([row(1)]);
    render(<NotificationsDashboardPage />);
    const select = await screen.findByRole("combobox", {
      name: "Filter by type",
    });
    for (const type of [
      "passport_warning",
      "passport_critical",
      "passport_expired",
      "visa_warning",
      "visa_critical",
      "visa_emergency",
      "visa_expired",
      "birthday",
    ]) {
      await user.selectOptions(select, type);
      expect(lastAlertsQuery().get("alert_type")).toBe(type);
    }
  });

  it("finds a client outside the first page by searching on the server after a pause", async () => {
    const user = userEvent.setup();
    serve([row(1)], (url) => {
      if (!url.startsWith(`${ALERTS_URL}?`)) return undefined;
      const q = new URL(url, "http://x").searchParams;
      if (q.get("search") !== "zzz far") {
        return Promise.resolve({
          alerts: [row(1)],
          total: 101,
          has_more: true,
        });
      }
      return Promise.resolve({
        alerts: [row(101, { client_name: "Zzz Far Client" })],
        total: 1,
        has_more: false,
      });
    });
    render(<NotificationsDashboardPage />);
    await screen.findByRole("button", {
      name: "Notification for Fixture Client 1",
    });
    expect(screen.queryByText("Zzz Far Client")).not.toBeInTheDocument();
    const before = callsTo(`${ALERTS_URL}?`).length;

    await user.type(
      screen.getByPlaceholderText("Search clients…"),
      "  zzz far ",
    );

    // Nothing is asked while the keys are still coming.
    expect(callsTo(`${ALERTS_URL}?`).length).toBe(before);
    expect(screen.queryByText(/alerts match/)).not.toBeInTheDocument();
    await waitFor(() =>
      expect(lastAlertsQuery().get("search")).toBe("zzz far"),
    );
    expect(callsTo(`${ALERTS_URL}?`).length).toBe(before + 1);
    expect(
      await screen.findByRole("button", {
        name: "Notification for Zzz Far Client",
      }),
    ).toBeInTheDocument();
  });

  it("appends the next page on Load more, and the button goes when there is no more", async () => {
    const user = userEvent.setup();
    serve([], (url) => {
      if (!url.startsWith(`${ALERTS_URL}?`)) return undefined;
      const before = new URL(url, "http://x").searchParams.get("before_id");
      return Promise.resolve(
        before === null
          ? { alerts: [row(1), row(2)], total: 3, has_more: true }
          : { alerts: [row(3)], total: 3, has_more: false },
      );
    });
    render(<NotificationsDashboardPage />);
    await screen.findByRole("button", {
      name: "Notification for Fixture Client 2",
    });
    expect(
      screen.getByText(/3 alerts in the last 30 days\. Showing 2\./),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Load more" }));

    await screen.findByRole("button", {
      name: "Notification for Fixture Client 3",
    });
    expect(lastAlertsQuery().get("before_id")).toBe("2");
    expect(lastAlertsQuery().get("before_created_at")).toBe(ALERT.created_at);
    expect(lastAlertsQuery().has("offset")).toBe(false);
    expect(
      screen.getByRole("button", { name: "Notification for Fixture Client 1" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Load more" }),
    ).not.toBeInTheDocument();
  });

  it.each(["pending", "resolved"])(
    "keeps the Retry refresh ahead of Load more before React renders (%s)",
    async (timing) => {
      const retry = Promise.resolve({ message: "Fixture result" });
      let finishRefresh!: (value: unknown) => void;
      const refresh = new Promise((resolve) => {
        finishRefresh = resolve;
      });
      const updated = { alerts: [row(3)], total: 2, has_more: true };
      const boundaries: (string | null)[] = [];
      serve([], (url) => {
        if (url === DASHBOARD_URL) {
          return Promise.resolve({
            ...DASHBOARD_RESPONSE,
            stats: { ...DASHBOARD_RESPONSE.stats, failed_count_24h: 1 },
          });
        }
        if (url === "/api/admin/notifications/retry") return retry;
        if (!url.startsWith(`${ALERTS_URL}?`)) return undefined;
        const before = new URL(url, "http://x").searchParams.get("before_id");
        boundaries.push(before);
        if (boundaries.length === 1) {
          return Promise.resolve({
            alerts: [row(2)],
            total: 2,
            has_more: true,
          });
        }
        if (!before) return refresh;
        return Promise.resolve({ alerts: [row(1)], total: 2, has_more: false });
      });
      render(<NotificationsDashboardPage />);
      const more = await screen.findByRole("button", { name: "Load more" });
      await act(async () => {
        screen.getByRole("button", { name: /Retry failed/ }).click();
        await retry;
        expect(boundaries).toEqual([null, null]);
        if (timing === "resolved") {
          finishRefresh(updated);
          await refresh;
          await Promise.resolve(); // let readAlertsPage return to loadFirstPage
        }
        // The old button still accepts clicks until React commits the update.
        expect(more).toBeEnabled();
        more.click();
      });
      expect(boundaries).toEqual([null, null]);
      if (timing === "pending") {
        expect(more).toBeDisabled();
        await act(async () => finishRefresh(updated));
      }
      expect(screen.getByText("Fixture Client 3")).toBeInTheDocument();
      expect(screen.queryByText("Fixture Client 2")).toBeNull();
      await act(async () =>
        screen.getByRole("button", { name: "Load more" }).click(),
      );
      expect(boundaries).toEqual([null, null, "3"]);
      expect(screen.getByText("Fixture Client 1")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Load more" })).toBeNull();
    },
  );

  it("reports a dashboard failure without logging the transport error", async () => {
    serve([row(1)], (url) =>
      url === DASHBOARD_URL
        ? Promise.reject(new Error("private-fixture"))
        : undefined,
    );
    render(<NotificationsDashboardPage />);
    await screen.findByRole("button", {
      name: "Notification for Fixture Client 1",
    });
    expect(logger.error).toHaveBeenCalledExactlyOnceWith(
      "Failed to load notifications dashboard",
    );
  });

  it("keeps the rows on screen when Load more fails, and says so", async () => {
    const user = userEvent.setup();
    serve([], (url) => {
      if (!url.startsWith(`${ALERTS_URL}?`)) return undefined;
      const before = new URL(url, "http://x").searchParams.get("before_id");
      return before === null
        ? Promise.resolve({ alerts: [row(1)], total: 2, has_more: true })
        : Promise.reject(new Error(`${url}&search=private-fixture`));
    });
    render(<NotificationsDashboardPage />);
    await screen.findByRole("button", {
      name: "Notification for Fixture Client 1",
    });

    await user.click(screen.getByRole("button", { name: "Load more" }));

    expect(
      await screen.findByText(/next alerts could not be loaded/),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Notification for Fixture Client 1" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Load more" })).toBeEnabled();
    expect(logger.error).toHaveBeenCalledExactlyOnceWith(
      "Failed to load more notification alerts",
    );
  });

  it("drops an answer that arrives after a newer request", async () => {
    const user = userEvent.setup();
    const slow: Array<(v: unknown) => void> = [];
    serve([], (url) => {
      if (!url.startsWith(`${ALERTS_URL}?`)) return undefined;
      const status = new URL(url, "http://x").searchParams.get("status");
      if (status === "failed") {
        return new Promise((resolve) => slow.push(resolve)); // answered by hand
      }
      return Promise.resolve({
        alerts: [
          row(status === "sent" ? 20 : 10, { status: status ?? "pending" }),
        ],
        total: 1,
        has_more: false,
      });
    });
    render(<NotificationsDashboardPage />);
    await screen.findByRole("button", {
      name: "Notification for Fixture Client 10",
    });

    await user.click(screen.getByRole("button", { name: "Failed" })); // stays pending
    await user.click(screen.getByRole("button", { name: "Sent" })); // newer, answers at once
    await screen.findByRole("button", {
      name: "Notification for Fixture Client 20",
    });

    await act(async () => {
      slow[0]({ alerts: [row(30)], total: 1, has_more: false }); // the late one
    });

    expect(
      screen.queryByRole("button", {
        name: "Notification for Fixture Client 30",
      }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", {
        name: "Notification for Fixture Client 20",
      }),
    ).toBeInTheDocument();
  });

  it("says the list could not be loaded, and offers to try again; it never says there are no notifications", async () => {
    const user = userEvent.setup();
    let failing = true;
    serve([row(1)], (url) =>
      failing && url.startsWith(`${ALERTS_URL}?`)
        ? Promise.reject(new Error("boom"))
        : undefined,
    );
    render(<NotificationsDashboardPage />);

    expect(
      await screen.findByText("The notifications could not be loaded."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/No notifications/)).not.toBeInTheDocument();
    // The tiles are separate: they loaded.
    expect(screen.getByText("Failed · 24h")).toBeInTheDocument();

    failing = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(
      await screen.findByRole("button", {
        name: "Notification for Fixture Client 1",
      }),
    ).toBeInTheDocument();
  });

  it("shows the held line only while a held alert is among the rows on screen", async () => {
    const user = userEvent.setup();
    const HELD_NOTICE =
      "Automatic expiry e-mails to clients are switched off. These alerts were not sent.";
    serve([
      row(1, { status: "sent" }),
      row(2, {
        status: "suppressed",
        error_message: "Client expiry emails are switched off",
      }),
    ]);
    render(<NotificationsDashboardPage />);
    await screen.findByRole("button", {
      name: "Notification for Fixture Client 1",
    });
    expect(screen.getByText(HELD_NOTICE)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Sent" }));

    await waitFor(() =>
      expect(
        screen.queryByRole("button", {
          name: "Notification for Fixture Client 2",
        }),
      ).not.toBeInTheDocument(),
    );
    expect(screen.queryByText(HELD_NOTICE)).not.toBeInTheDocument();
  });

  it("says that the count covers the last 30 days, in words", async () => {
    serve([row(1), row(2)]);
    render(<NotificationsDashboardPage />);
    await screen.findByRole("button", {
      name: "Notification for Fixture Client 1",
    });

    expect(
      screen.getByText(/2 alerts in the last 30 days\. Showing 2\./),
    ).toBeInTheDocument();
  });
});

describe("NotificationsDashboardPage — Load more while alerts arrive", () => {
  const row = (id: number, patch: Partial<Row> = {}): Row => ({
    ...ALERT,
    id,
    client_id: id,
    client_name: `Fixture Client ${id}`,
    client_email: `client-${id}@example.test`,
    email_subject: `Fixture alert ${id}`,
    ...patch,
  });

  /** Newest first, ids 1..n; `grow` puts `k` newer rows on top, as the server does. */
  function liveList(n: number) {
    let rows: Row[] = Array.from({ length: n }, (_, i) => row(n - i));
    const boundaries: (string | null)[] = [];
    serve([], (url) => {
      if (!url.startsWith(`${ALERTS_URL}?`)) return undefined;
      const before = new URL(url, "http://x").searchParams.get("before_id");
      boundaries.push(before);
      const remaining = rows.filter(
        (item) => before === null || item.id < Number(before),
      );
      const page = remaining.slice(0, 100);
      return Promise.resolve({
        alerts: page,
        total: rows.length,
        has_more: page.length < remaining.length,
      });
    });
    return {
      boundaries,
      grow(k: number) {
        const top = rows[0].id;
        rows = [
          ...Array.from({ length: k }, (_, i) => row(top + k - i)),
          ...rows,
        ];
      },
    };
  }

  async function clickToTheEnd(user: ReturnType<typeof userEvent.setup>) {
    for (let i = 0; i < 20; i += 1) {
      const more = screen.queryByRole("button", { name: "Load more" });
      if (!more) return;
      await user.click(more);
      await waitFor(() =>
        expect(screen.queryByRole("button", { name: "Loading…" })).toBeNull(),
      );
      await act(async () => {});
    }
  }

  beforeEach(() => {
    vi.clearAllMocks();
  });

  it.each([233, 99, 200])(
    "reaches every old alert when %i alerts arrive between two pages, without re-reading a boundary",
    async (added) => {
      const user = userEvent.setup();
      const list = liveList(450);
      render(<NotificationsDashboardPage />);
      await screen.findByText(/450 alerts in the last 30 days\. Showing 100\./);

      list.grow(added);
      await clickToTheEnd(user);

      // Rows newer than the first page sit above what was read and are not
      // reached by paging (Refresh shows them); every old row is, once.
      expect(
        await screen.findByText(/Showing 450\. Refresh to update/),
      ).toBeInTheDocument();
      expect(screen.queryByText("Fixture Client 451")).not.toBeInTheDocument();
      for (const id of [1, 225, 450]) {
        expect(
          screen.getByRole("button", {
            name: `Notification for Fixture Client ${id}`,
          }),
        ).toBeInTheDocument();
      }
      expect(
        screen.queryByRole("button", { name: "Load more" }),
      ).not.toBeInTheDocument();
      expect(new Set(list.boundaries).size).toBe(list.boundaries.length);
    },
  );

  it("passes a burst of new alerts with one request per click", async () => {
    const user = userEvent.setup();
    const list = liveList(450);
    render(<NotificationsDashboardPage />);
    await screen.findByText(/Showing 100\./);
    list.grow(200); // the first page now sits at positions 200 to 299

    await user.click(screen.getByRole("button", { name: "Load more" }));
    await screen.findByText(/Showing 200\./);
    await user.click(screen.getByRole("button", { name: "Load more" }));

    expect(await screen.findByText(/Showing 300\./)).toBeInTheDocument();
    expect(list.boundaries).toEqual([null, "351", "251"]);
  });

  it("continues past the last row when pending alerts leave the filter", async () => {
    const user = userEvent.setup();
    const stamp = "2026-09-01T10:00:00.123456+00:00";
    const rows = [5, 4, 3, 2, 1].map((id) => row(id, { created_at: stamp }));
    const reads: URLSearchParams[] = [];
    serve([], (url) => {
      if (!url.startsWith(`${ALERTS_URL}?`)) return undefined;
      const q = new URL(url, "http://x").searchParams;
      const status = q.get("status");
      if (status) reads.push(q);
      const matches = rows.filter((item) => !status || item.status === status);
      const remaining = matches
        .filter(
          (item) => !q.has("before_id") || item.id < Number(q.get("before_id")),
        )
        .slice(Number(q.get("offset")));
      return Promise.resolve({
        alerts: remaining.slice(0, 2),
        total: matches.length,
        has_more: remaining.length > 2,
      });
    });
    render(<NotificationsDashboardPage />);
    await user.click(await screen.findByRole("button", { name: "Pending" }));
    await screen.findByText(/5 alerts match .*Showing 2\./);
    // Both rows, including the boundary itself, have now been delivered.
    rows[0] = row(5, { status: "sent" });
    rows[1] = row(4, { status: "sent" });
    await clickToTheEnd(user);
    for (const id of [3, 2, 1]) {
      expect(screen.getByText(`Fixture Client ${id}`)).toBeInTheDocument();
    }
    expect(reads.map((q) => q.get("before_id"))).toEqual([null, "4", "2"]);
    expect(reads[1].get("before_created_at")).toBe(stamp);
    expect(reads[1].has("offset")).toBe(false);
    expect(screen.getByText(/Refresh to update/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Refresh/ }));
    await screen.findByText(/3 alerts match .*Showing 2\./);
    expect(reads[reads.length - 1].has("before_id")).toBe(false);
    expect(screen.queryByText("Fixture Client 4")).not.toBeInTheDocument();
  });

  it("drops a Load more answer that arrives after the filter changed", async () => {
    const user = userEvent.setup();
    let late: ((v: unknown) => void) | undefined;
    serve([], (url) => {
      if (!url.startsWith(`${ALERTS_URL}?`)) return undefined;
      const q = new URL(url, "http://x").searchParams;
      if (q.get("before_id") === "1") {
        return new Promise((resolve) => {
          late = resolve;
        });
      }
      return Promise.resolve(
        q.get("status") === "failed"
          ? {
              alerts: [row(50, { status: "failed" })],
              total: 1,
              has_more: false,
            }
          : { alerts: [row(1)], total: 2, has_more: true },
      );
    });
    render(<NotificationsDashboardPage />);
    await screen.findByRole("button", {
      name: "Notification for Fixture Client 1",
    });
    await user.click(screen.getByRole("button", { name: "Load more" })); // stays pending
    await user.click(screen.getByRole("button", { name: "Failed" }));
    await screen.findByRole("button", {
      name: "Notification for Fixture Client 50",
    });

    await act(async () => {
      late?.({ alerts: [row(99)], total: 2, has_more: false }); // the late page
    });

    expect(
      screen.queryByRole("button", {
        name: "Notification for Fixture Client 99",
      }),
    ).not.toBeInTheDocument();
  });

  it("shows a row once when the next page repeats it", async () => {
    const user = userEvent.setup();
    serve([], (url) => {
      if (!url.startsWith(`${ALERTS_URL}?`)) return undefined;
      const before = new URL(url, "http://x").searchParams.get("before_id");
      return Promise.resolve(
        before === null
          ? { alerts: [row(1), row(2)], total: 3, has_more: true }
          : { alerts: [row(2), row(3)], total: 3, has_more: false },
      );
    });
    render(<NotificationsDashboardPage />);
    await screen.findByRole("button", {
      name: "Notification for Fixture Client 2",
    });

    await user.click(screen.getByRole("button", { name: "Load more" }));

    await screen.findByRole("button", {
      name: "Notification for Fixture Client 3",
    });
    expect(
      screen.getAllByRole("button", {
        name: "Notification for Fixture Client 2",
      }),
    ).toHaveLength(1);
  });

  it("says the rows may be out of date when a refresh fails, and keeps them", async () => {
    const user = userEvent.setup();
    let failing = false;
    serve([row(1)], (url) =>
      failing && url.startsWith(`${ALERTS_URL}?`)
        ? Promise.reject(new Error("boom"))
        : undefined,
    );
    render(<NotificationsDashboardPage />);
    await screen.findByRole("button", {
      name: "Notification for Fixture Client 1",
    });

    failing = true;
    await user.click(screen.getByRole("button", { name: /Refresh/ }));

    expect(
      await screen.findByText(/could not be refreshed/),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Notification for Fixture Client 1" }),
    ).toBeInTheDocument();
  });

  it("does not say it is counting once the list has failed", async () => {
    serve([], (url) =>
      url.startsWith(`${ALERTS_URL}?`)
        ? Promise.reject(new Error(`${url}&search=private-fixture`))
        : undefined,
    );
    render(<NotificationsDashboardPage />);

    await screen.findByText("The notifications could not be loaded.");

    expect(screen.queryByText(/Counting the alerts/)).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Alerts: counting")).not.toBeInTheDocument();
    expect(logger.error).toHaveBeenCalledExactlyOnceWith(
      "Failed to load notification alerts",
    );
  });

  it.each([
    // ApiClient resolves a 204 or a non-JSON success to an empty object.
    {},
    { alerts: [], total: 1, has_more: false },
    { alerts: [], total: 1, has_more: true },
    { alerts: [row(1)], total: 1, has_more: true },
    { alerts: [row(1)], total: 2, has_more: false },
    { alerts: [row(1), row(1)], total: 2, has_more: false },
  ])("offers retry for an invalid first page %#", async (page) => {
    serve([], (url) =>
      url.startsWith(`${ALERTS_URL}?`) ? Promise.resolve(page) : undefined,
    );
    render(<NotificationsDashboardPage />);
    expect(
      await screen.findByRole("button", { name: "Try again" }),
    ).toBeEnabled();
    expect(screen.queryByText(/No notifications/)).not.toBeInTheDocument();
  });

  it("keeps its position when an old server ignores the boundary", async () => {
    const user = userEvent.setup();
    serve([], (url) =>
      url.startsWith(`${ALERTS_URL}?`)
        ? Promise.resolve({ alerts: [row(1)], total: 2, has_more: true })
        : undefined,
    );
    render(<NotificationsDashboardPage />);
    await user.click(await screen.findByRole("button", { name: "Load more" }));
    await screen.findByText(/next alerts could not be loaded/);
    expect(screen.getByText(/Showing 1\./)).toBeInTheDocument();
    expect(callsTo(`${ALERTS_URL}?`)).toHaveLength(2);
  });

  it.each([
    { created_at: "not-a-date" },
    { sent_at: "also-not-a-date" },
    { sent_at: "" },
    { created_at: "2026-09-01" },
    { created_at: "2026-09-01T10:00:00.123456" },
    { sent_at: "2026-09-01T10:00:00" },
    { created_at: "2026-02-29T10:00:00Z" },
    { sent_at: "2024-02-30T00:01:00+08:00" },
    { created_at: "2026-04-31T23:59:59-03:30" },
    { created_at: "0000-01-01T00:00:00Z" },
    { created_at: "2026-09-01T24:00:00Z" },
    { sent_at: "2026-09-01T01:00:00+01:60" },
  ])("rejects an invalid first-page timestamp and retries %#", async (bad) => {
    const user = userEvent.setup();
    serve([row(3, bad), row(2)]);
    render(<NotificationsDashboardPage />);
    await screen.findByText("The notifications could not be loaded.");
    expect(screen.queryByText(/Fixture Client|Invalid Date/)).toBeNull();
    expect(logger.error).toHaveBeenCalledExactlyOnceWith(
      "Failed to load notification alerts",
    );

    serve([row(1, { sent_at: "2026-09-01T10:00:00.000007Z" })]);
    await user.click(screen.getByRole("button", { name: "Try again" }));
    await screen.findByText("Fixture Client 1");
    expect(callsTo(`${ALERTS_URL}?`).map(([url]) => url)).toEqual([
      expect.stringContaining("offset=0"),
      expect.stringContaining("offset=0"),
    ]);
  });

  it("keeps the previous rows on a bad refresh timestamp until retry succeeds", async () => {
    const user = userEvent.setup();
    serve([row(1)]);
    render(<NotificationsDashboardPage />);
    await screen.findByText("Fixture Client 1");
    serve([row(2, { sent_at: "2026-09-31T12:00:00+00:00" })]);
    await user.click(screen.getByRole("button", { name: "Refresh" }));
    await screen.findByText(/could not be refreshed/);
    expect(screen.getByText("Fixture Client 1")).toBeInTheDocument();
    expect(screen.queryByText("Fixture Client 2")).toBeNull();
    expect(logger.error).toHaveBeenCalledExactlyOnceWith(
      "Failed to load notification alerts",
    );

    serve([row(2, { sent_at: "2026-09-30T12:00:00+00:00" })]);
    await user.click(screen.getByRole("button", { name: "Try again" }));
    await screen.findByText("Fixture Client 2");
    expect(
      screen.queryByText(/could not be refreshed|Fixture Client 1/),
    ).toBeNull();
  });

  it.each([{ created_at: "not-a-date" }, { sent_at: "also-not-a-date" }])(
    "keeps rows and the exact boundary after an invalid next-page timestamp %#",
    async (bad) => {
      const user = userEvent.setup();
      const stamp = "2024-02-29T00:01:02.000007+08:00";
      const boundaries: URLSearchParams[] = [];
      serve([], (url) => {
        if (!url.startsWith(`${ALERTS_URL}?`)) return undefined;
        boundaries.push(new URL(url, "http://x").searchParams);
        const first = boundaries.length === 1;
        return Promise.resolve({
          alerts: first
            ? [
                row(3, {
                  created_at: stamp,
                  sent_at: "2024-02-29T23:59:59-03:30",
                }),
              ]
            : [
                row(2, { created_at: stamp }),
                row(1, {
                  created_at: stamp,
                  ...(boundaries.length === 2 ? bad : {}),
                }),
              ],
          total: 3,
          has_more: first,
        });
      });
      render(<NotificationsDashboardPage />);
      await user.click(
        await screen.findByRole("button", { name: "Load more" }),
      );
      await screen.findByText(/next alerts could not be loaded/);
      expect(screen.getByText("Fixture Client 3")).toBeInTheDocument();
      expect(screen.queryByText(/Fixture Client [12]|Invalid Date/)).toBeNull();
      expect(screen.getByText(/Showing 1\./)).toBeInTheDocument();
      expect(logger.error).toHaveBeenCalledExactlyOnceWith(
        "Failed to load more notification alerts",
      );

      await user.click(screen.getByRole("button", { name: "Load more" }));
      await screen.findByText(/Showing 3\./);
      expect(screen.queryByText(/next alerts could not be loaded/)).toBeNull();
      expect(
        boundaries.map((q) => [q.get("before_id"), q.get("before_created_at")]),
      ).toEqual([
        [null, null],
        ["3", stamp],
        ["3", stamp],
      ]);
    },
  );

  it("keeps the previous page and boundary when the next page is malformed", async () => {
    const user = userEvent.setup();
    const boundaries: (string | null)[] = [];
    serve([], (url) => {
      if (!url.startsWith(`${ALERTS_URL}?`)) return undefined;
      boundaries.push(new URL(url, "http://x").searchParams.get("before_id"));
      if (boundaries.length === 1) {
        return Promise.resolve({ alerts: [row(1)], total: 2, has_more: true });
      }
      return Promise.resolve({
        alerts:
          boundaries.length === 2
            ? [{ ...row(2), alert_type: null }]
            : [row(2)],
        total: 2,
        has_more: false,
      });
    });
    render(<NotificationsDashboardPage />);
    await user.click(await screen.findByRole("button", { name: "Load more" }));
    await screen.findByText(/next alerts could not be loaded/);
    expect(screen.getByText(/Showing 1\./)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Load more" }));
    await screen.findByText(/Showing 2\./);
    expect(boundaries).toEqual([null, "1", "1"]);
  });

  it("limits the search box to the 100 characters the server accepts", async () => {
    serve([row(1)]);
    render(<NotificationsDashboardPage />);
    await screen.findByRole("button", {
      name: "Notification for Fixture Client 1",
    });

    expect(screen.getByPlaceholderText("Search clients…")).toHaveAttribute(
      "maxlength",
      "100",
    );
  });
});
