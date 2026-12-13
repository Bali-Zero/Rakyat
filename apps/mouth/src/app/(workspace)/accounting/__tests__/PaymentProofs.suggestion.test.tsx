/**
 * A suggested amount on a proof: the money-received search opens filtered on it, says so and lets her
 * drop the filter. Without one the picker is as before. Nothing is attached for her. Data is invented.
 */

import {
  act,
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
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
const MORE = "/credits?day_from=2026-11-21&day_to=2026-12-11";
const FILTER = "&amount_idr=1500000";
const NONE = "Nothing in the bank statements in Kita for these days.";
const NONE_OF_AMOUNT =
  "Nothing of this amount in the bank statements in Kita for these days.";
const CREDIT = {
  id: 9,
  day: "2026-12-02",
  amount_idr: 1500000,
  account: "Another account",
};

const row = (suggested?: unknown): ProofRow => ({
  id: 1,
  group: "Tax payments group",
  sender: "Sender A",
  posted_at: "2026-12-01T02:00:00+00:00",
  caption: [],
  has_file: false,
  file_type: "image",
  version: 2,
  link: null,
  ...(suggested === undefined
    ? {}
    : { suggested_amount_idr: suggested as number | null }),
});

let toLink: ProofRow[];
let credits: (typeof CREDIT)[];
beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({ ok: false, status: 404 })),
  );
  get.mockReset();
  post.mockReset();
  toLink = [row(1500000)];
  credits = [CREDIT];
  get.mockImplementation(async (path: string) => {
    if (path.endsWith("/movement-span")) return [];
    if (path.includes("/credits?")) return credits;
    return path.endsWith("linked") ? [] : toLink;
  });
  post.mockResolvedValue({});
});

const searches = () =>
  get.mock.calls
    .map(([path]) => path as string)
    .filter((path) => path.includes("/credits?"));

const openTransfers = async () => {
  render(<PaymentProofs />);
  fireEvent.click(await screen.findByRole("button", { name: "Attach to…" }));
  const dialog = screen.getByRole("dialog");
  fireEvent.click(
    within(dialog).getByRole("button", { name: "Attach to a bank transfer" }),
  );
  return within(dialog);
};

const field = (d: ReturnType<typeof within>) =>
  d.getByLabelText("Amount received in rupiah") as HTMLInputElement;
const sentence = (d: ReturnType<typeof within>) =>
  d.getByTestId("proof-suggestion").textContent?.replace(/\s+/g, " ");
const everyAmount = (d: ReturnType<typeof within>) =>
  d.queryByRole("button", { name: "Show every amount" });

describe("a proof with a suggested amount", () => {
  it("opens the money received already filtered, with one search, and says what it did", async () => {
    const d = await openTransfers();
    const hit = await d.findByTestId("proof-credit-hit");
    expect(searches()).toEqual([BASE + DAYS + FILTER]);
    expect(field(d).value).toBe("1.500.000");
    expect(sentence(d)).toBe(
      "The proof seems to show Rp 1.500.000. Check it on the image.",
    );
    expect(
      d.getByTestId("proof-suggestion").compareDocumentPosition(hit) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(everyAmount(d)).toBeTruthy();
  });

  it("does not search or say anything on the invoice side", async () => {
    render(<PaymentProofs />);
    fireEvent.click(await screen.findByRole("button", { name: "Attach to…" }));
    expect(screen.queryByTestId("proof-suggestion")).toBeNull();
    expect(searches()).toEqual([]);
  });

  it("Show every amount empties the field and searches the same days again", async () => {
    const d = await openTransfers();
    await d.findByTestId("proof-credit-hit");
    fireEvent.click(d.getByRole("button", { name: "Show more days" }));
    await d.findByTestId("proof-credit-hit");
    fireEvent.click(everyAmount(d)!);
    await d.findByTestId("proof-credit-hit");
    expect(searches().slice(1)).toEqual([BASE + MORE + FILTER, BASE + MORE]);
    expect(field(d).value).toBe("");
    expect(everyAmount(d)).toBeNull();
    expect(sentence(d)).toContain("Rp 1.500.000");
  });

  it("offers Show every amount for as long as the rows are filtered, whatever the field holds", async () => {
    const d = await openTransfers();
    await d.findByTestId("proof-credit-hit");
    fireEvent.change(field(d), { target: { value: "" } });
    expect(everyAmount(d)).toBeTruthy();
    fireEvent.click(d.getByRole("button", { name: "Search" }));
    await d.findByTestId("proof-credit-hit");
    expect(everyAmount(d)).toBeNull();
    fireEvent.change(field(d), { target: { value: "1.500.000" } });
    expect(everyAmount(d)).toBeNull();
  });

  it.each(["answers", "fails"])(
    "keeps the later rows when the first filtered search %s after them",
    async (end) => {
      let late = () => {};
      get.mockImplementation((path: string) => {
        if (path.endsWith("/movement-span")) return Promise.resolve([]);
        if (!path.includes("/credits?")) return Promise.resolve(toLink);
        if (!path.includes(FILTER))
          return Promise.resolve([{ ...CREDIT, id: 10, day: "2026-12-03" }]);
        return new Promise((resolve, reject) => {
          late = () =>
            end === "answers" ? resolve([CREDIT]) : reject(new Error("late"));
        });
      });
      const d = await openTransfers();
      fireEvent.click(everyAmount(d)!);
      await d.findByTestId("proof-credit-hit");
      await act(async () => late());
      expect(d.getByTestId("proof-credit-hit").textContent).toContain(
        "2026-12-03",
      );
    },
  );

  it("says no money of this amount under the filter, and the plain words once it is off", async () => {
    credits = [];
    const d = await openTransfers();
    expect(await d.findByText(NONE_OF_AMOUNT)).toBeTruthy();
    expect(d.queryByText(NONE)).toBeNull();
    fireEvent.change(field(d), { target: { value: "" } });
    expect(d.getByText(NONE_OF_AMOUNT)).toBeTruthy();
    fireEvent.click(d.getByRole("button", { name: "Search" }));
    expect(await d.findByText(NONE)).toBeTruthy();
    expect(d.queryByText(NONE_OF_AMOUNT)).toBeNull();
  });

  it("Show more days keeps the filter", async () => {
    const d = await openTransfers();
    await d.findByTestId("proof-credit-hit");
    fireEvent.click(d.getByRole("button", { name: "Show more days" }));
    await waitFor(() =>
      expect(searches()).toEqual([BASE + DAYS + FILTER, BASE + MORE + FILTER]),
    );
  });

  it("attaches nothing until she clicks, then sends only the transfer and the version", async () => {
    const d = await openTransfers();
    const attach = await d.findByRole("button", {
      name: "Attach to the transfer of 2026-12-02",
    });
    expect(post).not.toHaveBeenCalled();
    fireEvent.click(attach);
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(post.mock.calls[0]).toEqual([
      BASE + "/1/link",
      { bank_txn_id: 9, version: 2 },
    ]);
  });
});

describe("a proof without a usable suggestion", () => {
  const picker = async (suggested: unknown) => {
    toLink = [row(suggested)];
    get.mockClear();
    const d = await openTransfers();
    await d.findByTestId("proof-credit-hit");
    const seen = {
      html: screen
        .getByTestId("proof-attach-picker")
        .innerHTML.replace(/ (id|aria-describedby)="[^"]*"/g, ""),
      value: field(d).value,
      searches: searches(),
    };
    cleanup();
    return seen;
  };

  it.each([
    ["null", null],
    ["zero", 0],
    ["negative", -1500000],
    ["a fraction", 1500000.5],
    ["text", "1500000"],
    ["not a number", Number.NaN],
    ["too large to be exact", Number.MAX_SAFE_INTEGER + 1],
  ])("%s leaves the picker and its request as before", async (_, value) => {
    const without = await picker(undefined);
    expect(without.searches).toEqual([BASE + DAYS]);
    expect(without.value).toBe("");
    expect(without.html).not.toMatch(/seems to show|Show every amount/);
    expect(await picker(value)).toEqual(without);
  });

  it("uses the plain empty words until she searches an amount herself", async () => {
    toLink = [row()];
    credits = [];
    const d = await openTransfers();
    expect(await d.findByText(NONE)).toBeTruthy();
    fireEvent.change(field(d), { target: { value: "1.500.000" } });
    fireEvent.click(d.getByRole("button", { name: "Search" }));
    expect(await d.findByText(NONE_OF_AMOUNT)).toBeTruthy();
    expect(everyAmount(d)).toBeNull();
  });
});
