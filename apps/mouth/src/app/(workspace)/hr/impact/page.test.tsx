import React from "react";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { notifySessionChanged } from "@/lib/auth/session-signal";
import { tokenFor } from "@/lib/auth/session-test-utils";
import Page from "./page";
import type { Measure, Statement } from "./impact-types";

const { get, post, transport } = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  transport: { subject: "test" as string | null },
}));
vi.mock("@/lib/api", () => ({
  api: {
    requestWithCredential: async (
      path: string,
      options?: { method: string; body: string },
    ) => {
      const sentSub = transport.subject;
      const data =
        options?.method === "POST"
          ? await post(path, JSON.parse(options.body))
          : await get(path);
      return { data, sentSub };
    },
  },
}));

const draft: Measure = {
  key: "time",
  title: "Net hours saved",
  state: "missing",
  actions: ["submit"],
  unit: "hours",
  fields: { n: "Data points" },
  measure: "Subtract overlap.",
  evidence: "Check the original sample.",
  example: "Compare matching records.",
  steps: [
    [20, 10],
    [40, 20],
    [60, 30],
  ],
  target: null,
  amount: null,
  observed: null,
  rates: null,
  values: null,
  source: null,
  history: [],
};
const pending: Measure = {
  ...draft,
  state: "pending",
  source: "SOURCE00001",
  actions: ["verify", "reject"],
};
const verified: Measure = {
  ...draft,
  state: "verified",
  actions: ["dispute"],
  amount: 20,
  observed: 55,
  values: { n: 55 },
  history: [
    {
      state: "verified",
      at: "2027-03-01T00:01:00Z",
      by: "Owner",
      revision: 1,
      reason: "Independently verified",
    },
  ],
};
function fixture(item: Measure, owner = false): Statement {
  const groups = [
    "Time saved",
    "New customers",
    "Data protection",
    "Customer experience",
    "Reliability",
    "Initiative",
  ].map((title, index) => ({
    name: "group" + index,
    title,
    cap: 30,
    amount: index === 0 ? item.amount : null,
    items:
      index === 0
        ? [item]
        : [
            {
              ...draft,
              key: "demo" + index,
              title: "Measure " + index,
              actions: [],
              state: "unconfigured" as const,
            },
          ],
  }));
  return {
    month: "2027-02",
    months: ["2027-01", "2027-02"],
    owner,
    closed: true,
    plan: "a".repeat(64),
    revision: 1,
    period: ["2027-02-01", "2027-02-28"],
    amount: item.amount,
    cap: 120,
    pending: item.state === "pending" ? 1 : 0,
    missing: 1,
    unconfigured: 5,
    groups,
    award: {
      ...verified,
      key: "innovation",
      title: "One-off benefit",
      actions: [],
      amount: 300,
    },
    reasons: {
      reject: { source: "Source does not match" },
      dispute: { omission: "Evidence was missed" },
    },
    signed_at: null,
    can_sign: false,
    context: null,
  };
}
async function show(info: Statement) {
  get.mockResolvedValueOnce(info);
  render(<Page />);
  const hero = await screen.findByRole("region", { name: "Verified estimate" });
  expect(get).toHaveBeenCalledWith("/api/hr/impact/current");
  fireEvent.click(screen.getByText("Time saved"));
  return hero;
}

describe("Private simulation", () => {
  beforeAll(() => {
    HTMLDialogElement.prototype.showModal = function () {
      this.open = true;
    };
    HTMLDialogElement.prototype.close = function () {
      this.open = false;
    };
    HTMLElement.prototype.scrollIntoView = vi.fn();
  });
  beforeEach(() => {
    transport.subject = "test";
    localStorage.setItem("auth_token", tokenFor("test"));
    get.mockReset();
    post.mockReset();
  });

  const preview = {
    service: "sample_service",
    baseline: ["2027-01-01", "2027-01-28"],
    before: [0, 15],
    current: [1, 2],
  } satisfies Statement["usage_preview"];

  it("labels the live upload counts as context outside the bonus", async () => {
    await show({
      ...fixture(draft, true),
      closed: false,
      revision: 0,
      usage_preview: preview,
    });
    const panel = screen.getByRole("region", { name: "Portal upload preview" });
    expect(panel).toHaveTextContent("Sample service");
    expect(panel).toHaveTextContent("1 of 2");
    expect(panel).toHaveTextContent("0 of 15");
    expect(panel).toHaveTextContent("Excluded from the bonus");
    expect(within(panel).queryByRole("button")).toBeNull();
  });

  it("keeps the owner preview out of the member view", async () => {
    await show({
      ...fixture(draft),
      closed: false,
      revision: 0,
      usage_preview: preview,
    });
    expect(screen.queryByText(/Sample service/)).toBeNull();
  });

  it("shows a read-only summary with no evidence or sign-off actions", async () => {
    const info = { ...fixture(draft), observer: true, can_sign: true };
    await show(info);
    expect(screen.getByText("Read-only summary")).toBeInTheDocument();
    expect(screen.getByLabelText("Month")).toBeEnabled();
    expect(
      screen.queryByText(/Add evidence|Sign off month|Ask for a review/),
    ).toBeNull();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(post).not.toHaveBeenCalled();
  });

  it("keeps live source details out of the read-only summary", async () => {
    const info = { ...observed(20), observer: true };
    const item = info.groups[0].items[0];
    item.source = "PRIVATE-EXAMPLE";
    item.history = verified.history;
    get.mockResolvedValueOnce(info);
    render(<Page />);
    expect(await screen.findByText("Read-only summary")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Expand all" }));
    expect(screen.getByText("Net hours saved")).toBeVisible();
    expect(
      screen.queryByText(
        /PRIVATE-EXAMPLE|Timed work|Review history|What was measured|Ask for a review/,
      ),
    ).toBeNull();
    expect(screen.queryAllByRole("button")).toHaveLength(1);
    expect(post).not.toHaveBeenCalled();
  });

  it("reserves progress for actual totals, including a measured zero", async () => {
    const initial = fixture(draft);
    const hero = await show(initial);
    expect(hero.querySelector("progress")).toBeNull();
    expect(hero).toHaveTextContent("Not verified yet");
    const month = screen.getByRole("combobox", { name: "Month" });
    const zero = { ...fixture({ ...verified, amount: 0 }), month: "2027-01" };
    get.mockResolvedValueOnce(zero);
    fireEvent.change(month, { target: { value: zero.month } });
    const bar = await screen.findByRole("progressbar", {
      name: /verified share/i,
    });
    expect(bar).toHaveAttribute("value", "0");
    expect(bar).toHaveAttribute("max", String(zero.cap));
    expect(post).not.toHaveBeenCalled();
  });

  it("compares all monthly measures without opening the award, context or evidence history", async () => {
    get.mockResolvedValueOnce(fixture(verified, true));
    render(<Page />);
    const region = await screen.findByRole("region", {
      name: "Six monthly areas",
    });
    const toggle = within(region).getByRole("button", { name: "Expand all" });
    fireEvent.click(toggle);
    expect(within(region).getByText("Measure 5")).toBeVisible();
    expect(region.querySelectorAll("details[open]")).toHaveLength(6);
    expect(document.querySelectorAll("details[open]")).toHaveLength(6);
    fireEvent.click(
      within(region).getByRole("button", { name: "Collapse all" }),
    );
    expect(region.querySelectorAll("details[open]")).toHaveLength(0);
    expect(post).not.toHaveBeenCalled();
  });

  it("updates the bulk action when a single section is closed", async () => {
    await show(fixture(verified, true));
    const region = screen.getByRole("region", { name: "Six monthly areas" });
    fireEvent.click(within(region).getByRole("button", { name: "Expand all" }));
    const first = region.querySelector("details[open]")!;
    fireEvent.click(first.querySelector("summary")!);
    fireEvent(first, new Event("toggle"));
    expect(
      within(region).getByRole("button", { name: "Expand all" }),
    ).toBeVisible();
    expect(region.querySelectorAll("details[open]")).toHaveLength(5);
    expect(post).not.toHaveBeenCalled();
  });

  it("only prompts someone who can submit to add individual evidence", async () => {
    const info = fixture(
      { ...draft, actions: [], source_name: "Timed work" },
      true,
    );
    await show(info);
    fireEvent.click(screen.getByRole("button", { name: "Expand all" }));
    expect(screen.getByText(/no automatic result/i)).toBeVisible();
    expect(screen.queryByText(/add evidence/i)).not.toBeInTheDocument();
    expect(post).not.toHaveBeenCalled();
  });

  it("keeps the reviewed amount distinct from the live estimate and annual award", async () => {
    const data = fixture(verified, true);
    get.mockResolvedValueOnce({
      ...data,
      checked_at: "2027-03-02T14:18:00Z",
      provisional: 30,
    });
    render(<Page />);
    const hero = await screen.findByRole("region", { name: "Estimate so far" });
    expect(within(hero).getByRole("progressbar")).toHaveAttribute(
      "value",
      "30",
    );
    expect(hero).toHaveTextContent(/Owner-confirmed.*Rp 20/);
    expect(hero).not.toHaveTextContent("Rp 300");
  });

  it.each([false, true])(
    "shows rules without write controls in view-only mode (owner %s)",
    async (owner) => {
      const info = fixture(
        { ...draft, source_name: "Work records", related: "Team activity" },
        owner,
      );
      get.mockResolvedValueOnce({
        ...info,
        view_only: true,
        checked_at: "2027-02-20T05:00:00Z",
        closed: false,
        can_sign: true,
        award: { ...draft, key: "innovation", title: "Separate award" },
      });
      render(<Page />);
      expect(await screen.findByText("View only")).toBeInTheDocument();
      fireEvent.click(screen.getByText("Time saved"));
      fireEvent.click(screen.getAllByText("Separate award")[0]);
      expect(screen.getByText(/Team activity recorded/)).toBeInTheDocument();
      expect(
        screen.getAllByText(/Compare matching records/).length,
      ).toBeGreaterThan(0);
      expect(
        screen.queryByText(
          /Add evidence|Needs evidence|In progress|Awaiting owner/,
        ),
      ).toBeNull();
      expect(screen.queryByRole("button", { hidden: true })).toBeNull();
      expect(post).not.toHaveBeenCalled();
    },
  );

  function observed(n: number, owner = false) {
    const reading: Measure = {
      ...draft,
      state: "observed",
      actions: owner ? ["verify", "reject"] : ["dispute"],
      provisional: n >= 20 ? 10 : 0,
      observed: n,
      values: { n },
      reading: {
        token: "v" + n,
        origin: "Timed work",
        status: "ready",
        detail: "Automatic",
        counted: 2,
        expected: 2,
        period: ["2027-02-01", "2027-03-01"],
        comparison: null,
        observed_at: "2027-02-08T10:00:00Z",
        through: null,
      },
    };
    const info = fixture(reading, owner);
    info.automatic = 1;
    info.checked_at = "2027-02-08T10:05:00Z";
    info.provisional = reading.provisional;
    info.groups[0].provisional = reading.provisional;
    return info;
  }

  it("separates unlinked measures from evidence and flags unconfirmed live totals", async () => {
    const info = observed(21);
    info.pending = 1;
    get.mockResolvedValueOnce(info);
    render(<Page />);
    const hero = await screen.findByRole("region", { name: "Estimate so far" });
    expect(hero).toHaveTextContent("1 automatic · 1 not linked");
    expect(hero).not.toHaveTextContent(/need(s)? evidence/);
    expect(hero).toHaveTextContent("Awaiting owner confirmation");
    expect(hero).toHaveTextContent("1 awaiting review");
    expect(post).not.toHaveBeenCalled();
  });

  it.each([0, 20])(
    "gives a signable non-live statement a status for a verified %i",
    async (amount) => {
      const info = fixture({ ...verified, amount, actions: [] }, true);
      info.unconfigured = info.missing = info.pending = 0;
      info.can_sign = true;
      const hero = await show(info);
      expect(hero).toHaveTextContent("Ready for sign-off");
      expect(
        within(hero).getByRole("button", { name: "Sign off month" }),
      ).toBeVisible();
      expect(post).not.toHaveBeenCalled();
    },
  );

  it("identifies one-off monetary values and separates evidence labels in plain text", async () => {
    await show(fixture(verified));
    const summary = screen.getByText("Innovation award").closest("summary")!;
    expect(summary.querySelector('[data-amount="true"]')).toHaveTextContent(
      "Rp 300",
    );
    const article = screen
      .getByRole("heading", { name: "Net hours saved" })
      .closest("article")!;
    expect(article).toHaveTextContent(
      "Evidence needed Check the original sample.",
    );
    expect(article).toHaveTextContent("Example Compare matching records.");
  });

  it("keeps manual evidence discoverable when a checked statement has no automatic cohorts", async () => {
    const info = fixture({ ...draft, source_name: "Timed work" });
    info.automatic = 0;
    info.checked_at = "2027-02-08T10:05:00Z";
    get.mockResolvedValueOnce(info);
    render(<Page />);
    const hero = await screen.findByRole("region", { name: "Estimate so far" });
    const next = within(hero).getByRole("button", {
      name: /add evidence.*net hours saved/i,
    });
    fireEvent.click(next);
    expect(screen.getByText("Net hours saved")).toBeVisible();
    expect(
      screen.queryByText(
        /only for an exception|measurements update automatically/i,
      ),
    ).not.toBeInTheDocument();
    expect(within(hero).getByText(/1 needs evidence/)).toBeVisible();
  });

  it("crosses a threshold on a visible minute, serialises requests and sleeps in the background", async () => {
    vi.useFakeTimers();
    const visibility = vi.spyOn(document, "visibilityState", "get");
    try {
      get.mockResolvedValueOnce(observed(19));
      await act(async () => {
        render(<Page />);
      });
      const hero = screen.getByRole("region", { name: "Estimate so far" });
      expect(hero).toHaveTextContent("Rp 0");
      fireEvent.click(screen.getByText("Time saved"));
      expect(screen.getAllByText(/1 more hour/).length).toBeGreaterThan(0);
      expect(screen.getByText(/Data age 5 min/)).toBeVisible();
      let resolve!: (value: Statement) => void;
      get.mockImplementationOnce(
        () =>
          new Promise<Statement>((r) => {
            resolve = r;
          }),
      );
      await act(async () => {
        await vi.advanceTimersByTimeAsync(60000);
      });
      await act(async () => {
        window.dispatchEvent(new Event("focus"));
        await vi.advanceTimersByTimeAsync(60000);
      });
      expect(get).toHaveBeenCalledTimes(2);
      await act(async () => resolve(observed(20)));
      expect(hero).toHaveTextContent("Rp 10");
      visibility.mockReturnValue("hidden");
      await act(async () => {
        document.dispatchEvent(new Event("visibilitychange"));
        await vi.advanceTimersByTimeAsync(180000);
      });
      expect(get).toHaveBeenCalledTimes(2);
      expect(hero).not.toBeVisible();
      visibility.mockReturnValue("visible");
      get.mockResolvedValueOnce(observed(18));
      await act(async () =>
        document.dispatchEvent(new Event("visibilitychange")),
      );
      expect(hero).toHaveTextContent("Rp 0");
      expect(get).toHaveBeenCalledTimes(3);
      expect(post).not.toHaveBeenCalled();
    } finally {
      visibility.mockRestore();
      vi.useRealTimers();
    }
  });

  it("preserves an open form and its reason on a refresh, blocking review of changed data", async () => {
    get.mockResolvedValueOnce(observed(25));
    render(<Page />);
    fireEvent.click(await screen.findByText("Time saved"));
    fireEvent.click(screen.getByRole("button", { name: "Ask for a review" }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.queryByRole("checkbox")).toBeNull();
    expect(dialog.queryByRole("textbox")).toBeNull();
    fireEvent.change(dialog.getByRole("combobox"), {
      target: { value: "omission" },
    });
    get.mockResolvedValueOnce(observed(21));
    await act(async () => window.dispatchEvent(new Event("focus")));
    expect(dialog.getByRole("combobox")).toHaveValue("omission");
    expect(
      dialog.getByRole("button", { name: "Record request" }),
    ).toBeDisabled();
    expect(dialog.getByRole("alert")).toHaveTextContent("source changed");
    expect(post).not.toHaveBeenCalled();
  });

  it.each([403, 503])(
    "cancels a decision queued behind a failed refresh (%i)",
    async (statusCode) => {
      get.mockResolvedValueOnce(observed(25, true));
      render(<Page />);
      fireEvent.click(await screen.findByText("Time saved"));
      fireEvent.click(
        screen.getByRole("button", { name: "Review measurement" }),
      );
      const dialog = within(screen.getByRole("dialog"));
      fireEvent.click(dialog.getByRole("checkbox"));
      let fail!: (cause: unknown) => void;
      get.mockImplementationOnce(
        () =>
          new Promise((_, reject) => {
            fail = reject;
          }),
      );
      await act(async () => window.dispatchEvent(new Event("focus")));
      fireEvent.click(
        dialog.getByRole("button", { name: "Confirm independent check" }),
      );
      await act(async () => fail({ statusCode }));
      expect(
        await screen.findByText(
          statusCode === 403 ? "Page unavailable" : /Figures are hidden/,
        ),
      ).toBeVisible();
      expect(
        screen.queryByRole("region", { name: "Estimate so far" }),
      ).toBeNull();
      expect(post).not.toHaveBeenCalled();
    },
  );

  it("lets the owner check an observation without retyping any numbers", async () => {
    const info = observed(25, true);
    get.mockResolvedValueOnce(info);
    render(<Page />);
    fireEvent.click(await screen.findByText("Time saved"));
    fireEvent.click(screen.getByRole("button", { name: "Review measurement" }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.queryByRole("spinbutton")).toBeNull();
    expect(dialog.queryByLabelText("Source code")).toBeNull();
    fireEvent.click(dialog.getByRole("checkbox"));
    get.mockResolvedValueOnce(info);
    fireEvent.click(
      dialog.getByRole("button", { name: "Confirm independent check" }),
    );
    await waitFor(() =>
      expect(post).toHaveBeenCalledWith(expect.any(String), {
        action: "verify",
        plan: info.plan,
        metric: "time",
        revision: 1,
        reading: "v25",
        attested: true,
      }),
    );
  });

  it("shows no amounts to a denied caller", async () => {
    get.mockRejectedValueOnce({ statusCode: 404 });
    render(<Page />);
    expect(await screen.findByText("Page unavailable")).toBeInTheDocument();
    expect(screen.queryByText(/Rp/)).toBeNull();
  });
  it("uses the server total and keeps the award separate, even with no verified month", async () => {
    const hero = await show(fixture(pending, true));
    expect(hero).toHaveTextContent("Not verified yet");
    expect(hero).not.toHaveTextContent("Rp 300");
    expect(screen.getAllByText("Target not agreed").length).toBeGreaterThan(0);
    expect(screen.getByText(/Comparison unavailable/)).toBeTruthy();
    expect(
      screen.queryByText("Reported figures", {
        selector: "#metric-time summary",
      }),
    ).toBeNull();
  });
  it("distinguishes verified zero from missing data", async () => {
    const hero = await show(fixture({ ...verified, amount: 0, observed: 0 }));
    expect(hero).toHaveTextContent("Rp 0");
    expect(hero).not.toHaveTextContent("Not verified yet");
    expect(hero).not.toHaveTextContent("Rp 300");
  });
  it("clears on session change and ignores stale reads", async () => {
    const hero = await show(fixture(verified));
    expect(hero).toHaveTextContent("Rp 20");
    let resolve!: (data: Statement) => void;
    get
      .mockImplementationOnce(
        () =>
          new Promise<Statement>((r) => {
            resolve = r;
          }),
      )
      .mockRejectedValueOnce({ statusCode: 403 });
    act(() => {
      window.dispatchEvent(new StorageEvent("storage", { key: "auth_token" }));
    });
    expect(screen.queryByText("Rp 20")).toBeNull();
    act(() => {
      window.dispatchEvent(new Event("pageshow"));
    });
    // A superseded response cannot reveal data or overlap the revalidation request.
    expect(get).toHaveBeenCalledTimes(2);
    await act(async () => resolve(fixture(verified)));
    expect(await screen.findByText("Page unavailable")).toBeInTheDocument();
    expect(screen.queryByText(/Rp/)).toBeNull();
  });
  it.each([false, true])(
    "rechecks access without losing figures after a register visit (owner %s)",
    async (owner) => {
      const data = fixture(owner ? pending : draft, owner);
      await show(data);
      fireEvent.click(
        screen.getByRole("button", {
          name: owner ? "Check source" : "Add evidence",
        }),
      );
      const field = screen.getByLabelText("Benefit codes");
      fireEvent.change(field, { target: { value: "RESULT00001" } });
      fireEvent.change(screen.getByLabelText("Data points"), {
        target: { value: "21" },
      });
      act(() => {
        window.dispatchEvent(
          new StorageEvent("storage", { key: "user_profile" }),
        );
      });
      expect(get).toHaveBeenCalledTimes(1);
      let resolve!: (data: Statement) => void;
      get.mockImplementationOnce(
        () =>
          new Promise<Statement>((r) => {
            resolve = r;
          }),
      );
      const visibility = vi.spyOn(document, "visibilityState", "get");
      try {
        visibility.mockReturnValue("hidden");
        act(() => {
          document.dispatchEvent(new Event("visibilitychange"));
        });
        expect(field).not.toBeVisible();
        expect(get).toHaveBeenCalledTimes(1);
        visibility.mockReturnValue("visible");
        act(() => {
          document.dispatchEvent(new Event("visibilitychange"));
        });
        expect(field).not.toBeVisible();
        await act(async () => resolve(data));
        const box = within(await screen.findByRole("dialog"));
        expect(box.getByLabelText("Benefit codes")).toHaveValue("RESULT00001");
        expect(box.getByLabelText("Data points")).toHaveValue(21);
        get.mockResolvedValueOnce({ ...data, revision: data.revision + 1 });
        await act(async () => {
          document.dispatchEvent(new Event("visibilitychange"));
        });
        expect(screen.queryByRole("dialog")).toBeNull();
        expect(screen.queryByDisplayValue("RESULT00001")).toBeNull();
        expect(post).not.toHaveBeenCalled();
      } finally {
        visibility.mockRestore();
      }
    },
  );
  it("drops drafts when the session ends and refuses responses without a matching bearer", async () => {
    await show(fixture(draft));
    fireEvent.click(screen.getByRole("button", { name: "Add evidence" }));
    fireEvent.change(screen.getByLabelText("Benefit codes"), {
      target: { value: "RESULT00001" },
    });
    act(() => {
      localStorage.removeItem("auth_token");
      notifySessionChanged();
    });
    expect(screen.queryByDisplayValue("RESULT00001")).toBeNull();
    expect(screen.queryByText(/Rp/)).toBeNull();
    transport.subject = null;
    get.mockResolvedValueOnce(fixture(verified));
    act(() => {
      localStorage.setItem("auth_token", tokenFor("test"));
      notifySessionChanged();
    });
    expect(await screen.findByText("Page unavailable")).toBeVisible();
    expect(screen.queryByText(/Rp/)).toBeNull();
  });
  it("uses a fresh month after navigation", async () => {
    await show(fixture(verified));
    get.mockResolvedValueOnce({ ...fixture(pending, true), month: "2027-01" });
    fireEvent.change(screen.getByLabelText("Month"), {
      target: { value: "2027-01" },
    });
    expect(await screen.findByText("Not verified yet")).toBeTruthy();
    expect(get).toHaveBeenLastCalledWith("/api/hr/impact/2027-01");
  });
  it("lets the member replace a pending claim and returns focus on dismissal", async () => {
    const hero = await show(
      fixture({ ...pending, actions: ["submit"], values: { n: 11 } }),
    );
    expect(within(hero).queryByRole("progressbar")).toBeNull();
    const opener = screen.getByRole("button", { name: "Submit correction" });
    opener.focus();
    fireEvent.click(opener);
    const box = within(screen.getByRole("dialog"));
    expect(box.getByLabelText("Data points")).toHaveValue(11);
    expect(box.getByLabelText("Source code")).toHaveValue(pending.source);
    const cancel = box.getByRole("button", { name: "Close" });
    cancel.focus();
    fireEvent.click(cancel);
    expect(opener).toHaveFocus();
    expect(post).not.toHaveBeenCalled();
  });
  it("collects evidence with no self-verification, scores or payroll request", async () => {
    await show(fixture(draft));
    expect(screen.queryByRole("button", { name: "Check source" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Add evidence" }));
    const box = within(screen.getByRole("dialog"));
    fireEvent.change(box.getByLabelText("Source code"), {
      target: { value: "SOURCE00001" },
    });
    fireEvent.change(box.getByLabelText("Benefit codes"), {
      target: { value: "BENEFIT0001" },
    });
    fireEvent.change(box.getByLabelText("Data points"), {
      target: { value: "52" },
    });
    fireEvent.click(box.getByRole("checkbox"));
    post.mockResolvedValueOnce({ revision: 2 });
    get.mockResolvedValueOnce(fixture({ ...pending, actions: [] }));
    fireEvent.click(box.getByRole("button", { name: "Submit evidence" }));
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(post).toHaveBeenCalledWith("/api/hr/impact/2027-02", {
      action: "submit",
      plan: "a".repeat(64),
      revision: 1,
      metric: "time",
      attested: true,
      source: "SOURCE00001",
      benefits: ["BENEFIT0001"],
      values: { n: 52 },
    });
    await screen.findByText("1 awaiting review");
  });
  it("requires independent input and an explicit check, then shows a conflict", async () => {
    await show(fixture(pending, true));
    fireEvent.click(screen.getByRole("button", { name: "Check source" }));
    const box = within(screen.getByRole("dialog"));
    expect(box.getByLabelText("Data points")).toHaveValue(null);
    expect(box.getByLabelText("Source code")).toHaveAttribute("readonly");
    fireEvent.click(
      box.getByRole("button", { name: "Confirm independent check" }),
    );
    expect(post).not.toHaveBeenCalled();
    fireEvent.change(box.getByLabelText("Benefit codes"), {
      target: { value: "BENEFIT0001" },
    });
    fireEvent.change(box.getByLabelText("Data points"), {
      target: { value: "90" },
    });
    fireEvent.click(box.getByRole("checkbox"));
    post.mockRejectedValueOnce(
      Object.assign(new Error("Source mismatch"), { statusCode: 409 }),
    );
    fireEvent.click(
      box.getByRole("button", { name: "Confirm independent check" }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Source mismatch",
    );
  });
  it.each(["Submit correction", "Ask for a review"])(
    "warns before %s cancels unused permission",
    async (label) => {
      await show(
        fixture({
          ...pending,
          state: "rejected",
          can_refile: true,
          actions: ["submit", "dispute"],
        }),
      );
      fireEvent.click(screen.getByRole("button", { name: label }));
      expect(
        within(screen.getByRole("dialog")).getByText(/cancels permission/),
      ).toBeInTheDocument();
      expect(post).not.toHaveBeenCalled();
    },
  );
  it("starts with blank inputs when a different benefit has moved", async () => {
    await show(
      fixture({
        ...pending,
        state: "rejected",
        source_name: "Independent checks",
        moved: true,
        actions: ["submit"],
        values: { n: 12 },
        source: "SOURCE00001",
      }),
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Add missing evidence" }),
    );
    const modal = within(screen.getByRole("dialog"));
    expect(modal.getByLabelText("Source code")).toHaveValue("");
    expect(modal.getByLabelText("Data points")).toHaveValue(null);
  });
  it("requires explicit consent for a month correction without verifying evidence", async () => {
    const data = fixture(
      { ...pending, state: "rejected", actions: ["release"] },
      true,
    );
    await show(data);
    fireEvent.click(
      screen.getByRole("button", { name: "Allow month correction" }),
    );
    const box = within(screen.getByRole("dialog"));
    expect(box.getByText(/before either month is signed/i)).toBeInTheDocument();
    const confirm = box.getByRole("button", { name: "Allow resubmission" });
    fireEvent.click(confirm);
    expect(post).not.toHaveBeenCalled();
    get.mockResolvedValueOnce(data);
    fireEvent.click(box.getByRole("checkbox"));
    fireEvent.click(confirm);
    await waitFor(() =>
      expect(post).toHaveBeenCalledWith(expect.any(String), {
        action: "release",
        metric: pending.key,
        plan: data.plan,
        revision: data.revision,
        attested: true,
      }),
    );
  });
  it.each([
    ["reject", true, pending, "Reject", "Confirm rejection", "source"],
    [
      "dispute",
      false,
      verified,
      "Ask for a review",
      "Record request",
      "omission",
    ],
  ] as const)(
    "records %s with a reason and confirmation",
    async (action, owner, item, trigger, confirm, reason) => {
      const data = fixture(item, owner);
      await show(data);
      fireEvent.click(screen.getByRole("button", { name: trigger }));
      const box = within(screen.getByRole("dialog"));
      fireEvent.click(box.getByRole("button", { name: confirm }));
      expect(post).not.toHaveBeenCalled();
      fireEvent.change(box.getByLabelText("Reason"), {
        target: { value: reason },
      });
      fireEvent.click(box.getByRole("checkbox"));
      get.mockResolvedValueOnce(data);
      fireEvent.click(box.getByRole("button", { name: confirm }));
      await waitFor(() =>
        expect(post).toHaveBeenCalledWith(
          expect.any(String),
          expect.objectContaining({ action, reason }),
        ),
      );
    },
  );
  it("does not prompt a member for proof or a review once the month is locked", async () => {
    const info = fixture({ ...draft, actions: [] });
    info.signed_at = "2027-03-01T00:02:00Z";
    info.award = { ...info.award, state: "missing", amount: null, actions: [] };
    await show(info);
    fireEvent.click(screen.getByRole("button", { name: "Expand all" }));
    expect(
      screen.queryByText(/ask for a review before/i),
    ).not.toBeInTheDocument();
    expect(screen.queryAllByText("Needs evidence")).toHaveLength(0);
    expect(screen.getAllByText("No evidence recorded").length).toBeGreaterThan(
      1,
    );
    expect(
      screen.getByRole("region", { name: "Verified estimate" }),
    ).toHaveTextContent("No verified amount");
    expect(post).not.toHaveBeenCalled();
  });

  it("requires a fresh owner approval for the amount and actual bonus month", async () => {
    const data = {
      ...fixture({ ...verified, actions: [] }, true),
      can_sign: true,
      bonus_enabled: true,
      bonus: { month: "2027-03", amount_idr: 20, status: "ready" as const },
    };
    await show(data);
    fireEvent.click(
      screen.getByRole("button", { name: "Review and add bonus" }),
    );
    const box = within(screen.getByRole("dialog"));
    const check = box.getByRole("checkbox", {
      name: /I approve Rp 20 for the March 2027 bonus run/,
    });
    expect(box.getByText(/Bonus approval/)).toBeInTheDocument();
    expect(box.getByText(/Verified monthly bonus/)).toBeInTheDocument();
    expect(
      box.getByText(/February 2027 bonus run is closed.*March 2027/),
    ).toBeInTheDocument();
    expect(box.queryByText(/Simulation/)).not.toBeInTheDocument();
    const sign = box.getByRole("button", { name: "Sign and add bonus" });
    fireEvent.click(sign);
    expect(post).not.toHaveBeenCalled();
    fireEvent.click(check);
    get.mockResolvedValueOnce({
      ...data,
      can_sign: false,
      signed_at: "2027-03-02T05:00:00Z",
      bonus: { ...data.bonus, status: "approved" },
    });
    fireEvent.click(sign);
    expect(
      await screen.findByText(/Approved, awaiting payment/),
    ).toBeInTheDocument();
    expect(post).toHaveBeenCalledTimes(1);
    expect(post).toHaveBeenCalledWith(
      expect.any(String),
      expect.objectContaining({
        action: "sign",
        attested: true,
        bonus: { month: "2027-03", amount_idr: 20 },
      }),
    );
  });

  it("locks an award-only month without proposing a bonus", async () => {
    const data = {
      ...fixture({ ...draft, actions: [] }, true),
      can_sign: true,
      bonus_enabled: true,
    };
    await show(data);
    fireEvent.click(screen.getByRole("button", { name: "Sign off month" }));
    const box = within(screen.getByRole("dialog"));
    expect(box.queryByText(/Sign and add bonus|Simulation/)).toBeNull();
    fireEvent.click(
      box.getByRole("checkbox", {
        name: /Lock this month without adding a bonus/,
      }),
    );
    get.mockResolvedValueOnce({
      ...data,
      signed_at: "2027-03-01T00:02:00Z",
      checked_at: "2027-03-01T00:02:01Z",
      can_sign: false,
    });
    fireEvent.click(
      box.getByRole("button", { name: "Confirm and lock month" }),
    );
    expect(await screen.findByText("Month signed off")).toBeInTheDocument();
    expect(
      screen.getByRole("region", { name: "No monthly bonus" }),
    ).toBeInTheDocument();
    expect(post.mock.calls[0][1]).not.toHaveProperty("bonus");
  });

  it.each(["amount", "month", "closed", "revoked"])(
    "cancels an owner sign behind a changed %s",
    async (kind) => {
      const data = {
        ...fixture({ ...verified, actions: [] }, true),
        can_sign: true,
        bonus_enabled: true,
        bonus: { month: "2027-02", amount_idr: 20, status: "ready" as const },
      };
      await show(data);
      fireEvent.click(
        screen.getByRole("button", { name: "Review and add bonus" }),
      );
      const dialog = within(screen.getByRole("dialog"));
      fireEvent.click(dialog.getByRole("checkbox"));
      let finish!: (info: unknown) => void;
      get.mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            finish = resolve;
          }),
      );
      await act(async () => window.dispatchEvent(new Event("focus")));
      fireEvent.click(
        dialog.getByRole("button", { name: "Sign and add bonus" }),
      );
      expect(post).not.toHaveBeenCalled();
      const fresh = {
        ...data,
        can_sign: kind !== "closed",
        bonus_enabled: kind !== "revoked",
        bonus:
          kind === "closed" || kind === "revoked"
            ? undefined
            : {
                ...data.bonus,
                month: kind === "month" ? "2027-03" : "2027-02",
                amount_idr: kind === "amount" ? 10 : 20,
              },
      };
      await act(async () => finish(fresh));
      expect(post).not.toHaveBeenCalled();
      expect(screen.queryByRole("dialog")).toBeNull();
      if (kind === "month" || kind === "amount") {
        fireEvent.click(
          screen.getByRole("button", { name: "Review and add bonus" }),
        );
        expect(
          within(screen.getByRole("dialog")).getByRole("checkbox"),
        ).not.toBeChecked();
      }
    },
  );
  it("reports reversal to the member without offering a second signature", async () => {
    const data = {
      ...fixture({ ...verified, actions: [] }, false),
      signed_at: "2027-03-01T00:00:00Z",
      checked_at: "2027-03-02T00:00:00Z",
      bonus: { month: "2027-02", status: "reversed", amount_idr: 20 },
    };
    get.mockResolvedValueOnce(data);
    render(<Page />);
    expect(
      await screen.findByText(/My impact.*February 2027 bonus.*Reversed/),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Sign off|add bonus/ }),
    ).toBeNull();
    expect(post).not.toHaveBeenCalled();
  });

  it("shows the signature only for a signable month, and locks a signed month", async () => {
    const data = {
      ...fixture({ ...verified, actions: [] }, true),
      can_sign: true,
    };
    await show(data);
    fireEvent.click(screen.getByRole("button", { name: "Sign off month" }));
    const box = within(screen.getByRole("dialog"));
    fireEvent.click(box.getByRole("checkbox"));
    get.mockResolvedValueOnce({
      ...data,
      signed_at: "2027-03-01T00:02:00Z",
      can_sign: false,
    });
    fireEvent.click(
      box.getByRole("button", { name: "Confirm and lock month" }),
    );
    expect(await screen.findByText("Month signed off")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Sign off month" })).toBeNull();
    expect(post).toHaveBeenCalledWith(
      expect.any(String),
      expect.objectContaining({ metric: "", action: "sign" }),
    );
  });
});
