const RESUME_SCHEMA_VERSION = 1 as const;

export const VISA_ORACLE_RESUME_KEY = "visa-oracle:v2:resume:v1";
export const VISA_ORACLE_RESUME_TTL_MS = 2 * 60 * 60 * 1_000;

export interface ResumeEnvelope<TSnapshot> {
  schemaVersion: typeof RESUME_SCHEMA_VERSION;
  savedAtIso: string;
  expiresAtIso: string;
  snapshot: TSnapshot;
}

export interface LoadedInterviewResume<TSnapshot> {
  snapshot: TSnapshot;
  expiresAtIso: string;
}

export interface ResumeStoreOptions {
  storage?: Pick<Storage, "getItem" | "setItem" | "removeItem">;
  now?: Date;
  ttlMs?: number;
}

function browserStorage(): Storage | null {
  if (typeof window === "undefined") return null;
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

function resolveStorage(
  storage: ResumeStoreOptions["storage"],
): Pick<Storage, "getItem" | "setItem" | "removeItem"> | null {
  return storage ?? browserStorage();
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** The flow can capture its timestamp just before the shell reads its clock.
 * Older v1 envelopes use the latter for expiry. Neither clock can extend the
 * lifetime of the other. Untimed generic payloads use the envelope clock. */
function effectiveExpiry(
  snapshot: unknown,
  savedAt: number,
  expiresAt: number,
  now: number,
): number | null {
  let updatedAt = savedAt;
  if (isRecord(snapshot) && "updatedAtIso" in snapshot) {
    if (typeof snapshot.updatedAtIso !== "string") return null;
    updatedAt = Date.parse(snapshot.updatedAtIso);
  }
  if (
    ![updatedAt, savedAt, expiresAt, now].every(Number.isFinite) ||
    updatedAt > savedAt ||
    savedAt > now ||
    expiresAt - savedAt > VISA_ORACLE_RESUME_TTL_MS
  ) {
    return null;
  }
  const end = Math.min(expiresAt, updatedAt + VISA_ORACLE_RESUME_TTL_MS);
  // A positive lifetime can already have elapsed when the tab wakes up.
  return end > savedAt ? end : null;
}

function parseEnvelope(
  value: unknown,
  now: number,
  onExpired?: () => void,
): ResumeEnvelope<unknown> | null {
  if (!isRecord(value)) return null;
  if (value.schemaVersion !== RESUME_SCHEMA_VERSION) return null;
  if (typeof value.savedAtIso !== "string") return null;
  if (typeof value.expiresAtIso !== "string") return null;
  if (!Object.prototype.hasOwnProperty.call(value, "snapshot")) return null;

  const end = effectiveExpiry(
    value.snapshot,
    Date.parse(value.savedAtIso),
    Date.parse(value.expiresAtIso),
    now,
  );
  if (end === null) return null;
  if (end <= now) {
    onExpired?.();
    return null;
  }
  return {
    schemaVersion: RESUME_SCHEMA_VERSION,
    savedAtIso: value.savedAtIso,
    expiresAtIso: new Date(end).toISOString(),
    snapshot: value.snapshot,
  };
}

/**
 * Store only the already-minimized interview snapshot supplied by the flow.
 * The default is sessionStorage: cross-session persistence requires a separate,
 * explicit consented path and must never happen as an incidental default.
 */
export function saveInterviewResume<TSnapshot>(
  snapshot: TSnapshot,
  options: ResumeStoreOptions = {},
): boolean {
  const storage = resolveStorage(options.storage);
  if (!storage) return false;

  const now = options.now ?? new Date();
  const ttlMs = options.ttlMs ?? VISA_ORACLE_RESUME_TTL_MS;
  if (!Number.isSafeInteger(ttlMs) || ttlMs <= 0) return false;

  try {
    const savedAt = now.getTime();
    const end = effectiveExpiry(snapshot, savedAt, savedAt + ttlMs, savedAt);
    if (end === null) return false;
    const envelope: ResumeEnvelope<TSnapshot> = {
      schemaVersion: RESUME_SCHEMA_VERSION,
      savedAtIso: now.toISOString(),
      expiresAtIso: new Date(end).toISOString(),
      snapshot,
    };
    // A write can be dropped, or leave the previous answer behind.
    const expected = JSON.stringify(envelope);
    storage.setItem(VISA_ORACLE_RESUME_KEY, expected);
    return storage.getItem(VISA_ORACLE_RESUME_KEY) === expected;
  } catch {
    return false;
  }
}

/**
 * Load only a current envelope whose snapshot passes the flow-owned runtime
 * validator. Invalid, stale, or incompatible data is deleted fail-closed.
 */
export function loadInterviewResumeWithExpiry<TSnapshot>(
  validateSnapshot: (value: unknown) => TSnapshot | null,
  options: ResumeStoreOptions & { onExpired?: () => void } = {},
): LoadedInterviewResume<TSnapshot> | null {
  const storage = resolveStorage(options.storage);
  if (!storage) return null;

  try {
    const raw = storage.getItem(VISA_ORACLE_RESUME_KEY);
    if (raw === null) return null;

    const now = options.now?.getTime() ?? Date.now();
    const envelope = parseEnvelope(JSON.parse(raw), now, options.onExpired);
    if (envelope === null) {
      storage.removeItem(VISA_ORACLE_RESUME_KEY);
      return null;
    }

    const snapshot = validateSnapshot(envelope.snapshot);
    if (snapshot === null) {
      storage.removeItem(VISA_ORACLE_RESUME_KEY);
      return null;
    }
    return { snapshot, expiresAtIso: envelope.expiresAtIso };
  } catch {
    try {
      storage.removeItem(VISA_ORACLE_RESUME_KEY);
    } catch {
      // Storage may be disabled between the read and cleanup attempt.
    }
    return null;
  }
}

export function loadInterviewResume<TSnapshot>(
  validateSnapshot: (value: unknown) => TSnapshot | null,
  options: ResumeStoreOptions = {},
): TSnapshot | null {
  return (
    loadInterviewResumeWithExpiry(validateSnapshot, options)?.snapshot ?? null
  );
}

export interface ResumeCleanupOptions extends ResumeStoreOptions {
  onExpired?: (reason: "expired" | "interrupted") => void;
}

/**
 * Enforce the persisted expiry while the document stays mounted. Loading is
 * still expiry-checked independently, so background timer throttling cannot
 * revive stale data on the next read.
 */
export function scheduleInterviewResumeCleanup(
  expiresAtIso: string,
  options: ResumeCleanupOptions = {},
): () => void {
  const deadline = Date.parse(expiresAtIso);
  let expiresAt = deadline;
  const now = options.now?.getTime() ?? Date.now();
  let expired = now >= deadline;
  const finish = (reason: "expired" | "interrupted") => {
    clearInterviewResume(options);
    options.onExpired?.(reason);
  };
  // The caller schedules from its own save clock. The stored deadline can
  // be earlier when the snapshot was captured before that clock was read.
  try {
    const raw = resolveStorage(options.storage)?.getItem(
      VISA_ORACLE_RESUME_KEY,
    );
    const envelope =
      raw == null
        ? null
        : parseEnvelope(JSON.parse(raw), now, () => {
            expired = true;
          });
    expiresAt = envelope
      ? Math.min(deadline, Date.parse(envelope.expiresAtIso))
      : NaN;
  } catch {
    expiresAt = NaN;
  }
  if (
    !Number.isFinite(now) ||
    !Number.isFinite(expiresAt) ||
    expiresAt <= now ||
    expiresAt - now > VISA_ORACLE_RESUME_TTL_MS
  ) {
    finish(expired ? "expired" : "interrupted");
    return () => undefined;
  }

  const timer = setTimeout(() => finish("expired"), expiresAt - now);
  return () => clearTimeout(timer);
}

export function clearInterviewResume(options: ResumeStoreOptions = {}): void {
  const storage = resolveStorage(options.storage);
  if (!storage) return;
  try {
    storage.removeItem(VISA_ORACLE_RESUME_KEY);
  } catch {
    // Best-effort cleanup when browser storage is unavailable.
  }
}
