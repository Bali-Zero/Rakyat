/**
 * What the bank transfer search says: why a proof has no amount, which bank movements are in Kita,
 * what an empty or a cut answer means, and how a typed amount is read. Data is invented.
 */

import {
  act,
  cleanup,
  render,
  screen,
  fireEvent,
  within,
} from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import { PaymentProofs, type ProofRow } from "../_components/PaymentProofs";

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", () => ({
  api: {
    get,
    post,
    getBaseUrl: () => "https://api.example.invalid",
    getToken: () => "synthetic-token",
    getCsrfToken: () => "synthetic-csrf",
  },
}));
vi.mock("@/lib/logger");

const BASE = "/api/crm/accounting/payment-proofs";
const DAYS = "/credits?day_from=2026-11-28&day_to=2026-12-04";
const NOT_READ =
  "The amount on this proof was not read. Read it on the proof. You can type it in rupiah to search the bank statements in Kita; for a transfer in another currency search without an amount; a cash receipt is attached to the invoice.";
const NO_FILE =
  "The file of this proof is not in Kita yet, so its amount cannot be shown.";
const EMPTY_AMOUNT =
  "Nothing of this amount in the bank statements in Kita for these days.";
const EMPTY_DAYS = "Nothing in the bank statements in Kita for these days.";
const UNKNOWN = "Some statements may not be in Kita.";
const FIRST_50 =
  "Only the latest 50 are shown; there may be more in these days. Searching an amount narrows the list.";
const FIRST_50_OF_AMOUNT =
  "Only the latest 50 of this amount are shown; there may be more in these days.";
const CENTS = "Type the amount in whole rupiah.";

const span = (
  account: string,
  first_day: string | null,
  last_day: string | null,
) => ({ account, first_day, last_day });
const SPAN = [
  span("PT BAYU BALI NOL", "2026-10-01", "2026-12-01"),
  span("PT BALI NOL IMPRESARIAT", "2026-11-01", "2026-11-30"),
  span("CV BAYU SANTERO", null, null),
  span("PT BALI NOL KONSULTAN", "2026-12-01", "2026-12-01"),
  span("Unassigned bank account", "2026-09-01", "2026-09-30"),
  span("Unassigned bank account", "2026-08-01", "2026-08-31"),
];
const LINE =
  "Bank movements in Kita, first and last day: " +
  "PT BAYU BALI NOL 2026-10-01 to 2026-12-01; " +
  "PT BALI NOL IMPRESARIAT 2026-11-01 to 2026-11-30; " +
  "CV BAYU SANTERO none; " +
  "PT BALI NOL KONSULTAN 2026-12-01 to 2026-12-01; " +
  "Unassigned bank account 2026-09-01 to 2026-09-30; " +
  "Unassigned bank account 2026-08-01 to 2026-08-31";

const row = (over: Partial<ProofRow> = {}): ProofRow => ({
  id: 1,
  group: "Tax payments group",
  sender: "Sender A",
  posted_at: "2026-12-01T02:00:00+00:00",
  caption: [],
  has_file: true,
  file_type: "image",
  version: 2,
  link: null,
  ...over,
});
const credits = (n: number) =>
  Array.from({ length: n }, (_, i) => ({
    id: i + 1,
    day: "2026-12-02",
    amount_idr: 1500000,
    account: "Another account",
  }));

let toLink: ProofRow[];
let creditAnswer: () => Promise<unknown>;
let spanAnswer: () => Promise<unknown>;
beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({ ok: false, status: 404 })),
  );
  get.mockReset();
  post.mockReset();
  toLink = [row()];
  creditAnswer = async () => credits(1);
  spanAnswer = async () => SPAN;
  get.mockImplementation((path: string) => {
    if (path.endsWith("/movement-span")) return spanAnswer();
    if (path.includes("/credits?")) return creditAnswer();
    return Promise.resolve(path.endsWith("linked") ? [] : toLink);
  });
});
const calls = (part: string) =>
  get.mock.calls
    .map(([path]) => path as string)
    .filter((path) => path.includes(part));

const openTransfers = async () => {
  render(<PaymentProofs />);
  fireEvent.click(await screen.findByRole("button", { name: "Attach to…" }));
  const dialog = screen.getByRole("dialog");
  fireEvent.click(
    within(dialog).getByRole("button", { name: "Attach to a bank transfer" }),
  );
  await act(async () => {});
  return within(dialog);
};
const field = (d: ReturnType<typeof within>) =>
  d.getByLabelText("Amount received in rupiah") as HTMLInputElement;
const type = async (d: ReturnType<typeof within>, value: string) => {
  fireEvent.change(field(d), { target: { value } });
  fireEvent.click(d.getByRole("button", { name: "Search" }));
  await act(async () => {});
};
const line = (d: ReturnType<typeof within>) =>
  d.queryByTestId("proof-span")?.textContent ?? null;

describe("why the search has no amount", () => {
  it.each([
    ["no suggestion", undefined],
    ["null", null],
    ["zero", 0],
    ["negative", -1500000],
    ["a fraction", 1500000.5],
  ])(
    "with a file, %s says the amount was not read and describes the field",
    async (_, value) => {
      toLink = [row({ suggested_amount_idr: value })];
      const d = await openTransfers();
      const why = d.getByText(NOT_READ);
      expect(field(d).getAttribute("aria-describedby")).toBe(why.id);
      expect(
        why.compareDocumentPosition(field(d)) &
          Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy();
      expect(d.queryByText(NO_FILE)).toBeNull();
      expect(field(d).placeholder).toBe("Amount received in rupiah");
      expect(field(d).value).toBe("");
    },
  );

  it("without a file says only that the file is not in Kita", async () => {
    toLink = [row({ has_file: false, suggested_amount_idr: null })];
    const d = await openTransfers();
    expect(field(d).getAttribute("aria-describedby")).toBe(
      d.getByText(NO_FILE).id,
    );
    expect(d.queryByText(NOT_READ)).toBeNull();
  });

  it("says neither sentence beside a suggestion", async () => {
    toLink = [row({ suggested_amount_idr: 1500000 })];
    const d = await openTransfers();
    expect(d.queryByText(NOT_READ)).toBeNull();
    expect(d.queryByText(NO_FILE)).toBeNull();
    expect(field(d).getAttribute("aria-describedby")).toBeNull();
    expect(field(d).placeholder).toBe("Amount received in rupiah");
  });
});

describe("which bank movements are in Kita", () => {
  it("lists every account under the results, in a polite live region, asked once per dialog", async () => {
    const d = await openTransfers();
    expect(line(d)).toBe(LINE);
    const results = d.getByTestId("proof-credit-hit").closest("ul") as Element;
    expect(
      results.compareDocumentPosition(d.getByTestId("proof-span")) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(d.getByTestId("proof-span").closest("[aria-live]")).toBe(
      screen
        .getByTestId("proof-attach-picker")
        .querySelector('[aria-live="polite"]'),
    );
    fireEvent.click(d.getByRole("button", { name: "Attach to an invoice" }));
    fireEvent.click(
      d.getByRole("button", { name: "Attach to a bank transfer" }),
    );
    await act(async () => {});
    expect(line(d)).toBe(LINE);
    expect(calls("/movement-span")).toEqual([BASE + "/movement-span"]);
  });

  it("prints whichever day of a row is known", async () => {
    spanAnswer = async () => [
      span("PT BAYU BALI NOL", "2026-10-01", "2026-12-01"),
      span("PT BALI NOL IMPRESARIAT", "2026-11-01", null),
      span("PT BALI NOL KONSULTAN", null, "2026-11-30"),
      span("CV BAYU SANTERO", null, null),
    ];
    const d = await openTransfers();
    expect(line(d)).toBe(
      "Bank movements in Kita, first and last day: " +
        "PT BAYU BALI NOL 2026-10-01 to 2026-12-01; " +
        "PT BALI NOL IMPRESARIAT from 2026-11-01; " +
        "PT BALI NOL KONSULTAN to 2026-11-30; " +
        "CV BAYU SANTERO none",
    );
  });

  it("is not asked for on the invoice side", async () => {
    render(<PaymentProofs />);
    fireEvent.click(await screen.findByRole("button", { name: "Attach to…" }));
    await act(async () => {});
    expect(calls("/movement-span")).toEqual([]);
  });

  // A worker thread cannot change its own time zone, so the test watches what becomes a Date and how a Date is read:
  // that holds in every zone, and a run under TZ=America/Los_Angeles shows the shifted day too.
  it("shows the days exactly as received, never through a Date", async () => {
    const constructorCalls: unknown[][] = [];
    const parseTexts: string[] = [];
    const utcCalls: Parameters<typeof Date.UTC>[] = [];
    const utcValues: number[] = [];
    const setterCalls: { name: string; args: unknown[] }[] = [];
    const zoneReads: string[] = [];
    const intlCalls: { zone: string; args: unknown[] }[] = [];
    const builtFrom = new WeakMap<object, unknown[]>();
    const saved: [object, string, PropertyDescriptor][] = [];
    const Real = Date;
    const Format = Intl.DateTimeFormat.prototype;
    const resolvedOptions = Format.resolvedOptions;
    const zoneOf = (format: Intl.DateTimeFormat) =>
      (
        Reflect.apply(
          resolvedOptions,
          format,
          [],
        ) as Intl.ResolvedDateTimeFormatOptions
      ).timeZone;
    const allowedPostedAt = new Set(toLink.map(({ posted_at }) => posted_at));
    const spanRows = [
      span("PT BAYU BALI NOL", "2026-10-07", "2026-10-09"),
      span("PT BALI NOL IMPRESARIAT", "2026-11-02", null),
      span("PT BALI NOL KONSULTAN", null, "2026-12-06"),
    ];
    const printedDays = spanRows
      .flatMap(({ first_day, last_day }) => [first_day, last_day])
      .filter((day): day is string => day !== null);
    spanAnswer = async () => spanRows;

    class StubDate extends Real {
      constructor(...args: []) {
        super(...args);
        constructorCalls.push(args);
        builtFrom.set(this, args);
      }
      static parse(text: string) {
        parseTexts.push(text);
        return Real.parse(text);
      }
      static UTC(...args: Parameters<typeof Real.UTC>) {
        const v = Real.UTC(...args);
        utcCalls.push(args);
        utcValues.push(v);
        return v;
      }
    }

    const replace = (target: object, name: string, by: PropertyDescriptor) => {
      saved.push([
        target,
        name,
        Object.getOwnPropertyDescriptor(target, name)!,
      ]);
      Object.defineProperty(target, name, { configurable: true, ...by });
    };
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
    // Days no other test prints, so nothing cached earlier can answer for them. A day turned into milliseconds by hand and given straight to Temporal never touches Date or Intl; what a module took from Date or Intl before this stub (the constructor, Date.prototype or its methods, a bound format) and a Date of another realm never meet it; code that checks the reader's zone on purpose is sabotage, not a regression; the TZ=America/Los_Angeles mutant run proves the shift.
    try {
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
            if (setter) setterCalls.push({ name, args });
            else zoneReads.push(name);
            return Reflect.apply(original, this, args);
          },
        });
      }
      const boundFormat = Object.getOwnPropertyDescriptor(
        Format,
        "format",
      )!.get!;
      replace(Format, "format", {
        get(this: Intl.DateTimeFormat) {
          const bound = boundFormat.call(this) as (date?: unknown) => string;
          const zone = zoneOf(this);
          return (date?: unknown) => {
            intlCalls.push({ zone, args: [date] });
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
            intlCalls.push({ zone: zoneOf(this), args });
            return Reflect.apply(original, this, args);
          },
        });
      }
      vi.stubGlobal("Date", StubDate);

      const d = await openTransfers();
      expect(line(d)).toBe(
        "Bank movements in Kita, first and last day: PT BAYU BALI NOL 2026-10-07 to 2026-10-09; " +
          "PT BALI NOL IMPRESARIAT from 2026-11-02; PT BALI NOL KONSULTAN to 2026-12-06",
      );

      const constructorStrings = constructorCalls
        .flatMap((args) => args)
        .filter((value): value is string => typeof value === "string");
      const recordedStrings = [...constructorStrings, ...parseTexts];
      for (const { posted_at } of toLink)
        expect(recordedStrings).toContain(posted_at);
      for (const text of recordedStrings)
        expect(allowedPostedAt.has(text)).toBe(true);
      for (const args of constructorCalls) {
        expect(
          args.length === 0 ||
            (args.length === 1 &&
              ((typeof args[0] === "string" && allowedPostedAt.has(args[0])) ||
                (typeof args[0] === "number" && utcValues.includes(args[0])))),
        ).toBe(true);
      }
      const windowDays = calls("/credits?").flatMap((path) => {
        const query = new URLSearchParams(path.split("?")[1]);
        return [query.get("day_from"), query.get("day_to")];
      });
      expect(windowDays.length).toBeGreaterThan(0);
      expect(windowDays.filter((day) => printedDays.includes(day!))).toEqual(
        [],
      );
      for (const args of utcCalls) {
        // around() alone calls Date.UTC, with year, month and day, for the days the page asks /credits for: any other call (an hour argument, a month moved and moved back) can carry a printed day into a Date.
        expect(args).toHaveLength(3);
        const day = new Real(Real.UTC(...args)).toISOString().slice(0, 10);
        expect(windowDays).toContain(day);
      }
      expect(setterCalls).toEqual([]);
      // Whatever a Date holds, reading it in the reader's zone is what shifts a day: no Date method may do it,
      expect(zoneReads).toEqual([]);
      // and Intl may only read, in the fixed zone, a Date built from a proof's posted_at.
      expect(intlCalls.length).toBeGreaterThan(0);
      for (const { zone, args } of intlCalls) {
        expect(zone).toBe("Asia/Makassar");
        for (const date of args) {
          expect(Object.getPrototypeOf(date)).toBe(StubDate.prototype);
          expect(typeof builtFrom.get(date as object)?.[0]).toBe("string");
        }
      }
    } finally {
      for (const [target, name, descriptor] of saved.reverse())
        Object.defineProperty(target, name, descriptor);
      vi.unstubAllGlobals();
    }
  });

  it.each([
    ["rejected", () => Promise.reject(new Error("404"))],
    ["not a list", async () => ({ detail: "Not Found" })],
    ["a list of something else", async () => [row()]],
    ["a null row", async () => [null]],
    ["a day that is a number", async () => [{ ...SPAN[0], last_day: 7 }]],
    ["still loading", () => new Promise(() => {})],
  ])(
    "%s gives no line, and says so under an empty result",
    async (_, answer) => {
      spanAnswer = answer as () => Promise<unknown>;
      creditAnswer = async () => [];
      const d = await openTransfers();
      expect(line(d)).toBeNull();
      const empty = d.getByText(EMPTY_DAYS);
      expect(
        empty.compareDocumentPosition(d.getByText(UNKNOWN)) &
          Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy();
      expect(d.getByText(UNKNOWN).closest('[aria-live="polite"]')).toBeTruthy();
    },
  );

  it("does not add the warning when there are rows", async () => {
    spanAnswer = () => Promise.reject(new Error("404"));
    const d = await openTransfers();
    expect(d.getByTestId("proof-credit-hit")).toBeTruthy();
    expect(d.queryByText(UNKNOWN)).toBeNull();
  });

  it("shows no line when the money search failed", async () => {
    creditAnswer = () => Promise.reject(new Error("synthetic"));
    const d = await openTransfers();
    expect(d.getByText(/could not be done/)).toBeTruthy();
    expect(line(d)).toBeNull();
    expect(d.queryByText(UNKNOWN)).toBeNull();
  });

  it("keeps both empty sentences free of any claim that no money came", async () => {
    creditAnswer = async () => [];
    const d = await openTransfers();
    expect(d.getByText(EMPTY_DAYS)).toBeTruthy();
    expect(document.body.textContent).not.toContain("No money received");
    expect(line(d)).toBe(LINE);
    await type(d, "1500000");
    expect(d.getByText(EMPTY_AMOUNT)).toBeTruthy();
    expect(document.body.textContent).not.toContain("No money received");
    expect(line(d)).toBe(LINE);
  });
});

describe("a typed amount", () => {
  it.each([
    "Rp 1.500.000,00",
    "IDR 1,500,000.00",
    "Rp1.500.000",
    "1500000.0 ",
    "1.500.000",
  ])("%j searches 1500000 and says so", async (typed) => {
    const d = await openTransfers();
    expect(d.queryByTestId("proof-searched")).toBeNull();
    await type(d, typed);
    expect(calls("/credits?").slice(1)).toEqual([
      BASE + DAYS + "&amount_idr=1500000",
    ]);
    expect(
      d.getByTestId("proof-searched").textContent?.replace(/\s+/g, " "),
    ).toBe("Searched: Rp 1.500.000");
    expect(d.queryByText(CENTS)).toBeNull();
  });

  it.each(["1.500.000,50", "1,500,000.5", "Rp 12,01"])(
    "%j has cents: it says so and searches nothing",
    async (typed) => {
      const d = await openTransfers();
      await type(d, typed);
      expect(d.getByText(CENTS)).toBeTruthy();
      fireEvent.click(d.getByRole("button", { name: "Show more days" }));
      expect(calls("/credits?")).toEqual([BASE + DAYS]);
      expect(d.getByText("Days 2026-11-28 to 2026-12-04")).toBeTruthy();
      fireEvent.change(field(d), { target: { value: "1500000" } });
      expect(d.queryByText(CENTS)).toBeNull();
    },
  );
});

describe("more days", () => {
  // Posted 2026-12-01: the window is that day plus and minus 3, then 10, 17, 24 and 30 days.
  it("shows the days it searched, step by step, until 30", async () => {
    const d = await openTransfers();
    expect(d.getByText("Days 2026-11-28 to 2026-12-04")).toBeTruthy();
    fireEvent.click(d.getByRole("button", { name: "Show more days" }));
    await act(async () => {});
    expect(d.getByText("Days 2026-11-21 to 2026-12-11")).toBeTruthy();
    expect(calls("/credits?")).toEqual([
      BASE + DAYS,
      BASE + "/credits?day_from=2026-11-21&day_to=2026-12-11",
    ]);
    const windows = [
      ["2026-11-14", "2026-12-18"],
      ["2026-11-07", "2026-12-25"],
      ["2026-11-01", "2026-12-31"],
    ];
    for (const [from, to] of windows) {
      fireEvent.click(d.getByRole("button", { name: "Show more days" }));
      await act(async () => {});
      expect(d.getByText(`Days ${from} to ${to}`)).toBeTruthy();
      const sent = calls("/credits?");
      expect(sent[sent.length - 1]).toBe(
        `${BASE}/credits?day_from=${from}&day_to=${to}`,
      );
    }
    expect(d.queryByRole("button", { name: "Show more days" })).toBeNull();
    expect(d.getByText("Days 2026-11-01 to 2026-12-31")).toBeTruthy();
    expect(calls("/credits?")).toHaveLength(5);
  });
});

describe("an answer cut at 50 rows", () => {
  it.each([
    [50, true],
    [49, false],
  ])("%i unfiltered rows: the note is %s", async (n, shown) => {
    creditAnswer = async () => credits(n);
    const d = await openTransfers();
    expect(d.getAllByTestId("proof-credit-hit")).toHaveLength(n);
    expect(d.queryByText(FIRST_50) !== null).toBe(shown);
    expect(d.queryByText(FIRST_50_OF_AMOUNT)).toBeNull();
    cleanup();
  });

  it.each([
    [50, true],
    [49, false],
  ])("%i filtered rows: the note of this amount is %s", async (n, shown) => {
    creditAnswer = async () => credits(n);
    const d = await openTransfers();
    await type(d, "1500000");
    expect(d.getAllByTestId("proof-credit-hit")).toHaveLength(n);
    expect(d.queryByText(FIRST_50_OF_AMOUNT) !== null).toBe(shown);
    expect(d.queryByText(FIRST_50)).toBeNull();
  });

  it.each([
    ["a filtered", "1500000", "", FIRST_50_OF_AMOUNT, FIRST_50],
    ["an unfiltered", "", "1500000", FIRST_50, FIRST_50_OF_AMOUNT],
  ])(
    "keeps the note of %s search while another amount is typed",
    async (_, searched, typed, note, other) => {
      creditAnswer = async () => credits(50);
      const d = await openTransfers();
      await type(d, searched);
      fireEvent.change(field(d), { target: { value: typed } });
      expect(d.getByText(note)).toBeTruthy();
      expect(d.queryByText(other)).toBeNull();
    },
  );
});
