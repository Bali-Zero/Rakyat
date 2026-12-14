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
 * Ref callback of a row: the row `want` names takes focus once, when it mounts. A Load more
 * button that disappears with the last page would otherwise leave focus on the page body.
 * The row carries tabIndex -1, so it can take focus without joining the tab order.
 */
export function takeFocus(
  el: HTMLElement | null,
  id: number,
  want: { current: number | null },
): void {
  if (el && want.current === id) {
    want.current = null;
    el.focus();
  }
}
