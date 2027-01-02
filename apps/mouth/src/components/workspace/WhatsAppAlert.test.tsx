import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { notifySessionChanged } from "@/lib/auth/session-signal";
import { tokenFor } from "@/lib/auth/session-test-utils";
import { WhatsAppAlert } from "./WhatsAppAlert";

const reading = (status: string, ts = Date.now() / 1000) => ({
  ok: true,
  json: async () => ({
    channel: "whatsapp",
    ts,
    status,
    queue_depth: 0,
    last_event_seen_at: null,
  }),
});
const tick = async (ms: number) => {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
};

beforeEach(() => {
  vi.useFakeTimers();
  localStorage.setItem("auth_token", tokenFor("staff"));
});

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("shows a persistent alert within two minutes of a lost poll, then clears on recovery", async () => {
  let lastPoll = Date.now();
  const fetcher = vi.fn(async () =>
    reading(Date.now() - lastPoll > 90000 ? "fail" : "ok"),
  );
  vi.stubGlobal("fetch", fetcher);
  render(<WhatsAppAlert />);
  await tick(90000);
  expect(screen.queryByRole("alert")).toBeNull();
  await tick(30000);
  expect(screen.getByRole("alert")).toHaveTextContent(
    "replies may have stopped",
  );
  expect(screen.getByRole("link")).toHaveAttribute("href", "/bot");
  expect(fetcher).toHaveBeenCalledTimes(5);
  expect(fetcher).toHaveBeenCalledWith(
    "/api/channels/whatsapp/health",
    expect.objectContaining({ cache: "no-store" }),
  );
  await tick(30000);
  expect(screen.getByRole("alert")).toBeVisible();
  lastPoll = Date.now();
  await tick(30000);
  expect(screen.queryByRole("alert")).toBeNull();
});

it("distinguishes a stale reading or network error from a stopped worker", async () => {
  const fetcher = vi
    .fn()
    .mockResolvedValueOnce(reading("fail", 1))
    .mockRejectedValueOnce(new Error("network"))
    .mockImplementation(async () => reading("degraded"));
  vi.stubGlobal("fetch", fetcher);
  render(<WhatsAppAlert />);
  await tick(0);
  expect(screen.getByRole("alert")).toHaveTextContent("status unavailable");
  await tick(30000);
  expect(screen.getByRole("alert")).toHaveTextContent("status unavailable");
  await tick(30000);
  expect(screen.getByRole("alert")).toHaveTextContent("backing up");
});

it("does not let a late healthy response clear a newer warning", async () => {
  let finish!: (value: unknown) => void;
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            finish = resolve;
          }),
      )
      .mockImplementation(async () => reading("fail")),
  );
  render(<WhatsAppAlert />);
  await tick(8001);
  expect(screen.getByRole("alert")).toHaveTextContent("status unavailable");
  await tick(22000);
  expect(screen.getByRole("alert")).toHaveTextContent(
    "replies may have stopped",
  );
  await act(async () => finish(reading("ok")));
  expect(screen.getByRole("alert")).toHaveTextContent(
    "replies may have stopped",
  );
});

it("pauses when hidden, checks immediately on return and clears on logout", async () => {
  const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true);
  const fetcher = vi.fn(async () => reading("fail"));
  vi.stubGlobal("fetch", fetcher);
  render(<WhatsAppAlert />);
  await tick(90000);
  expect(fetcher).not.toHaveBeenCalled();
  hidden.mockReturnValue(false);
  await act(async () => {
    document.dispatchEvent(new Event("visibilitychange"));
  });
  expect(screen.getByRole("alert")).toBeVisible();
  localStorage.removeItem("auth_token");
  act(() => notifySessionChanged());
  await tick(60000);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(fetcher).toHaveBeenCalledTimes(1);
});

it("raises sticky page strips only while the warning occupies space", async () => {
  let status = "fail";
  const size = vi
    .spyOn(HTMLElement.prototype, "offsetHeight", "get")
    .mockReturnValue(80);
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => reading(status)),
  );
  render(
    <>
      <WhatsAppAlert />
      <main id="main-content" />
    </>,
  );
  await tick(0);
  const main = screen.getByRole("main");
  expect(screen.getByRole("alert")).toHaveClass("z-[25]");
  expect(main.style.getPropertyValue("--bz-header-height")).toContain("80px");
  size.mockReturnValue(60);
  status = "ok";
  await tick(30000);
  expect(main.style.getPropertyValue("--bz-header-height")).toBe("");
});
