// The resume confirmation alone: contract, guards, refusals, accessibility.
// Synthetic fixtures only (invented company, @example.test).
import React from "react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CompanyDuty } from "@/lib/types/company-duties";
import { ApiError } from "@/lib/api/error-handler";

const { mockGet, mockPost } = vi.hoisted(() => ({
  mockGet: vi.fn(),
  mockPost: vi.fn(),
}));

vi.mock("@/lib/api", () => ({ api: { get: mockGet, post: mockPost } }));

const UUID = "11111111-2222-4333-8444-555555555555";
const URL7 = "/api/crm/duties/companies?client_id=7";
const STALE_MSG = "This duty was already resumed. The list is up to date.";

const duty: CompanyDuty = {
  duty_key: "monthly_tax",
  duty_label: "Monthly tax",
  unit: "month",
  carried: true,
  claims: [],
  decisions: [],
  stopped_from: "2027-01",
  next_due: null,
};

const fresh = (
  stoppedFrom: string | null = "2027-01",
  active = true,
  dutyKey = "monthly_tax",
) => ({
  companies: [
    {
      company_id: 101,
      active,
      duties: [{ duty_key: dutyKey, stopped_from: stoppedFrom }],
    },
  ],
});

async function renderDialog(
  over: { duty?: CompanyDuty; onRefresh?: () => void } = {},
) {
  const { DutyResumeDialog } = await import("./DutyResumeDialog");
  const onDone = vi.fn();
  const onClose = vi.fn();
  const onStale = vi.fn();
  const view = render(
    <DutyResumeDialog
      clientId={7}
      company={{
        company_id: 101,
        company_name: "Example One Ltd",
        active: true,
      }}
      duty={over.duty ?? duty}
      onDone={onDone}
      onStale={onStale}
      onRefresh={over.onRefresh}
      onClose={onClose}
    />,
  );
  return { onDone, onClose, onStale, view };
}

const reasonBox = () => screen.getByLabelText("Why is it resumed?");
const submitBtn = () =>
  screen.getByRole("button", { name: /^Resum(e duty|ing…)$/ });
const type = (text: string) =>
  fireEvent.change(reasonBox(), { target: { value: text } });
const confirm = () =>
  fireEvent.click(screen.getByRole("button", { name: "Resume duty" }));
const deferred = () => {
  let resolve: (v: unknown) => void = () => {};
  let reject: (e: unknown) => void = () => {};
  const promise = new Promise((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
};
const refusal = (status: number, detail: unknown, message = "refused") =>
  new ApiError(message, status, { detail });

let uuidSpy: ReturnType<typeof vi.spyOn>;
beforeEach(() => {
  mockGet.mockReset();
  mockPost.mockReset();
  uuidSpy = vi.spyOn(crypto, "randomUUID").mockReturnValue(UUID as never);
});
afterEach(() => uuidSpy.mockRestore());

describe("the confirmation text", () => {
  it("says the consequence word for word, for a month", async () => {
    await renderDialog();
    expect(
      screen.getByText(
        "Monthly tax of Example One Ltd is stopped from January 2027. If you resume it, it is proposed again from January 2027 onward, on the duty desk and on this page; periods that already have a practice are not proposed twice. The stop stays in the list of decisions. This opens no practice and notifies no one.",
      ),
    ).toBeTruthy();
    expect(screen.getByText("Resume this duty?")).toBeTruthy();
    expect(
      screen.getByText(
        "Required. Up to 500 characters. Kept with the decision.",
      ),
    ).toBeTruthy();
  });

  it("names a quarter and a year by their raw keys", async () => {
    const quarter = {
      ...duty,
      unit: "quarter" as const,
      stopped_from: "2027-Q1",
    };
    const { view } = await renderDialog({ duty: quarter });
    expect(
      screen.getByText(
        /is stopped from 2027-Q1\. If you resume it, it is proposed again from 2027-Q1 onward/,
      ),
    ).toBeTruthy();
    view.unmount();
    const year = { ...duty, unit: "year" as const, stopped_from: "FY2027" };
    await renderDialog({ duty: year });
    expect(
      screen.getByText(
        /is stopped from FY2027\. If you resume it, it is proposed again from FY2027 onward/,
      ),
    ).toBeTruthy();
  });
});

describe("the reason", () => {
  it("is required: empty and blank keep Resume duty disabled", async () => {
    await renderDialog();
    expect(submitBtn()).toBeDisabled();
    type("   \n\t ");
    expect(submitBtn()).toBeDisabled();
  });

  it("accepts 1 to 500 trimmed characters and refuses 501 or a NUL", async () => {
    await renderDialog();
    type("x");
    expect(submitBtn()).toBeEnabled();
    type("  " + "x".repeat(500) + "  ");
    expect(submitBtn()).toBeEnabled();
    type("x".repeat(501));
    expect(submitBtn()).toBeDisabled();
    type("bad\0reason");
    expect(submitBtn()).toBeDisabled();
  });

  it("is not cut at 500: a longer paste stays whole", async () => {
    await renderDialog();
    type("y".repeat(600));
    expect((reasonBox() as HTMLTextAreaElement).value).toHaveLength(600);
  });
});

describe("the write", () => {
  it("reads the client first, then sends exactly one resume with the whole contract", async () => {
    mockGet.mockResolvedValue(fresh());
    mockPost.mockResolvedValue({});
    const { onDone, onClose, onStale } = await renderDialog();
    type("  Corrected stop  ");
    confirm();
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1));
    expect(mockGet).toHaveBeenCalledWith(URL7);
    expect(mockPost.mock.invocationCallOrder[0]).toBeGreaterThan(
      mockGet.mock.invocationCallOrder[0]!,
    );
    expect(mockPost.mock.calls[0]).toEqual([
      "/api/crm/duties/decisions",
      {
        company_id: 101,
        duty_key: "monthly_tax",
        period_key: "2027-01",
        decision: "resume",
        reason: "Corrected stop",
        request_id: UUID,
      },
    ]);
    expect(Object.keys(mockPost.mock.calls[0]![1]).sort()).toEqual([
      "company_id",
      "decision",
      "duty_key",
      "period_key",
      "reason",
      "request_id",
    ]);
    await waitFor(() => expect(onDone).toHaveBeenCalledOnce());
    expect(onClose).toHaveBeenCalledOnce();
    expect(onStale).not.toHaveBeenCalled();
  });

  it("sends the stop's own period for a quarter", async () => {
    mockGet.mockResolvedValue({
      companies: [
        {
          company_id: 101,
          active: true,
          duties: [{ duty_key: "monthly_tax", stopped_from: "2027-Q1" }],
        },
      ],
    });
    mockPost.mockResolvedValue({});
    await renderDialog({
      duty: { ...duty, unit: "quarter", stopped_from: "2027-Q1" },
    });
    type("Because");
    confirm();
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1));
    expect(mockPost.mock.calls[0]![1]).toMatchObject({ period_key: "2027-Q1" });
  });

  it("is busy while in flight: disabled controls, announced, and a second press sends one POST", async () => {
    const post = deferred();
    mockGet.mockResolvedValue(fresh());
    mockPost.mockReturnValue(post.promise);
    const { onClose, onDone } = await renderDialog();
    type("Corrected stop");
    const user = userEvent.setup();
    await user.dblClick(screen.getByRole("button", { name: "Resume duty" }));
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1));
    expect(mockGet).toHaveBeenCalledTimes(1);
    const busyBtn = screen.getByRole("button", { name: "Resuming…" });
    expect(busyBtn).toBeDisabled();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled();
    expect(reasonBox()).toBeDisabled();
    expect(screen.getByRole("dialog")).toHaveAttribute("aria-busy", "true");
    await user.keyboard("{Enter}");
    fireEvent.click(busyBtn);
    expect(mockPost).toHaveBeenCalledTimes(1);
    // Escape and the close X do nothing while busy
    fireEvent.keyDown(document.activeElement ?? document.body, {
      key: "Escape",
    });
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(onClose).not.toHaveBeenCalled();
    post.resolve({});
    await waitFor(() => expect(onDone).toHaveBeenCalledOnce());
    expect(mockPost).toHaveBeenCalledTimes(1);
  });

  it("starts one POST even when the press lands twice before React re-renders", async () => {
    const post = deferred();
    mockGet.mockResolvedValue(fresh());
    mockPost.mockReturnValue(post.promise);
    await renderDialog();
    type("Corrected stop");
    const button = screen.getByRole("button", { name: "Resume duty" });
    // two native clicks inside one act: the busy state cannot have drawn yet
    const { act } = await import("@testing-library/react");
    act(() => {
      button.click();
      button.click();
    });
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1));
    expect(mockGet).toHaveBeenCalledTimes(1);
    post.resolve({});
  });

  it("does not call back after the dialog is unmounted mid-flight", async () => {
    const post = deferred();
    mockGet.mockResolvedValue(fresh());
    mockPost.mockReturnValue(post.promise);
    const { onDone, onClose, view } = await renderDialog();
    type("Corrected stop");
    confirm();
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1));
    view.unmount();
    post.resolve({});
    await new Promise((r) => setTimeout(r, 0));
    expect(onDone).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
  });
});

describe("cancel", () => {
  it("sends nothing and closes", async () => {
    const { onClose, onDone } = await renderDialog();
    type("Corrected stop");
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onClose).toHaveBeenCalledOnce();
    expect(onDone).not.toHaveBeenCalled();
    expect(mockGet).not.toHaveBeenCalled();
    expect(mockPost).not.toHaveBeenCalled();
  });

  it("closes on Escape when idle, sending nothing", async () => {
    const { onClose } = await renderDialog();
    await userEvent.setup().keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledOnce();
    expect(mockPost).not.toHaveBeenCalled();
  });
});

describe("a stale read: no POST", () => {
  const cases: [string, unknown, string][] = [
    ["the stop is gone", fresh(null), STALE_MSG],
    ["another stop key", fresh("2027-03"), STALE_MSG],
    ["the duty is gone", fresh("2027-01", true, "other_duty"), STALE_MSG],
    [
      "the company is gone",
      { companies: [] },
      "This company is inactive: nothing to resume.",
    ],
    [
      "the company turned inactive",
      fresh("2027-01", false),
      "This company is inactive: nothing to resume.",
    ],
  ];
  it.each(cases)("%s", async (_n, read, message) => {
    mockGet.mockResolvedValue(read);
    const { onStale, onDone } = await renderDialog();
    type("Corrected stop");
    confirm();
    await waitFor(() => expect(onStale).toHaveBeenCalledWith(message));
    expect(mockPost).not.toHaveBeenCalled();
    expect(onDone).not.toHaveBeenCalled();
  });

  it("when the pre-read itself fails nothing is posted and the error shows", async () => {
    mockGet.mockRejectedValue(new Error("network"));
    await renderDialog();
    type("Corrected stop");
    confirm();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not record the decision. Check the list below before trying again.",
    );
    expect(mockPost).not.toHaveBeenCalled();
  });
});

describe("a refusal stays inside the dialog", () => {
  beforeEach(() => mockGet.mockResolvedValue(fresh()));

  const cases: [string, unknown, string][] = [
    [
      "404 with a string detail",
      refusal(404, "Not found", "Not found"),
      "You cannot change this duty.",
    ],
    [
      "409 company_not_found",
      refusal(
        409,
        { code: "company_not_found", message: "Company 101 does not exist" },
        "Company 101 does not exist",
      ),
      "This company no longer exists.",
    ],
    [
      "409 duty_not_found shows the server's words",
      refusal(
        409,
        { code: "duty_not_found", message: "Unknown duty." },
        "Unknown duty.",
      ),
      "Unknown duty.",
    ],
    [
      "409 period_unit_mismatch shows the server's words",
      refusal(
        409,
        {
          code: "period_unit_mismatch",
          message: "The period does not fit the duty.",
        },
        "The period does not fit the duty.",
      ),
      "The period does not fit the duty.",
    ],
    [
      "409 request_id_reused shows the server's words",
      refusal(
        409,
        {
          code: "request_id_reused",
          message: "This request id was used for another decision.",
        },
        "This request id was used for another decision.",
      ),
      "This request id was used for another decision.",
    ],
    [
      "409 whose detail has an unknown shape falls back to the message",
      new ApiError("Conflict happened", 409, { detail: "plain" }),
      "Conflict happened",
    ],
    [
      "409 with no body falls back to the message",
      new ApiError("Conflict happened", 409),
      "Conflict happened",
    ],
    [
      "422 with an array detail",
      refusal(422, [{ loc: ["body", "reason"], msg: "too short", type: "x" }]),
      "The reason must be 1 to 500 characters.",
    ],
    [
      "401 shows the message the client threw",
      new ApiError("Session expired. Sign in again.", 401),
      "Session expired. Sign in again.",
    ],
    [
      "403 shows the message the client threw",
      new ApiError("Forbidden for you.", 403),
      "Forbidden for you.",
    ],
    [
      "a 500",
      new ApiError("boom", 500, { detail: "x" }),
      "Could not record the decision. Check the list below before trying again.",
    ],
    [
      "a network error",
      new ApiError("x", 0),
      "Could not record the decision. Check the list below before trying again.",
    ],
    [
      "a plain Error",
      new Error("socket hang up"),
      "Could not record the decision. Check the list below before trying again.",
    ],
  ];
  it.each(cases)("%s", async (_n, error, message) => {
    mockPost.mockRejectedValue(error);
    const { onDone, onClose, onStale } = await renderDialog();
    type("Corrected stop");
    confirm();
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe(message);
    expect(alert.textContent).not.toMatch(
      /company_not_found|duty_not_found|request_id|\b101\b|stack/i,
    );
    expect(screen.getByRole("dialog")).toBeTruthy();
    expect(reasonBox()).toHaveValue("Corrected stop");
    expect(reasonBox()).toBeEnabled();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeEnabled();
    expect(onDone).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
    expect(onStale).not.toHaveBeenCalled();
  });

  it("a 404 disables Resume duty afterwards", async () => {
    mockPost.mockRejectedValue(refusal(404, "Not found", "Not found"));
    await renderDialog();
    type("Corrected stop");
    confirm();
    await screen.findByRole("alert");
    expect(submitBtn()).toBeDisabled();
  });

  it("company_not_found asks the section to re-read, the dialog stays", async () => {
    mockPost.mockRejectedValue(
      refusal(409, { code: "company_not_found", message: "gone" }, "gone"),
    );
    const onRefresh = vi.fn();
    const { onClose } = await renderDialog({ onRefresh });
    type("Corrected stop");
    confirm();
    await screen.findByRole("alert");
    expect(onRefresh).toHaveBeenCalledOnce();
    expect(onClose).not.toHaveBeenCalled();
  });

  it("other refusals do not ask for a re-read", async () => {
    mockPost.mockRejectedValue(refusal(404, "Not found", "Not found"));
    const onRefresh = vi.fn();
    await renderDialog({ onRefresh });
    type("Corrected stop");
    confirm();
    await screen.findByRole("alert");
    expect(onRefresh).not.toHaveBeenCalled();
  });

  it("clears the error on the next attempt and can succeed", async () => {
    mockPost
      .mockRejectedValueOnce(
        refusal(
          409,
          { code: "duty_not_found", message: "Unknown duty." },
          "Unknown duty.",
        ),
      )
      .mockResolvedValueOnce({});
    const { onDone } = await renderDialog();
    type("Corrected stop");
    confirm();
    await screen.findByRole("alert");
    confirm();
    await waitFor(() => expect(onDone).toHaveBeenCalledOnce());
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("the request id", () => {
  let n = 0;
  beforeEach(() => {
    n = 0;
    uuidSpy.mockImplementation(
      (() =>
        "00000000-0000-4000-8000-" + String(++n).padStart(12, "0")) as never,
    );
  });
  const sent = () => mockPost.mock.calls.map((c) => c[1].request_id);

  it("after an unknown outcome with the stop still there, a retry sends the SAME id", async () => {
    mockGet.mockResolvedValue(fresh());
    mockPost
      .mockRejectedValueOnce(new ApiError("boom", 500, { detail: "x" }))
      .mockResolvedValueOnce({});
    const { onStale, onDone } = await renderDialog();
    type("Corrected stop");
    confirm();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not record the decision.",
    );
    expect(onStale).not.toHaveBeenCalled();
    expect(submitBtn()).toBeEnabled();
    confirm();
    await waitFor(() => expect(onDone).toHaveBeenCalledOnce());
    const ids = sent();
    expect(ids).toHaveLength(2);
    expect(ids[1]).toBe(ids[0]);
  });

  it("closing and opening again makes a NEW id", async () => {
    mockGet.mockResolvedValue(fresh());
    mockPost.mockResolvedValue({});
    const first = await renderDialog();
    type("One");
    confirm();
    await waitFor(() => expect(first.onDone).toHaveBeenCalledOnce());
    first.view.unmount();
    await renderDialog();
    type("Two");
    confirm();
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(2));
    expect(sent()[1]).not.toBe(sent()[0]);
  });

  it("request_id_reused renews the id for the next attempt", async () => {
    mockGet.mockResolvedValue(fresh());
    mockPost
      .mockRejectedValueOnce(
        refusal(
          409,
          { code: "request_id_reused", message: "Reused." },
          "Reused.",
        ),
      )
      .mockResolvedValueOnce({});
    const { onDone } = await renderDialog();
    type("Corrected stop");
    confirm();
    await screen.findByRole("alert");
    confirm();
    await waitFor(() => expect(onDone).toHaveBeenCalledOnce());
    expect(sent()[1]).not.toBe(sent()[0]);
  });

  it("a plain refusal (404 or 422) keeps the id", async () => {
    mockGet.mockResolvedValue(fresh());
    mockPost.mockRejectedValueOnce(refusal(422, [])).mockResolvedValueOnce({});
    const { onDone } = await renderDialog();
    type("Corrected stop");
    confirm();
    await screen.findByRole("alert");
    confirm();
    await waitFor(() => expect(onDone).toHaveBeenCalledOnce());
    expect(sent()[1]).toBe(sent()[0]);
  });
});

describe("an unknown outcome re-reads first", () => {
  it("the stop is gone: says Resumed, closes through the section, no second POST", async () => {
    mockGet.mockResolvedValueOnce(fresh()).mockResolvedValueOnce(fresh(null));
    mockPost.mockRejectedValue(new ApiError("boom", 500, { detail: "x" }));
    const { onStale, onDone } = await renderDialog();
    type("Corrected stop");
    confirm();
    await waitFor(() => expect(onStale).toHaveBeenCalledWith("Resumed."));
    expect(mockPost).toHaveBeenCalledTimes(1);
    expect(mockGet).toHaveBeenCalledTimes(2);
    expect(onDone).not.toHaveBeenCalled();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("the stop moved to another key: counts as recorded", async () => {
    mockGet
      .mockResolvedValueOnce(fresh())
      .mockResolvedValueOnce(fresh("2027-05"));
    mockPost.mockRejectedValue(new ApiError("x", 0));
    const { onStale } = await renderDialog();
    type("Corrected stop");
    confirm();
    await waitFor(() => expect(onStale).toHaveBeenCalledWith("Resumed."));
    expect(mockPost).toHaveBeenCalledTimes(1);
  });

  it("the confirmation read fails: the original error shows", async () => {
    mockGet
      .mockResolvedValueOnce(fresh())
      .mockRejectedValueOnce(new Error("net"));
    mockPost.mockRejectedValue(new ApiError("boom", 500, { detail: "x" }));
    const { onStale } = await renderDialog();
    type("Corrected stop");
    confirm();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not record the decision.",
    );
    expect(onStale).not.toHaveBeenCalled();
  });

  it("a refusal (404) does not trigger the confirmation read", async () => {
    mockGet.mockResolvedValue(fresh());
    mockPost.mockRejectedValue(refusal(404, "Not found", "Not found"));
    await renderDialog();
    type("Corrected stop");
    confirm();
    await screen.findByRole("alert");
    expect(mockGet).toHaveBeenCalledTimes(1);
  });
});

describe("keyboard and accessible names", () => {
  it("is a named, described, modal dialog with the field focused", async () => {
    await renderDialog();
    const dialog = screen.getByRole("dialog", { name: "Resume this duty?" });
    expect(dialog).toHaveAccessibleDescription(
      /^Monthly tax of Example One Ltd is stopped from January 2027\. If you resume it/,
    );
    expect(document.activeElement).toBe(reasonBox());
    expect(reasonBox().tagName).toBe("TEXTAREA");
    expect(screen.getByRole("button", { name: "Cancel" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Resume duty" })).toBeTruthy();
    expect(dialog).toHaveAttribute("aria-busy", "false");
  });

  it("links the helper, and the error once there is one, to the field", async () => {
    mockGet.mockResolvedValue(fresh());
    mockPost.mockRejectedValue(refusal(422, []));
    await renderDialog();
    expect(reasonBox()).toHaveAttribute("aria-invalid", "false");
    expect(reasonBox()).toHaveAccessibleDescription(
      "Required. Up to 500 characters. Kept with the decision.",
    );
    type("Corrected stop");
    confirm();
    const alert = await screen.findByRole("alert");
    expect(reasonBox()).toHaveAttribute("aria-invalid", "true");
    expect(reasonBox()).toHaveAccessibleDescription(
      "Required. Up to 500 characters. Kept with the decision. " +
        alert.textContent,
    );
  });

  it("can be driven by keyboard alone: tab reaches the buttons, Enter on Resume duty posts once", async () => {
    mockGet.mockResolvedValue(fresh());
    mockPost.mockResolvedValue({});
    const { onDone } = await renderDialog();
    const user = userEvent.setup();
    await user.keyboard("Corrected stop");
    await user.tab();
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: "Cancel" }),
    );
    await user.tab();
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: "Resume duty" }),
    );
    await user.keyboard("{Enter}");
    await waitFor(() => expect(onDone).toHaveBeenCalledOnce());
    expect(mockPost).toHaveBeenCalledTimes(1);
    expect(mockPost.mock.calls[0]![1].reason).toBe("Corrected stop");
  });

  it("gives the touch buttons a 44px target and wraps a long name", async () => {
    await renderDialog();
    expect(screen.getByRole("button", { name: "Cancel" }).className).toContain(
      "[@media(hover:none)]:min-h-11",
    );
    expect(
      screen.getByRole("button", { name: "Resume duty" }).className,
    ).toContain("[@media(hover:none)]:min-h-11");
    expect(screen.getByRole("dialog").className).toContain("overflow-y-auto");
    expect(
      screen.getByText(/Monthly tax of Example One Ltd/).className,
    ).toContain("[overflow-wrap:anywhere]");
  });
});

describe("source guards", () => {
  const read = (f: string) => readFileSync(join(__dirname, f), "utf8");
  const dialog = read("DutyResumeDialog.tsx");
  const tab = read("TaxTab.tsx");

  it("the only decision literal sent is resume, and nothing writes stop_from or not_needed", () => {
    expect(dialog.match(/decision:\s*"[a-z_]+"/g)).toEqual([
      'decision: "resume"',
    ]);
    expect(tab).not.toMatch(/decision:\s*"(stop_from|not_needed|open)"/);
    expect(dialog).not.toContain("stop_from");
    expect(dialog).not.toContain("not_needed");
    expect(tab).not.toMatch(/api\.post/);
    expect(dialog.match(/api\.post/g)).toHaveLength(1);
  });

  it("neither file goes through crm.api", () => {
    for (const src of [dialog, tab]) {
      expect(src).not.toMatch(/from\s+["'][^"']*crm\.api["']/);
      expect(src).not.toContain("api/crm/crm.api");
    }
  });

  it("has no Stop or Not needed button", () => {
    expect(dialog).not.toMatch(/>\s*(Stop|Not needed)\s*</);
    expect(tab).not.toMatch(/>\s*(Stop|Not needed)\s*</);
  });
});
