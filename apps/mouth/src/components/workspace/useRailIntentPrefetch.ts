"use client";

import { useCallback, useEffect, useRef } from "react";

/**
 * How long the pointer (or focus) has to rest on a rail item before its route
 * is prefetched. A sweep down the rail crosses each row in well under this, so
 * passing over 13 links on the way to the page costs nothing; a pointer that
 * stops on "Clients" is about to click it.
 */
export const RAIL_INTENT_DELAY_MS = 100;

// Hrefs already prefetched in this page session (one browser tab, until a
// full reload). Module scope on purpose: the desktop and the mobile rail are
// two AppSidebar instances, and an unmount/remount must not ask again.
const prefetchedHrefs = new Set<string>();

/** Forget what was prefetched. Only the tests need this. */
export function resetRailIntentPrefetch(): void {
  prefetchedHrefs.clear();
}

/**
 * Intent prefetch for the workspace rail: `schedule(href)` on pointer enter or
 * focus, `cancel()` on pointer leave or blur. After RAIL_INTENT_DELAY_MS the
 * route is prefetched once per href per session. Without `prefetch` (the
 * portal, or a layout that has not cleared its gate) both are no-ops.
 */
export function useRailIntentPrefetch(prefetch?: (href: string) => void) {
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const cancel = useCallback(() => {
    if (timer.current !== null) {
      clearTimeout(timer.current);
      timer.current = null;
    }
  }, []);

  const schedule = useCallback(
    (href: string) => {
      cancel();
      if (!prefetch || prefetchedHrefs.has(href)) return;
      timer.current = setTimeout(() => {
        timer.current = null;
        if (prefetchedHrefs.has(href)) return;
        prefetchedHrefs.add(href);
        prefetch(href);
      }, RAIL_INTENT_DELAY_MS);
    },
    [prefetch, cancel],
  );

  // A rail that goes away (mobile drawer closed, route change) leaves no
  // timer behind.
  useEffect(() => cancel, [cancel]);

  return { schedule, cancel };
}
