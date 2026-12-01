import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import {
  afterAll,
  beforeAll,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from "vitest";

const { get, post, put, del, getProfile, toast } = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  del: vi.fn(),
  getProfile: vi.fn(),
  toast: { success: vi.fn(), error: vi.fn() },
}));
vi.mock("@/lib/api", () => ({
  api: { get, post, put, delete: del, getProfile },
}));
vi.mock("sonner", () => ({ toast }));

import { ApiError } from "@/lib/api/error-handler";
import type { EditorialEntry } from "@/lib/api/hr/editorial";
import EditorialPage from "./page";

const entry = (over: Partial<EditorialEntry>): EditorialEntry => ({
  id: "e1",
  team_member_id: "member-a",
  member_name: "Contributor A",
  published_on: "2026-11-29",
  kind: "article",
  origin: "news_room",
  title: "Pending piece",
  proof_url: "https://example.com/1",
  canonical_proof_url: "https://example.com/1",
  decision: null,
  approved_idr: null,
  decision_note: null,
  decided_by: null,
  decided_at: null,
  ledger_id: null,
  ledger_status: null,
  status: "pending",
  version: 4,
  created_at: "2026-11-29T01:00:00Z",
  updated_at: "2026-11-29T01:00:00Z",
  ...over,
});

const ITEMS = [
  entry({}),
  entry({
    id: "e2",
    title: "Reversed piece",
    kind: "carousel",
    origin: "wr2",
    decision: "excellent",
    approved_idr: 100000,
    ledger_id: 70801,
    ledger_status: "reversed",
    status: "reversed",
  }),
  entry({
    id: "e3",
    title: "Paid piece",
    decision: "approved",
    approved_idr: 5000,
    ledger_id: 70901,
    ledger_status: "paid",
    status: "paid",
  }),
  entry({
    id: "e4",
    title: "Other pending piece",
    team_member_id: "member-b",
    member_name: "Contributor B",
  }),
];

const CANDIDATE = {
  kind: "carousel",
  origin: "wr2",
  published_on: "2026-11-28",
  title: "Candidate piece",
  proof_url: "https://example.com/c",
  canonical_proof_url: "https://example.com/c",
};

function serve(
  access: { can_contribute: boolean; can_review: boolean },
  items = ITEMS,
) {
  get.mockImplementation(async (url: string) => {
    if (url.endsWith("/access")) return { ...access, can_configure: false };
    if (url.endsWith("/candidates")) return { items: [CANDIDATE] };
    return {
      month: "2026-11",
      run: {
        bonus_month: "2026-11-01",
        closed: false,
        approval_opens_on: "2026-12-05",
      },
      items,
      totals: {
        approved_idr: 200000,
        approved_count: 2,
        pending_count: 2,
        rejected_count: 0,
        articles: 3,
        carousels: 1,
      },
    };
  });
}

const CONTRIBUTOR = { can_contribute: true, can_review: false };

async function table() {
  return within(
    await screen.findByRole("table", { name: "Editorial entries" }),
  );
}
const rowOf = (t: Awaited<ReturnType<typeof table>>, title: string) =>
  within(t.getByText(title).closest("tr")!);

describe("/hr/editorial", () => {
  beforeAll(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-11-30T04:00:00Z"));
  });
  afterAll(() => {
    vi.useRealTimers();
  });
  beforeEach(() => {
    vi.clearAllMocks();
    getProfile.mockResolvedValue({ id: "member-a" });
  });

  it("asks for no entries when the member has neither flag", async () => {
    serve({ can_contribute: false, can_review: false });
    render(<EditorialPage />);
    expect(
      await screen.findByText("You do not have access to Editorial."),
    ).toBeInTheDocument();
    expect(get.mock.calls.map((c) => c[0])).toEqual([
      "/api/hr/editorial/access",
    ]);
    expect(screen.queryByText("Add Entry")).not.toBeInTheDocument();
  });

  it("shows the KPIs and offers Edit and Delete on pending rows only", async () => {
    serve(CONTRIBUTOR, ITEMS.slice(0, 3));
    render(<EditorialPage />);
    const t = await table();
    const kpis = within(screen.getByTestId("editorial-kpis"));
    expect(kpis.getByText(/200\.000/)).toBeInTheDocument();
    expect(kpis.getByText("2 items")).toBeInTheDocument();
    expect(kpis.getByText("3 Articles · 1 Carousel")).toBeInTheDocument();
    expect(kpis.getByText("OPEN · Closes 5 Dec 2026")).toBeInTheDocument();

    const pending = rowOf(t, "Pending piece");
    expect(pending.getByText("Edit")).toBeInTheDocument();
    expect(pending.getByText("Delete")).toBeInTheDocument();
    expect(pending.queryByText("Locked")).not.toBeInTheDocument();

    for (const [title, pill] of [
      ["Reversed piece", "Reversed · #70801"],
      ["Paid piece", "Paid · #70901"],
    ]) {
      const row = rowOf(t, title);
      expect(row.getByText(pill)).toBeInTheDocument();
      expect(row.getByText("Locked")).toBeInTheDocument();
      expect(row.queryByText("Edit")).not.toBeInTheDocument();
      expect(row.queryByText("Delete")).not.toBeInTheDocument();
    }
    expect(getProfile).not.toHaveBeenCalled();
  });

  it("gives a reviewer who also contributes no actions on other people's rows", async () => {
    serve({ can_contribute: true, can_review: true });
    render(<EditorialPage />);
    const t = await table();
    await waitFor(() =>
      expect(rowOf(t, "Pending piece").getByText("Edit")).toBeInTheDocument(),
    );
    expect(
      rowOf(t, "Other pending piece").queryByText("Edit"),
    ).not.toBeInTheDocument();
  });

  it("gives a review-only admin no contributor actions", async () => {
    serve({ can_contribute: false, can_review: true });
    render(<EditorialPage />);
    const t = await table();
    expect(t.queryByText("Edit")).not.toBeInTheDocument();
    expect(screen.queryByText("Add Entry")).not.toBeInTheDocument();
    expect(screen.queryByText("Paste from Excel")).not.toBeInTheDocument();
  });

  it("sends the version on edit and explains a version conflict", async () => {
    serve(CONTRIBUTOR, [ITEMS[0]]);
    put.mockRejectedValue(
      new ApiError("conflict", 409, { code: "version_conflict" }),
    );
    render(<EditorialPage />);
    fireEvent.click((await table()).getByText("Edit"));
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        expect.stringContaining("changed since you opened it"),
      ),
    );
    expect(put).toHaveBeenCalledWith("/api/hr/editorial/entries/e1", {
      published_on: "2026-11-29",
      kind: "article",
      title: "Pending piece",
      proof_url: "https://example.com/1",
      version: 4,
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("deletes only after a confirmation", async () => {
    serve(CONTRIBUTOR, [ITEMS[0]]);
    del.mockResolvedValue({});
    render(<EditorialPage />);
    const t = await table();
    fireEvent.click(t.getByText("Delete"));
    expect(del).not.toHaveBeenCalled();
    fireEvent.click(t.getByText("Yes, delete"));
    await waitFor(() =>
      expect(del).toHaveBeenCalledWith("/api/hr/editorial/entries/e1"),
    );
  });

  it("keeps the same id when an unconfirmed add is retried", async () => {
    serve(CONTRIBUTOR, []);
    post
      .mockRejectedValueOnce(new Error("Request timeout"))
      .mockResolvedValueOnce(entry({}));
    render(<EditorialPage />);
    await screen.findByText("No entries for November 2026.");
    fireEvent.click(screen.getByRole("button", { name: "Add Entry" }));
    fireEvent.change(screen.getByLabelText("Title"), {
      target: { value: "New piece" },
    });
    fireEvent.change(screen.getByLabelText("Proof URL"), {
      target: { value: "https://example.com/new" },
    });
    const submit = () =>
      fireEvent.click(screen.getByRole("button", { name: "Add entry" }));
    submit();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Request timeout",
    );
    submit();
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
    expect(post.mock.calls[1]).toEqual(post.mock.calls[0]);
    expect(post.mock.calls[0][1]).toMatchObject({
      published_on: "2026-11-30",
      origin: "manual",
      title: "New piece",
    });
  });

  it("previews a paste, resolves the date order and saves one bulk payload", async () => {
    serve(CONTRIBUTOR, []);
    post
      .mockRejectedValueOnce(
        new ApiError("dup", 409, { code: "batch_duplicate_url", rows: [0, 1] }),
      )
      .mockResolvedValueOnce({ items: [] });
    render(<EditorialPage />);
    await screen.findByText("No entries for November 2026.");
    fireEvent.click(screen.getByRole("button", { name: "Paste from Excel" }));
    fireEvent.change(screen.getByLabelText("Rows copied from Excel"), {
      target: {
        value: [
          "Date\tType\tTitle\tProof URL",
          "05/11/2026\tArtikel\tFirst\thttps://example.com/a",
          "22/11/2026\tCarousel\tSecond\thttps://example.com/b",
        ].join("\n"),
      },
    });
    expect(screen.getByText(/Ambiguous date detected \(05\/11\/2026\)/));
    expect(screen.getByRole("button", { name: "Save All (0)" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Excel date order"), {
      target: { value: "DMY" },
    });
    const preview = within(screen.getByRole("table", { name: "Preview" }));
    expect(preview.getByText("5 Nov 2026")).toBeInTheDocument();
    expect(
      screen.getByText("1 Article · 1 Carousel across 1 month ready"),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Save All (2)" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /same published link.*row 1, row 2.*Nothing was saved/,
    );
    fireEvent.click(screen.getByRole("button", { name: "Save All (2)" }));
    await waitFor(() => expect(toast.success).toHaveBeenCalled());

    const [url, body] = post.mock.calls[0];
    expect(url).toBe("/api/hr/editorial/entries/bulk");
    const uuid = expect.stringMatching(/^[0-9a-f-]{36}$/);
    expect(body).toEqual({
      entries: [
        {
          id: uuid,
          published_on: "2026-11-05",
          kind: "article",
          title: "First",
          proof_url: "https://example.com/a",
          origin: "excel_bulk",
        },
        {
          id: uuid,
          published_on: "2026-11-22",
          kind: "carousel",
          title: "Second",
          proof_url: "https://example.com/b",
          origin: "excel_bulk",
        },
      ],
    });
    expect(body.entries[0].id).not.toBe(body.entries[1].id);
    expect(post.mock.calls[1][1]).toEqual(body);
  });

  it("blocks pasted dates the server would refuse", async () => {
    serve(CONTRIBUTOR, []);
    render(<EditorialPage />);
    await screen.findByText("No entries for November 2026.");
    fireEvent.click(screen.getByRole("button", { name: "Paste from Excel" }));
    fireEvent.change(screen.getByLabelText("Rows copied from Excel"), {
      target: {
        value: "28/10/2026\tArtikel\tOld\thttps://example.com/old",
      },
    });
    expect(screen.getByRole("status")).toHaveTextContent(
      "28 Oct 2026 is outside the accepted dates",
    );
    expect(screen.getByRole("button", { name: "Save All (0)" })).toBeDisabled();
  });

  it("imports only the selected candidates with their own origin", async () => {
    serve(CONTRIBUTOR, []);
    post.mockResolvedValue({ items: [] });
    render(<EditorialPage />);
    await screen.findByText("No entries for November 2026.");
    fireEvent.click(screen.getByRole("button", { name: "Import News / WR2" }));
    const box = await screen.findByRole("checkbox", {
      name: /Candidate piece/,
    });
    expect(box).not.toBeChecked();
    expect(
      screen.getByRole("tab", { name: /\(1 ready\)/ }),
    ).toBeInTheDocument();
    fireEvent.click(box);
    fireEvent.click(screen.getByRole("button", { name: "Save All (1)" }));
    await waitFor(() => expect(post).toHaveBeenCalled());
    expect(post.mock.calls[0][1].entries).toEqual([
      {
        id: expect.any(String),
        published_on: "2026-11-28",
        kind: "carousel",
        title: "Candidate piece",
        proof_url: "https://example.com/c",
        origin: "wr2",
      },
    ]);
  });

  it("renders an English fallback for a null member name, never the word null", async () => {
    serve({ can_contribute: false, can_review: true }, [
      entry({ id: "e9", title: "Nameless piece", member_name: null }),
    ]);
    const { container } = render(<EditorialPage />);
    await table();
    expect(screen.getAllByText(/Unknown member/).length).toBeGreaterThan(0);
    expect(container.textContent).not.toMatch(/null/);
  });

  it("asks for the month that was chosen", async () => {
    vi.setSystemTime(new Date("2026-12-15T04:00:00Z"));
    try {
      serve(CONTRIBUTOR, ITEMS.slice(0, 1));
      render(<EditorialPage />);
      await waitFor(() =>
        expect(get.mock.calls.map((c) => c[0])).toContain(
          "/api/hr/editorial/entries?month=2026-12",
        ),
      );
      fireEvent.change(screen.getByLabelText("Month"), {
        target: { value: "2026-11" },
      });
      await waitFor(() =>
        expect(get.mock.calls.map((c) => c[0])).toContain(
          "/api/hr/editorial/entries?month=2026-11",
        ),
      );
    } finally {
      vi.setSystemTime(new Date("2026-11-30T04:00:00Z"));
    }
  });

  it("explains that a closed month takes no more changes", async () => {
    serve(CONTRIBUTOR, [ITEMS[0]]);
    del.mockRejectedValue(
      new ApiError("locked", 409, { code: "bonus_period_locked" }),
    );
    render(<EditorialPage />);
    const t = await table();
    fireEvent.click(t.getByText("Delete"));
    fireEvent.click(t.getByText("Yes, delete"));
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        expect.stringContaining("bonus run for that month is closed"),
      ),
    );
  });
});
