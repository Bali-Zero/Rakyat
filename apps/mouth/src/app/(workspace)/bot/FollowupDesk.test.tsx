import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { notifySessionChanged } from "@/lib/auth/session-signal";
import { tokenFor } from "@/lib/auth/session-test-utils";
import FollowupDesk from "./FollowupDesk";
import * as layout from "./layout";

const request = vi.hoisted(() => vi.fn());
const sent = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({
  api: {
    requestWithCredential: async (...args: unknown[]) => ({
      data: await request(...args),
      sentSub: sent(),
    }),
  },
}));

const ticket = {
  thread_id: 3,
  client_id: 11,
  assignee: "You",
  topic: "timing",
  language: "en",
  reason: "uncertain",
  questions: 2,
  delivery: "read",
  window_open: true,
  staff_pending: false,
  draft: "Which date do you need?",
  since: "2026-12-25T06:20:00Z",
  latest_at: "2026-12-25T06:30:00Z",
};
const good = {
  scope: "mine",
  delivery: { confirmed: 8, failed: 2, waiting: 1, sent: 5 },
  latest_confirmed_send_at: "2026-12-25T06:20:00Z",
  followups: [ticket],
};
const copy = vi.fn();
beforeEach(() => {
  localStorage.setItem("auth_token", tokenFor("staff"));
  sent.mockReturnValue("staff");
  request.mockResolvedValue(good);
  copy.mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", {
    value: { writeText: copy },
    configurable: true,
  });
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation(async () => ({
      ok: true,
      json: async () => ({
        status: "ok",
        channel: "whatsapp",
        ts: Date.now() / 1000,
        queue_depth: 0,
        last_event_seen_at: null,
      }),
    })),
  );
});
afterEach(() => {
  cleanup();
  localStorage.removeItem("auth_token");
  vi.unstubAllGlobals();
  vi.resetAllMocks();
  Reflect.deleteProperty(navigator, "clipboard");
});

it.each([
  ["absent", ""],
  ["invalid", "invalid"],
  ["expired", tokenFor("staff", -3600)],
])("withholds the desk for an %s identity", (_, value) => {
  if (value) localStorage.setItem("auth_token", value);
  else localStorage.removeItem("auth_token");
  render(<FollowupDesk />);
  expect(request).not.toHaveBeenCalled();
  expect(screen.queryByText("WhatsApp assistant")).not.toBeInTheDocument();
});

it.each([null, "different"])(
  "rejects an unbound response (%s)",
  async (sub) => {
    sent.mockReturnValue(sub);
    render(<FollowupDesk />);
    expect(await screen.findByRole("alert")).toHaveTextContent("staff access");
    expect(screen.queryByText(ticket.draft)).not.toBeInTheDocument();
  },
);

it("drops the draft without a cookie fallback on cross-tab logout", async () => {
  render(<FollowupDesk />);
  await screen.findByText(ticket.draft);
  localStorage.removeItem("auth_token");
  act(() => {
    window.dispatchEvent(new StorageEvent("storage", { key: "auth_token" }));
  });
  expect(screen.queryByText(ticket.draft)).not.toBeInTheDocument();
  expect(request).toHaveBeenCalledTimes(1);
});

it("disables copy during refresh and forgets Copied on a changed draft for the same turn", async () => {
  let finish!: (data: unknown) => void;
  request.mockResolvedValueOnce(good).mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        finish = resolve;
      }),
  );
  render(<FollowupDesk />);
  fireEvent.click(await screen.findByText("Review draft"));
  fireEvent.click(screen.getByText("Copy draft"));
  await screen.findByText("Copied");
  fireEvent.click(await screen.findByText("Check now"));
  expect(screen.getByText("Refreshing conversations…")).toBeInTheDocument();
  expect(screen.queryByText("Copied")).not.toBeInTheDocument();
  await act(async () =>
    finish({ ...good, followups: [{ ...ticket, draft: "Updated draft" }] }),
  );
  await screen.findByText("Updated draft");
  expect(screen.getByText("Copy draft")).toBeInTheDocument();
});

it("renders the staff desk per request, outside the public prerender manifest", () => {
  expect(layout.dynamic).toBe("force-dynamic");
});

it("requires the staff endpoint, not just an authenticated shell", async () => {
  request.mockRejectedValue(new Error("Forbidden"));
  render(<FollowupDesk />);
  expect(await screen.findByRole("alert")).toHaveTextContent("staff access");
  expect(screen.queryByText("WhatsApp assistant")).not.toBeInTheDocument();
});

it("separates delivery from follow-up and copies a draft without sending", async () => {
  render(<FollowupDesk />);
  expect(await screen.findByText("8")).toBeInTheDocument();
  expect(screen.getByText("Sent, unconfirmed")).toBeInTheDocument();
  expect(screen.getByText("2 questions")).toBeInTheDocument();
  expect(screen.getByText("You")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Client #11" })).toHaveAttribute(
    "href",
    "/clients/11",
  );
  fireEvent.click(screen.getByText("Review draft"));
  fireEvent.click(screen.getByRole("button", { name: "Copy draft" }));
  await screen.findByText("Copied");
  expect(copy).toHaveBeenCalledWith(ticket.draft);
  expect(request).toHaveBeenCalledTimes(1);
  expect(request).toHaveBeenCalledWith(
    "/api/crm/notifications/whatsapp",
    expect.objectContaining({
      cache: "no-store",
      redirectOnUnauthorized: false,
    }),
    10000,
  );
  expect(
    screen.queryByRole("button", { name: /send/i }),
  ).not.toBeInTheDocument();
});

it("does not encourage another send for a closed window or an unconfirmed staff reply", async () => {
  request.mockResolvedValue({
    ...good,
    scope: "all",
    followups: [
      { ...ticket, window_open: false, assignee: "Owner", client_id: null },
      { ...ticket, thread_id: 4, staff_pending: true },
    ],
  });
  render(<FollowupDesk />);
  await screen.findByText("Owner");
  expect(screen.getByText(/window closed/i)).toBeInTheDocument();
  expect(screen.getByText(/staff reply is pending/i)).toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "Copy draft" }),
  ).not.toBeInTheDocument();
});

it("removes an earlier desk on a refused refresh", async () => {
  request.mockResolvedValueOnce(good).mockRejectedValue(new Error("Forbidden"));
  render(<FollowupDesk />);
  fireEvent.click(await screen.findByText("Check now"));
  await waitFor(() =>
    expect(screen.queryByText(ticket.draft)).not.toBeInTheDocument(),
  );
  expect(screen.getByRole("alert")).toHaveTextContent("staff access");
});

it("ignores an in-flight result from the previous login", async () => {
  let old!: (v: unknown) => void;
  request
    .mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          old = resolve;
        }),
    )
    .mockRejectedValue(new Error("Forbidden"));
  render(<FollowupDesk />);
  act(() => notifySessionChanged());
  await act(async () => old(good));
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(screen.queryByText(ticket.draft)).not.toBeInTheDocument();
});

it("does not infer a language or offer a copy action for a voice note", async () => {
  request.mockResolvedValue({
    ...good,
    followups: [
      {
        ...ticket,
        language: "auto",
        topic: "media",
        delivery: null,
        client_id: null,
      },
    ],
  });
  render(<FollowupDesk />);
  fireEvent.click(await screen.findByText("Review draft"));
  expect(screen.queryByText(/text messages only/i)).not.toBeInTheDocument();
  expect(screen.getByText(/Check the language first/)).toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "Copy draft" }),
  ).not.toBeInTheDocument();
});

it("does not display or offer two drafts for the same thread", async () => {
  request.mockResolvedValue({
    ...good,
    followups: [ticket, { ...ticket, draft: "A conflicting draft" }],
  });
  render(<FollowupDesk />);
  expect(await screen.findByRole("alert")).toHaveTextContent("staff access");
  expect(screen.queryByText(ticket.draft)).not.toBeInTheDocument();
  expect(screen.queryByText("A conflicting draft")).not.toBeInTheDocument();
});

it("rejects malformed delivery data", async () => {
  request.mockResolvedValue({
    ...good,
    delivery: { ...good.delivery, confirmed: -1 },
  });
  render(<FollowupDesk />);
  expect(await screen.findByRole("alert")).toHaveTextContent("staff access");
  expect(screen.queryByText(ticket.draft)).not.toBeInTheDocument();
});

it("rejects a response after the access check times out", async () => {
  vi.useFakeTimers();
  try {
    let reply!: (v: unknown) => void;
    request.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          reply = resolve;
        }),
    );
    render(<FollowupDesk />);
    await act(async () => vi.advanceTimersByTime(10001));
    expect(screen.getByRole("alert")).toHaveTextContent("staff access");
    await act(async () => reply(good));
    expect(screen.queryByText(ticket.draft)).not.toBeInTheDocument();
  } finally {
    vi.useRealTimers();
  }
});
