import { useLayoutEffect, useRef } from "react";

// The server pages a list by `offset` and counts it apart (`.../count`). These three small
// pieces are what every screen that loads "more" shares.

/** The label of the button that fetches the next page. */
export const LOAD_MORE = "Load more";

/** `have` plus the rows of `more` it does not hold yet (a row that moved between pages is kept once). */
export function appendUnique<T extends { id: number }>(
  have: T[],
  more: T[],
): T[] {
  const seen = new Set(have.map((r) => r.id));
  return [...have, ...more.filter((r) => !seen.has(r.id))];
}

/** Older rows are left out: by the total when it is known, else by the last answer being full. */
export const hasMore = (
  loaded: number,
  total: number | null,
  full: boolean,
): boolean => (total !== null ? loaded < total : full);

/** The total, or null when it could not be read: the screen then keeps the notice it had. */
export async function countOrNull(
  read: () => Promise<number>,
): Promise<number | null> {
  try {
    const n = await read();
    return typeof n === "number" ? n : null;
  } catch {
    return null;
  }
}

/**
 * A page answers for the list it was asked for only when the list is still the one it was asked
 * against: the same load (token) and the same number of rows held (offset). A refresh that
 * started, or a row that left, meanwhile makes the page stale.
 */
export const pageIsCurrent = (
  sent: { token: number; offset: number },
  now: { token: number; offset: number },
): boolean => sent.token === now.token && sent.offset === now.offset;

/**
 * Where focus goes after a Load more. A click creates ONE intent (the ids the page brought);
 * it is resolved in the commit that appends the page and is never kept for a later render.
 * Target: the first new row that is on screen NOW (a row the current search hides is not
 * mounted, so it is not in `rows`). Else the Load more button if it still exists, else
 * `fallback` (the search field, or the list's heading or container). Focus moves only when it
 * was on the button, on the page body or nowhere: a person who moved it elsewhere keeps it.
 * Rows and the heading carry tabIndex -1, so they can take focus without joining the tab order.
 */
export function useLoadMoreFocus() {
  const intent = useRef<number[] | null>(null);
  const rows = useRef(new Map<number, HTMLElement>());
  const button = useRef<HTMLElement | null>(null);
  const fallback = useRef<HTMLElement | null>(null);

  // runs inside every commit, so focus has moved before the new rows are painted or read;
  // the intent is cleared the first time it is seen
  useLayoutEffect(() => {
    const ids = intent.current;
    if (ids === null) return;
    intent.current = null;
    const active = document.activeElement;
    const free =
      active === null ||
      active === document.body ||
      (button.current !== null && active === button.current);
    if (!free) return;
    const id = ids.find((one) => rows.current.has(one));
    const target =
      (id !== undefined ? rows.current.get(id) : undefined) ??
      button.current ??
      fallback.current;
    target?.focus();
  });

  return {
    /** Called right before the page is appended: the ids it brought, in list order. */
    request: (ids: number[]) => {
      intent.current = ids;
    },
    /** Ref callback of a row that is on screen. */
    rowRef: (id: number) => (el: HTMLElement | null) => {
      if (el) rows.current.set(id, el);
      else rows.current.delete(id);
    },
    buttonRef: (el: HTMLElement | null) => {
      button.current = el;
    },
    fallbackRef: (el: HTMLElement | null) => {
      fallback.current = el;
    },
  };
}
