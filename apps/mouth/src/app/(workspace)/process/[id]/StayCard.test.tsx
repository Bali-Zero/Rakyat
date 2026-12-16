import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SWRConfig } from "swr";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api/error-handler";
import { workDayOf } from "@/lib/format/work-day";
import { StayCard, addDays, type Stay } from "./StayCard";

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

const URL = "/api/crm/practices/12/stay";
const SERVICE = { code: "zz_c1_ext", name: "Zz C1 Extension" };
const CLOCK: Stay = {
  entry_date: "2026-12-12",
  entry_source: "confirmed",
  stay_days: 60,
  end_of_stay: "2027-02-09",
  extension: {
    from: "2027-01-26",
    service: SERVICE,
    answer: null,
    practice_id: null,
  },
};
const NO_DAY: Stay = {
  ...CLOCK,
  entry_date: null,
  entry_source: null,
  end_of_stay: null,
  extension: { ...CLOCK.extension!, from: null },
};

function setup(stay: Stay | null, canEdit = true) {
  requests.get.mockResolvedValue({ stay });
  const onChanged = vi.fn();
  render(
    <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
      <StayCard practiceId={12} canEdit={canEdit} onChanged={onChanged} />
    </SWRConfig>,
  );
  return { onChanged, user: userEvent.setup() };
}

const card = () => screen.getByTestId("stay-card");
const lines = () =>
  [...card().querySelectorAll("li")].map((li) => li.textContent);

describe("The clock", () => {
  beforeEach(() => {
    requests.get.mockReset();
    requests.post.mockReset();
    requests.sentSub = "staff-a";
  });
  afterEach(cleanup);

  it("draws nothing for a practice without a clock", async () => {
    setup(null);
    await waitFor(() => expect(requests.get).toHaveBeenCalledWith(URL));
    expect(screen.queryByTestId("stay-card")).toBeNull();
  });

  it("draws the entry day, the first filing day of the extension and the last day of the stay", async () => {
    setup(CLOCK);
    expect(await screen.findByText("The clock")).toBeTruthy();
    expect(lines()).toEqual([
      "12 Dec 2026 · enters Indonesia",
      "26 Jan 2027 · the extension can be filed from this day",
      "9 Feb 2027 · last day of the 60-day stay",
    ]);
    expect(
      [...card().querySelectorAll("time")].map((t) =>
        t.getAttribute("dateTime"),
      ),
    ).toEqual(["2026-12-12", "2027-01-26", "2027-02-09"]);
    expect(screen.getByText("Next: Zz C1 Extension")).toBeTruthy();
  });

  it("records the entry day and draws the dates the answer brings", async () => {
    const { onChanged, user } = setup(NO_DAY);
    expect(await screen.findByText("Entry day not recorded yet.")).toBeTruthy();
    expect(
      screen.getByText(
        "Record the entry day to see when the extension can be filed.",
      ),
    ).toBeTruthy();
    expect(
      screen.queryByRole("button", { name: "Open the extension" }),
    ).toBeNull();
    requests.post.mockResolvedValue({ stay: CLOCK });

    await user.click(
      screen.getByRole("button", { name: "Record the entry day" }),
    );
    const input = screen.getByLabelText(
      "Day the client enters Indonesia",
    ) as HTMLInputElement;
    expect(input.value).toBe(workDayOf());
    expect(input.max).toBe(addDays(workDayOf(), 365));
    await user.clear(input);
    await user.type(input, "2026-12-12");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(requests.post).toHaveBeenCalledWith(`${URL}/entry`, {
        entry_date: "2026-12-12",
      }),
    );
    expect(await screen.findByText(/last day of the 60-day stay/)).toBeTruthy();
    expect(
      screen.queryByLabelText("Day the client enters Indonesia"),
    ).toBeNull();
    expect(requests.get).toHaveBeenCalledTimes(1);
    expect(onChanged).not.toHaveBeenCalled();
  });

  it("starts a change from the recorded day and refuses a day more than a year ahead", async () => {
    const { user } = setup(CLOCK);
    await user.click(
      await screen.findByRole("button", { name: "Change the entry day" }),
    );
    const input = screen.getByLabelText(
      "Day the client enters Indonesia",
    ) as HTMLInputElement;
    expect(input.value).toBe("2026-12-12");
    await user.clear(input);
    await user.type(input, addDays(workDayOf(), 366));
    expect(
      (screen.getByRole("button", { name: "Save" }) as HTMLButtonElement)
        .disabled,
    ).toBe(true);
    await user.clear(input);
    await user.type(input, addDays(workDayOf(), 365));
    expect(
      (screen.getByRole("button", { name: "Save" }) as HTMLButtonElement)
        .disabled,
    ).toBe(false);
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(requests.post).not.toHaveBeenCalled();
  });

  it("says a proposed day is not confirmed and confirms it", async () => {
    const { user } = setup({ ...CLOCK, entry_source: "proposed" });
    await screen.findByText("The clock");
    expect(lines()[0]).toBe(
      "12 Dec 2026 · enters Indonesia · proposed, not confirmed",
    );
    requests.post.mockResolvedValue({ stay: CLOCK });

    await user.click(
      screen.getByRole("button", { name: "Confirm the entry day" }),
    );

    await waitFor(() =>
      expect(requests.post).toHaveBeenCalledWith(`${URL}/entry/confirm`, {}),
    );
    await waitFor(() =>
      expect(screen.queryByText(/proposed, not confirmed/)).toBeNull(),
    );
    expect(
      screen.queryByRole("button", { name: "Confirm the entry day" }),
    ).toBeNull();
  });

  it("says that the verified papers are proposed on the extension", async () => {
    setup(CLOCK);

    expect(
      await screen.findByText(
        "Kita can open the extension now and keep it in Inquiry. Papers verified here, such as passport and photo, are proposed there for a person to confirm.",
      ),
    ).toBeTruthy();
  });

  it("opens the extension, links to it and refreshes the client", async () => {
    const { onChanged, user } = setup(CLOCK);
    requests.post.mockResolvedValue({
      stay: {
        ...CLOCK,
        extension: { ...CLOCK.extension!, answer: "opened", practice_id: 901 },
      },
      created: 901,
    });

    await user.click(
      await screen.findByRole("button", { name: "Open the extension" }),
    );

    await waitFor(() =>
      expect(requests.post).toHaveBeenCalledWith(`${URL}/extension`, {
        answer: "open",
      }),
    );
    expect(
      await screen.findByText(/Zz C1 Extension opened in Inquiry/),
    ).toBeTruthy();
    expect(
      screen
        .getByRole("link", { name: "Go to the extension" })
        .getAttribute("href"),
    ).toBe("/process/901");
    expect(screen.queryByRole("button", { name: "Not needed" })).toBeNull();
    expect(onChanged).toHaveBeenCalledTimes(1);
  });

  it("records that the extension is not needed without refreshing the client", async () => {
    const { onChanged, user } = setup(CLOCK);
    requests.post.mockResolvedValue({
      stay: {
        ...CLOCK,
        extension: { ...CLOCK.extension!, answer: "not_needed" },
      },
      created: null,
    });

    await user.click(await screen.findByRole("button", { name: "Not needed" }));

    await waitFor(() =>
      expect(requests.post).toHaveBeenCalledWith(`${URL}/extension`, {
        answer: "not_needed",
      }),
    );
    expect(
      await screen.findByText("Zz C1 Extension: not needed."),
    ).toBeTruthy();
    expect(
      screen.queryByRole("button", { name: "Open the extension" }),
    ).toBeNull();
    expect(onChanged).not.toHaveBeenCalled();
  });

  it("names an opened extension without a link once its practice is gone", async () => {
    setup({ ...CLOCK, extension: { ...CLOCK.extension!, answer: "opened" } });
    expect(
      await screen.findByText("Zz C1 Extension opened in Inquiry"),
    ).toBeTruthy();
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("draws the end of stay and no extension for a visa whose extension is not offered", async () => {
    setup({
      ...CLOCK,
      stay_days: 180,
      end_of_stay: "2027-06-09",
      extension: null,
    });
    await screen.findByText("The clock");
    expect(lines()).toEqual([
      "12 Dec 2026 · enters Indonesia",
      "9 Jun 2027 · last day of the 180-day stay",
    ]);
    expect(screen.queryByText(/extension/i)).toBeNull();
  });

  it("draws the entry day alone for a permit not counted in days", async () => {
    setup({ ...CLOCK, stay_days: null, end_of_stay: null, extension: null });
    await screen.findByText("The clock");
    expect(lines()).toEqual(["12 Dec 2026 · enters Indonesia"]);
  });

  it("shows the dates without any action to a caller who may not manage the practice", async () => {
    setup({ ...CLOCK, entry_source: "proposed" }, false);
    await screen.findByText("Next: Zz C1 Extension");
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("shows the server's reason and reads the clock again when a write is refused", async () => {
    const { onChanged, user } = setup(CLOCK);
    requests.post.mockRejectedValue(
      new ApiError("Conflict", 409, {
        detail: "The extension is already answered",
      }),
    );

    await user.click(
      await screen.findByRole("button", { name: "Open the extension" }),
    );

    expect((await screen.findByRole("alert")).textContent).toBe(
      "The extension is already answered",
    );
    expect(requests.get).toHaveBeenCalledTimes(2);
    expect(onChanged).not.toHaveBeenCalled();
  });

  it("says when the clock cannot be read", async () => {
    requests.get.mockRejectedValue(new ApiError("Not found", 404));
    render(
      <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
        <StayCard practiceId={12} canEdit onChanged={vi.fn()} />
      </SWRConfig>,
    );
    expect((await screen.findByRole("alert")).textContent).toContain(
      "could not be read",
    );
  });

  it("drops an answer that comes back for another session", async () => {
    requests.sentSub = "staff-b";
    requests.get.mockResolvedValue({ stay: CLOCK });
    render(
      <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
        <StayCard practiceId={12} canEdit onChanged={vi.fn()} />
      </SWRConfig>,
    );
    expect((await screen.findByRole("alert")).textContent).toContain(
      "could not be read",
    );
    expect(screen.queryByText(/enters Indonesia/)).toBeNull();
  });
});

describe("addDays", () => {
  it("counts civil days across a month, a year and a leap day", () => {
    expect(addDays("2026-12-12", 365)).toBe("2027-12-12");
    expect(addDays("2027-12-31", 1)).toBe("2028-01-01");
    expect(addDays("2028-02-28", 1)).toBe("2028-02-29");
    expect(addDays("2027-02-28", 1)).toBe("2027-03-01");
  });
});
