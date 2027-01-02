/**
 * Locale-aware date formatting for the portal.
 *
 * Portal surfaces used to hardcode `toLocaleDateString("en-US", ...)` in
 * ~20 call sites regardless of the client's saved language preference
 * (`useLanguage`, cookie `bz_lang`). This module is the single place that
 * maps a saved language to an IETF locale tag, so the choice a client
 * makes is actually honoured.
 */
import type { Language } from "@/lib/schemas/settings";

/**
 * Map a saved portal language to an IETF locale tag for `Intl`/
 * `toLocaleDateString`/`toLocaleString`.
 *
 * `null`/`undefined` (no saved preference yet) returns `undefined`,
 * which tells the `Intl` APIs to fall back to the browser's own locale
 * rather than guessing.
 */
export function localeTagFor(
  language: Language | null | undefined,
): string | undefined {
  switch (language) {
    case "it":
      return "it-IT";
    case "en":
      return "en-US";
    case "id":
      return "id-ID";
    case "fr":
      return "fr-FR";
    case "ru":
      return "ru-RU";
    default:
      return undefined;
  }
}

function toValidDate(value: string | Date | null | undefined): Date | null {
  if (value == null) return null;
  const date = value instanceof Date ? value : new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
}

/** A day with no hour. An instant always comes with one. */
const DAY = /^\d{4}-\d{2}-\d{2}$/;

/** The same day, or the midnight UTC the API writes for a due day. */
const DAY_OR_ITS_MIDNIGHT =
  /^\d{4}-\d{2}-\d{2}(T00:00(:00(\.0+)?)?(Z|\+00:?00))?$/;

/**
 * For a field that holds a DAY (an expiry, a due day, the day of a deed), never
 * for an instant: a message can be sent at midnight UTC too.
 *
 * That day is the same wherever it is read. JavaScript takes it as midnight UTC,
 * so a browser west of Greenwich writes the day before: these options, spread
 * LAST into the others, keep the day as it is.
 */
export function wholeDayZone(
  value: string | Date | null | undefined,
): Pick<Intl.DateTimeFormatOptions, "timeZone"> {
  return typeof value === "string" && DAY_OR_ITS_MIDNIGHT.test(value)
    ? { timeZone: "UTC" }
    : {};
}

/**
 * Locale-aware wrapper over `Date#toLocaleDateString`. A day with no hour is
 * written as that day, anything with an hour in the reader's zone: for a field
 * that is a day even when the API gives it an hour, use `formatDay`.
 * Returns `""` for `null`/`undefined`/unparseable input instead of the
 * native `"Invalid Date"` string.
 */
export function formatDate(
  value: string | Date | null | undefined,
  language: Language | null | undefined,
  options?: Intl.DateTimeFormatOptions,
): string {
  const date = toValidDate(value);
  if (!date) return "";
  return date.toLocaleDateString(localeTagFor(language), {
    ...options,
    ...(typeof value === "string" && DAY.test(value)
      ? { timeZone: "UTC" }
      : {}),
  });
}

/** `formatDate` for a field that holds a day: see `wholeDayZone`. */
export function formatDay(
  value: string | null | undefined,
  language: Language | null | undefined,
  options?: Intl.DateTimeFormatOptions,
): string {
  return formatDate(value, language, { ...options, ...wholeDayZone(value) });
}

/**
 * Locale-aware wrapper over `Date#toLocaleString`.
 * Returns `""` for `null`/`undefined`/unparseable input instead of the
 * native `"Invalid Date"` string.
 */
export function formatDateTime(
  value: string | Date | null | undefined,
  language: Language | null | undefined,
  options?: Intl.DateTimeFormatOptions,
): string {
  const date = toValidDate(value);
  if (!date) return "";
  return date.toLocaleString(localeTagFor(language), options);
}
