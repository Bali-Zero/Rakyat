import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/error-handler";

import { SetAside } from "./set-aside";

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

const paper = (id: number, doc_type: string, why: string) => ({
  proposal_id: id,
  doc_type,
  why,
  created_at: "2027-01-02T10:00:00+00:00",
});
const INVOICE = paper(1, "invoice", "One of our own invoices.");
const PHOTO = paper(2, "unknown", "Photo of an object.");
const LATE = paper(3, "passport", "Client One already has this file.");

let pages: Record<string, unknown>;
const onBack = vi.fn();
const onOpen = vi.fn();
const tap = (name: string | RegExp) =>
  act(async () => {
    fireEvent.click(screen.getByRole("button", { name }));
  });
async function show() {
  const shown = render(<SetAside onBack={onBack} onOpen={onOpen} />);
  await act(async () => {});
  return shown;
}

describe("SetAside", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({ ok: false, status: 410 })),
    );
    pages = { "20/0": { total: 1086, days: 30, items: [INVOICE, PHOTO] } };
    apiMock.get.mockImplementation(async (url: string) => {
      const asked = /parked\?limit=(\d+)&offset=(\d+)/.exec(url);
      if (!asked) return { ocr_pages: [{ text: `Text of ${url}` }] };
      const page = pages[`${asked[1]}/${asked[2]}`];
      if (!page) throw new Error("no answer");
      return page;
    });
    apiMock.post.mockResolvedValue({ status: "review_pending" });
  });

  it("says how many, and lists them only when it is opened", async () => {
    await show();
    expect(
      screen.getByText(/1,086 documents in the last 30 days/),
    ).toBeInTheDocument();
    expect(screen.queryByText(/One of our own invoices/)).toBeNull();
    await tap(/Set aside by the system/);
    expect(
      screen.getByText("One of our own invoices. Arrived 2 January 2027"),
    ).toBeInTheDocument();
    expect(screen.getByText("document")).toBeInTheDocument();
  });

  it("is not there when nothing was set aside or the list does not answer", async () => {
    pages["20/0"] = { total: 0, days: 30, items: [] };
    expect((await show()).container).toBeEmptyDOMElement();
    pages = {};
    expect((await show()).container).toBeEmptyDOMElement();
  });

  it("shows the document and puts it back in the queue", async () => {
    await show();
    await tap(/Set aside by the system/);
    await tap(/See it: the invoice/);
    expect(
      screen.getByText("Text of /api/intake/review/1"),
    ).toBeInTheDocument();
    await tap(/Put it back: the invoice/);
    expect(apiMock.post.mock.calls).toEqual([
      ["/api/intake/review/1/recover", {}],
    ]);
    expect(onBack).toHaveBeenCalledOnce();
    expect(screen.getByRole("status")).toHaveTextContent(
      "The invoice is back in the queue.",
    );
    expect(screen.getByText(/1,085 documents/)).toBeInTheDocument();
    expect(screen.queryByText(/Text of/)).toBeNull();
    expect(
      screen.queryByRole("button", { name: /See it: the invoice/ }),
    ).toBeNull();
    const openIt = screen.getByRole("button", { name: /Open it: the invoice/ });
    expect(openIt).toHaveFocus();
    await tap(/Open it: the invoice/);
    expect(onOpen.mock.calls).toEqual([[1]]);
  });

  it("never says that it failed when it does not know", async () => {
    await show();
    await tap(/Set aside by the system/);
    apiMock.post.mockRejectedValueOnce(new ApiError("down", 503));
    await tap(/Put it back: the invoice/);
    expect(screen.getByRole("alert")).toHaveTextContent(
      "No clear answer from the server. Try again: if it was already done, this page will say so.",
    );
    expect(onBack).not.toHaveBeenCalled();
    apiMock.post.mockRejectedValueOnce(new ApiError("not parked", 409));
    await tap(/Put it back: the invoice/);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent(
      "no longer set aside: you or somebody else already moved it",
    );
    expect(onBack).toHaveBeenCalledOnce();
    expect(
      screen.queryByRole("button", { name: /See it: the invoice/ }),
    ).toBeNull();
  });

  it("keeps a document that the server refused to put back", async () => {
    await show();
    await tap(/Set aside by the system/);
    apiMock.post.mockRejectedValueOnce(new ApiError("no", 403));
    await tap(/Put it back: the invoice/);
    expect(screen.getByRole("alert")).toHaveTextContent(
      "The invoice was not put back, the server refused it.",
    );
    expect(
      screen.getByRole("button", { name: /Put it back: the invoice/ }),
    ).toBeEnabled();
  });

  it("keeps the good picture when an older answer comes late", async () => {
    let late!: (r: unknown) => void;
    const picture = {
      ok: true,
      headers: { get: () => "image/png" },
      blob: async () => new Blob(["x"], { type: "image/png" }),
    };
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockImplementationOnce(() => new Promise((done) => (late = done)))
        .mockResolvedValue(picture),
    );
    vi.stubGlobal(
      "URL",
      Object.assign(URL, {
        createObjectURL: vi.fn(() => "blob:second"),
        revokeObjectURL: vi.fn(),
      }),
    );
    await show();
    await tap(/Set aside by the system/);
    await tap(/See it: the invoice/);
    await tap(/Hide: the invoice/);
    await tap(/See it: the invoice/);
    expect(screen.getByRole("img")).toHaveAttribute("src", "blob:second");
    await act(async () => late({ ok: false, status: 410 }));
    expect(screen.getByRole("img")).toHaveAttribute("src", "blob:second");
    expect(URL.revokeObjectURL).not.toHaveBeenCalled();
  });

  it("keeps the list when the next ones do not come", async () => {
    await show();
    await tap(/Set aside by the system/);
    await tap("Show more");
    expect(screen.getByRole("alert")).toHaveTextContent("did not answer");
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
  });

  describe("when the list moves while it is open", () => {
    const papers = Array.from({ length: 130 }, (_, i) =>
      paper(100 + i, "invoice", `Reason ${i}!`),
    );
    let set: typeof papers;
    const more = () => screen.queryByRole("button", { name: "Show more" });
    const shows = (those: typeof papers) => {
      expect(screen.getAllByRole("listitem")).toHaveLength(those.length);
      for (const p of those)
        expect(screen.getByText(new RegExp(p.why))).toBeInTheDocument();
    };
    beforeEach(() => {
      apiMock.get.mockImplementation(async (url: string) => {
        const [, limit, offset] = /limit=(\d+)&offset=(\d+)/.exec(url)!;
        if (Number(limit) > 50) throw new Error("422");
        const items = set.slice(Number(offset), Number(offset) + Number(limit));
        return { total: set.length, days: 30, items };
      });
    });

    it.each([
      ["others were put back", 45, 130],
      ["new ones came in", 0, 130],
    ])("skips none when %s", async (_, from, to) => {
      set = papers.slice(30, 130);
      await show();
      await tap(/Set aside by the system/);
      await tap("Show more");
      shows(papers.slice(30, 70));
      set = papers.slice(from, to);
      while (more()) await tap("Show more");
      shows(set);
      expect(screen.getByText("These are all of them.")).toHaveFocus();
    });
  });
});
