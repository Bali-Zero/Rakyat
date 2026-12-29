import { useLayoutEffect, useRef, type MouseEvent } from "react";

/**
 * Lets through only the clicks meant for what is on screen. The page can change under a finger:
 * the second click of a double one does nothing, nor does a click within a second of a change
 * of `place`, because it was meant for what was there before.
 */
export function useMeant(place: () => string | null) {
  const last = useRef<string | null>(null);
  const changedAt = useRef(0);
  useLayoutEffect(() => {
    const now = place();
    if (now !== null && now !== last.current)
      changedAt.current = performance.now();
    last.current = now;
  });
  return (act: () => void) => (click: MouseEvent) => {
    if (click.detail > 1 || performance.now() - changedAt.current < 1000)
      return;
    act();
  };
}
