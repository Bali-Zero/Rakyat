import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/error-handler";

import { QuickReview, YES_AFTER_MS } from "./quick-review";

// Placeholder ids and names only (public repo).

const apiMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  getToken: vi.fn(() => null),
}));
vi.mock("@/lib/api", () => ({ api: apiMock }));
vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), warn: vi.fn(), info: vi.fn(), debug: vi.fn() },
}));

const ONE = { client_id: 21, full_name: "Client One", nationality: "XX" };
const TWO = { client_id: 22, full_name: "Client Two" };
const FIRST = {
  proposal_id: 1,
  doc_type: "bank_statement",
  why: "2 clients share the phone it came from.",
  clients: [ONE, TWO],
};
const SECOND = {
  proposal_id: 2,
  doc_type: "passport",
  why: "The name looks like Client Two. No document number confirms it.",
  clients: [TWO],
};

let list: { total: number; items: unknown[] };
let answer: (url: string) => Promise<unknown>;
const onOpen = vi.fn();
const onDecided = vi.fn();
const onBusy = vi.fn();

const sent = () =>
  apiMock.post.mock.calls.map((c) => [
    String(c[0]).replace("/api/intake/review/", ""),
    c[1],
  ]);
const settle = () => act(async () => {});
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const tap = (target: string | RegExp | HTMLElement) =>
  fireEvent.click(target instanceof HTMLElement ? target : button(target));

const view = (inEditor: number | null = null) => (
  <QuickReview
    inEditor={inEditor}
    onOpen={onOpen}
    onDecided={onDecided}
    onBusy={onBusy}
  />
);
async function show() {
  const shown = render(view());
  await settle();
  return shown;
}
const wait = (ms = YES_AFTER_MS) => act(() => vi.advanceTimersByTime(ms));
async function file(name: RegExp) {
  tap(name);
  wait();
  tap("Yes, file it");
  await settle();
}

describe("QuickReview", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
    list = { total: 2, items: [FIRST, SECOND] };
    answer = async () => ({
      outcome: "committed",
      status: "routed",
      dry_run: false,
    });
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({ ok: false, status: 410 })),
    );
    apiMock.get.mockImplementation(async (url: string) =>
      url.includes("/ready")
        ? list
        : { ocr_pages: [{ text: `Text of ${url.split("/").pop()}` }] },
    );
    apiMock.post.mockImplementation(async (url: string) =>
      url.endsWith("/claim")
        ? { claim_token: "t" }
        : url.endsWith("/approve")
          ? answer(url)
          : {},
    );
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("shows one document, why it waits, and its text when it has no image", async () => {
    await show();
    expect(screen.getByText("2 documents to settle")).toBeInTheDocument();
    expect(screen.getByText(FIRST.why)).toBeInTheDocument();
    expect(screen.getByText("Text of 1")).toBeInTheDocument();
    expect(screen.queryByText(SECOND.why)).toBeNull();
  });

  it("files to the tapped client after a confirmation, and moves on", async () => {
    await show();
    tap(/Client Two/);
    expect(
      screen.getByText("File this bank statement on Client Two's card?"),
    ).toBeInTheDocument();
    expect(sent()).toEqual([]);
    list = { total: 1, items: [SECOND] };
    wait();
    const yes = button("Yes, file it");
    act(() => {
      yes.click();
      yes.click();
    });
    expect(screen.getByText("Filing it on Client Two's card…")).toBeVisible();
    expect(screen.getByText(FIRST.why)).toBeInTheDocument();
    expect(onBusy.mock.calls).toEqual([[true]]);
    await settle();
    expect(sent()).toEqual([
      ["1/claim", {}],
      ["1/approve", { claim_token: "t", client_id: 22, practice_id: null }],
    ]);
    expect(onDecided.mock.calls).toEqual([[1]]);
    expect(onBusy.mock.calls).toEqual([[true], [false]]);
    expect(screen.getByText(SECOND.why)).toBeInTheDocument();
    expect(screen.getByText("1 document to settle")).toBeInTheDocument();
    expect(screen.queryByText(/Filing it/)).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("a double tap never confirms, wherever the buttons are", async () => {
    await show();
    tap(/Client Two/);
    wait(YES_AFTER_MS - 1);
    expect(button("Yes, file it")).toBeDisabled();
    tap("Yes, file it");
    await settle();
    expect(sent()).toEqual([]);
    wait(1);
    expect(button("Yes, file it")).toBeEnabled();
    // Another choice starts again from a button that takes no tap yet.
    tap("Back");
    tap(/Client One/);
    expect(button("Yes, file it")).toBeDisabled();
  });

  it("back sends nothing", async () => {
    await show();
    tap(/Client One/);
    tap("Back");
    expect(button(/Client One/)).toBeInTheDocument();
    expect(sent()).toEqual([]);
  });

  it("a document that is not a client's is rejected after a confirmation", async () => {
    await show();
    tap("Not a client document");
    expect(sent()).toEqual([]);
    wait();
    tap("Yes, remove it");
    await settle();
    expect(sent()).toEqual([
      ["1/claim", {}],
      ["1/reject", { claim_token: "t", reason: "Not a client document" }],
    ]);
  });

  it("no button of one document is a button of the next one", async () => {
    await show();
    const before = button(/Client Two/);
    list = { total: 1, items: [SECOND] };
    await file(/Client One/);
    expect(button(/Client Two/)).not.toBe(before);
  });

  it("someone else opens the full editor and decides nothing", async () => {
    await show();
    tap("Someone else");
    expect(onOpen).toHaveBeenCalledWith(1);
    expect(sent()).toEqual([]);
  });

  it("skip puts the document last, and it comes back", async () => {
    await show();
    tap("Skip for now");
    expect(screen.getByText(SECOND.why)).toBeInTheDocument();
    tap("Skip for now");
    expect(screen.getByText(FIRST.why)).toBeInTheDocument();
    expect(sent()).toEqual([]);
  });

  it("while the editor is open only the notices stay, and the list is read again after", async () => {
    answer = async () => ({ outcome: "blocked", status: "x", dry_run: false });
    const shown = await show();
    await file(/Client One/);
    shown.rerender(view(2));
    expect(screen.getByRole("alert")).toHaveTextContent("not filed");
    expect(screen.queryByText("Whose document is it?")).toBeNull();
    list = { total: 0, items: [] };
    shown.rerender(view());
    await settle();
    expect(screen.queryByText("Whose document is it?")).toBeNull();
  });

  it("a document that was not filed stays, with the reason, and can be filed again", async () => {
    answer = async () => ({ outcome: "blocked", status: "x", dry_run: false });
    await show();
    await file(/Client One/);
    expect(sent().map(([url]) => url)).toEqual(["1/claim", "1/approve"]);
    expect(screen.getByRole("alert")).toHaveTextContent(
      "bank statement for Client One: not filed.",
    );
    expect(onDecided).not.toHaveBeenCalled();
    expect(screen.getByText(FIRST.why)).toBeInTheDocument();
    answer = async () => ({
      outcome: "committed",
      status: "routed",
      dry_run: false,
    });
    await file(/Client Two/);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(onDecided).toHaveBeenCalledWith(1);
  });

  it("a notice goes when the same document opens in the editor, from wherever", async () => {
    answer = async () => ({ outcome: "blocked", status: "x", dry_run: false });
    const shown = await show();
    await file(/Client One/);
    shown.rerender(view(2));
    expect(screen.getByRole("alert")).toHaveTextContent("not filed");
    shown.rerender(view(1));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  describe("what is brought into view", () => {
    let seen: string[];
    beforeEach(() => {
      seen = [];
      Element.prototype.scrollIntoView = function (this: Element) {
        seen.push(this.textContent ?? "");
      };
    });
    afterEach(() => {
      Reflect.deleteProperty(Element.prototype, "scrollIntoView");
    });

    it("the next document after a decision or a skip, not the one being decided", async () => {
      const shown = await show();
      tap(/Client Two/);
      tap("Back");
      expect(seen).toEqual([]);
      tap("Skip for now");
      expect(seen).toEqual(["2 documents to settlepassport"]);
      list = { total: 1, items: [FIRST] };
      await file(/Client Two/);
      expect(seen).toEqual([
        "2 documents to settlepassport",
        "Done: the passport is on Client Two's card. This is the next one.1 document to settlebank statement",
      ]);
      // Not when the same document is read again, or the editor closes.
      shown.rerender(view(7));
      shown.rerender(view());
      expect(seen).toHaveLength(2);
    });

    it("the document that takes the place of one somebody else settled", async () => {
      const THIRD = { ...SECOND, proposal_id: 3 };
      list = { total: 3, items: [FIRST, SECOND, THIRD] };
      await show();
      let late = (_: unknown) => {};
      apiMock.get.mockImplementation((url: string) =>
        url.includes("/ready")
          ? new Promise((resolve) => (late = resolve))
          : new Promise(() => {}),
      );
      await file(/Client One/);
      tap(/Client Two/);
      wait();
      expect(button("Yes, file it")).toBeInTheDocument();
      expect(seen).toHaveLength(1);
      await act(async () => late({ total: 1, items: [THIRD] }));
      // The question about the other document is gone, and the screen says why.
      expect(screen.queryByText("Yes, file it")).toBeNull();
      expect(seen).toHaveLength(2);
      expect(seen[1]).toContain(
        "The document that was here is no longer in this list. This is the next one.",
      );
      expect(document.activeElement).toHaveAccessibleName(
        `passport ${THIRD.why}`,
      );
      expect(sent().map(([url]) => url)).toEqual(["1/claim", "1/approve"]);
    });

    it("not the empty place below a notice that is still open", async () => {
      answer = async () => ({
        outcome: "committed",
        status: "x",
        dry_run: false,
      });
      await show();
      list = { total: 1, items: [SECOND] };
      await file(/Client One/);
      list = { total: 0, items: [] };
      await file(/Client Two/);
      expect(screen.getAllByRole("alert")).toHaveLength(2);
      const before = seen.length;
      tap(screen.getAllByRole("button", { name: "Close" })[0]);
      expect(screen.getAllByRole("alert")).toHaveLength(1);
      expect(seen).toHaveLength(before);
    });

    it("a new notice, not an old one", async () => {
      answer = async () => ({
        outcome: "blocked",
        status: "x",
        dry_run: false,
      });
      await show();
      await file(/Client One/);
      expect(seen).toHaveLength(1);
      expect(seen[0]).toContain("bank statement for Client One: not filed.");
      tap("Skip for now");
      await file(/Client Two/);
      expect(seen).toHaveLength(3);
      expect(seen[2]).toContain("passport for Client Two: not filed.");
      tap(screen.getAllByRole("button", { name: "Close" })[0]);
      expect(seen).toHaveLength(3);
    });
  });

  it("a notice is closed by hand", async () => {
    answer = async () => ({
      outcome: "committed",
      status: "x",
      dry_run: false,
    });
    await show();
    list = { total: 1, items: [SECOND] };
    await file(/Client One/);
    await file(/Client Two/);
    // The keyboard goes on from what is left: the question, or else the other notice.
    tap(screen.getAllByRole("button", { name: "Close" })[0]);
    expect(screen.getAllByRole("alert")).toHaveLength(1);
    expect(document.activeElement).toContainElement(button("Someone else"));
    tap("Close");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("an old list never brings back a decided document", async () => {
    await show();
    let late = (_: unknown) => {};
    apiMock.get.mockImplementationOnce(() => new Promise((r) => (late = r)));
    const shown = render(view(2));
    shown.rerender(view());
    list = { total: 0, items: [] };
    shown.rerender(view(2));
    shown.rerender(view());
    await settle();
    await act(async () => late({ total: 2, items: [FIRST, SECOND] }));
    expect(shown.container).toBeEmptyDOMElement();
  });

  it("a list read again does not close the confirmation", async () => {
    await show();
    list = { total: 1, items: [SECOND] };
    let late = (_: unknown) => {};
    const reads = apiMock.get.getMockImplementation();
    answer = async () => {
      apiMock.get.mockImplementation((url: string) =>
        url.includes("/ready") ? new Promise((r) => (late = r)) : reads?.(url),
      );
      return { outcome: "committed", status: "routed", dry_run: false };
    };
    await file(/Client One/);
    tap(/Client Two/);
    await act(async () => late({ total: 1, items: [{ ...SECOND }] }));
    expect(button("Yes, file it")).toBeInTheDocument();
  });

  it("a question left open is not asked again after the editor", async () => {
    const shown = await show();
    tap(/Client One/);
    expect(screen.getByText(/^File this/)).toBeInTheDocument();
    shown.rerender(view(2));
    shown.rerender(view());
    // The editor may have decided it: nothing is asked before the list is read again.
    expect(screen.queryByText("Whose document is it?")).toBeNull();
    await settle();
    expect(screen.queryByText(/^File this/)).toBeNull();
    expect(button(/Client One/)).toBeInTheDocument();
  });

  it("a read that ends while the editor is open brings nothing back when it closes", async () => {
    let late = (_: unknown) => {};
    apiMock.get.mockImplementationOnce(() => new Promise((r) => (late = r)));
    const shown = render(view());
    shown.rerender(view(1));
    await act(async () => late({ total: 2, items: [FIRST, SECOND] }));
    apiMock.get.mockImplementationOnce(() => new Promise((r) => (late = r)));
    shown.rerender(view());
    await settle();
    expect(screen.queryByText("Whose document is it?")).toBeNull();
    await act(async () => late({ total: 1, items: [SECOND] }));
    expect(screen.getByText(SECOND.why)).toBeInTheDocument();
  });

  it("a list that cannot be read after the editor leaves the last one", async () => {
    const shown = await show();
    shown.rerender(view(2));
    apiMock.get.mockImplementationOnce(async () => {
      throw new Error("offline");
    });
    shown.rerender(view());
    await settle();
    expect(button(/Client One/)).toBeInTheDocument();
  });

  it("says what the last decision did, until the next one starts", async () => {
    await show();
    list = { total: 1, items: [SECOND] };
    await file(/Client One/);
    expect(
      screen.getByText(
        "Done: the bank statement is on Client One's card. This is the next one.",
      ),
    ).toBeInTheDocument();
    // What a screen reader hears when the focus lands on the next document.
    expect(document.activeElement).toHaveAccessibleName(
      `passport ${SECOND.why}`,
    );
    tap("Not a client document");
    expect(screen.queryByText(/^Done/)).toBeNull();
    list = { total: 0, items: [] };
    wait();
    tap("Yes, remove it");
    await settle();
    expect(
      screen.getByText("Done: the passport is out of the queue."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Whose document is it?")).toBeNull();
  });

  it("a card without a name is called so", async () => {
    const nameless = { client_id: 24, full_name: " " };
    list = { total: 1, items: [{ ...FIRST, clients: [nameless] }] };
    await show();
    tap(/Client without a name/);
    expect(
      screen.getByText(
        "File this bank statement on Client without a name's card?",
      ),
    ).toBeInTheDocument();
  });

  it("two cards with one name show their number", async () => {
    const twin = { client_id: 23, full_name: "Client  One " };
    list = { total: 1, items: [{ ...FIRST, clients: [ONE, twin] }] };
    await show();
    tap(/Client One \(card 23\)/);
    expect(
      screen.getByText(
        "File this bank statement on Client One (card 23)'s card?",
      ),
    ).toBeInTheDocument();
  });

  it("the keyboard goes on from the new buttons", async () => {
    await show();
    tap(/Client One/);
    expect(document.activeElement).toContainElement(button("Back"));
    tap("Back");
    expect(document.activeElement).toContainElement(button("Someone else"));
  });

  const refuse = (status: number, body: object) => async () => {
    throw new ApiError("refused", status, body);
  };
  const fail = (text: string) => async () => {
    throw new Error(text);
  };
  const TRY_AGAIN = /the server refused it\. You can try again/;
  const GONE = /no longer waits: you or someone else decided it/;
  const LOOK = /Look for it on the client's card in Kita/;
  it.each([
    [
      async () => ({ outcome: "committed", status: "x", dry_run: false }),
      /NOT delivered to Kita/,
      false,
    ],
    [
      async () => ({ outcome: "committed", status: "x", dry_run: true }),
      /filing is switched off/,
      true,
    ],
    [
      refuse(409, { code: "kitas_holder_conflict", detail: "Other holder." }),
      /not filed\. Other holder\./,
      true,
    ],
    [refuse(403, {}), TRY_AGAIN, true],
    [refuse(409, {}), TRY_AGAIN, true],
    [fail("Proposal must be review_claimed (status=routed)."), GONE, false],
    [fail("network"), LOOK, true],
    [refuse(502, {}), LOOK, true],
  ])(
    "says what happened when it is not filed (%#)",
    async (reply, text, stays) => {
      answer = reply;
      await show();
      list = { total: 1, items: [SECOND] };
      await file(/Client One/);
      expect(screen.getByRole("alert")).toHaveTextContent(text);
      expect(screen.queryByText(FIRST.why) !== null).toBe(stays);
      expect(onDecided.mock.calls).toEqual(stays ? [] : [[1]]);
      // The claim may be somebody else's by now: it is never released from here.
      expect(sent().map(([url]) => url)).toEqual(["1/claim", "1/approve"]);
    },
  );

  it.each([
    [refuse(409, {}), /not removed, the server refused it/],
    [fail("network"), /no clear answer from the server\. Try again/],
  ])(
    "a removal that failed never speaks of filing (%#)",
    async (reply, text) => {
      apiMock.post.mockImplementation(async (url: string) =>
        url.endsWith("/claim") ? { claim_token: "t" } : reply(),
      );
      await show();
      tap("Not a client document");
      wait();
      tap("Yes, remove it");
      await settle();
      expect(screen.getByRole("alert")).toHaveTextContent(text);
      expect(screen.getByRole("alert")).not.toHaveTextContent(/filed|Kita/);
      expect(sent().map(([url]) => url)).toEqual(["1/claim", "1/reject"]);
    },
  );

  it.each([
    ["review_claimed", /another person has it open/, []],
    ["review_pending", /not filed: .* You can try again/, null],
    ["routed", GONE, [[1]]],
    ["superseded", GONE, [[1]]],
  ])(
    "says who has it when the claim is refused (%s)",
    async (status, text, left) => {
      apiMock.post.mockRejectedValue(
        new Error(`Proposal not claimable (status=${status}, lease_owner=x)`),
      );
      await show();
      list = { total: 1, items: [SECOND] };
      await file(/Client One/);
      expect(screen.getByRole("alert")).toHaveTextContent(text);
      expect(onDecided.mock.calls).toEqual(left ?? []);
      expect(screen.getByText((left ? SECOND : FIRST).why)).toBeInTheDocument();
      expect(sent().map(([url]) => url)).toEqual(["1/claim"]);
    },
  );

  it("shows nothing when the list is empty or does not answer", async () => {
    list = { total: 0, items: [] };
    expect((await show()).container).toBeEmptyDOMElement();
    apiMock.get.mockRejectedValue(new Error("404"));
    expect((await show()).container).toBeEmptyDOMElement();
  });
});
