/**
 * useVisiblePolling — guard for the portal chat poll (both sides).
 *
 * Before 2026-12-03 both threads polled every 30 s with a bare setInterval
 * that kept running in a hidden tab. The contract pinned here:
 *   - visible tab: one call every CHAT_POLL_VISIBLE_MS;
 *   - hidden tab: no calls at all (positive control: the same window while
 *     visible does produce calls, so "0" is not a dead timer);
 *   - back to visible: exactly one call at once, then the cadence resumes;
 *   - a call still in flight is never stacked by the next tick;
 *   - refresh() runs now, shares the guard, and restarts the cadence.
 */
import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CHAT_POLL_VISIBLE_MS, useVisiblePolling } from "./chatPolling";

let visibility: DocumentVisibilityState = "visible";

const setVisibility = async (state: DocumentVisibilityState) => {
  visibility = state;
  await act(async () => {
    document.dispatchEvent(new Event("visibilitychange"));
  });
};

const advance = async (ms: number) => {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
};

beforeEach(() => {
  vi.useFakeTimers();
  visibility = "visible";
  vi.spyOn(document, "visibilityState", "get").mockImplementation(
    () => visibility,
  );
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("useVisiblePolling", () => {
  it("polls every CHAT_POLL_VISIBLE_MS while the tab is visible", async () => {
    expect(CHAT_POLL_VISIBLE_MS).toBeLessThanOrEqual(5000);
    const callback = vi.fn();
    renderHook(() => useVisiblePolling(callback, CHAT_POLL_VISIBLE_MS));

    await advance(CHAT_POLL_VISIBLE_MS - 1);
    expect(callback).not.toHaveBeenCalled();
    await advance(1);
    expect(callback).toHaveBeenCalledTimes(1);
    await advance(CHAT_POLL_VISIBLE_MS);
    expect(callback).toHaveBeenCalledTimes(2);
  });

  it("makes no calls while hidden; the same 30 s while visible does", async () => {
    // Positive control first: 30 s visible produces calls.
    const visibleCallback = vi.fn();
    const visibleHook = renderHook(() =>
      useVisiblePolling(visibleCallback, CHAT_POLL_VISIBLE_MS),
    );
    await advance(30_000);
    expect(visibleCallback.mock.calls.length).toBeGreaterThanOrEqual(1);
    visibleHook.unmount();

    // Hidden from mount: nothing in 30 s.
    visibility = "hidden";
    const hiddenCallback = vi.fn();
    renderHook(() => useVisiblePolling(hiddenCallback, CHAT_POLL_VISIBLE_MS));
    await advance(30_000);
    expect(hiddenCallback).not.toHaveBeenCalled();
  });

  it("stops when the tab is hidden mid-session", async () => {
    const callback = vi.fn();
    renderHook(() => useVisiblePolling(callback, CHAT_POLL_VISIBLE_MS));
    await advance(CHAT_POLL_VISIBLE_MS);
    expect(callback).toHaveBeenCalledTimes(1);

    await setVisibility("hidden");
    await advance(30_000);
    expect(callback).toHaveBeenCalledTimes(1);
  });

  it("calls exactly once on return to visible, then resumes the cadence", async () => {
    visibility = "hidden";
    const callback = vi.fn();
    renderHook(() => useVisiblePolling(callback, CHAT_POLL_VISIBLE_MS));
    await advance(30_000);
    expect(callback).not.toHaveBeenCalled();

    await setVisibility("visible");
    expect(callback).toHaveBeenCalledTimes(1);
    await advance(CHAT_POLL_VISIBLE_MS - 1);
    expect(callback).toHaveBeenCalledTimes(1);
    await advance(1);
    expect(callback).toHaveBeenCalledTimes(2);
  });

  it("skips ticks while the previous call is still in flight", async () => {
    let resolve: () => void = () => {};
    const callback = vi.fn(
      () =>
        new Promise<void>((r) => {
          resolve = r;
        }),
    );
    renderHook(() => useVisiblePolling(callback, CHAT_POLL_VISIBLE_MS));

    await advance(CHAT_POLL_VISIBLE_MS);
    expect(callback).toHaveBeenCalledTimes(1);
    // Three more ticks pass while the first call hangs: none stack.
    await advance(CHAT_POLL_VISIBLE_MS * 3);
    expect(callback).toHaveBeenCalledTimes(1);
    // A tab coming back mid-flight does not stack either.
    await setVisibility("hidden");
    await setVisibility("visible");
    expect(callback).toHaveBeenCalledTimes(1);

    await act(async () => {
      resolve();
    });
    await advance(CHAT_POLL_VISIBLE_MS);
    expect(callback).toHaveBeenCalledTimes(2);
  });

  it("refresh() runs now, restarts the cadence, and queues once if busy", async () => {
    let resolve: () => void = () => {};
    const callback = vi.fn(
      () =>
        new Promise<void>((r) => {
          resolve = r;
        }),
    );
    const { result } = renderHook(() =>
      useVisiblePolling(callback, CHAT_POLL_VISIBLE_MS),
    );

    await advance(CHAT_POLL_VISIBLE_MS - 1000);
    await act(async () => {
      void result.current();
    });
    expect(callback).toHaveBeenCalledTimes(1);

    // Two refreshes while busy collapse into one trailing call, never parallel.
    await act(async () => {
      void result.current();
      void result.current();
    });
    expect(callback).toHaveBeenCalledTimes(1);
    await act(async () => {
      resolve();
    });
    expect(callback).toHaveBeenCalledTimes(2);
    await act(async () => {
      resolve();
    });

    // The cadence restarted at the first refresh: the old tick slot is gone.
    await advance(1000);
    expect(callback).toHaveBeenCalledTimes(2);
  });

  it("clears its interval and listener on unmount", async () => {
    const callback = vi.fn();
    const { unmount } = renderHook(() =>
      useVisiblePolling(callback, CHAT_POLL_VISIBLE_MS),
    );
    unmount();
    await advance(30_000);
    await setVisibility("hidden");
    await setVisibility("visible");
    expect(callback).not.toHaveBeenCalled();
  });
});
