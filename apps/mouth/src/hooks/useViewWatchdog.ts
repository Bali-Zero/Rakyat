import { useCallback, useEffect, useRef } from "react";
import { safeStorage } from "@/lib/utils/storage";

/**
 * Falls back to a safe view when a heavy one stops responding.
 *
 * A plain setTimeout cannot do this alone: while the main thread is blocked no
 * timer fires, and a tab the visitor has to kill never runs one at all. So
 * there are three nets:
 *  1. the view has not mounted after `timeoutMs` of visible time;
 *  2. two ticks landed `timeoutMs` or more apart, so the thread was blocked;
 *  3. a marker, written before the view loads and removed once it is calm, is
 *     still there on the next page load — see `readStuckView`.
 */

export const VIEW_TIMEOUT_MS = 5000;
const TICK_MS = 500;

/** The view that never became calm on the previous load. Reads only. */
export function readStuckView(key: string): string | null {
  return safeStorage.getItem(key);
}

export function markViewPending(key: string, view: string): void {
  safeStorage.setItem(key, view);
}

interface Options {
  /** Storage key of the pending marker. */
  storageKey: string;
  view: string;
  /** The view to fall back to. It is never watched. */
  safeView: string;
  /** Views that report their own progress through the returned callbacks. */
  selfReporting: readonly string[];
  onUnresponsive: (view: string) => void;
  timeoutMs?: number;
}

export function useViewWatchdog({
  storageKey,
  view,
  safeView,
  selfReporting,
  onUnresponsive,
  timeoutMs = VIEW_TIMEOUT_MS,
}: Options) {
  const mounted = useRef(false);
  const settled = useRef(false);
  const callback = useRef(onUnresponsive);
  useEffect(() => {
    callback.current = onUnresponsive;
  }, [onUnresponsive]);

  const reportsItself = selfReporting.includes(view);

  useEffect(() => {
    if (view === safeView) {
      safeStorage.removeItem(storageKey);
      return;
    }

    markViewPending(storageKey, view);
    // An ordinary view is in the DOM by the time this effect runs.
    mounted.current = !reportsItself;
    settled.current = !reportsItself;

    let last = performance.now();
    let waited = 0;
    let calm = 0;

    const stop = () => {
      clearInterval(interval);
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("pagehide", onPageHide);
    };
    const finish = () => {
      stop();
      safeStorage.removeItem(storageKey);
    };
    // Browsers throttle timers in a hidden tab; that is not a freeze.
    const onVisibility = () => {
      last = performance.now();
    };
    // Leaving a responsive page is not a freeze; leaving a blocked one is.
    const onPageHide = () => {
      if (performance.now() - last < timeoutMs) finish();
    };
    const interval = setInterval(() => {
      const now = performance.now();
      const gap = now - last;
      last = now;
      if (document.hidden) return;

      waited += gap;
      const blocked = gap >= timeoutMs;
      if (blocked || (!mounted.current && waited >= timeoutMs)) {
        finish();
        callback.current(view);
        return;
      }
      calm = settled.current ? calm + gap : 0;
      if (calm >= timeoutMs) finish();
    }, TICK_MS);
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("pagehide", onPageHide);

    return finish;
  }, [view, safeView, storageKey, timeoutMs, reportsItself]);

  const reportMounted = useCallback(() => {
    mounted.current = true;
  }, []);
  const reportSettled = useCallback(() => {
    settled.current = true;
  }, []);
  return { reportMounted, reportSettled };
}
