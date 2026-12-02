import { act, renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useWriteLock } from "../_components/useWriteLock";

describe("the shared write lock", () => {
  it("refuses a second action in the same tick, and accepts it after the first finishes", async () => {
    const h = renderHook(() => useWriteLock());
    const lock = h.result.current;
    let finish!: () => void;
    const next = vi.fn(async () => {});
    expect(lock.isFree()).toBe(true);
    let first!: Promise<boolean>;
    let second!: Promise<boolean>;
    act(() => {
      first = lock.runWrite(
        () =>
          new Promise<void>((resolve) => {
            finish = resolve;
          }),
      );
      second = lock.runWrite(next);
    });
    expect(h.result.current.locked).toBe(true);
    expect(lock.isFree()).toBe(false);
    expect(await second).toBe(false);
    expect(next).not.toHaveBeenCalled();
    await act(async () => {
      finish();
      expect(await first).toBe(true);
    });
    expect(h.result.current.locked).toBe(false);
    await act(async () => {
      expect(await lock.runWrite(next)).toBe(true);
    });
    expect(next).toHaveBeenCalledOnce();
  });
  it.each([
    () => {
      throw new Error("failed");
    },
    () => Promise.reject(new Error("failed")),
  ])("releases on a thrown or rejected write", async (write) => {
    const h = renderHook(() => useWriteLock());
    await act(async () => {
      await expect(h.result.current.runWrite(write)).rejects.toThrow("failed");
    });
    expect(h.result.current.isFree()).toBe(true);
    expect(h.result.current.locked).toBe(false);
  });
});
