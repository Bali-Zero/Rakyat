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
const LATE = paper(3, "passport", "Client One already has this document.");

let pages: Record<string, unknown>;
const onBack = vi.fn();
const tap = (name: string | RegExp) =>
  act(async () => {
    fireEvent.click(screen.getByRole("button", { name }));
  });
async function show() {
  const shown = render(<SetAside onBack={onBack} />);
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
    pages = { "0": { total: 1086, days: 30, items: [INVOICE, PHOTO] } };
    apiMock.get.mockImplementation(async (url: string) => {
      const offset = /parked\?limit=20&offset=(\d+)/.exec(url)?.[1];
      if (!offset) return { ocr_pages: [{ text: `Text of ${url}` }] };
      if (!pages[offset]) throw new Error("no answer");
      return pages[offset];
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
    pages["0"] = { total: 0, days: 30, items: [] };
    expect((await show()).container).toBeEmptyDOMElement();
    pages = {};
    expect((await show()).container).toBeEmptyDOMElement();
  });

  it("shows the document and puts it back in the queue", async () => {
    await show();
    await tap(/Set aside by the system/);
    await tap(/See the invoice/);
    expect(
      screen.getByText("Text of /api/intake/review/1"),
    ).toBeInTheDocument();
    await tap(/Put the invoice back/);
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
      screen.queryByRole("button", { name: /See the invoice/ }),
    ).toBeNull();
  });

  it("keeps a document that was not put back, and drops one that somebody moved", async () => {
    await show();
    await tap(/Set aside by the system/);
    apiMock.post.mockRejectedValueOnce(new ApiError("down", 503));
    await tap(/Put the invoice back/);
    expect(screen.getByRole("alert")).toHaveTextContent(
      "The invoice was not put back. Try again.",
    );
    apiMock.post.mockRejectedValueOnce(new ApiError("not parked", 409));
    await tap(/Put the invoice back/);
    expect(screen.getByRole("alert")).toHaveTextContent(/already moved it/);
    expect(
      screen.queryByRole("button", { name: /See the invoice/ }),
    ).toBeNull();
    expect(onBack).not.toHaveBeenCalled();
  });

  it("adds the next ones without showing one twice", async () => {
    pages["2"] = { total: 1087, days: 30, items: [PHOTO, LATE] };
    await show();
    await tap(/Set aside by the system/);
    await tap("Show more");
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
    expect(screen.getByText(/Client One already has/)).toBeInTheDocument();
    await tap("Show more");
    expect(screen.getByRole("alert")).toHaveTextContent("did not answer");
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
  });
});
