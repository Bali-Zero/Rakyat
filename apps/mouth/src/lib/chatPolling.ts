import { useCallback, useEffect, useRef } from "react";

/**
 * Portal chat poll, both sides (client `portal/(authenticated)/chat` and the
 * team's `clients/[id]` PortalMessages). A message reaches the other side
 * within this many ms while the thread is open and the tab is visible.
 */
export const CHAT_POLL_VISIBLE_MS = 5000;

/**
 * Calls `callback` every `intervalMs` while `document.visibilityState` is
 * "visible". Hidden tab: the interval is cleared, no requests. Back to
 * visible: one call at once, then the cadence resumes.
 *
 * Never two calls at once: a tick that lands while the previous call is
 * still pending is skipped.
 *
 * Returns `refresh()` for an out-of-band fetch (e.g. after marking messages
 * read). It shares the same guard — if a call is pending it queues one
 * trailing call instead of running in parallel — and restarts the cadence,
 * so a fresh fetch is not followed by a redundant tick moments later.
 *
 * The callback owns its own error handling; a rejection is swallowed here so
 * a failed poll does not surface as an unhandled rejection.
 */
export function useVisiblePolling(
  callback: () => unknown,
  intervalMs: number,
): () => Promise<void> {
  const callbackRef = useRef(callback);
  useEffect(() => {
    callbackRef.current = callback;
  });

  const inFlightRef = useRef(false);
  const trailingRef = useRef(false);
  const restartRef = useRef<() => void>(() => {});

  const run = useCallback(async (queueIfBusy: boolean) => {
    if (inFlightRef.current) {
      if (queueIfBusy) trailingRef.current = true;
      return;
    }
    inFlightRef.current = true;
    try {
      do {
        trailingRef.current = false;
        try {
          await callbackRef.current();
        } catch {
          // see doc comment: the callback reports its own failures
        }
      } while (trailingRef.current);
    } finally {
      inFlightRef.current = false;
    }
  }, []);

  useEffect(() => {
    let timer: ReturnType<typeof setInterval> | undefined;
    const stop = () => {
      if (timer !== undefined) clearInterval(timer);
      timer = undefined;
    };
    const start = () => {
      stop();
      if (document.visibilityState === "visible") {
        timer = setInterval(() => void run(false), intervalMs);
      }
    };
    const onVisibilityChange = () => {
      if (document.visibilityState === "visible") {
        void run(false);
        start();
      } else {
        stop();
      }
    };

    restartRef.current = start;
    start();
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => {
      document.removeEventListener("visibilitychange", onVisibilityChange);
      stop();
      restartRef.current = () => {};
    };
  }, [intervalMs, run]);

  return useCallback(async () => {
    if (!inFlightRef.current) restartRef.current();
    await run(true);
  }, [run]);
}
