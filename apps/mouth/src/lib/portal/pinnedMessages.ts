/**
 * Pinned chat messages — storage adapter.
 *
 * INTERIM: pins live in this browser's localStorage only (per device, not
 * visible to the Bali Zero team). The backend has no pin field yet
 * (portal.py SendMessageRequest / portal_messages). When
 * `POST /api/portal/messages/{id}/pin` and a `pinnedAt` field exist, replace
 * the body of load/save with API calls; the UI only talks to this module.
 */

const KEY = "bz.portal.chat.pinned.v1";
export const MAX_PINS = 3;

export interface PinnedRef {
  id: string;
  /** Snippet shown in the pinned bar; kept so it shows before history loads. */
  preview: string;
  pinnedAt: string;
}

export function loadPins(): PinnedRef[] {
  try {
    const raw = window.localStorage.getItem(KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter(
        (p): p is PinnedRef =>
          !!p && typeof p.id === "string" && typeof p.preview === "string",
      )
      .slice(0, MAX_PINS);
  } catch {
    return [];
  }
}

export function savePins(pins: PinnedRef[]): void {
  try {
    window.localStorage.setItem(KEY, JSON.stringify(pins.slice(0, MAX_PINS)));
  } catch {
    // Storage full or blocked (private mode): pins stay in memory only.
  }
}

/** Toggle a pin; newest first; oldest pin drops off past MAX_PINS, like WhatsApp. */
export function togglePin(
  pins: PinnedRef[],
  message: { id: string; content: string },
  now: Date = new Date(),
): PinnedRef[] {
  if (pins.some((p) => p.id === message.id)) {
    return pins.filter((p) => p.id !== message.id);
  }
  const preview = message.content.replace(/\s+/g, " ").trim().slice(0, 120);
  return [{ id: message.id, preview, pinnedAt: now.toISOString() }, ...pins].slice(
    0,
    MAX_PINS,
  );
}
