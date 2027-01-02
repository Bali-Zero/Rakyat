import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/error-handler";

import { QuickReview, UNDO_MS } from "./quick-review";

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
  subject: "Example Person",
  why: "2 clients share the phone it came from.",
  clients: [ONE, TWO],
};
const SECOND = {
  proposal_id: 2,
  doc_type: "passport",
  subject: null,
  why: "The name looks like Client Two. No document number confirms it.",
  clients: [TWO],
};

let list: { total: number; items: unknown[] };
let approve: () => Promise<unknown>;
const onOpen = vi.fn();
const onDecided = vi.fn();

const sent = () =>
  apiMock.post.mock.calls.map((c) => [
    String(c[0]).replace("/api/intake/review/", ""),
    c[1],
  ]);
const settle = (ms = 0) =>
  act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
const tap = (name: string | RegExp) =>
  fireEvent.click(screen.getByRole("button", { name }));

async function show() {
  const view = render(<QuickReview onOpen={onOpen} onDecided={onDecided} />);
  await settle();
  return view;
}

describe("QuickReview", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
    list = { total: 2, items: [FIRST, SECOND] };
    approve = async () => ({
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
          ? approve()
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

  it("files to the tapped client only after the undo time", async () => {
    await show();
    tap(/Client Two/);
    expect(screen.getByText(SECOND.why)).toBeInTheDocument();
    await settle(UNDO_MS - 1);
    expect(sent()).toEqual([]);
    await settle(1);
    expect(sent()).toEqual([
      ["1/claim", {}],
      ["1/approve", { claim_token: "t", client_id: 22, practice_id: null }],
    ]);
    expect(onDecided).toHaveBeenCalledWith(1);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("undo sends nothing and brings the document back", async () => {
    await show();
    tap(/Client One/);
    tap("Undo");
    await settle(UNDO_MS * 2);
    expect(sent()).toEqual([]);
    expect(screen.getByText(FIRST.why)).toBeInTheDocument();
    expect(screen.getByText("2 documents to settle")).toBeInTheDocument();
  });

  it("a second decision sends the first one at once", async () => {
    await show();
    tap(/Client One/);
    tap("Not a client document");
    await settle();
    expect(sent().map(([url]) => url)).toEqual(["1/claim", "1/approve"]);
    await settle(UNDO_MS);
    expect(sent().slice(2)).toEqual([
      ["2/claim", {}],
      ["2/reject", { claim_token: "t", reason: "Not a client document" }],
    ]);
  });

  it("leaving the page sends the decision that was waiting", async () => {
    const view = await show();
    tap(/Client One/);
    view.unmount();
    await settle();
    expect(sent().map(([url]) => url)).toEqual(["1/claim", "1/approve"]);
  });

  it("someone else opens the full editor and decides nothing", async () => {
    await show();
    tap("Someone else");
    await settle(UNDO_MS);
    expect(onOpen).toHaveBeenCalledWith(1);
    expect(sent()).toEqual([]);
  });

  it("skip moves on and decides nothing", async () => {
    await show();
    tap("Skip for now");
    await settle(UNDO_MS);
    expect(screen.getByText(SECOND.why)).toBeInTheDocument();
    expect(sent()).toEqual([]);
  });

  it.each([
    [
      async () => ({ outcome: "committed", status: "x", dry_run: false }),
      /NOT delivered to Kita/,
    ],
    [
      async () => ({ outcome: "committed", status: "x", dry_run: true }),
      /filing is switched off/,
    ],
    [
      async () => ({ outcome: "blocked", status: "x", dry_run: false }),
      /not filed/,
    ],
    [
      async () => {
        throw new Error("Proposal must be review_claimed (status=routed).");
      },
      /another person has already taken it/,
    ],
    [
      async () => {
        throw new Error("network");
      },
      /Check in Kita before you file it again/,
    ],
  ])("says what happened when it is not filed (%#)", async (answer, text) => {
    approve = answer;
    await show();
    tap(/Client One/);
    await settle(UNDO_MS);
    expect(screen.getByRole("alert")).toHaveTextContent(text);
    expect(onDecided).not.toHaveBeenCalled();
  });

  it("shows the reason when Kita names another permit holder", async () => {
    approve = async () => {
      throw new ApiError("conflict", 409, {
        code: "kitas_holder_conflict",
        detail: "Kita has another holder.",
      });
    };
    await show();
    tap(/Client One/);
    await settle(UNDO_MS);
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Kita has another holder.",
    );
  });

  it("shows nothing when the list is empty or does not answer", async () => {
    list = { total: 0, items: [] };
    expect((await show()).container).toBeEmptyDOMElement();
    apiMock.get.mockRejectedValue(new Error("404"));
    expect((await show()).container).toBeEmptyDOMElement();
  });
});
