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

let candidateList: (typeof CANDIDATE)[] = [CANDIDATE];

const RATES = {
  article_approved: 6000,
  carousel_good: 55000,
  carousel_excellent: 120000,
};

function serve(
  access: { can_contribute: boolean; can_review: boolean },
  items = ITEMS,
  otherMonths: Record<string, EditorialEntry[]> = {},
  closed = false,
) {
  get.mockImplementation(async (url: string) => {
    if (url.endsWith("/access")) return { ...access, can_configure: false };
    if (url.endsWith("/candidates")) return { items: candidateList };
    const month =
      new URL(url, "http://localhost").searchParams.get("month") ?? "2026-11";
    if (url.includes("/queue")) {
      return {
        items: (month === "2026-11" ? items : (otherMonths[month] ?? [])).map(
          (item) => ({ ...item, has_visa_hold: false }),
        ),
        booked: [],
        rates: RATES,
        run: {
          bonus_month: `${month}-01`,
          closed,
          approval_opens_on: "2026-12-05",
        },
      };
    }
    return {
      month,
      run: {
        bonus_month: `${month}-01`,
        closed,
        approval_opens_on: "2026-12-05",
      },
      items: month === "2026-11" ? items : (otherMonths[month] ?? []),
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
    candidateList = [CANDIDATE];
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

  describe("deciding in the row", () => {
    const REVIEWER = { can_contribute: false, can_review: true };
    const APPROVED = entry({
      decision: "approved",
      approved_idr: 6000,
      ledger_id: 764,
      ledger_status: "approved",
      status: "approved",
    });
    const asAdmin = () => getProfile.mockResolvedValue({ id: "admin-1" });
    const enabled = (row: ReturnType<typeof rowOf>, name: string) =>
      waitFor(() => {
        const found = row.getByRole("button", { name });
        expect(found).toBeEnabled();
        return found;
      });
    const deferredRead = () => {
      const answer = get.getMockImplementation()!;
      let release: () => void = () => {};
      const gate = new Promise<void>((resolve) => (release = resolve));
      let armed = false;
      get.mockImplementation(async (url: string) => {
        const result = await answer(url);
        if (armed && url.includes("/entries?")) await gate;
        return result;
      });
      return { arm: () => (armed = true), release };
    };

    it("shows the result in the same row before the re-read lands", async () => {
      asAdmin();
      serve(REVIEWER, [ITEMS[0], ITEMS[3]]);
      post.mockResolvedValue(APPROVED);
      const read = deferredRead();
      render(<EditorialPage />);
      const t = await table();
      const row = rowOf(t, "Pending piece");
      const other = rowOf(t, "Other pending piece");
      const button = await enabled(row, "Approve · Rp\u00a06.000");
      read.arm();
      fireEvent.click(button);
      expect(row.getByRole("button", { name: "Saving…" })).toBeDisabled();
      expect(other.getByRole("button", { name: "Approve · Rp\u00a06.000" })).toBeEnabled();
      await waitFor(() =>
        expect(post).toHaveBeenCalledWith(
          "/api/hr/editorial/entries/e1/review",
          { decision: "approved", amount_idr: 6000, version: 4 },
        ),
      );
      expect(await row.findByText("Approved · #764")).toBeInTheDocument();
      expect(row.getByText(/6\.000/)).toBeInTheDocument();
      expect(row.queryByRole("button", { name: /Approve/ })).toBeNull();
      expect(row.getByText("Change")).toBeInTheDocument();
      expect(toast.success).toHaveBeenCalledWith(
        "Approved and booked in the bonus ledger",
      );
      expect(other.getByRole("button", { name: "Approve · Rp\u00a06.000" })).toBeEnabled();
      read.release();
    });

    it("never brings the buttons back when a stale read still lists it pending", async () => {
      asAdmin();
      serve(REVIEWER, [ITEMS[0]]);
      post.mockResolvedValue(APPROVED);
      render(<EditorialPage />);
      const row = rowOf(await table(), "Pending piece");
      const reads = () =>
        get.mock.calls.filter((c) => String(c[0]).includes("/entries?")).length;
      fireEvent.click(await enabled(row, "Approve · Rp\u00a06.000"));
      const before = reads();
      await waitFor(() => expect(toast.success).toHaveBeenCalled());
      await waitFor(() => expect(reads()).toBeGreaterThan(before));
      await waitFor(() => expect(row.queryByRole("button")).toBeNull());
      expect(post).toHaveBeenCalledTimes(1);
    });

    it("offers a carousel's two ratings and sends a typed amount", async () => {
      asAdmin();
      serve(REVIEWER, [
        entry({
          id: "c1",
          kind: "carousel",
          origin: "wr2",
          title: "Carousel piece",
        }),
      ]);
      post.mockResolvedValue(entry({ id: "c1", status: "approved" }));
      render(<EditorialPage />);
      const row = rowOf(await table(), "Carousel piece");
      await enabled(row, "Good · Rp\u00a055.000");
      expect(
        row.getByRole("button", { name: "Excellent · Rp\u00a0120.000" }),
      ).toBeEnabled();
      fireEvent.click(row.getByRole("button", { name: "Amount" }));
      fireEvent.change(row.getByLabelText("Bonus amount for Carousel piece"), {
        target: { value: "75.000" },
      });
      fireEvent.click(row.getByRole("button", { name: "Excellent · Rp\u00a075.000" }));
      await waitFor(() =>
        expect(post).toHaveBeenCalledWith(
          "/api/hr/editorial/entries/c1/review",
          { decision: "excellent", amount_idr: 75000, version: 4 },
        ),
      );
    });

    it("GUILT: a typed amount above a million shows exactly on the button it books", async () => {
      asAdmin();
      serve(REVIEWER, [
        entry({
          id: "c1",
          kind: "carousel",
          origin: "wr2",
          title: "Carousel piece",
        }),
      ]);
      post.mockResolvedValue(entry({ id: "c1", status: "approved" }));
      render(<EditorialPage />);
      const row = rowOf(await table(), "Carousel piece");
      await enabled(row, "Good · Rp\u00a055.000");
      fireEvent.click(row.getByRole("button", { name: "Amount" }));
      fireEvent.change(row.getByLabelText("Bonus amount for Carousel piece"), {
        target: { value: "1.234.567" },
      });
      fireEvent.click(
        row.getByRole("button", { name: "Excellent · Rp\u00a01.234.567" }),
      );
      await waitFor(() =>
        expect(post).toHaveBeenCalledWith(
          "/api/hr/editorial/entries/c1/review",
          { decision: "excellent", amount_idr: 1234567, version: 4 },
        ),
      );
    });

    it("blocks an invalid typed amount", async () => {
      asAdmin();
      serve(REVIEWER, [ITEMS[0]]);
      render(<EditorialPage />);
      const row = rowOf(await table(), "Pending piece");
      await enabled(row, "Approve · Rp\u00a06.000");
      fireEvent.click(row.getByRole("button", { name: "Amount" }));
      fireEvent.change(row.getByLabelText("Bonus amount for Pending piece"), {
        target: { value: "12x" },
      });
      expect(
        row.getByText("Enter whole rupiah from 1 to 100.000.000."),
      ).toBeInTheDocument();
      expect(row.getByRole("button", { name: /^Approve/ })).toBeDisabled();
    });

    it("rejects with a note and shows the rejected pill", async () => {
      asAdmin();
      serve(REVIEWER, [ITEMS[0]]);
      post.mockResolvedValue(
        entry({ decision: "rejected", status: "rejected" }),
      );
      const read = deferredRead();
      render(<EditorialPage />);
      const row = rowOf(await table(), "Pending piece");
      await enabled(row, "Approve · Rp\u00a06.000");
      read.arm();
      fireEvent.click(row.getByRole("button", { name: "Reject" }));
      fireEvent.change(row.getByLabelText("Rejection note (optional)"), {
        target: { value: "Off topic" },
      });
      fireEvent.click(row.getByRole("button", { name: "Confirm reject" }));
      await waitFor(() =>
        expect(post).toHaveBeenCalledWith(
          "/api/hr/editorial/entries/e1/review",
          { decision: "rejected", note: "Off topic", version: 4 },
        ),
      );
      expect(await row.findByText("Rejected")).toBeInTheDocument();
      expect(toast.success).toHaveBeenCalledWith("Entry rejected");
    });

    it("brings the buttons back when a decision is refused", async () => {
      asAdmin();
      serve(REVIEWER, [ITEMS[0]]);
      post.mockRejectedValue(
        new ApiError("off payroll", 409, { code: "off_payroll" }),
      );
      render(<EditorialPage />);
      const row = rowOf(await table(), "Pending piece");
      fireEvent.click(await enabled(row, "Approve · Rp\u00a06.000"));
      await waitFor(() => expect(toast.error).toHaveBeenCalled());
      await enabled(row, "Approve · Rp\u00a06.000");
    });

    it("gives the reviewer's own pending entry no decision, only Edit and Delete", async () => {
      serve({ can_contribute: true, can_review: true });
      render(<EditorialPage />);
      const t = await table();
      await waitFor(() =>
        expect(rowOf(t, "Pending piece").getByText("Edit")).toBeInTheDocument(),
      );
      expect(
        rowOf(t, "Pending piece").queryByRole("button", { name: /Approve/ }),
      ).toBeNull();
      expect(
        rowOf(t, "Other pending piece").getByRole("button", {
          name: "Approve · Rp\u00a06.000",
        }),
      ).toBeInTheDocument();
    });

    describe("changing a decision", () => {
      const REJECTED = entry({
        id: "e5",
        team_member_id: "member-b",
        title: "Rejected piece",
        decision: "rejected",
        decision_note: "no",
        decided_by: "admin-1",
        decided_at: "2026-11-30T01:00:00Z",
        status: "rejected",
        version: 3,
      });
      const PAID = ITEMS[2];
      const REOPENED = { ...APPROVED, ...entry({ version: 5 }) };
      // The server moves on with the reopen: the re-read lists the pending entry.
      const reopens = () =>
        post.mockImplementationOnce(async () => {
          serve(REVIEWER, [REOPENED, ITEMS[3]]);
          return REOPENED;
        });
      const confirmChange = (row: ReturnType<typeof rowOf>) => {
        fireEvent.click(row.getByRole("button", { name: "Change" }));
        return row.getByRole("button", { name: "Yes, change" });
      };

      it("offers Change only to a reviewer, on another person's approved or rejected row of an open month", async () => {
        asAdmin();
        serve(REVIEWER, [APPROVED, REJECTED, PAID, ITEMS[1]]);
        render(<EditorialPage />);
        const t = await table();
        await waitFor(() =>
          expect(
            rowOf(t, "Pending piece").getByRole("button", { name: "Change" }),
          ).toBeInTheDocument(),
        );
        expect(
          rowOf(t, "Rejected piece").getByRole("button", { name: "Change" }),
        ).toBeInTheDocument();
        for (const title of ["Paid piece", "Reversed piece"]) {
          expect(rowOf(t, title).getByText("Locked")).toBeInTheDocument();
          expect(
            rowOf(t, title).queryByRole("button", { name: "Change" }),
          ).toBeNull();
        }
      });

      it("keeps Locked in a closed month, on the reviewer's own row, and for a non-reviewer", async () => {
        asAdmin();
        serve(REVIEWER, [APPROVED, REJECTED], {}, true);
        const { unmount } = render(<EditorialPage />);
        let t = await table();
        await waitFor(() => expect(getProfile).toHaveBeenCalled());
        expect(
          rowOf(t, "Pending piece").getByText("Locked"),
        ).toBeInTheDocument();
        expect(screen.queryByRole("button", { name: "Change" })).toBeNull();
        unmount();

        getProfile.mockResolvedValue({ id: "member-a" });
        serve({ can_contribute: true, can_review: true }, [APPROVED, REJECTED]);
        render(<EditorialPage />);
        t = await table();
        await waitFor(() =>
          expect(
            rowOf(t, "Rejected piece").getByRole("button", { name: "Change" }),
          ).toBeInTheDocument(),
        );
        expect(
          rowOf(t, "Pending piece").getByText("Locked"),
        ).toBeInTheDocument();
        unmount();
      });

      it("shows a non-reviewer no Change", async () => {
        serve(CONTRIBUTOR, [APPROVED, REJECTED]);
        render(<EditorialPage />);
        const t = await table();
        expect(
          rowOf(t, "Pending piece").getByText("Locked"),
        ).toBeInTheDocument();
        expect(screen.queryByRole("button", { name: "Change" })).toBeNull();
      });

      it("asks first, then reopens with the version and shows the decision buttons in the row", async () => {
        asAdmin();
        serve(REVIEWER, [APPROVED, ITEMS[3]]);
        reopens();
        render(<EditorialPage />);
        const row = rowOf(await table(), "Pending piece");
        await waitFor(() =>
          expect(row.getByRole("button", { name: "Change" })).toBeEnabled(),
        );
        confirmChange(row);
        expect(
          row.getByText("Withdraw the booked bonus and decide again?"),
        ).toBeInTheDocument();
        expect(post).not.toHaveBeenCalled();
        fireEvent.click(row.getByRole("button", { name: "Keep" }));
        expect(row.getByRole("button", { name: "Change" })).toBeInTheDocument();
        fireEvent.click(row.getByRole("button", { name: "Change" }));
        fireEvent.click(row.getByRole("button", { name: "Yes, change" }));
        await waitFor(() =>
          expect(post).toHaveBeenCalledWith(
            "/api/hr/editorial/entries/e1/reopen",
            { version: 4 },
          ),
        );
        expect(
          await row.findByRole("button", { name: "Approve · Rp\u00a06.000" }),
        ).toBeEnabled();
        expect(row.queryByRole("button", { name: "Change" })).toBeNull();
        expect(row.getByText("Pending")).toBeInTheDocument();
        // The reopened entry has a new version, so it is decidable again.
        post.mockResolvedValueOnce(APPROVED);
        fireEvent.click(row.getByRole("button", { name: "Approve · Rp\u00a06.000" }));
        await waitFor(() =>
          expect(post).toHaveBeenLastCalledWith(
            "/api/hr/editorial/entries/e1/review",
            { decision: "approved", amount_idr: 6000, version: 5 },
          ),
        );
      });

      it("asks a shorter question for a rejection", async () => {
        asAdmin();
        serve(REVIEWER, [REJECTED]);
        render(<EditorialPage />);
        const row = rowOf(await table(), "Rejected piece");
        await waitFor(() =>
          expect(row.getByRole("button", { name: "Change" })).toBeEnabled(),
        );
        confirmChange(row);
        expect(row.getByText("Decide again?")).toBeInTheDocument();
      });

      it("keeps the row and explains a refusal", async () => {
        asAdmin();
        serve(REVIEWER, [APPROVED]);
        post.mockRejectedValue(
          new ApiError("paid", 409, { code: "not_reopenable" }),
        );
        render(<EditorialPage />);
        const row = rowOf(await table(), "Pending piece");
        await waitFor(() =>
          expect(row.getByRole("button", { name: "Change" })).toBeEnabled(),
        );
        fireEvent.click(confirmChange(row));
        await waitFor(() =>
          expect(toast.error).toHaveBeenCalledWith(
            expect.stringContaining("already paid, reversed or withdrawn"),
          ),
        );
        expect(
          await row.findByRole("button", { name: "Change" }),
        ).toBeInTheDocument();
        expect(row.queryByRole("button", { name: /Approve/ })).toBeNull();
      });

      it("changes from the mobile card too", async () => {
        asAdmin();
        serve(REVIEWER, [APPROVED]);
        reopens();
        render(<EditorialPage />);
        await table();
        const card = within(
          screen
            .getByRole("list", { name: "Editorial entry cards" })
            .querySelector("li")!,
        );
        fireEvent.click(await card.findByRole("button", { name: "Change" }));
        fireEvent.click(card.getByRole("button", { name: "Yes, change" }));
        expect(
          await card.findByRole("button", { name: "Approve · Rp\u00a06.000" }),
        ).toBeInTheDocument();
      });
    });

    it("decides from the mobile card too", async () => {
      asAdmin();
      serve(REVIEWER, [ITEMS[0]]);
      post.mockResolvedValue(APPROVED);
      const read = deferredRead();
      render(<EditorialPage />);
      await table();
      read.arm();
      const card = within(
        screen
          .getByRole("list", { name: "Editorial entry cards" })
          .querySelector("li")!,
      );
      fireEvent.click(
        await card.findByRole("button", { name: "Approve · Rp\u00a06.000" }),
      );
      expect(await card.findByText("Approved · #764")).toBeInTheDocument();
    });
  });

  it("shows no decision controls and asks for no queue without the review flag", async () => {
    serve(CONTRIBUTOR);
    render(<EditorialPage />);
    await table();
    expect(screen.queryByRole("button", { name: /Approve/ })).toBeNull();
    expect(get.mock.calls.some((c) => String(c[0]).includes("/queue"))).toBe(
      false,
    );
  });

  it("offers a retry when the rates cannot be read", async () => {
    serve({ can_contribute: false, can_review: true });
    getProfile.mockResolvedValue({ id: "admin-1" });
    const answer = get.getMockImplementation()!;
    let fail = true;
    get.mockImplementation(async (url: string) => {
      if (url.includes("/queue") && fail) throw new Error("down");
      return answer(url);
    });
    render(<EditorialPage />);
    await table();
    expect(
      await screen.findByText("The bonus rates could not be loaded."),
    ).toBeInTheDocument();
    // Without rates the approve button already holds its place, disabled: nothing shifts later.
    const row = rowOf(await table(), "Pending piece");
    const buttons = row.getAllByRole("button").map((b) => b.textContent);
    expect(buttons.indexOf("Approve")).toBeLessThan(buttons.indexOf("Reject"));
    expect(row.getByRole("button", { name: "Approve" })).toBeDisabled();
    expect(row.getByRole("button", { name: "Reject" })).toBeEnabled();
    fail = false;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(
      (await screen.findAllByRole("button", { name: "Approve · Rp\u00a06.000" })).length,
    ).toBeGreaterThan(0);
  });

  it("says so, with a Retry, when the profile cannot be read, and Retry brings the decision controls", async () => {
    serve({ can_contribute: false, can_review: true });
    getProfile.mockRejectedValueOnce(new Error("down"));
    getProfile.mockResolvedValue({ id: "admin-1" });
    render(<EditorialPage />);
    const t = await table();
    const alert = await screen.findByText(/Your profile could not be loaded/);
    expect(alert).toBeInTheDocument();
    // While the id is unknown no row offers a decision it could wrongly refuse.
    expect(
      rowOf(t, "Pending piece").queryByRole("button", { name: /Approve/ }),
    ).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(getProfile).toHaveBeenCalledTimes(2);
    expect(
      (await screen.findAllByRole("button", { name: /Approve/ })).length,
    ).toBeGreaterThan(0);
    expect(
      screen.queryByText(/Your profile could not be loaded/),
    ).not.toBeInTheDocument();
  });

  it("shows no profile alert when the profile is read", async () => {
    serve({ can_contribute: false, can_review: true });
    getProfile.mockResolvedValue({ id: "admin-1" });
    render(<EditorialPage />);
    await table();
    await waitFor(() =>
      expect(
        screen.getAllByRole("button", { name: /Approve/ }).length,
      ).toBeGreaterThan(0),
    );
    expect(
      screen.queryByText(/Your profile could not be loaded/),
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

  describe("with December open", () => {
    const DECEMBER = [
      entry({
        id: "d1",
        title: "December piece",
        published_on: "2026-12-03",
      }),
    ];
    beforeEach(() => {
      vi.setSystemTime(new Date("2026-12-15T04:00:00Z"));
    });
    afterAll(() => {
      vi.setSystemTime(new Date("2026-11-30T04:00:00Z"));
    });

    const monthSelect = () => screen.getByLabelText("Month");
    const choose = (value: string) =>
      fireEvent.change(monthSelect(), { target: { value } });
    const deferred = () => {
      let resolve: (value?: unknown) => void = () => {};
      let reject: (reason?: unknown) => void = () => {};
      const promise = new Promise((res, rej) => {
        resolve = res;
        reject = rej;
      });
      return { promise, resolve, reject };
    };

    it("never offers a decision in flight again after a month switch", async () => {
      getProfile.mockResolvedValue({ id: "admin-1" });
      serve({ can_contribute: false, can_review: true }, ITEMS.slice(0, 1), {
        "2026-12": DECEMBER,
      });
      const pending = deferred();
      post.mockReturnValue(pending.promise);
      render(<EditorialPage />);
      const december = rowOf(await table(), "December piece");
      fireEvent.click(
        await waitFor(() => {
          const found = december.getByRole("button", { name: "Approve · Rp\u00a06.000" });
          expect(found).toBeEnabled();
          return found;
        }),
      );
      expect(december.getByRole("button", { name: "Saving…" })).toBeDisabled();

      choose("2026-11");
      expect((await table()).getByText("Pending piece")).toBeInTheDocument();
      choose("2026-12");
      await screen.findAllByText("December piece");
      expect(
        rowOf(await table(), "December piece").queryByRole("button", {
          name: /^Approve/,
        }),
      ).toBeNull();

      pending.resolve(entry({ id: "d1", status: "approved" }));
      await waitFor(() => expect(toast.success).toHaveBeenCalled());
      expect(
        rowOf(await table(), "December piece").queryByRole("button", {
          name: /^Approve/,
        }),
      ).toBeNull();
      expect(post).toHaveBeenCalledTimes(1);
    });

    it("shows each month's own rows when the month changes", async () => {
      serve(CONTRIBUTOR, ITEMS.slice(0, 1), { "2026-12": DECEMBER });
      render(<EditorialPage />);
      expect(await screen.findAllByText("December piece")).not.toHaveLength(0);
      expect(screen.queryAllByText("Pending piece")).toHaveLength(0);
      choose("2026-11");
      expect(await screen.findAllByText("Pending piece")).not.toHaveLength(0);
      expect(screen.queryAllByText("December piece")).toHaveLength(0);
    });

    it("stays on the selected month when a delete started in another month resolves", async () => {
      serve(CONTRIBUTOR, ITEMS.slice(0, 1), { "2026-12": DECEMBER });
      const pending = deferred();
      del.mockReturnValue(pending.promise);
      render(<EditorialPage />);
      (await screen.findAllByText("December piece"))[0];
      choose("2026-11");
      const t = await table();
      fireEvent.click(t.getByText("Delete"));
      fireEvent.click(t.getByText("Yes, delete"));
      await waitFor(() => expect(del).toHaveBeenCalled());
      choose("2026-12");
      (await screen.findAllByText("December piece"))[0];
      pending.resolve({});
      await waitFor(() =>
        expect(toast.success).toHaveBeenCalledWith("Entry deleted"),
      );
      expect(await screen.findAllByText("December piece")).not.toHaveLength(0);
      expect(screen.queryByText("Loading…")).toBeNull();
      expect(monthSelect()).toHaveValue("2026-12");
    });

    it("refreshes the selected month when a save started in another month resolves", async () => {
      let december = [] as EditorialEntry[];
      serve(CONTRIBUTOR, ITEMS.slice(0, 1));
      const base = get.getMockImplementation()!;
      get.mockImplementation(async (url: string) =>
        url.includes("month=2026-12")
          ? { ...(await base(url)), items: december }
          : base(url),
      );
      const pending = deferred();
      post.mockReturnValue(pending.promise);
      render(<EditorialPage />);
      await screen.findByText("No entries for December 2026.");
      choose("2026-11");
      await table();
      fireEvent.click(screen.getByRole("button", { name: "Add Entry" }));
      fireEvent.change(screen.getByLabelText("Publication date"), {
        target: { value: "2026-12-10" },
      });
      fireEvent.change(screen.getByLabelText("Title"), {
        target: { value: "Saved December piece" },
      });
      fireEvent.change(screen.getByLabelText("Proof URL"), {
        target: { value: "https://example.com/dec" },
      });
      fireEvent.click(screen.getByRole("button", { name: "Add entry" }));
      await waitFor(() => expect(post).toHaveBeenCalled());
      choose("2026-12");
      await screen.findByText("No entries for December 2026.");
      december = [
        entry({
          id: "d2",
          title: "Saved December piece",
          published_on: "2026-12-10",
        }),
      ];
      pending.resolve(december[0]);
      expect(
        await screen.findAllByText("Saved December piece"),
      ).not.toHaveLength(0);
      expect(monthSelect()).toHaveValue("2026-12");
    });
  });

  it.each([
    ["2026-10-31", "before the first day"],
    ["2026-12-01", "after today"],
  ])("refuses a manual date %s (%s) without posting", async (value) => {
    serve(CONTRIBUTOR, []);
    render(<EditorialPage />);
    await screen.findByText("No entries for November 2026.");
    fireEvent.click(screen.getByRole("button", { name: "Add Entry" }));
    fireEvent.change(screen.getByLabelText("Publication date"), {
      target: { value },
    });
    fireEvent.change(screen.getByLabelText("Title"), {
      target: { value: "Bounded piece" },
    });
    fireEvent.change(screen.getByLabelText("Proof URL"), {
      target: { value: "https://example.com/b" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add entry" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Choose a publication date from 1 November 2026 up to today.",
    );
    expect(post).not.toHaveBeenCalled();
  });

  it("explains a closed month on an add and keeps the dialog open", async () => {
    serve(CONTRIBUTOR, []);
    post.mockRejectedValue(
      new ApiError("locked", 409, { code: "bonus_period_locked" }),
    );
    render(<EditorialPage />);
    await screen.findByText("No entries for November 2026.");
    fireEvent.click(screen.getByRole("button", { name: "Add Entry" }));
    fireEvent.change(screen.getByLabelText("Title"), {
      target: { value: "Late piece" },
    });
    fireEvent.change(screen.getByLabelText("Proof URL"), {
      target: { value: "https://example.com/late" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add entry" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "bonus run for that month is closed",
    );
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("explains a closed month on an edit", async () => {
    serve(CONTRIBUTOR, [ITEMS[0]]);
    put.mockRejectedValue(
      new ApiError("locked", 409, { code: "bonus_period_locked" }),
    );
    render(<EditorialPage />);
    fireEvent.click((await table()).getByText("Edit"));
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "bonus run for that month is closed",
    );
  });

  it("drops a piece another member claimed first from the import list", async () => {
    serve(CONTRIBUTOR, []);
    post.mockRejectedValue(
      new ApiError("duplicate", 409, { code: "duplicate_url" }),
    );
    render(<EditorialPage />);
    await screen.findByText("No entries for November 2026.");
    fireEvent.click(screen.getByRole("button", { name: "Import News / WR2" }));
    fireEvent.click(
      await screen.findByRole("checkbox", { name: /Candidate piece/ }),
    );
    candidateList = [];
    fireEvent.click(screen.getByRole("button", { name: "Save All (1)" }));
    await waitFor(() =>
      expect(
        screen.queryByRole("checkbox", { name: /Candidate piece/ }),
      ).toBeNull(),
    );
    expect(screen.getByRole("alert")).toHaveTextContent(
      "already on another entry",
    );
  });

  it("lists each entry as a card for a reviewer, with the member and its actions", async () => {
    serve({ can_contribute: false, can_review: true }, ITEMS.slice(2, 4));
    render(<EditorialPage />);
    await table();
    const cards = within(
      screen.getByRole("list", { name: "Editorial entry cards" }),
    );
    const paid = within(cards.getByText("Paid piece").closest("li")!);
    expect(paid.getByText(/Contributor A/)).toBeInTheDocument();
    expect(paid.getByText("Paid · #70901")).toBeInTheDocument();
    expect(paid.queryByText("Delete")).toBeNull();
    const other = within(cards.getByText("Other pending piece").closest("li")!);
    expect(other.getByText(/Contributor B/)).toBeInTheDocument();
    expect(other.queryByText("Edit")).toBeNull();
  });
});
