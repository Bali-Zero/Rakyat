import { useLayoutEffect, useRef, useState } from "react";

/**
 * One visit is the uninterrupted time one state of the open transfer is on screen. The function
 * returned belongs to the render that asked for it and says whether that render's visit is the
 * one on screen now: a handler kept from an earlier visit asks it and does nothing.
 *
 * A visit ends when the key changes and when React takes the component off the screen: unmounted,
 * or hidden with its state kept (a Suspense fallback, an Activity). Shown again, with the same key
 * or not, is another visit. Renders of one visit share it. "On screen" follows the commit: the
 * mark moves in a layout effect, never while rendering.
 */
export function useVisit(key: string | null): () => boolean {
  const [visit, setVisit] = useState({ key, turn: 0 });
  // The key changed: this render already belongs to the next turn.
  const mine = visit.key === key ? visit : { key, turn: visit.turn + 1 };
  if (mine !== visit) setVisit(mine);
  const { turn } = mine;
  const onScreen = useRef<number | null>(null);
  // The last turn that left the screen. A turn that left is not marked again: shown again after
  // being hidden, the component turns instead, and the handlers it renders then are a new visit's.
  const left = useRef(-1);
  useLayoutEffect(() => {
    if (left.current >= turn) {
      setVisit((shown) => ({ key: shown.key, turn: shown.turn + 1 }));
      return;
    }
    onScreen.current = turn;
    return () => {
      onScreen.current = null;
      left.current = turn;
    };
  }, [turn]);
  return () => onScreen.current === turn;
}
