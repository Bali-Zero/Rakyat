import { describe, expect, it } from "vitest";
import {
  BROWSER_ZONES,
  asBrowserIn,
} from "@/app/(workspace)/clients/[id]/components/browserTimeZone.testutil";
import {
  formatDate,
  formatDateTime,
  formatDay,
  localeTagFor,
  wholeDayZone,
} from "./date";

describe("localeTagFor", () => {
  it("maps it to it-IT", () => {
    expect(localeTagFor("it")).toBe("it-IT");
  });

  it("maps en to en-US", () => {
    expect(localeTagFor("en")).toBe("en-US");
  });

  it("maps id to id-ID", () => {
    expect(localeTagFor("id")).toBe("id-ID");
  });

  it("maps fr to fr-FR and ru to ru-RU", () => {
    expect(localeTagFor("fr")).toBe("fr-FR");
    expect(localeTagFor("ru")).toBe("ru-RU");
  });

  it("maps null/undefined to undefined (browser default)", () => {
    expect(localeTagFor(null)).toBeUndefined();
    expect(localeTagFor(undefined)).toBeUndefined();
  });
});

describe("formatDate", () => {
  // An instant with its hour: it is written in the zone of the machine.
  const sample = "2026-03-25T09:30:00.000Z";

  it("returns empty string for null/undefined", () => {
    expect(formatDate(null, "en")).toBe("");
    expect(formatDate(undefined, "en")).toBe("");
  });

  it("returns empty string for an unparseable value", () => {
    expect(formatDate("not-a-date", "en")).toBe("");
  });

  it("matches Intl.DateTimeFormat for the mapped locale, with no options", () => {
    const date = new Date(sample);
    expect(formatDate(sample, "it")).toBe(
      new Intl.DateTimeFormat("it-IT").format(date),
    );
    expect(formatDate(sample, "id")).toBe(
      new Intl.DateTimeFormat("id-ID").format(date),
    );
  });

  it("passes an explicit options object through unchanged", () => {
    const date = new Date(sample);
    const options: Intl.DateTimeFormatOptions = {
      day: "numeric",
      month: "short",
      year: "numeric",
    };
    expect(formatDate(sample, "en", options)).toBe(
      new Intl.DateTimeFormat("en-US", options).format(date),
    );
  });

  it("accepts a Date instance directly", () => {
    const date = new Date(sample);
    expect(formatDate(date, "en")).toBe(
      new Intl.DateTimeFormat("en-US").format(date),
    );
  });
});

describe("the day of a document", () => {
  const long: Intl.DateTimeFormatOptions = {
    day: "numeric",
    month: "short",
    year: "numeric",
  };

  // What the API sends for a day with no hour.
  const DAYS = [
    "2027-01-01",
    "2027-01-01T00:00:00+00:00",
    "2027-01-01T00:00:00Z",
    "2027-01-01T00:00:00.000Z",
  ];

  it.each(BROWSER_ZONES.flatMap((tz) => DAYS.map((day) => [tz, day])))(
    "is the same day in %s for %s",
    (tz, day) => {
      expect(asBrowserIn(tz, () => formatDay(day, "en", long))).toBe(
        "Jan 1, 2027",
      );
      expect(asBrowserIn(tz, () => formatDay(day, "en"))).toBe("1/1/2027");
    },
  );

  it.each(BROWSER_ZONES)(
    "needs no word of the caller without an hour",
    (tz) => {
      expect(asBrowserIn(tz, () => formatDate("2027-01-01", "en", long))).toBe(
        "Jan 1, 2027",
      );
    },
  );

  it("keeps the day even when the caller names a zone", () => {
    const zone = { ...long, timeZone: "America/Los_Angeles" };
    expect(formatDate("2027-01-01", "en", zone)).toBe("Jan 1, 2027");
    expect(formatDay("2027-01-01T00:00:00+00:00", "en", zone)).toBe(
      "Jan 1, 2027",
    );
  });

  it("does not take a message of midnight UTC for a day", () => {
    const read = (tz: string) =>
      asBrowserIn(tz, () =>
        formatDate("2027-01-01T00:00:00+00:00", "en", long),
      );
    expect(read("America/Los_Angeles")).toBe("Dec 31, 2026");
    expect(read("Asia/Makassar")).toBe("Jan 1, 2027");
  });

  it("writes nothing for a day that is missing or cannot be read", () => {
    expect(formatDay(null, "en", long)).toBe("");
    expect(formatDay(undefined, "en", long)).toBe("");
    expect(formatDay("-", "en", long)).toBe("");
  });

  it("leaves an instant in the zone of the reader", () => {
    const sent = "2027-01-01T03:30:00+00:00";
    const read = (tz: string, value: string | Date) =>
      asBrowserIn(tz, () => formatDate(value, "en", long));
    expect(read("America/Los_Angeles", sent)).toBe("Dec 31, 2026");
    expect(read("Asia/Makassar", sent)).toBe("Jan 1, 2027");
    // Midnight in Bali is an instant too: it is still the day before in UTC.
    expect(read("Asia/Makassar", "2027-01-01T00:00:00+08:00")).toBe(
      "Jan 1, 2027",
    );
    expect(wholeDayZone("2027-01-01T00:00:00+08:00")).toEqual({});
    expect(wholeDayZone("2027-01-01T00:00:00")).toEqual({});
    expect(wholeDayZone(new Date(sent))).toEqual({});
    expect(wholeDayZone(null)).toEqual({});
  });
});

describe("formatDateTime", () => {
  const sample = "2026-03-25T14:30:00.000Z";

  it("returns empty string for null/undefined/unparseable input", () => {
    expect(formatDateTime(null, "en")).toBe("");
    expect(formatDateTime(undefined, "en")).toBe("");
    expect(formatDateTime("not-a-date", "en")).toBe("");
  });

  it("matches Date#toLocaleString for a null language (browser default)", () => {
    const date = new Date(sample);
    expect(formatDateTime(sample, null)).toBe(date.toLocaleString(undefined));
  });

  it("passes an explicit options object through unchanged", () => {
    const date = new Date(sample);
    const options: Intl.DateTimeFormatOptions = {
      hour: "2-digit",
      minute: "2-digit",
    };
    expect(formatDateTime(sample, "id", options)).toBe(
      new Intl.DateTimeFormat("id-ID", options).format(date),
    );
  });
});
