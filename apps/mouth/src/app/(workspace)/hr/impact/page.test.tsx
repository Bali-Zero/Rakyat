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
    expect(await screen.findByText("Page unavailable")).toBeInTheDocument();
    await act(async () => resolve(fixture(verified)));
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
