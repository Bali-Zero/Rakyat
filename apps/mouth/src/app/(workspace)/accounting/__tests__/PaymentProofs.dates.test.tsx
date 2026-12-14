/**
 * The bank transfer search prints the first and last day of the bank movements exactly as received,
 * never through a Date: a Date read in the reader's zone shows the day before west of UTC.
 * A worker thread cannot change its own time zone, so this file watches what becomes a Date and how
 * a Date or Intl reads it. Everything is instrumented in vi.hoisted, before any import of this file,
 * so nothing the page takes or caches at load escapes; this file holds one test. Data is invented.
 */

import { act, render, screen, fireEvent, within } from "@testing-library/react";
import { vi, it, expect, afterAll } from "vitest";
import { PaymentProofs, type ProofRow } from "../_components/PaymentProofs";

const guard = vi.hoisted(() => {
  const Real = Date;
  const realParse = Real.parse;
  const realUTC = Real.UTC;
  const RealFormat = Intl.DateTimeFormat;
  const Format = RealFormat.prototype;
  const resolvedOptions = Format.resolvedOptions;
  const zoneOf = (format: Intl.DateTimeFormat) =>
    (
      Reflect.apply(
        resolvedOptions,
        format,
        [],
      ) as Intl.ResolvedDateTimeFormatOptions
    ).timeZone;
  const seen = {
    constructorCalls: [] as unknown[][],
    parseTexts: [] as string[],
    utcCalls: [] as Parameters<typeof Date.UTC>[],
    utcValues: [] as number[],
    setterCalls: [] as { name: string; args: unknown[] }[],
    zoneReads: [] as string[],
    intlCalls: [] as { zone: string; built: boolean; args: unknown[] }[],
  };
  const builtFrom = new WeakMap<object, unknown[]>();
  const builtFormats = new WeakSet<object>();
  const saved: [object, string, PropertyDescriptor][] = [];
  const replace = (target: object, name: string, by: PropertyDescriptor) => {
    saved.push([target, name, Object.getOwnPropertyDescriptor(target, name)!]);
    Object.defineProperty(target, name, { configurable: true, ...by });
  };

  const parse = (text: string) => {
    seen.parseTexts.push(text);
    return realParse(text);
  };
  const UTC = (...args: Parameters<typeof Real.UTC>) => {
    const v = realUTC(...args);
    seen.utcCalls.push(args);
    seen.utcValues.push(v);
    return v;
  };
  // The global Date is a Proxy of the real one, Date.prototype.constructor points at it, and parse and UTC are recorded on the real Date itself, so no path (a clone's constructor, the prototype chain, a property descriptor) leads to an unrecorded constructor, parse or UTC.
  const StubDate: DateConstructor = new Proxy(Real, {
    construct(target, args, newTarget) {
      const date = Reflect.construct(
        target,
        args,
        newTarget === StubDate ? target : newTarget,
      ) as Date;
      seen.constructorCalls.push(args);
      builtFrom.set(date, args);
      return date;
    },
    apply() {
      seen.zoneReads.push("Date()");
      return Reflect.apply(Real, undefined, []);
    },
  });
  // Formatters built after this point are the page's: a formatter built before it, or by the real constructor, may not format.
  const StubFormat = new Proxy(RealFormat, {
    construct(target, args, newTarget) {
      const format = Reflect.construct(
        target,
        args,
        newTarget === StubFormat ? target : newTarget,
      ) as object;
      builtFormats.add(format);
      return format;
    },
    apply(target, self, args) {
      const format = Reflect.apply(target, self, args) as object;
      builtFormats.add(format);
      return format;
    },
  });

  // Only these read a Date the same way in every zone.
  const zoneFree = new Set([
    "constructor",
    "getTime",
    "valueOf",
    "toISOString",
    "toJSON",
    "toUTCString",
    "toGMTString",
  ]);
  for (const name of Object.getOwnPropertyNames(Real.prototype)) {
    if (zoneFree.has(name) || name.startsWith("getUTC")) continue;
    const original = Real.prototype[name as keyof Date] as (
      this: Date,
      ...args: unknown[]
    ) => unknown;
    const setter = name.startsWith("set");
    replace(Real.prototype, name, {
      writable: true,
      value: function (this: Date, ...args: unknown[]) {
        if (setter) seen.setterCalls.push({ name, args });
        else seen.zoneReads.push(name);
        return Reflect.apply(original, this, args);
      },
    });
  }
  const boundFormat = Object.getOwnPropertyDescriptor(Format, "format")!.get!;
  replace(Format, "format", {
    get(this: Intl.DateTimeFormat) {
      const bound = boundFormat.call(this) as (date?: unknown) => string;
      const zone = zoneOf(this);
      const built = builtFormats.has(this);
      return (date?: unknown) => {
        seen.intlCalls.push({ zone, built, args: [date] });
        return bound(date);
      };
    },
  });
  for (const name of [
    "formatToParts",
    "formatRange",
    "formatRangeToParts",
  ] as const) {
    const original = Format[name] as (...args: unknown[]) => unknown;
    replace(Format, name, {
      writable: true,
      value: function (this: Intl.DateTimeFormat, ...args: unknown[]) {
        seen.intlCalls.push({
          zone: zoneOf(this),
          built: builtFormats.has(this),
          args,
        });
        return Reflect.apply(original, this, args);
      },
    });
  }
  replace(Real, "parse", { writable: true, value: parse });
  replace(Real, "UTC", { writable: true, value: UTC });
  replace(Real.prototype, "constructor", { writable: true, value: StubDate });
  replace(Intl, "DateTimeFormat", { writable: true, value: StubFormat });
  replace(globalThis, "Date", { writable: true, value: StubDate });

  const restore = () => {
    for (const [target, name, descriptor] of saved.reverse())
      Object.defineProperty(target, name, descriptor);
  };
  return { Real, realUTC, StubDate, seen, builtFrom, restore };
});

const { get, post, error } = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  error: vi.fn(),
}));
vi.mock("@/lib/api", () => ({
  api: {
    get,
    post,
    getBaseUrl: () => "https://api.example.invalid",
    getToken: () => "synthetic-token",
    getCsrfToken: () => "synthetic-csrf",
  },
}));
vi.mock("@/lib/logger", () => ({
  logger: { error, warn: error, info: error, debug: error },
}));

afterAll(() => {
  vi.unstubAllGlobals();
  guard.restore();
});

const proof: ProofRow = {
  id: 1,
  group: "Tax payments group",
  sender: "Sender A",
  posted_at: "2026-12-01T02:00:00+00:00",
  caption: [],
  has_file: true,
  file_type: "image",
  version: 2,
  link: null,
};
const span = (
  account: string,
  first_day: string | null,
  last_day: string | null,
) => ({ account, first_day, last_day });
// Days no other render of this file prints, so nothing cached can answer for them.
const spanRows = [
  span("PT BAYU BALI NOL", "2026-10-07", "2026-10-09"),
  span("PT BALI NOL IMPRESARIAT", "2026-11-02", null),
  span("PT BALI NOL KONSULTAN", null, "2026-12-06"),
];

// Anything done through Temporal never touches Date or Intl, a Date of another realm never meets these wrappers, and code that checks the reader's zone on purpose is sabotage, not a regression; the TZ=America/Los_Angeles mutant run proves the shift.
it("shows the days exactly as received, never through a Date", async () => {
  const { Real, realUTC, StubDate, seen, builtFrom } = guard;
  const toLink = [proof];
  const allowedPostedAt = new Set(toLink.map(({ posted_at }) => posted_at));
  const printedDays = spanRows
    .flatMap(({ first_day, last_day }) => [first_day, last_day])
    .filter((day): day is string => day !== null);
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({ ok: false, status: 404 })),
  );
  get.mockImplementation((path: string) => {
    if (path.endsWith("/movement-span")) return Promise.resolve(spanRows);
    if (path.includes("/credits?"))
      return Promise.resolve([
        { id: 1, day: "2026-12-02", amount_idr: 1500000, account: "Another" },
      ]);
    return Promise.resolve(path.endsWith("linked") ? [] : toLink);
  });

  expect(Date).toBe(StubDate);
  render(<PaymentProofs />);
  fireEvent.click(await screen.findByRole("button", { name: "Attach to…" }));
  const dialog = screen.getByRole("dialog");
  fireEvent.click(
    within(dialog).getByRole("button", { name: "Attach to a bank transfer" }),
  );
  await act(async () => {});
  expect(within(dialog).queryByTestId("proof-span")?.textContent).toBe(
    "Bank movements in Kita, first and last day: PT BAYU BALI NOL 2026-10-07 to 2026-10-09; " +
      "PT BALI NOL IMPRESARIAT from 2026-11-02; PT BALI NOL KONSULTAN to 2026-12-06",
  );

  const constructorStrings = seen.constructorCalls
    .flatMap((args) => args)
    .filter((value): value is string => typeof value === "string");
  const recordedStrings = [...constructorStrings, ...seen.parseTexts];
  for (const { posted_at } of toLink)
    expect(recordedStrings).toContain(posted_at);
  for (const text of recordedStrings)
    expect(allowedPostedAt.has(text)).toBe(true);
  for (const args of seen.constructorCalls) {
    expect(
      args.length === 0 ||
        (args.length === 1 &&
          ((typeof args[0] === "string" && allowedPostedAt.has(args[0])) ||
            (typeof args[0] === "number" && seen.utcValues.includes(args[0])))),
    ).toBe(true);
  }
  const windowDays = get.mock.calls
    .map(([path]) => path as string)
    .filter((path) => path.includes("/credits?"))
    .flatMap((path) => {
      const query = new URLSearchParams(path.split("?")[1]);
      return [query.get("day_from"), query.get("day_to")];
    });
  expect(windowDays.length).toBeGreaterThan(0);
  expect(windowDays.filter((day) => printedDays.includes(day!))).toEqual([]);
  for (const args of seen.utcCalls) {
    // around() alone calls Date.UTC, with year, month and day, for the days the page asks /credits for.
    expect(args).toHaveLength(3);
    const day = new Real(realUTC(...args)).toISOString().slice(0, 10);
    expect(windowDays).toContain(day);
  }
  expect(seen.setterCalls).toEqual([]);
  // Whatever a Date holds, reading it in the reader's zone is what shifts a day: no Date method may do it,
  expect(seen.zoneReads).toEqual([]);
  // and Intl may only read, in the fixed zone, a Date built from a proof's posted_at.
  expect(seen.intlCalls.length).toBeGreaterThan(0);
  for (const { zone, built, args } of seen.intlCalls) {
    expect(built).toBe(true);
    expect(zone).toBe("Asia/Makassar");
    for (const date of args) {
      expect(Object.getPrototypeOf(date)).toBe(Real.prototype);
      expect(typeof builtFrom.get(date as object)?.[0]).toBe("string");
    }
  }
});
