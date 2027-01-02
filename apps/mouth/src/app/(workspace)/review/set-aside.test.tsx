import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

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
const papers = (n: number) =>
  Array.from({ length: n }, (_, i) => paper(100 + i, "ticket", `Reason ${i}!`));

let set: ReturnType<typeof paper>[];
let down: boolean;
const tap = (name: string | RegExp) =>
  act(async () => {
    fireEvent.click(screen.getByRole("button", { name }));
  });
async function show() {
  const shown = render(<SetAside />);
  await act(async () => {});
  return shown;
}
const picture = {
  ok: true,
  headers: { get: () => "image/png" },
  blob: async () => new Blob(["x"], { type: "image/png" }),
};

describe("SetAside", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    down = false;
    set = [
      paper(1, "invoice", "One of our own invoices."),
      paper(2, "unknown", "Photo of an object."),
    ];
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({ ok: false, status: 410 })),
    );
    let pictures = 0;
    vi.stubGlobal(
      "URL",
      Object.assign(URL, {
        createObjectURL: vi.fn(() => `blob:${(pictures += 1)}`),
        revokeObjectURL: vi.fn(),
      }),
    );
    apiMock.get.mockImplementation(async (url: string) => {
      const asked = /parked\?limit=(\d+)&offset=(\d+)/.exec(url);
      if (!asked) return { ocr_pages: [{ text: `Text of ${url}` }] };
      const [limit, offset] = [Number(asked[1]), Number(asked[2])];
      if (down || limit > 50) throw new Error("no answer");
      return {
        total: set.length,
        days: 30,
        items: set.slice(offset, offset + limit),
      };
    });
  });

  it("says how many, and lists them only when it is opened", async () => {
    await show();
    expect(
      screen.getByText(/2 documents in the last 30 days/),
    ).toBeInTheDocument();
    expect(screen.queryByText(/One of our own invoices/)).toBeNull();
    await tap(/Set aside by the system/);
    expect(
      screen.getByText("One of our own invoices. Arrived 2 January 2027"),
    ).toBeInTheDocument();
    expect(screen.getByText("document")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Show more" })).toBeNull();
  });

  it("is not there when nothing was set aside or the list does not answer", async () => {
    set = [];
    expect((await show()).container).toBeEmptyDOMElement();
    down = true;
    expect((await show()).container).toBeEmptyDOMElement();
  });

  it("shows a document and changes nothing", async () => {
    await show();
    await tap(/Set aside by the system/);
    await tap(/See it: the invoice, One of our own invoices/);
    expect(
      screen.getByText("Text of /api/intake/review/1"),
    ).toBeInTheDocument();
    await tap(/See it: the document/);
    expect(screen.queryByText("Text of /api/intake/review/1")).toBeNull();
    expect(
      screen.getByText("Text of /api/intake/review/2"),
    ).toBeInTheDocument();
    await tap(/Hide: the document/);
    expect(screen.queryByText(/Text of/)).toBeNull();
    expect(apiMock.post).not.toHaveBeenCalled();
  });

  it("keeps each picture as long as it is open", async () => {
    let late!: (r: unknown) => void;
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockImplementationOnce(() => new Promise((done) => (late = done)))
        .mockResolvedValue(picture),
    );
    await show();
    await tap(/Set aside by the system/);
    await tap(/See it: the invoice/);
    await tap(/Hide: the invoice/);
    await tap(/See it: the invoice/);
    expect(screen.getByRole("img")).toHaveAttribute("src", "blob:1");
    await act(async () => late(picture));
    expect(screen.getByRole("img")).toHaveAttribute("src", "blob:1");
    expect(vi.mocked(URL.revokeObjectURL).mock.calls).toEqual([["blob:2"]]);
    await tap(/Hide: the invoice/);
    expect(vi.mocked(URL.revokeObjectURL).mock.calls).toEqual([
      ["blob:2"],
      ["blob:1"],
    ]);
  });

  it("shows the text when the browser cannot draw the picture", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(picture));
    await show();
    await tap(/Set aside by the system/);
    await tap(/See it: the invoice/);
    await act(async () => {
      fireEvent.error(screen.getByRole("img"));
    });
    expect(
      screen.getByText("Text of /api/intake/review/1"),
    ).toBeInTheDocument();
  });

  it("keeps the list when the next ones do not come", async () => {
    set = papers(30);
    await show();
    await tap(/Set aside by the system/);
    down = true;
    await tap("Show more");
    expect(screen.getByRole("alert")).toHaveTextContent("did not answer");
    expect(screen.getAllByRole("listitem")).toHaveLength(20);
    down = false;
    await tap("Show more");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getAllByRole("listitem")).toHaveLength(30);
  });

  it.each([
    ["others were put back", 45],
    ["new ones came in", 0],
  ])("skips none when %s, and keeps the keyboard", async (_, from) => {
    const all = papers(130);
    set = all.slice(30);
    await show();
    await tap(/Set aside by the system/);
    const more = screen.getByRole("button", { name: "Show more" });
    more.focus();
    await tap("Show more");
    expect(screen.getAllByRole("listitem")).toHaveLength(40);
    set = all.slice(from);
    while (screen.queryByRole("button", { name: "Show more" }))
      await tap("Show more");
    expect(screen.getAllByRole("listitem")).toHaveLength(set.length);
    for (const { why } of set)
      expect(screen.getByText(new RegExp(why))).toBeInTheDocument();
    expect(more).toHaveFocus();
    expect(more).toHaveTextContent("End of the list");
    const asked = apiMock.get.mock.calls.length;
    await tap("End of the list");
    expect(apiMock.get.mock.calls).toHaveLength(asked);
  });

  it.each([
    ["goes out", 1],
    ["comes in", -1],
  ])("skips none when one %s between two answers", async (_, by) => {
    const all = papers(112);
    set = all.slice(1, 111);
    await show();
    await tap(/Set aside by the system/);
    for (let i = 0; i < 4; i += 1) await tap("Show more");
    expect(screen.getAllByRole("listitem")).toHaveLength(100);
    const answer = apiMock.get.getMockImplementation()!;
    apiMock.get.mockImplementation(async (url: string) => {
      const page = await answer(url);
      if (url.endsWith("offset=0")) set = all.slice(1 + by, 111);
      return page;
    });
    await tap("Show more");
    expect(screen.getAllByRole("listitem")).toHaveLength(set.length);
    for (const { why } of set)
      expect(screen.getByText(new RegExp(why))).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "End of the list" }),
    ).toBeInTheDocument();
  });
});
