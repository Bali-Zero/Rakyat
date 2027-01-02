import { afterEach, describe, expect, it, vi } from "vitest";
import {
  VISA_ORACLE_RESUME_KEY,
  VISA_ORACLE_RESUME_TTL_MS,
  clearInterviewResume,
  loadInterviewResume,
  loadInterviewResumeWithExpiry,
  saveInterviewResume,
  scheduleInterviewResumeCleanup,
} from "./resume-store";

function memoryStorage() {
  const values = new Map<string, string>();
  return {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => values.set(key, value),
    removeItem: (key: string) => values.delete(key),
    values,
  };
}

const NOW = new Date("2026-08-03T10:00:00.000Z");
const TTL = VISA_ORACLE_RESUME_TTL_MS;
const iso = (delta: number) => new Date(NOW.getTime() + delta).toISOString();

afterEach(() => vi.useRealTimers());

describe("Visa Oracle resume store", () => {
  it("defaults to short-lived session storage and never writes local storage", () => {
    window.sessionStorage.clear();
    window.localStorage.clear();

    expect(saveInterviewResume({ facts: { category: "work" } })).toBe(true);
    expect(
      window.sessionStorage.getItem(VISA_ORACLE_RESUME_KEY),
    ).not.toBeNull();
    expect(window.localStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();

    clearInterviewResume();
    expect(window.sessionStorage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
  });

  it("persists a versioned snapshot and restores it through a validator", () => {
    const storage = memoryStorage();
    const snapshot = {
      schemaVersion: 1,
      attempt: 2,
      facts: { category: "work" },
    };

    expect(
      saveInterviewResume(snapshot, { storage, now: NOW, ttlMs: 5_000 }),
    ).toBe(true);

    const raw = JSON.parse(storage.values.get(VISA_ORACLE_RESUME_KEY) ?? "{}");
    expect(raw).toMatchObject({
      schemaVersion: 1,
      savedAtIso: NOW.toISOString(),
      snapshot,
    });

    expect(
      loadInterviewResume(
        (value) =>
          typeof value === "object" && value !== null
            ? (value as typeof snapshot)
            : null,
        { storage, now: new Date(NOW.getTime() + 1_000) },
      ),
    ).toEqual(snapshot);
    expect(
      loadInterviewResumeWithExpiry((value) => value as typeof snapshot, {
        storage,
        now: new Date(NOW.getTime() + 1_000),
      }),
    ).toEqual({
      snapshot,
      expiresAtIso: new Date(NOW.getTime() + 5_000).toISOString(),
    });
  });

  it("refuses a saved indicator when the browser drops the write", () => {
    const storage = { ...memoryStorage(), setItem: vi.fn() };
    expect(saveInterviewResume({ facts: {} }, { storage, now: NOW })).toBe(
      false,
    );
  });

  it("reports a shorter deadline already reached when scheduling", () => {
    const storage = memoryStorage();
    saveInterviewResume({ facts: {} }, { storage, now: NOW, ttlMs: 100 });
    const onExpired = vi.fn();
    scheduleInterviewResumeCleanup(iso(1000), {
      storage,
      now: new Date(iso(100)),
      onExpired,
    })();
    expect(onExpired).toHaveBeenCalledExactlyOnceWith("expired");
    expect(storage.values.has(VISA_ORACLE_RESUME_KEY)).toBe(false);
  });

  it("reports a missing draft immediately instead of waiting for the timer", () => {
    const storage = memoryStorage();
    const onExpired = vi.fn();
    const cancel = scheduleInterviewResumeCleanup(iso(1000), {
      storage,
      now: NOW,
      onExpired,
    });
    cancel();
    expect(onExpired).toHaveBeenCalledWith("interrupted");
  });

  it("deletes the snapshot at its wall-clock expiry while the tab remains open", () => {
    vi.useFakeTimers();
    vi.setSystemTime(NOW);
    const storage = memoryStorage();
    saveInterviewResume({ facts: {} }, { storage, now: NOW, ttlMs: 1_000 });
    const onExpired = vi.fn();
    const cancel = scheduleInterviewResumeCleanup(
      new Date(NOW.getTime() + 1_000).toISOString(),
      { storage, onExpired },
    );

    vi.advanceTimersByTime(999);
    expect(storage.values.has(VISA_ORACLE_RESUME_KEY)).toBe(true);
    vi.advanceTimersByTime(1);
    expect(storage.values.has(VISA_ORACLE_RESUME_KEY)).toBe(false);
    expect(onExpired).toHaveBeenCalledOnce();
    expect(onExpired).toHaveBeenCalledWith("expired");
    cancel();
  });

  it("deletes expired, malformed, and flow-invalid data", () => {
    const storage = memoryStorage();
    saveInterviewResume({ facts: {} }, { storage, now: NOW, ttlMs: 1_000 });

    expect(
      loadInterviewResume(() => ({ facts: {} }), {
        storage,
        now: new Date(NOW.getTime() + 1_001),
      }),
    ).toBeNull();
    expect(storage.values.has(VISA_ORACLE_RESUME_KEY)).toBe(false);

    storage.values.set(VISA_ORACLE_RESUME_KEY, "not-json");
    expect(
      loadInterviewResume(() => ({ facts: {} }), { storage, now: NOW }),
    ).toBeNull();
    expect(storage.values.has(VISA_ORACLE_RESUME_KEY)).toBe(false);

    saveInterviewResume({ facts: { smuggled: true } }, { storage, now: NOW });
    expect(loadInterviewResume(() => null, { storage, now: NOW })).toBeNull();
    expect(storage.values.has(VISA_ORACLE_RESUME_KEY)).toBe(false);
  });

  it.each([
    ["future envelope", 1, 0, TTL],
    ["future snapshot", 0, 1, TTL],
    ["snapshot after its envelope", -2, -1, 20],
    ["stale snapshot in a recent envelope", 0, -TTL, 10],
    ["future envelope and snapshot", 1, 1, TTL + 1],
    ["overlong lifetime", 0, 0, TTL + 1],
    ["overlong lifetime with little time left", -TTL + 1, -TTL + 1, 2],
    ["expired at this millisecond", -TTL, -TTL, 0],
    ["zero lifetime", 0, 0, 0],
  ] as const)("removes %s before replay", (_, saved, updated, expires) => {
    const storage = memoryStorage();
    storage.setItem(
      VISA_ORACLE_RESUME_KEY,
      JSON.stringify({
        schemaVersion: 1,
        savedAtIso: iso(saved),
        expiresAtIso: iso(expires),
        snapshot: { updatedAtIso: iso(updated) },
      }),
    );
    const validate = vi.fn((value: unknown) => value);
    expect(loadInterviewResume(validate, { storage, now: NOW })).toBeNull();
    expect(validate).not.toHaveBeenCalled();
    expect(storage.getItem(VISA_ORACLE_RESUME_KEY)).toBeNull();
  });

  it.each([TTL + 1, 0, -1, 0.1, NaN, Infinity])(
    "refuses to write an invalid lifetime of %s ms",
    (ttlMs) => {
      const storage = memoryStorage();
      expect(saveInterviewResume({}, { storage, now: NOW, ttlMs })).toBe(false);
      expect(storage.values.size).toBe(0);
    },
  );

  it.each([iso(1), iso(-TTL), "invalid", null])(
    "refuses to wrap an unusable snapshot timestamp %s",
    (updatedAtIso) => {
      const storage = memoryStorage();
      expect(saveInterviewResume({ updatedAtIso }, { storage, now: NOW })).toBe(
        false,
      );
      expect(storage.values.size).toBe(0);
    },
  );

  it("fails closed for an invalid clock without throwing", () => {
    const storage = memoryStorage();
    const now = new Date(NaN);
    expect(saveInterviewResume({}, { storage, now })).toBe(false);
    expect(saveInterviewResume({}, { storage, now: NOW })).toBe(true);
    expect(loadInterviewResume((value) => value, { storage, now })).toBeNull();
    expect(storage.values.size).toBe(0);
  });

  it("honours the earlier deadline of a v1 snapshot written before its envelope", () => {
    const storage = memoryStorage();
    const snapshot = { updatedAtIso: iso(-1) };
    const raw = JSON.stringify({
      schemaVersion: 1,
      savedAtIso: iso(0),
      expiresAtIso: iso(TTL),
      snapshot,
    });
    storage.setItem(VISA_ORACLE_RESUME_KEY, raw);
    const read = (offset: number) =>
      loadInterviewResumeWithExpiry((value) => value, {
        storage,
        now: new Date(iso(offset)),
      });
    expect(read(TTL - 2)).toEqual({ snapshot, expiresAtIso: iso(TTL - 1) });
    expect(storage.getItem(VISA_ORACLE_RESUME_KEY)).toBe(raw);
    expect(read(TTL - 1)).toBeNull();
    expect(storage.values.size).toBe(0);
  });

  it("bounds persistence and cleanup when the two clock reads differ", () => {
    vi.useFakeTimers();
    vi.setSystemTime(NOW);
    const storage = memoryStorage();
    const snapshot = { updatedAtIso: iso(-5) };
    expect(saveInterviewResume(snapshot, { storage, now: NOW })).toBe(true);
    const raw = JSON.parse(storage.getItem(VISA_ORACLE_RESUME_KEY)!);
    expect(raw.expiresAtIso).toBe(iso(TTL - 5));
    const onExpired = vi.fn();
    const cancel = scheduleInterviewResumeCleanup(iso(TTL), {
      storage,
      onExpired,
    });
    vi.advanceTimersByTime(TTL - 6);
    expect(storage.values.size).toBe(1);
    vi.advanceTimersByTime(1);
    expect(storage.values.size).toBe(0);
    expect(onExpired).toHaveBeenCalledOnce();
    cancel();
  });

  it("keeps an explicitly shorter lifetime and never extends it on read", () => {
    const storage = memoryStorage();
    const snapshot = { updatedAtIso: iso(-5) };
    expect(saveInterviewResume(snapshot, { storage, now: NOW, ttlMs: 1 })).toBe(
      true,
    );
    expect(
      loadInterviewResumeWithExpiry((value) => value, { storage, now: NOW }),
    ).toEqual({ snapshot, expiresAtIso: iso(1) });
    expect(
      loadInterviewResume((value) => value, { storage, now: new Date(iso(1)) }),
    ).toBeNull();
    expect(storage.values.size).toBe(0);
  });

  it("rejects stale data even if storage denies erasure", () => {
    const storage = memoryStorage();
    expect(saveInterviewResume({}, { storage, now: NOW })).toBe(true);
    storage.removeItem = vi.fn(() => {
      throw new Error("blocked");
    });
    expect(
      loadInterviewResume((value) => value, {
        storage,
        now: new Date(iso(TTL)),
      }),
    ).toBeNull();
    expect(storage.removeItem).toHaveBeenCalled();
    expect(storage.values.size).toBe(1);
  });

  it("fails closed when storage throws", () => {
    const storage = {
      getItem: vi.fn(() => {
        throw new Error("blocked");
      }),
      setItem: vi.fn(() => {
        throw new Error("quota");
      }),
      removeItem: vi.fn(() => {
        throw new Error("blocked");
      }),
    };

    expect(saveInterviewResume({}, { storage, now: NOW })).toBe(false);
    expect(loadInterviewResume(() => ({}), { storage, now: NOW })).toBeNull();
    expect(() => clearInterviewResume({ storage })).not.toThrow();
  });
});
