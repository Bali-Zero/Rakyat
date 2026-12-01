import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { observeHrUpdates } from "./observe-hr-updates";

describe("observeHrUpdates", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    vi.clearAllTimers();
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("coalesces delivery changes during a request into one immediate follow-up", async () => {
    let finish!: () => void;
    const read = vi
      .fn()
      .mockImplementationOnce(
        () =>
          new Promise<void>((done) => {
            finish = done;
          }),
      )
      .mockResolvedValue(undefined);
    const stop = observeHrUpdates(read);
    try {
      window.dispatchEvent(new Event("kita:delivery-changed"));
      window.dispatchEvent(new Event("kita:delivery-changed"));
      expect(read).toHaveBeenCalledTimes(1);
      finish();
      await vi.advanceTimersByTimeAsync(1);
      expect(read).toHaveBeenCalledTimes(2);
      await vi.advanceTimersByTimeAsync(30_000);
      expect(read).toHaveBeenCalledTimes(3);
    } finally {
      stop();
    }
  });

  it("pauses offline, wakes on reconnect and drops a pending callback after cleanup", async () => {
    const online = vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    let finish!: () => void;
    const read = vi.fn(
      () =>
        new Promise<void>((done) => {
          finish = done;
        }),
    );
    const stop = observeHrUpdates(read);
    expect(read).not.toHaveBeenCalled();
    online.mockReturnValue(true);
    window.dispatchEvent(new Event("online"));
    expect(read).toHaveBeenCalledTimes(1);
    window.dispatchEvent(new Event("kita:delivery-changed"));
    stop();
    finish();
    await vi.advanceTimersByTimeAsync(60_000);
    window.dispatchEvent(new Event("focus"));
    expect(read).toHaveBeenCalledTimes(1);
  });
});
