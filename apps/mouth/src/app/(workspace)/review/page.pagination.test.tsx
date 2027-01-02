import { ApiError } from "@/lib/api/error-handler";
import {
  act,
  render,
  screen,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import ReviewPage from "./page";

const getUserProfileMock = vi.hoisted(() => vi.fn());
const apiMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  getToken: vi.fn(() => null),
  getProfile: vi.fn(),
  getUserProfile: getUserProfileMock,
  crm: { createClient: vi.fn() },
}));

vi.mock("@/lib/api", () => ({ api: apiMock }));
vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), warn: vi.fn(), info: vi.fn(), debug: vi.fn() },
}));

const VIEWER = "staff@example.test";

function rows(from: number, to: number, receivedBy = VIEWER) {
  return Array.from({ length: to - from + 1 }, (_, i) => ({
    proposal_id: from + i,
    doc_type: `doc_${from + i}`,
    decision: "NO_MATCH",
    source: "whatsapp",
    status: "review_pending",
    received_by: receivedBy,
    entity_candidates: [],
    extracted_fields: {},
    created_at: "2026-06-15T09:00:00Z",
  }));
}

type Page = { items: ReturnType<typeof rows>; total: number };

function serveQueue(...pages: Array<Page | Error>) {
  apiMock.get.mockImplementation(async (endpoint: string) => {
    if (endpoint.startsWith("/api/intake/review/queue")) {
      const next = pages.shift();
      if (!next) throw new Error(`Unexpected GET ${endpoint}`);
      if (next instanceof Error) throw next;
      return next;
    }
    if (endpoint === "/api/intake/review/document-categories")
      return { items: [] };
    throw new Error(`Unexpected GET ${endpoint}`);
  });
}

const queueUrls = () =>
  apiMock.get.mock.calls
    .map((c: unknown[]) => String(c[0]))
    .filter((u: string) => u.startsWith("/api/intake/review/queue"));

const loadMore = () => screen.getByRole("button", { name: "Load more" });
const queryLoadMore = () => screen.queryByRole("button", { name: "Load more" });

describe("ReviewPage queue longer than one page", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getUserProfileMock.mockReturnValue({ email: VIEWER, role: "team" });
  });

  it("says how many rows are shown and the heading counts the server total", async () => {
    serveQueue({ items: rows(1, 50), total: 73 });
    render(<ReviewPage />);
    expect(await screen.findByText("Showing 50 of 73")).toBeInTheDocument();
    expect(
      screen.getByText("73 documents are waiting for your decision."),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("50 shown")).toBeInTheDocument();
    expect(loadMore()).toBeEnabled();
  });

  it("Load more appends the rest once each and then goes away", async () => {
    serveQueue(
      { items: rows(1, 50), total: 73 },
      { items: rows(1, 73), total: 73 },
    );
    render(<ReviewPage />);
    await screen.findByText("Showing 50 of 73");
    fireEvent.click(loadMore());
    expect(await screen.findByLabelText("73 in the queue")).toBeInTheDocument();
    expect(screen.getAllByText("doc_1")).toHaveLength(1);
    expect(screen.getAllByText("doc_73")).toHaveLength(1);
    expect(queryLoadMore()).not.toBeInTheDocument();
    expect(queueUrls()[1]).toBe(
      "/api/intake/review/queue?status=review_pending&limit=100&offset=0",
    );
  });

  it("overlaps the previous page so rows decided elsewhere do not hide others", async () => {
    serveQueue(
      { items: rows(1, 50), total: 120 },
      { items: rows(1, 100), total: 120 },
      { items: rows(53, 120), total: 118 },
    );
    render(<ReviewPage />);
    await screen.findByText("Showing 50 of 120");
    fireEvent.click(loadMore());
    await screen.findByText("Showing 100 of 120");
    fireEvent.click(loadMore());
    await waitFor(() => expect(queryLoadMore()).not.toBeInTheDocument());
    expect(queueUrls()[2]).toBe(
      "/api/intake/review/queue?status=review_pending&limit=100&offset=50",
    );
    expect(screen.getByText("doc_120")).toBeInTheDocument();
    expect(screen.getByText("doc_1")).toBeInTheDocument();
  });

  it("shows no Load more when the total fits in what is shown", async () => {
    serveQueue({ items: rows(1, 3), total: 3 });
    render(<ReviewPage />);
    expect(
      await screen.findByText("3 documents are waiting for your decision."),
    ).toBeInTheDocument();
    expect(queryLoadMore()).not.toBeInTheDocument();
    expect(screen.queryByText(/^Showing /)).not.toBeInTheDocument();
  });

  it("does not claim the whole total for an admin whose queue is global", async () => {
    getUserProfileMock.mockReturnValue({ email: VIEWER, role: "admin" });
    serveQueue({
      items: [...rows(1, 2), ...rows(3, 50, "other@example.test")],
      total: 73,
    });
    render(<ReviewPage />);
    expect(
      await screen.findByText(
        "2 of the 50 shown are waiting for your decision — 73 in the queue.",
      ),
    ).toBeInTheDocument();
  });

  it.each([
    [2, "2 documents in the queue."],
    [1, "1 document in the queue."],
    [73, "73 documents in the queue."],
  ])(
    "only counts when no loaded row is the viewer's (%i in the queue)",
    async (total, heading) => {
      getUserProfileMock.mockReturnValue({ email: VIEWER, role: "admin" });
      serveQueue({
        items: rows(1, Math.min(total, 50), "other@example.test"),
        total,
      });
      render(<ReviewPage />);
      expect(await screen.findByText(heading)).toBeInTheDocument();
    },
  );

  it("counts only what is shown for an admin who owns every loaded row", async () => {
    getUserProfileMock.mockReturnValue({ email: VIEWER, role: "admin" });
    serveQueue({ items: rows(1, 50), total: 73 });
    render(<ReviewPage />);
    expect(
      await screen.findByText(
        "50 of the 50 shown are waiting for your decision — 73 in the queue.",
      ),
    ).toBeInTheDocument();
  });

  it("a failed Load more keeps the loaded rows and can be retried", async () => {
    serveQueue({ items: rows(1, 50), total: 73 }, new ApiError("boom", 500), {
      items: rows(1, 73),
      total: 73,
    });
    render(<ReviewPage />);
    await screen.findByText("Showing 50 of 73");
    fireEvent.click(loadMore());
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not load more documents.",
    );
    expect(screen.getByText("doc_50")).toBeInTheDocument();
    expect(screen.getByText("Showing 50 of 73")).toBeInTheDocument();
    fireEvent.click(loadMore());
    expect(await screen.findByLabelText("73 in the queue")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it.each([401, 403])(
    "a Load more refused with %i clears the previous viewer's rows",
    async (status) => {
      serveQueue({ items: rows(1, 50), total: 73 }, new ApiError("no", status));
      render(<ReviewPage />);
      await screen.findByText("Showing 50 of 73");
      fireEvent.click(loadMore());
      expect(await screen.findByRole("alert")).toHaveTextContent(
        "Could not load the review queue.",
      );
      expect(screen.queryByText("doc_1")).not.toBeInTheDocument();
      expect(queryLoadMore()).not.toBeInTheDocument();
    },
  );

  it("drops a Load more that answers after the queue was reloaded", async () => {
    let answerLate: (page: Page) => void = () => {};
    let queueCalls = 0;
    apiMock.get.mockImplementation(async (endpoint: string) => {
      if (endpoint.startsWith("/api/intake/review/queue")) {
        queueCalls += 1;
        if (queueCalls === 1) return { items: rows(1, 50), total: 73 };
        if (queueCalls === 2)
          return new Promise<Page>((resolve) => (answerLate = resolve));
        return { items: rows(2, 3), total: 2 };
      }
      if (endpoint === "/api/intake/review/1") return rows(1, 1)[0];
      return { items: [] };
    });
    apiMock.post.mockResolvedValue({ claim_token: "tok-1" });
    vi.spyOn(window, "prompt").mockReturnValue("");

    render(<ReviewPage />);
    await screen.findByText("Showing 50 of 73");
    fireEvent.click(loadMore());
    fireEvent.click(screen.getAllByRole("button", { name: "Review" })[0]);
    fireEvent.click(await screen.findByRole("button", { name: "Reject" }));
    await screen.findByLabelText("2 in the queue");

    await act(async () => answerLate({ items: rows(1, 73), total: 73 }));
    expect(screen.getByLabelText("2 in the queue")).toBeInTheDocument();
    expect(screen.queryByText("doc_73")).not.toBeInTheDocument();
  });
});
