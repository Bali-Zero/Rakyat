import { vi } from "vitest";

/**
 * Runs `fn` as a browser whose local timezone is `tz`.
 *
 * Setting `process.env.TZ` inside a test worker does not move the zone the
 * worker's `Date` formats in, so a formatter that forgets its own `timeZone`
 * would still pass. This replaces `Date.prototype.toLocaleDateString` with
 * one that defaults to `tz` whenever the caller names no zone, which is what
 * a real browser does, and honours a zone the caller names. `getFullYear`
 * answers in `tz` too: the other getters do not.
 */
export function asBrowserIn<T>(tz: string, fn: () => T): T {
  const spy = moveBrowserTo(tz);
  try {
    return fn();
  } finally {
    spy.mockRestore();
  }
}

/** The same browser until `mockRestore()`, for a page that loads in steps. */
export function moveBrowserTo(tz: string) {
  const year = vi
    .spyOn(Date.prototype, "getFullYear")
    .mockImplementation(function (this: Date) {
      return Number(
        new Intl.DateTimeFormat("en-US", {
          timeZone: tz,
          year: "numeric",
        }).format(this),
      );
    });
  const day = vi
    .spyOn(Date.prototype, "toLocaleDateString")
    .mockImplementation(function (
      this: Date,
      locales?: Intl.LocalesArgument,
      options?: Intl.DateTimeFormatOptions,
    ) {
      return new Intl.DateTimeFormat(locales, {
        timeZone: tz,
        ...options,
      }).format(this);
    });
  return {
    mockRestore() {
      year.mockRestore();
      day.mockRestore();
    },
  };
}

/** The two zones the spec names, plus one far east. */
export const BROWSER_ZONES = [
  "America/Los_Angeles",
  "Asia/Makassar",
  "Pacific/Kiritimati",
] as const;
