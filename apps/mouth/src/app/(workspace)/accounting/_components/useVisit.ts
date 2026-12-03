import { useLayoutEffect, useRef, useState } from "react";

/**
 * One visit is the uninterrupted time one state of the open transfer is on screen. The function
 * returned belongs to the render that asked for it and says whether that render's visit is the
 * one on screen now: a handler kept from an earlier visit asks it and does nothing.
 *
 * A visit ends when the key changes and when the component leaves the screen, and it never comes
 * back: the same key shown again later is another visit. Renders of one visit share it. "On
 * screen" follows the commit: the mark moves in a layout effect, never while rendering.
 */
export function useVisit(key: string | null): () => boolean {
  const [visit, setVisit] = useState({ key, turn: 0 });
  if (visit.key !== key) setVisit({ key, turn: visit.turn + 1 });
  const { turn } = visit;
  const onScreen = useRef<number | null>(null);
  useLayoutEffect(() => {
    onScreen.current = turn;
    return () => {
      onScreen.current = null;
    };
  }, [turn]);
  return () => onScreen.current === turn;
}
