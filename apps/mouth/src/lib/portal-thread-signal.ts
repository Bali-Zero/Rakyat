/**
 * Same-tab signal: "open this client's portal thread".
 *
 * The team alert bell links to /clients/<id>?tab=overview#portal-messages.
 * When that overview is already the open page, the App Router soft-navigates
 * with history.pushState, which never fires "hashchange", so the vault card
 * could not see the hash arrive. The bell sends this window event on click
 * and the card of that client opens its whole thread. Arriving from another
 * page still works through the hash read on mount.
 */

export const OPEN_PORTAL_THREAD_EVENT = "bz:open-portal-thread";

export function requestPortalThread(clientId: number): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(
    new CustomEvent(OPEN_PORTAL_THREAD_EVENT, { detail: { clientId } }),
  );
}

/** The client the signal asks for, or null when the event is not one. */
export function portalThreadClientId(event: Event): number | null {
  const detail = (event as CustomEvent<{ clientId?: unknown }>).detail;
  return typeof detail?.clientId === "number" ? detail.clientId : null;
}
