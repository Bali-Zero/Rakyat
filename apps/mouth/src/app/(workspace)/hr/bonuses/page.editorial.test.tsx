import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { get, post, put, del, toast, hrApiMock } = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  del: vi.fn(),
  toast: { success: vi.fn(), error: vi.fn() },
  hrApiMock: {
    listBonuses: vi.fn(),
    listBonusHistorical: vi.fn(),
    listBonusRuns: vi.fn(),
    listEmployees: vi.fn(),
    listBonusPracticeTypes: vi.fn(),
    getCapabilities: vi.fn(),
  },
}));
vi.mock("@/lib/api", () => ({ api: { get, post, put, delete: del } }));
vi.mock("@/lib/api/hr/hr", () => hrApiMock);
vi.mock("sonner", () => ({ toast }));

import { ApiError } from "@/lib/api/error-handler";
import BonusesPage from "./page";

const queueItem = (over: Record<string, unknown>) => ({
  id: "e1",
  team_member_id: "member-a",
  member_name: "Contributor A",
  published_on: "2026-11-29",
  kind: "article",
  origin: "news_room",
  title: "Article piece",
  proof_url: "https://example.com/article",
  canonical_proof_url: "https://example.com/article",
  decision: null,
  status: "pending",
  version: 4,
  has_visa_hold: false,
  ...over,
});

const QUEUE = {
  items: [
    queueItem({}),
    queueItem({
      id: "e2",
      kind: "carousel",
      origin: "wr2",
      title: "Carousel piece",
      member_name: "Contributor B",
      version: 7,
      has_visa_hold: true,
    }),
    queueItem({
      id: "e3",
      title: "Decided piece",
      decision: "rejected",
      status: "rejected",
    }),
  ],
  booked: [
    {
      ledger_id: 70801,
      entry_id: "e9",
      member_name: "Contributor A",
      kind: "carousel",
      decision: "excellent",
      amount_idr: 90000,
      ledger_status: "approved",
      bonus_month: "2026-11-01",
    },
  ],
  rates: {
    article_approved: 6000,
    carousel_good: 55000,
    carousel_excellent: 120000,
  },
  run: {
    bonus_month: "2026-11-01",
    closed: false,
    approval_opens_on: "2026-12-06",
  },
};

const archiveRow = (id: number, over: Record<string, unknown> = {}) => ({
  id,
  team_member_id: "member-a",
  member_name: "Contributor A",
  source_sheet: "Sheet Nov",
  source_row: id,
  published_on: "2026-11-06",
  kind: "article",
  title: `Old piece ${id}`,
  proof_url: "https://example.com/old",
  decision: "approved",
  source_idr: 50000,
  needs_reconciliation: false,
  ...over,
});

let access = { can_contribute: false, can_review: true, can_configure: false };
const archiveUrls: URLSearchParams[] = [];

beforeEach(() => {
  vi.clearAllMocks();
  archiveUrls.length = 0;
  access = { can_contribute: false, can_review: true, can_configure: false };
  hrApiMock.listBonuses.mockResolvedValue({ bonuses: [], count: 0 });
  hrApiMock.listBonusHistorical.mockResolvedValue({ records: [] });
  hrApiMock.listBonusRuns.mockResolvedValue({ runs: [] });
  hrApiMock.listEmployees.mockResolvedValue({ employees: [] });
  hrApiMock.listBonusPracticeTypes.mockResolvedValue({ practice_types: [] });
  hrApiMock.getCapabilities.mockResolvedValue({ hr_edit: true });
  get.mockImplementation(async (url: string) => {
    if (url.endsWith("/access")) return access;
    if (url.includes("/queue")) return QUEUE;
    if (url.includes("/historical")) {
      const params = new URLSearchParams(url.split("?")[1]);
      if (params.get("limit") === "50") archiveUrls.push(params);
      return {
        items: [
          archiveRow(1),
          archiveRow(2, {
            published_on: null,
            decision: null,
            proof_url: null,
            source_idr: null,
            needs_reconciliation: true,
          }),
        ],
        total: 151,
        months: ["2026-11", "2026-10"],
      };
    }
    throw new Error(`unexpected ${url}`);
  });
  post.mockResolvedValue({});
});

async function openQueue() {
  render(<BonusesPage />);
  fireEvent.click(
    await screen.findByRole("tab", { name: "Editorial Queue (2)" }),
  );
}

const card = (title: string) =>
  within(screen.getByText(title).closest("li") as HTMLElement);

const amountOf = (title: string) =>
  screen.getByLabelText(`Bonus amount for ${title}`) as HTMLInputElement;

describe("bonuses page: editorial tabs", () => {
  it("leaves the page unchanged without can_review", async () => {
    access = { can_contribute: true, can_review: false, can_configure: false };
    render(<BonusesPage />);
    await screen.findByRole("button", { name: "CSV" });
    expect(screen.queryByRole("tablist")).toBeNull();
    expect(get.mock.calls.map(([url]) => url)).toEqual([
      "/api/hr/editorial/access",
    ]);
  });

  it("counts pending entries and archive rows, and lists the booked ledger", async () => {
    await openQueue();
    expect(
      screen.getByRole("tab", { name: "Historical Archive (151)" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Decided piece")).toBeNull();
    expect(screen.queryByRole("button", { name: "CSV" })).toBeNull();
    const booked = within(
      screen.getByRole("region", { name: "Booked in the bonus ledger" }),
    );
    expect(booked.getByText("#70801")).toBeInTheDocument();
    expect(booked.getByText("Carousel Excellent")).toBeInTheDocument();
    expect(booked.getByText("approved")).toBeInTheDocument();
    expect(booked.getByText("Nov 2026 run")).toBeInTheDocument();
  });

  it("offers per-kind buttons from live rates and flags a visa hold", async () => {
    await openQueue();
    const article = card("Article piece");
    expect(amountOf("Article piece").value).toBe("6.000");
    expect(
      article.getByRole("button", { name: "Approve → Ledger" }),
    ).toBeEnabled();
    expect(article.queryByRole("button", { name: /Excellent/ })).toBeNull();
    expect(article.queryByText("Payout may be held (visa)")).toBeNull();
    const carousel = card("Carousel piece");
    expect(amountOf("Carousel piece").value).toBe("120.000");
    expect(carousel.getByRole("button", { name: "Good (Rp\u00a055.000)" })).toBeEnabled();
    expect(
      carousel.getByRole("button", { name: "Excellent (Rp\u00a0120.000)" }),
    ).toBeEnabled();
    expect(carousel.queryByRole("button", { name: /Approve/ })).toBeNull();
    expect(carousel.getByText("Payout may be held (visa)")).toBeInTheDocument();
  });

  it.each([
    ["Article piece", "Approve → Ledger", "e1", "approved", 6000, 4],
    ["Carousel piece", "Good (Rp\u00a055.000)", "e2", "good", 55000, 7],
    ["Carousel piece", "Excellent (Rp\u00a0120.000)", "e2", "excellent", 120000, 7],
  ])(
    "%s: %s posts its own rate with the version, then re-reads",
    async (title, button, id, decision, amount, version) => {
      await openQueue();
      fireEvent.click(card(title).getByRole("button", { name: button }));
      await waitFor(() => expect(toast.success).toHaveBeenCalled());
      expect(post).toHaveBeenCalledWith(
        `/api/hr/editorial/entries/${id}/review`,
        {
          decision,
          amount_idr: amount,
          version,
        },
      );
      await waitFor(() =>
        expect(hrApiMock.listBonuses).toHaveBeenCalledTimes(2),
      );
      expect(get.mock.calls.filter(([u]) => u.includes("/queue"))).toHaveLength(
        2,
      );
    },
  );

  it("sends a typed amount and shows it on both carousel buttons", async () => {
    await openQueue();
    fireEvent.change(amountOf("Carousel piece"), {
      target: { value: "75000" },
    });
    const carousel = card("Carousel piece");
    expect(
      carousel.getByRole("button", { name: "Excellent (Rp\u00a075.000)" }),
    ).toBeEnabled();
    fireEvent.click(carousel.getByRole("button", { name: "Good (Rp\u00a075.000)" }));
    await waitFor(() => expect(post).toHaveBeenCalled());
    expect(post.mock.calls[0][1]).toEqual({
      decision: "good",
      amount_idr: 75000,
      version: 7,
    });
  });

  it("GUILT: a typed amount above a million shows exactly on the buttons it books", async () => {
    await openQueue();
    fireEvent.change(amountOf("Carousel piece"), {
      target: { value: "1234567" },
    });
    const carousel = card("Carousel piece");
    expect(
      carousel.getByRole("button", { name: "Excellent (Rp\u00a01.234.567)" }),
    ).toBeEnabled();
    fireEvent.click(
      carousel.getByRole("button", { name: "Good (Rp\u00a01.234.567)" }),
    );
    await waitFor(() => expect(post).toHaveBeenCalled());
    expect(post.mock.calls[0][1]).toEqual({
      decision: "good",
      amount_idr: 1234567,
      version: 7,
    });
  });

  it.each(["", "0", "100000001", "5000.50", "50,000", "-1"])(
    "refuses to approve the amount %j",
    async (value) => {
      await openQueue();
      fireEvent.change(amountOf("Article piece"), { target: { value } });
      const article = card("Article piece");
      expect(
        article.getByRole("button", { name: "Approve → Ledger" }),
      ).toBeDisabled();
      expect(article.getByRole("alert")).toHaveTextContent("whole rupiah");
      expect(article.getByRole("button", { name: "Reject" })).toBeEnabled();
    },
  );

  it("rejects with an optional note capped at 300 characters", async () => {
    await openQueue();
    const article = card("Article piece");
    fireEvent.click(article.getByRole("button", { name: "Reject" }));
    const note = article.getByLabelText("Rejection note (optional)");
    expect(note).toHaveAttribute("maxlength", "300");
    fireEvent.change(note, { target: { value: "  Not the author  " } });
    fireEvent.click(article.getByRole("button", { name: "Confirm reject" }));
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith("Entry rejected"),
    );
    expect(post.mock.calls[0][1]).toEqual({
      decision: "rejected",
      note: "Not the author",
      version: 4,
    });
  });

  it("omits an empty rejection note", async () => {
    await openQueue();
    const article = card("Article piece");
    fireEvent.click(article.getByRole("button", { name: "Reject" }));
    fireEvent.click(article.getByRole("button", { name: "Confirm reject" }));
    await waitFor(() => expect(post).toHaveBeenCalled());
    expect(JSON.stringify(post.mock.calls[0][1])).toBe(
      '{"decision":"rejected","version":4}',
    );
  });

  it("on a 409 shows the mapped message and re-reads the queue", async () => {
    post.mockRejectedValue(
      new ApiError("conflict", 409, { code: "version_conflict" }),
    );
    await openQueue();
    fireEvent.click(
      card("Article piece").getByRole("button", { name: "Approve → Ledger" }),
    );
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "This entry changed since you opened it. Check the latest version and try again.",
      ),
    );
    await waitFor(() =>
      expect(get.mock.calls.filter(([u]) => u.includes("/queue"))).toHaveLength(
        2,
      ),
    );
    expect(toast.success).not.toHaveBeenCalled();
  });

  it.each([
    ["1", 1],
    ["100000000", 100000000],
  ])(
    "accepts the amount %s at the edge of the range",
    async (value, amount) => {
      await openQueue();
      fireEvent.change(amountOf("Article piece"), { target: { value } });
      fireEvent.click(
        card("Article piece").getByRole("button", { name: "Approve → Ledger" }),
      );
      await waitFor(() => expect(post).toHaveBeenCalled());
      expect(post.mock.calls[0][1]).toMatchObject({ amount_idr: amount });
    },
  );

  it("drops a reviewed card once the queue is read again", async () => {
    const healthy = get.getMockImplementation()!;
    let reviewed = false;
    get.mockImplementation(async (url: string) =>
      url.includes("/queue") && reviewed
        ? { ...QUEUE, items: QUEUE.items.filter((i) => i.id !== "e1") }
        : healthy(url),
    );
    post.mockImplementation(async () => {
      reviewed = true;
      return {};
    });
    await openQueue();
    fireEvent.click(
      card("Article piece").getByRole("button", { name: "Approve → Ledger" }),
    );
    await waitFor(() => expect(screen.queryByText("Article piece")).toBeNull());
    expect(screen.getByText("Carousel piece")).toBeInTheDocument();
  });

  it("ignores a slower, older queue answer that would restore a reviewed card", async () => {
    const healthy = get.getMockImplementation()!;
    let queueReads = 0;
    let releaseSlow: (value: unknown) => void = () => {};
    get.mockImplementation(async (url: string) => {
      if (!url.includes("/queue")) return healthy(url);
      queueReads += 1;
      if (queueReads === 2) {
        return new Promise((resolve) => {
          releaseSlow = resolve;
        });
      }
      if (queueReads === 3) return { ...QUEUE, items: [] };
      return QUEUE;
    });
    await openQueue();
    fireEvent.click(
      card("Article piece").getByRole("button", { name: "Approve → Ledger" }),
    );
    await waitFor(() => expect(queueReads).toBe(2));
    fireEvent.click(
      card("Carousel piece").getByRole("button", { name: "Good (Rp\u00a055.000)" }),
    );
    await waitFor(() => expect(queueReads).toBe(3));
    await waitFor(() => expect(screen.queryByText("Article piece")).toBeNull());
    releaseSlow(QUEUE);
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.queryByText("Article piece")).toBeNull();
    expect(screen.queryByText("Carousel piece")).toBeNull();
  });

  it("shows a fallback for a booked row without a member name", async () => {
    const healthy = get.getMockImplementation()!;
    get.mockImplementation(async (url: string) =>
      url.includes("/queue")
        ? {
            ...QUEUE,
            items: [queueItem({ member_name: null })],
            booked: [{ ...QUEUE.booked[0], member_name: null }],
          }
        : healthy(url),
    );
    render(<BonusesPage />);
    fireEvent.click(
      await screen.findByRole("tab", { name: "Editorial Queue (1)" }),
    );
    await screen.findByText("Article piece");
    expect(screen.getAllByText(/Unknown member/).length).toBeGreaterThanOrEqual(
      2,
    );
    expect(document.body.textContent).not.toMatch(/null/);
  });

  it("shows no actionable card when the queue cannot be read, and retries", async () => {
    const healthy = get.getMockImplementation()!;
    let broken = true;
    get.mockImplementation(async (url: string) => {
      if (broken && url.includes("/queue")) throw new Error("down");
      return healthy(url);
    });
    render(<BonusesPage />);
    fireEvent.click(
      await screen.findByRole("tab", { name: "Editorial Queue" }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "could not be loaded",
    );
    broken = false;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Article piece")).toBeInTheDocument();
  });
});

describe("bonuses page: historical archive", () => {
  async function openArchive() {
    render(<BonusesPage />);
    fireEvent.click(
      await screen.findByRole("tab", { name: /Historical Archive/ }),
    );
    await screen.findByText("Old piece 1");
  }

  it("is read-only, with status pills and dashes for unknown values", async () => {
    await openArchive();
    expect(
      screen.getByText("Read-only · No payroll payout generated"),
    ).toBeInTheDocument();
    expect(screen.getByText("Historical · Approved")).toBeInTheDocument();
    expect(screen.getByText("Unconfirmed · Reconcile")).toBeInTheDocument();
    const row = screen.getByText("Old piece 2").closest("tr") as HTMLElement;
    expect(within(row).getAllByText("—")).toHaveLength(3);
    expect(within(row).queryByRole("button")).toBeNull();
    expect(screen.getByText("06/11/2026")).toBeInTheDocument();
  });

  it("shows an error when the archive cannot be read, and retries", async () => {
    const healthy = get.getMockImplementation()!;
    let broken = true;
    get.mockImplementation(async (url: string) => {
      if (broken && url.includes("/historical") && url.includes("limit=50")) {
        throw new Error("down");
      }
      return healthy(url);
    });
    render(<BonusesPage />);
    fireEvent.click(
      await screen.findByRole("tab", { name: /Historical Archive/ }),
    );
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.queryByText("Old piece 1")).toBeNull();
    broken = false;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Old piece 1")).toBeInTheDocument();
  });

  it("filters by month, searches and pages, resetting the offset on a new filter", async () => {
    await openArchive();
    const last = () => Object.fromEntries(archiveUrls[archiveUrls.length - 1]);
    expect(last()).toEqual({ limit: "50", offset: "0" });
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => expect(last().offset).toBe("50"));
    fireEvent.change(screen.getByLabelText("Archive month"), {
      target: { value: "2026-10" },
    });
    await waitFor(() =>
      expect(last()).toEqual({ month: "2026-10", limit: "50", offset: "0" }),
    );
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Next" })).toBeEnabled(),
    );
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => expect(last().offset).toBe("50"));
    fireEvent.change(screen.getByLabelText("Search the archive"), {
      target: { value: " visa " },
    });
    await waitFor(() =>
      expect(last()).toEqual({
        month: "2026-10",
        q: "visa",
        limit: "50",
        offset: "0",
      }),
    );
  });
});
