import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { readStuckView, useViewWatchdog } from "./useViewWatchdog";

const KEY = "test:viewPending";

function setHidden(hidden: boolean) {
  Object.defineProperty(document, "hidden", {
    configurable: true,
    get: () => hidden,
  });
  document.dispatchEvent(new Event("visibilitychange"));
}

function mount(view: string) {
  const onUnresponsive = vi.fn();
  const hook = renderHook(
    (props: { view: string }) =>
      useViewWatchdog({
        storageKey: KEY,
        view: props.view,
        safeView: "list",
        selfReporting: ["map"],
        onUnresponsive,
      }),
    { initialProps: { view } },
  );
  return { ...hook, onUnresponsive };
}

/** The clock moves on but no timer runs, as when the main thread is blocked. */
function block(ms: number) {
  const now = performance.now();
  vi.spyOn(performance, "now").mockReturnValue(now + ms);
}

describe("useViewWatchdog", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.useFakeTimers();
  });
  afterEach(() => {
    setHidden(false);
    vi.restoreAllMocks();
    vi.useRealTimers();
    Reflect.deleteProperty(document, "hidden");
  });

  it("falls back once when the map has not mounted after 5 s", () => {
    const { onUnresponsive } = mount("map");
    act(() => void vi.advanceTimersByTime(4500));
    expect(onUnresponsive).not.toHaveBeenCalled();
    act(() => void vi.advanceTimersByTime(500));
    expect(onUnresponsive).toHaveBeenCalledWith("map");
    act(() => void vi.advanceTimersByTime(20000));
    expect(onUnresponsive).toHaveBeenCalledTimes(1);
  });

  it("leaves a mounted map alone while it is still drawing", () => {
    const { result, onUnresponsive } = mount("map");
    act(() => result.current.reportMounted());
    act(() => void vi.advanceTimersByTime(30000));
    expect(onUnresponsive).not.toHaveBeenCalled();
    expect(readStuckView(KEY)).toBe("map");
  });

  it("clears the marker once the map has settled and stayed calm", () => {
    const { result, onUnresponsive } = mount("map");
    act(() => {
      result.current.reportMounted();
      result.current.reportSettled();
    });
    act(() => void vi.advanceTimersByTime(5500));
    expect(readStuckView(KEY)).toBeNull();
    expect(onUnresponsive).not.toHaveBeenCalled();
  });

  it.each(["map", "table", "kanban"])(
    "falls back when %s blocks the thread for 5 s",
    (view) => {
      const { result, onUnresponsive } = mount(view);
      act(() => result.current.reportMounted());
      act(() => void vi.advanceTimersByTime(1000));
      block(5000);
      act(() => void vi.advanceTimersToNextTimer());
      expect(onUnresponsive).toHaveBeenCalledWith(view);
    },
  );

  it("does not count time in a hidden tab", () => {
    const { onUnresponsive } = mount("map");
    setHidden(true);
    act(() => void vi.advanceTimersByTime(60000));
    setHidden(false);
    act(() => void vi.advanceTimersByTime(1000));
    expect(onUnresponsive).not.toHaveBeenCalled();
  });

  it("keeps the marker when a blocked page is left, not a responsive one", () => {
    mount("map");
    block(6000);
    window.dispatchEvent(new Event("pagehide"));
    expect(readStuckView(KEY)).toBe("map");
    vi.restoreAllMocks();
    window.dispatchEvent(new Event("pagehide"));
    expect(readStuckView(KEY)).toBeNull();
  });

  it("clears the marker when the visitor moves to the safe view", () => {
    const { rerender, onUnresponsive } = mount("map");
    rerender({ view: "list" });
    act(() => void vi.advanceTimersByTime(20000));
    expect(readStuckView(KEY)).toBeNull();
    expect(onUnresponsive).not.toHaveBeenCalled();
  });
});
