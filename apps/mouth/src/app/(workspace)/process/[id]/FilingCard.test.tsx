import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SWRConfig } from "swr";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api/error-handler";
import { workDayOf } from "@/lib/format/work-day";
import { FilingCard, showDay, type Filing } from "./FilingCard";

const requests = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  sentSub: "staff-a",
  identity: { sub: "staff-a", epoch: 1 },
}));
vi.mock("@/lib/auth/session-identity", () => ({
  useSessionIdentity: () => requests.identity,
  readSessionIdentity: () => requests.identity,
  isSameIdentity: (a: { sub: string }, b: { sub: string }) => a.sub === b.sub,
  acceptResponse: (res: { sentSub: string }, who: { sub: string }) =>
    res.sentSub === who.sub,
}));
vi.mock("@/lib/api", () => ({
  api: {
    requestWithCredential: async (
      path: string,
      opts?: { method?: string; body?: string },
    ) => {
      const data =
        opts?.method === "POST"
          ? await requests.post(path, JSON.parse(opts.body ?? "null"))
          : await requests.get(path);
      return { data, sentSub: requests.sentSub };
    },
  },
}));

const URL = "/api/crm/practices/12/filing";
const TODAY = workDayOf();
const WAITING: Filing = {
  filed_on: "2026-11-20",
  authority_reference: "ZZ-REF-1",
  usual_days: { min: 6, max: 8 },
  expected_by: "2026-12-02",
  working_days_since: 1,
  answered_on: null,
  answer: null,
  followups: [
    { noted_on: "2026-11-23", note: "Called the office" },
    { noted_on: "2026-11-24", note: "Visited the counter" },
  ],
};

function setup(filing: Filing | null, canEdit = true) {
  requests.get.mockResolvedValue({ filing });
  const onChanged = vi.fn();
  render(
    <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
      <FilingCard practiceId={12} canEdit={canEdit} onChanged={onChanged} />
    </SWRConfig>,
  );
  return { onChanged, user: userEvent.setup() };
}

const save = () => screen.getByRole("button", { name: "Save" });

describe("At the authority", () => {
  beforeEach(() => {
    requests.get.mockReset();
    requests.post.mockReset();
    requests.sentSub = "staff-a";
  });
  afterEach(cleanup);

  it("says a practice is not filed yet and records the filing with a trimmed reference", async () => {
    const { onChanged, user } = setup(null);
    expect(await screen.findByText("Not filed yet.")).toBeTruthy();
    requests.post.mockResolvedValue({
      filing: { ...WAITING, filed_on: TODAY, followups: [] },
    });

    await user.click(screen.getByRole("button", { name: "Record the filing" }));
    expect(
      (screen.getByLabelText("Filing day") as HTMLInputElement).value,
    ).toBe(TODAY);
    await user.type(
      screen.getByLabelText("Authority reference (optional)"),
      "  ZZ-REF-1 ",
    );
    await user.click(save());

    await waitFor(() =>
      expect(requests.post).toHaveBeenCalledWith(URL, {
        filed_on: TODAY,
        authority_reference: "ZZ-REF-1",
      }),
    );
    expect(await screen.findByText(/reference ZZ-REF-1/)).toBeTruthy();
    expect(onChanged).toHaveBeenCalledTimes(1);
  });

  it("sends no reference when none is typed", async () => {
    const { user } = setup(null);
    await user.click(
      await screen.findByRole("button", { name: "Record the filing" }),
    );
    requests.post.mockResolvedValue({ filing: WAITING });
    await user.type(
      screen.getByLabelText("Authority reference (optional)"),
      "   ",
    );
    await user.click(save());
    await waitFor(() =>
      expect(requests.post).toHaveBeenCalledWith(URL, { filed_on: TODAY }),
    );
  });

  it("shows a filing waiting for its answer, its window, its days and its follow-ups", async () => {
    setup(WAITING);
    expect(await screen.findByText(/Filed on/)).toBeTruthy();
    const card = screen.getByTestId("filing-card");
    expect(card.textContent).toContain(
      "Filed on 20 Nov 2026 · reference ZZ-REF-1",
    );
    expect(card.textContent).toContain(
      "Usually 6–8 working days · expected by 2 Dec 2026",
    );
    expect(card.textContent).toContain("1 working day since filing");
    const items = screen.getAllByRole("listitem").map((li) => li.textContent);
    expect(items).toEqual([
      "23 Nov 2026 · Called the office",
      "24 Nov 2026 · Visited the counter",
    ]);
    expect(
      screen.getByRole("button", { name: "Add a follow-up" }),
    ).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Record the answer" }),
    ).toBeTruthy();
    expect(screen.queryByRole("button", { name: /new filing/ })).toBeNull();
  });

  it("leaves out the window and the expected day when the service names none", async () => {
    setup({
      ...WAITING,
      usual_days: null,
      expected_by: null,
      working_days_since: 3,
    });
    await screen.findByText(/Filed on/);
    const card = screen.getByTestId("filing-card");
    expect(card.textContent).not.toContain("Usually");
    expect(card.textContent).toContain("3 working days since filing");
  });

  it("adds a follow-up with its note trimmed, and not before the note is written", async () => {
    const { onChanged, user } = setup(WAITING);
    await user.click(
      await screen.findByRole("button", { name: "Add a follow-up" }),
    );
    expect(save()).toHaveProperty("disabled", true);
    await user.type(
      screen.getByLabelText("What was done or heard"),
      "  Office says next week ",
    );
    requests.post.mockResolvedValue({ filing: WAITING });
    await user.click(save());
    await waitFor(() =>
      expect(requests.post).toHaveBeenCalledWith(`${URL}/followups`, {
        noted_on: TODAY,
        note: "Office says next week",
      }),
    );
    expect(onChanged).toHaveBeenCalledTimes(1);
  });

  it("records the answer only once one is chosen", async () => {
    const { user } = setup(WAITING);
    await user.click(
      await screen.findByRole("button", { name: "Record the answer" }),
    );
    expect(save()).toHaveProperty("disabled", true);
    await user.selectOptions(screen.getByLabelText("Answer"), "more_documents");
    requests.post.mockResolvedValue({
      filing: {
        ...WAITING,
        answered_on: TODAY,
        answer: "more_documents",
        working_days_since: null,
      },
    });
    await user.click(save());
    await waitFor(() =>
      expect(requests.post).toHaveBeenCalledWith(`${URL}/answer`, {
        answered_on: TODAY,
        answer: "more_documents",
      }),
    );
    expect(await screen.findByText(/More documents requested/)).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Record a new filing" }),
    ).toBeTruthy();
  });

  it("shows an answered filing without the days since and offers a new filing", async () => {
    setup({
      ...WAITING,
      answered_on: "2026-12-01",
      answer: "issued",
      working_days_since: null,
    });
    await screen.findByText(/Filed on/);
    const card = screen.getByTestId("filing-card");
    expect(card.textContent).toContain("Answer on 1 Dec 2026: Issued");
    expect(card.textContent).not.toContain("since filing");
    expect(
      screen.queryByRole("button", { name: "Add a follow-up" }),
    ).toBeNull();
    expect(
      screen.getByRole("button", { name: "Record a new filing" }),
    ).toBeTruthy();
  });

  it("offers no action to a caller who cannot edit the practice", async () => {
    setup(WAITING, false);
    await screen.findByText(/Filed on/);
    expect(screen.queryAllByRole("button")).toEqual([]);
  });

  it("refuses a day after today, and a follow-up before the filing day", async () => {
    const { user } = setup(WAITING);
    await user.click(
      await screen.findByRole("button", { name: "Add a follow-up" }),
    );
    await user.type(screen.getByLabelText("What was done or heard"), "Called");
    const day = screen.getByLabelText("Follow-up day") as HTMLInputElement;
    expect(day.min).toBe("2026-11-20");
    expect(day.max).toBe(TODAY);
    await user.clear(day);
    await user.type(day, "2026-11-19");
    expect(save()).toHaveProperty("disabled", true);
    await user.clear(day);
    await user.type(day, "2999-01-01");
    expect(save()).toHaveProperty("disabled", true);
    expect(requests.post).not.toHaveBeenCalled();
  });

  it("shows the server's reason and reads the filing again when a write is refused", async () => {
    const { onChanged, user } = setup(null);
    await user.click(
      await screen.findByRole("button", { name: "Record the filing" }),
    );
    requests.post.mockRejectedValue(
      new ApiError("Conflict", 409, {
        detail: "A filing is recorded on a practice that is On Process",
      }),
    );
    await user.click(save());
    expect((await screen.findByRole("alert")).textContent).toBe(
      "A filing is recorded on a practice that is On Process",
    );
    expect(requests.get).toHaveBeenCalledTimes(2);
    expect(onChanged).not.toHaveBeenCalled();
  });

  it("reads an answer without a filing key as no filing", async () => {
    requests.get.mockResolvedValue({});
    render(
      <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
        <FilingCard practiceId={12} canEdit onChanged={vi.fn()} />
      </SWRConfig>,
    );
    expect(await screen.findByText("Not filed yet.")).toBeTruthy();
  });

  it("says when the filing cannot be read", async () => {
    requests.get.mockRejectedValue(new ApiError("Not found", 404));
    render(
      <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
        <FilingCard practiceId={12} canEdit onChanged={vi.fn()} />
      </SWRConfig>,
    );
    expect((await screen.findByRole("alert")).textContent).toContain(
      "could not be read",
    );
  });

  it("drops an answer that comes back for another session", async () => {
    requests.sentSub = "staff-b";
    requests.get.mockResolvedValue({ filing: WAITING });
    render(
      <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
        <FilingCard practiceId={12} canEdit onChanged={vi.fn()} />
      </SWRConfig>,
    );
    expect((await screen.findByRole("alert")).textContent).toContain(
      "could not be read",
    );
    expect(screen.queryByText(/Filed on/)).toBeNull();
  });
});

describe("showDay", () => {
  it("writes the civil day without a leading zero", () => {
    expect(showDay("2027-01-06")).toBe("6 Jan 2027");
    expect(showDay("2026-12-22")).toBe("22 Dec 2026");
  });
});
