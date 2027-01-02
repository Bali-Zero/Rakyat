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
import FollowupDesk from "./FollowupDesk";

const request = vi.hoisted(() => vi.fn());
const session = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({ api: { crm: { request } } }));
vi.mock("@/hooks/useSessionState", () => ({ useSessionState: session }));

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
  session.mockReturnValue("authenticated");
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
  vi.unstubAllGlobals();
  vi.resetAllMocks();
  Reflect.deleteProperty(navigator, "clipboard");
});

it.each(["pending", "anonymous", "unknown"])(
  "withholds the desk for %s",
  (value) => {
    session.mockReturnValue(value);
    render(<FollowupDesk />);
    expect(request).not.toHaveBeenCalled();
    expect(screen.queryByText("WhatsApp assistant")).not.toBeInTheDocument();
  },
);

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
    expect.objectContaining({ cache: "no-store" }),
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
