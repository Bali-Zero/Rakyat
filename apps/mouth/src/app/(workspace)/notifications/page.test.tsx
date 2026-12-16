import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import NotificationsDashboardPage from "./page";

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
  recent_alerts: [ALERT],
  system_status: "healthy",
};

describe("NotificationsDashboardPage — keyboard activation (K2c CONFIRM 4)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    requestMock.mockResolvedValue(DASHBOARD_RESPONSE);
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

    await options.action.onClick();
    expect(requestMock).toHaveBeenCalledWith(
      "/api/admin/notifications/pause-client?client_id=42",
      { method: "POST" },
    );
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
    requestMock.mockImplementation((url: string) =>
      String(url).includes("pause-client")
        ? Promise.reject(new Error("boom"))
        : Promise.resolve(DASHBOARD_RESPONSE),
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
    requestMock.mockResolvedValue({
      ...DASHBOARD_RESPONSE,
      recent_alerts: [{ ...ALERT, status: "suppressed" }],
    });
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
    requestMock.mockResolvedValue({
      ...DASHBOARD_RESPONSE,
      recent_alerts: [
        ALERT,
        {
          ...ALERT,
          id: 502,
          client_name: "Fixture Client Beta",
          client_email: null,
          email_subject: null,
        },
      ],
    });
    render(<NotificationsDashboardPage />);
    await screen.findByRole("button", {
      name: "Notification for Fixture Client Beta",
    });

    // Before the search: Beta is still on the page, so a "null" here would
    // be a real defect. After the search Beta is gone and the check proves
    // nothing.
    expect(screen.queryByText("null")).not.toBeInTheDocument();

    await user.type(screen.getByPlaceholderText("Search clients…"), "alpha");

    expect(
      screen.getByRole("button", {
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
      requestMock.mockResolvedValue({
        ...DASHBOARD_RESPONSE,
        recent_alerts: [held, cancelled],
      });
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
      requestMock.mockResolvedValue({
        ...DASHBOARD_RESPONSE,
        recent_alerts: [
          held,
          { ...ALERT, id: 603, status: "failed", error_message: "boom" },
        ],
      });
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
      requestMock.mockResolvedValue({
        ...DASHBOARD_RESPONSE,
        recent_alerts: [ALERT, held, cancelled],
      });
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
      requestMock.mockResolvedValue({
        ...DASHBOARD_RESPONSE,
        recent_alerts: [held],
      });
      const { unmount } = render(<NotificationsDashboardPage />);
      expect(await screen.findByText(HELD_NOTICE)).toBeInTheDocument();
      expect(screen.getByText(/All systems operational/)).toBeInTheDocument();
      unmount();

      requestMock.mockResolvedValue({
        ...DASHBOARD_RESPONSE,
        recent_alerts: [ALERT, cancelled],
      });
      render(<NotificationsDashboardPage />);
      await screen.findByRole("button", {
        name: "Notification for Fixture Client Alpha",
      });
      expect(screen.queryByText(HELD_NOTICE)).not.toBeInTheDocument();
    });
  });
});
