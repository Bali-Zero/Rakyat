import { describe, expect, it } from "vitest";
import { runInSlices } from "./runInSlices";

const spin = (ms: number) => {
  const end = performance.now() + ms;
  while (performance.now() < end);
};

describe("runInSlices", () => {
  it("visits every item in order and lets timers run in between", async () => {
    const seen: number[] = [];
    let ticks = 0;
    const timer = setInterval(() => ticks++, 1);
    const done = await runInSlices(
      Array.from({ length: 60 }, (_, i) => i),
      (i) => {
        spin(1);
        seen.push(i);
      },
      () => false,
      5,
    );
    clearInterval(timer);
    expect(done).toBe(true);
    expect(seen).toEqual(Array.from({ length: 60 }, (_, i) => i));
    expect(ticks).toBeGreaterThan(2);
  });

  it("stops early when cancelled", async () => {
    let cancelled = false;
    let count = 0;
    setTimeout(() => (cancelled = true), 0);
    const done = await runInSlices(
      Array.from({ length: 500 }, (_, i) => i),
      () => {
        spin(1);
        count++;
      },
      () => cancelled,
      5,
    );
    expect(done).toBe(false);
    expect(count).toBeLessThan(500);
  });
});
