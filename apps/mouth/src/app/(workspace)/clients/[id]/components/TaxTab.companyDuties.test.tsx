// Client tax tab, "Company duties": one read per client, drawn per company and duty,
// read only. Synthetic fixtures only (invented companies, @example.test authors).
import React from "react";
import {
  render,
  screen,
  waitFor,
  within,
  act,
  fireEvent,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { describe, expect, it, vi, beforeEach } from "vitest";
import type { Client } from "@/lib/api/crm/crm.types";
import { ApiError } from "@/lib/api/error-handler";

const { mockGet, mockPost } = vi.hoisted(() => ({
  mockGet: vi.fn(),
  mockPost: vi.fn(),
}));
vi.mock("@/lib/api", () => ({
  api: {
    getProfile: vi.fn().mockResolvedValue({ email: "tester@example.test" }),
    crm: { updateClient: vi.fn() },
    get: mockGet,
    post: mockPost,
  },
}));
const { mockGetClientHistory, mockGetClientReceipts } = vi.hoisted(() => ({
  mockGetClientHistory: vi.fn(),
  mockGetClientReceipts: vi.fn(),
}));
vi.mock("@/lib/api/workspace/lkpm.api", () => ({
  lkpmApi: {
    getClientHistory: mockGetClientHistory,
    getClientReceipts: mockGetClientReceipts,
  },
}));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

const NOW = new Date(Date.UTC(2026, 2, 21, 4, 0, 0));
const URL7 = "/api/crm/duties/companies?client_id=7";

type Json = Record<string, unknown>;

const claim = (over: Json = {}): Json => ({
  claim_id: 43,
  period_key: "2026-11",
  period_label: "November 2026",
  discharged_on: null,
  practice: { practice_id: 31, state: "open" },
  ...over,
});
const decision = (over: Json = {}): Json => ({
  id: 1,
  decision: "not_needed",
  period_key: "2026-12",
  reason: "Dormant that month",
  decided_by: "staff@example.test",
  decided_at: "2026-12-09T17:00:00+00:00", // 10 Dec 01:00 WITA, 9 Dec in UTC
  ...over,
});
const duty = (over: Json = {}): Json => ({
  duty_key: "monthly_tax",
  duty_label: "Monthly tax",
  unit: "month",
  carried: true,
  claims: [claim()],
  decisions: [],
  stopped_from: null,
  next_due: { period_key: "2026-12", period_label: "December 2026" },
  ...over,
});
const company = (over: Json = {}): Json => ({
  company_id: 101,
  company_name: "Example One Ltd",
  active: true,
  duties: [duty()],
  ...over,
});
const body = (companies: Json[], clientId = 7): Json => ({
  client_id: clientId,
  as_of: "2026-12-09",
  companies,
});
const TWO = body([
  company(),
  company({
    company_id: 102,
    company_name: "Example Two Ltd",
    active: false,
    duties: [
      duty({
        duty_key: "lkpm",
        duty_label: "Investment activity report (LKPM)",
        unit: "quarter",
        claims: [],
        next_due: null,
      }),
    ],
  }),
]);

const CLIENT = { id: 7, tax_consultant: "tester" } as unknown as Client;

async function mount(clientId = 7) {
  const { TaxTab } = await import("./TaxTab");
  const ui = (id: number) => (
    <TaxTab
      clientId={id}
      formatDate={(d: string) => d}
      client={CLIENT}
      taxConsultants={[]}
      now={NOW}
    />
  );
  const view = render(ui(clientId));
  return { ...view, again: (id: number) => view.rerender(ui(id)) };
}

const section = () =>
  screen
    .getByRole("heading", { level: 2, name: "Company duties" })
    .closest("section") as HTMLElement;
const heading = () =>
  screen.queryByRole("heading", { level: 2, name: "Company duties" });

beforeEach(() => {
  vi.clearAllMocks();
  mockGetClientHistory.mockResolvedValue({ items: [] });
  mockGetClientReceipts.mockResolvedValue({ items: [] });
  mockGet.mockReset();
  mockPost.mockReset();
});

describe("the read", () => {
  it("goes to the duties route once per mount", async () => {
    mockGet.mockResolvedValue(TWO);
    await mount();
    await screen.findByRole("heading", { level: 2, name: "Company duties" });
    expect(mockGet).toHaveBeenCalledTimes(1);
    expect(mockGet).toHaveBeenCalledWith(URL7);
  });
});

describe("nothing is drawn", () => {
  const failures: [string, () => Promise<unknown>][] = [
    [
      "404 not found",
      () =>
        Promise.reject(new ApiError("Not found", 404, { detail: "Not found" })),
    ],
    ["500", () => Promise.reject(new ApiError("boom", 500, { detail: "x" }))],
    ["a network error", () => Promise.reject(new Error("network"))],
    [
      "a thrown TypeError",
      () => {
        throw new TypeError("x is not a function");
      },
    ],
    [
      "a body that fails the parser",
      () => Promise.resolve({ client_id: 7, companies: [{ company_id: "x" }] }),
    ],
    ["no company", () => Promise.resolve(body([]))],
    ["a body for another client", () => Promise.resolve(body([company()], 8))],
  ];
  it.each(failures)("on %s", async (_n, answer) => {
    mockGet.mockImplementation(answer);
    await mount();
    await waitFor(() => expect(mockGet).toHaveBeenCalled());
    await act(async () => {});
    expect(heading()).toBeNull();
    expect(screen.queryByText("No recurring duty on record.")).toBeNull();
  });

  it("while the read is in flight", async () => {
    mockGet.mockReturnValue(new Promise(() => {}));
    await mount();
    await waitFor(() => expect(mockGet).toHaveBeenCalled());
    expect(heading()).toBeNull();
  });
});

describe("the companies", () => {
  it("are drawn apart, in the read's order, the inactive one marked", async () => {
    mockGet.mockResolvedValue(TWO);
    await mount();
    await screen.findByRole("heading", { level: 2, name: "Company duties" });
    const names = within(section())
      .getAllByRole("heading", { level: 3 })
      .map((h) => h.textContent);
    expect(names).toEqual(["Example One Ltd", "Example Two LtdInactive"]);
    expect(
      within(screen.getByTestId("company-duties-101")).queryByText("Inactive"),
    ).toBeNull();
    expect(
      within(screen.getByTestId("company-duties-102")).getByText("Inactive"),
    ).toBeTruthy();
  });

  it("with no duty say so", async () => {
    mockGet.mockResolvedValue(body([company({ duties: [] })]));
    await mount();
    expect(
      await screen.findByText("No recurring duty on record."),
    ).toBeTruthy();
  });
});

describe("a duty", () => {
  it("shows its label, the last period with a link to the practice and the next due", async () => {
    mockGet.mockResolvedValue(TWO);
    await mount();
    const box = within(await screen.findByTestId("company-duties-101"));
    expect(box.getByRole("heading", { level: 4 }).textContent).toBe(
      "Monthly tax",
    );
    const row = box.getByText("Practice #31").closest("li") as HTMLElement;
    expect(row.textContent).toBe("November 2026· open ·Practice #31");
    const link = box.getByRole("link", {
      name: "Practice #31, Monthly tax · November 2026",
    });
    expect(link.getAttribute("href")).toBe("/process/31");
    expect(box.getByText("Next due: December 2026")).toBeTruthy();
    expect(box.getByText("Last periods")).toBeTruthy();
    expect(box.queryByText("Decisions")).toBeNull();
  });

  it("says done as the backend says it, hides a practice the viewer may not see, adds the filed day", async () => {
    mockGet.mockResolvedValue(
      body([
        company({
          duties: [
            duty({
              claims: [
                claim({
                  claim_id: 3,
                  period_key: "2026-10",
                  period_label: "October 2026",
                  practice: { practice_id: 30, state: "done" },
                  discharged_on: "2026-11-20",
                }),
                claim({
                  claim_id: 2,
                  period_key: "2026-09",
                  period_label: "September 2026",
                  practice: { hidden: true },
                }),
              ],
            }),
          ],
        }),
      ]),
    );
    await mount();
    const box = within(await screen.findByTestId("company-duties-101"));
    const done = box.getByText("Practice #30").closest("li") as HTMLElement;
    expect(done.textContent).toContain("· done ·");
    expect(done.textContent).toContain("· filed 20 Nov 2026");
    const hidden = box.getByText("September 2026").closest("li") as HTMLElement;
    expect(hidden.textContent).toBe(
      "September 2026· practice not visible to you",
    );
    expect(within(hidden).queryByRole("link")).toBeNull();
    expect(hidden.textContent).not.toContain("#");
  });

  it("lists the decisions in words, with reason, author and the WITA day, and the stop", async () => {
    mockGet.mockResolvedValue(
      body([
        company({
          duties: [
            duty({
              decisions: [
                decision({
                  id: 3,
                  decision: "resume",
                  period_key: "2027-03",
                  reason: "Back in business",
                }),
                decision({
                  id: 2,
                  decision: "stop_from",
                  period_key: "2027-01",
                  reason: "Client left",
                }),
                decision({ id: 1 }),
              ],
              stopped_from: "2027-01",
            }),
          ],
        }),
      ]),
    );
    await mount();
    const box = within(await screen.findByTestId("company-duties-101"));
    const rows = box
      .getByText("Decisions")
      .parentElement!.querySelectorAll("li");
    expect([...rows].map((r) => r.textContent)).toEqual([
      "Resume from March 2027· Back in business· staff@example.test, 10 Dec 2026",
      "Stop from January 2027· Client left· staff@example.test, 10 Dec 2026",
      "Not needed: December 2026· Dormant that month· staff@example.test, 10 Dec 2026",
    ]);
    expect(box.getByText("Stopped from January 2027.")).toBeTruthy();
  });

  const nextLine = async (c: Json) => {
    mockGet.mockResolvedValue(body([c]));
    await mount();
    return within(await screen.findByTestId("company-duties-101"));
  };

  it("says an inactive company proposes nothing, even when the duty is carried", async () => {
    const box = await nextLine(
      company({ active: false, duties: [duty({ next_due: null })] }),
    );
    expect(
      box.getByText("Inactive company: nothing is proposed."),
    ).toBeTruthy();
    expect(box.queryByText("Nothing due.")).toBeNull();
  });

  it("says the stop also under an inactive company", async () => {
    const box = await nextLine(
      company({
        active: false,
        duties: [duty({ next_due: null, stopped_from: "2027-01" })],
      }),
    );
    expect(
      box.getByText("Inactive company: nothing is proposed."),
    ).toBeTruthy();
    expect(box.getByText("Stopped from January 2027.")).toBeTruthy();
  });

  it("says a duty no practice holds is not carried", async () => {
    const box = await nextLine(
      company({
        duties: [
          duty({
            carried: false,
            claims: [],
            next_due: null,
            decisions: [decision()],
          }),
        ],
      }),
    );
    expect(
      box.getByText("Not carried: no practice holds a period of this duty."),
    ).toBeTruthy();
    expect(box.getByText("Decisions")).toBeTruthy();
  });

  it("says nothing is due when the read finds nothing", async () => {
    const box = await nextLine(company({ duties: [duty({ next_due: null })] }));
    expect(box.getByText("Nothing due.")).toBeTruthy();
  });
});

describe("the section is read only and sits after Company tax", () => {
  it("has no button, no text box and no select", async () => {
    mockGet.mockResolvedValue(TWO);
    await mount();
    await screen.findByRole("heading", { level: 2, name: "Company duties" });
    const s = within(section());
    expect(s.queryAllByRole("button")).toEqual([]);
    expect(s.queryAllByRole("textbox")).toEqual([]);
    expect(s.queryAllByRole("combobox")).toEqual([]);
  });

  it("reads Company tax, Company duties, LKPM in document order", async () => {
    mockGet.mockResolvedValue(TWO);
    await mount();
    await screen.findByRole("heading", { level: 2, name: "Company duties" });
    const names = screen
      .getAllByRole("heading", { level: 2 })
      .map((h) => h.textContent ?? "");
    const at = (start: string) => names.findIndex((n) => n.startsWith(start));
    expect(at("Company tax")).toBeGreaterThan(-1);
    expect(at("Company duties")).toBe(at("Company tax") + 1);
    expect(at("LKPM")).toBe(at("Company duties") + 1);
  });
});

describe("lifetime", () => {
  it("sets nothing when unmounted before the answer", async () => {
    let answer: (v: unknown) => void = () => {};
    mockGet.mockReturnValue(new Promise((r) => (answer = r)));
    const err = vi.spyOn(console, "error").mockImplementation(() => {});
    const view = await mount();
    await waitFor(() => expect(mockGet).toHaveBeenCalled());
    view.unmount();
    await act(async () => answer(TWO));
    expect(err).not.toHaveBeenCalled();
    err.mockRestore();
  });

  it("drops one client's section at once and reads the next client's", async () => {
    let second: (v: unknown) => void = () => {};
    mockGet.mockImplementation((url: string) =>
      url === URL7 ? Promise.resolve(TWO) : new Promise((r) => (second = r)),
    );
    const view = await mount(7);
    await screen.findByRole("heading", { level: 2, name: "Company duties" });
    view.again(9);
    await waitFor(() => expect(heading()).toBeNull());
    expect(mockGet).toHaveBeenLastCalledWith(
      "/api/crm/duties/companies?client_id=9",
    );
    await act(async () =>
      second(
        body(
          [company({ company_id: 201, company_name: "Example Three Ltd" })],
          9,
        ),
      ),
    );
    expect(await screen.findByText("Example Three Ltd")).toBeTruthy();
    expect(screen.queryByText("Example One Ltd")).toBeNull();
  });
});

describe("Resume on a stopped duty", () => {
  const STOPPED = () =>
    duty({
      stopped_from: "2027-01",
      next_due: null,
      decisions: [
        decision({
          id: 2,
          decision: "stop_from",
          period_key: "2027-01",
          reason: "Client left",
        }),
      ],
    });
  const RESUMED = () =>
    duty({
      stopped_from: null,
      next_due: { period_key: "2027-03", period_label: "March 2027" },
      decisions: [
        decision({
          id: 3,
          decision: "resume",
          period_key: "2027-03",
          reason: "Back in business",
        }),
        decision({
          id: 2,
          decision: "stop_from",
          period_key: "2027-01",
          reason: "Client left",
        }),
      ],
    });
  const stoppedBody = () => body([company({ duties: [STOPPED()] })]);
  const resumedBody = () => body([company({ duties: [RESUMED()] })]);
  const BTN = "Resume Monthly tax for Example One Ltd";
  const openIt = async () => {
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: BTN }));
    return user;
  };
  const why = () => screen.getByLabelText("Why is it resumed?");
  const type = (text: string) =>
    fireEvent.change(why(), { target: { value: text } });
  const confirm = () =>
    fireEvent.click(screen.getByRole("button", { name: "Resume duty" }));
  const gets = () => mockGet.mock.calls.filter((c) => c[0] === URL7).length;
  const reasonsToRefuse = (status: number, detail: unknown, msg = "refused") =>
    new ApiError(msg, status, { detail });

  it("draws one named button per stopped duty of an ACTIVE company, nowhere else", async () => {
    mockGet.mockResolvedValue(
      body([
        company({
          duties: [
            STOPPED(),
            duty({
              duty_key: "annual_tax",
              duty_label: "Annual tax",
              unit: "year",
              claims: [],
              stopped_from: null,
              next_due: null,
            }),
          ],
        }),
        company({
          company_id: 102,
          company_name: "Example Two Ltd",
          active: false,
          duties: [duty({ stopped_from: "2027-01", next_due: null })],
        }),
      ]),
    );
    await mount();
    await screen.findByRole("heading", { level: 2, name: "Company duties" });
    const s = within(section());
    const buttons = s.getAllByRole("button");
    expect(buttons.map((b) => b.getAttribute("aria-label"))).toEqual([BTN]);
    expect(buttons[0]!.textContent).toBe("Resume");
    expect(buttons[0]!.className).toContain("[@media(hover:none)]:min-h-11");
    expect(
      s.queryByRole("button", { name: /Stop|Not needed|Open/ }),
    ).toBeNull();
    // the inactive company still shows its stop line, without a button
    const inactive = within(screen.getByTestId("company-duties-102"));
    expect(inactive.getByText("Stopped from January 2027.")).toBeTruthy();
    expect(inactive.queryAllByRole("button")).toEqual([]);
    // the button sits under the stop line, not in the decisions list
    const decisions = screen.getByText("Decisions")
      .parentElement as HTMLElement;
    expect(within(decisions).queryAllByRole("button")).toEqual([]);
    expect(buttons[0]!.previousElementSibling!.textContent).toBe(
      "Stopped from January 2027.",
    );
  });

  it("draws no button on a duty with no stop", async () => {
    mockGet.mockResolvedValue(TWO);
    await mount();
    await screen.findByRole("heading", { level: 2, name: "Company duties" });
    expect(within(section()).queryAllByRole("button")).toEqual([]);
  });

  it("opens its own company's dialog when two companies are stopped on the same duty", async () => {
    mockGet.mockResolvedValue(
      body([
        company({ duties: [STOPPED()] }),
        company({
          company_id: 102,
          company_name: "Example Two Ltd",
          duties: [duty({ stopped_from: "2027-02", next_due: null })],
        }),
      ]),
    );
    await mount();
    const user = userEvent.setup();
    await user.click(
      await screen.findByRole("button", {
        name: "Resume Monthly tax for Example Two Ltd",
      }),
    );
    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveAccessibleDescription(
      /^Monthly tax of Example Two Ltd is stopped from February 2027\./,
    );
    mockGet.mockResolvedValue(
      body([
        company({ duties: [STOPPED()] }),
        company({
          company_id: 102,
          company_name: "Example Two Ltd",
          duties: [duty({ stopped_from: "2027-02", next_due: null })],
        }),
      ]),
    );
    mockPost.mockResolvedValue({});
    type("Reason two");
    confirm();
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1));
    expect(mockPost.mock.calls[0]![1]).toMatchObject({
      company_id: 102,
      period_key: "2027-02",
    });
  });

  it("names the consequence in the open dialog", async () => {
    mockGet.mockResolvedValue(stoppedBody());
    await mount();
    await openIt();
    expect(
      screen.getByRole("dialog", { name: "Resume this duty?" }),
    ).toHaveAccessibleDescription(
      "Monthly tax of Example One Ltd is stopped from January 2027. If you resume it, it is proposed again from January 2027 onward, on the duty desk and on this page; periods that already have a practice are not proposed twice. The stop stays in the list of decisions. This opens no practice and notifies no one.",
    );
    expect(document.activeElement).toBe(why());
    expect(screen.getByRole("button", { name: "Resume duty" })).toBeDisabled();
  });

  it("names a quarterly and a yearly stop by their raw key", async () => {
    mockGet.mockResolvedValue(
      body([
        company({
          duties: [
            duty({
              duty_key: "lkpm",
              duty_label: "LKPM",
              unit: "quarter",
              claims: [],
              stopped_from: "2027-Q1",
              next_due: null,
            }),
            duty({
              duty_key: "annual_tax",
              duty_label: "Annual tax",
              unit: "year",
              claims: [],
              stopped_from: "FY2027",
              next_due: null,
            }),
          ],
        }),
      ]),
    );
    await mount();
    const user = userEvent.setup();
    await user.click(
      await screen.findByRole("button", {
        name: "Resume LKPM for Example One Ltd",
      }),
    );
    expect(screen.getByRole("dialog")).toHaveAccessibleDescription(
      /^LKPM of Example One Ltd is stopped from 2027-Q1\. If you resume it, it is proposed again from 2027-Q1 onward/,
    );
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    await user.click(
      screen.getByRole("button", {
        name: "Resume Annual tax for Example One Ltd",
      }),
    );
    expect(screen.getByRole("dialog")).toHaveAccessibleDescription(
      /^Annual tax of Example One Ltd is stopped from FY2027\. If you resume it, it is proposed again from FY2027 onward/,
    );
  });

  it("sends nothing on Cancel and puts focus back on the same Resume button", async () => {
    mockGet.mockResolvedValue(stoppedBody());
    await mount();
    const user = await openIt();
    type("Changed my mind");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(mockPost).not.toHaveBeenCalled();
    expect(gets()).toBe(1);
    await waitFor(() =>
      expect(document.activeElement).toBe(
        screen.getByRole("button", { name: BTN }),
      ),
    );
  });

  it("re-reads, posts once the whole contract, then reloads without blanking and focuses the duty heading", async () => {
    const reload = (() => {
      let resolve: (v: unknown) => void = () => {};
      const promise = new Promise((r) => (resolve = r));
      return { promise, resolve };
    })();
    mockGet
      .mockResolvedValueOnce(stoppedBody()) // first read
      .mockResolvedValueOnce(stoppedBody()) // the pre-read of the dialog
      .mockReturnValueOnce(reload.promise); // the reload after the write
    mockPost.mockResolvedValue({});
    await mount();
    const user = await openIt();
    await user.type(why(), "  Back in business  ");
    await user.click(screen.getByRole("button", { name: "Resume duty" }));
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(1));
    expect(mockPost.mock.calls[0]).toEqual([
      "/api/crm/duties/decisions",
      {
        company_id: 101,
        duty_key: "monthly_tax",
        period_key: "2027-01",
        decision: "resume",
        reason: "Back in business",
        request_id: expect.stringMatching(/^[0-9a-f-]{36}$/),
      },
    ]);
    expect(Object.keys(mockPost.mock.calls[0]![1])).toHaveLength(6);
    await waitFor(() => expect(gets()).toBe(3));
    expect(toast.success).toHaveBeenCalledWith(
      "Monthly tax resumed for Example One Ltd.",
    );
    expect(toast.error).not.toHaveBeenCalled();
    expect(screen.queryByRole("dialog")).toBeNull();
    // while the reload is pending the section is still drawn, with the old read
    expect(heading()).toBeTruthy();
    expect(screen.getByText("Stopped from January 2027.")).toBeTruthy();
    await act(async () => reload.resolve(resumedBody()));
    await waitFor(() =>
      expect(screen.queryByText("Stopped from January 2027.")).toBeNull(),
    );
    const box = within(screen.getByTestId("company-duties-101"));
    expect(box.queryAllByRole("button")).toEqual([]);
    const rows = box
      .getByText("Decisions")
      .parentElement!.querySelectorAll("li");
    expect(rows[0]!.textContent).toBe(
      "Resume from March 2027· Back in business· staff@example.test, 10 Dec 2026",
    );
    expect(box.getByText("Next due: March 2027")).toBeTruthy();
    expect(mockPost).toHaveBeenCalledTimes(1);
    await waitFor(() =>
      expect(document.activeElement).toBe(
        box.getByRole("heading", { level: 4, name: "Monthly tax" }),
      ),
    );
  });

  it("never blanks the section between the write and the new read", async () => {
    let resolve: (v: unknown) => void = () => {};
    mockGet
      .mockResolvedValueOnce(stoppedBody())
      .mockResolvedValueOnce(stoppedBody())
      .mockReturnValueOnce(new Promise((r) => (resolve = r)));
    mockPost.mockResolvedValue({});
    await mount();
    await openIt();
    type("Reason");
    const seen: boolean[] = [];
    const watch = new MutationObserver(() => seen.push(heading() !== null));
    watch.observe(document.body, { childList: true, subtree: true });
    confirm();
    await waitFor(() => expect(gets()).toBe(3));
    await act(async () => resolve(resumedBody()));
    await waitFor(() =>
      expect(screen.queryByText("Stopped from January 2027.")).toBeNull(),
    );
    watch.disconnect();
    expect(seen.length).toBeGreaterThan(0);
    expect(seen.every(Boolean)).toBe(true);
  });

  it("keeps the old read and says so when the reload fails or fails the parser", async () => {
    for (const bad of [
      () => Promise.reject(new Error("net")),
      () => Promise.resolve({ client_id: 7, companies: [{ company_id: "x" }] }),
    ]) {
      mockGet.mockReset();
      mockPost.mockReset();
      mockGet
        .mockResolvedValueOnce(stoppedBody())
        .mockResolvedValueOnce(stoppedBody())
        .mockImplementationOnce(bad);
      mockPost.mockResolvedValue({});
      const view = await mount();
      await openIt();
      type("Reason");
      confirm();
      const note = await screen.findByText(
        "Resumed, but the list could not be refreshed. Reload the page.",
      );
      expect(note.getAttribute("role")).toBe("status");
      expect(heading()).toBeTruthy();
      expect(screen.getByText("Stopped from January 2027.")).toBeTruthy();
      view.unmount();
    }
  });

  const refusals: [string, unknown, string][] = [
    [
      "404",
      reasonsToRefuse(404, "Not found", "Not found"),
      "You cannot change this duty.",
    ],
    [
      "409 duty_not_found",
      reasonsToRefuse(
        409,
        { code: "duty_not_found", message: "Unknown duty." },
        "Unknown duty.",
      ),
      "Unknown duty.",
    ],
    [
      "409 company_not_found",
      reasonsToRefuse(
        409,
        { code: "company_not_found", message: "gone" },
        "gone",
      ),
      "This company no longer exists.",
    ],
    [
      "422",
      reasonsToRefuse(422, [{ msg: "x" }]),
      "The reason must be 1 to 500 characters.",
    ],
    [
      "a network error",
      new ApiError("x", 0),
      "Could not record the decision. Check the list below before trying again.",
    ],
  ];
  it.each(refusals)(
    "a %s keeps the dialog open with its words and no toast",
    async (_n, error, message) => {
      mockGet.mockResolvedValue(stoppedBody());
      mockPost.mockRejectedValue(error);
      await mount();
      await openIt();
      type("Corrected stop");
      confirm();
      const dialog = screen.getByRole("dialog");
      expect((await within(dialog).findByRole("alert")).textContent).toBe(
        message,
      );
      expect(why()).toHaveValue("Corrected stop");
      expect(toast.error).not.toHaveBeenCalled();
      expect(toast.success).not.toHaveBeenCalled();
      expect(mockPost).toHaveBeenCalledTimes(1);
    },
  );

  it("company_not_found also re-reads the section, the dialog staying", async () => {
    mockGet.mockResolvedValue(stoppedBody());
    mockPost.mockRejectedValue(
      reasonsToRefuse(
        409,
        { code: "company_not_found", message: "gone" },
        "gone",
      ),
    );
    await mount();
    await openIt();
    type("Corrected stop");
    confirm();
    await within(screen.getByRole("dialog")).findByRole("alert");
    await waitFor(() => expect(gets()).toBe(3));
    expect(screen.getByRole("dialog")).toBeTruthy();
  });

  it("after an unknown outcome the stop is gone: Resumed, no second POST", async () => {
    mockGet
      .mockResolvedValueOnce(stoppedBody())
      .mockResolvedValueOnce(stoppedBody()) // pre-read
      .mockResolvedValueOnce(resumedBody()) // confirmation read
      .mockResolvedValue(resumedBody()); // the section's reload
    mockPost.mockRejectedValue(new ApiError("boom", 500, { detail: "x" }));
    await mount();
    await openIt();
    type("Corrected stop");
    confirm();
    const note = await screen.findByText("Resumed.");
    expect(note.getAttribute("role")).toBe("status");
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() =>
      expect(screen.queryByText("Stopped from January 2027.")).toBeNull(),
    );
    expect(mockPost).toHaveBeenCalledTimes(1);
    expect(toast.success).not.toHaveBeenCalled();
  });

  it("after an unknown outcome the stop is still there: the same id goes out again; a reopened dialog gets a new one", async () => {
    mockGet.mockResolvedValue(stoppedBody());
    mockPost
      .mockRejectedValueOnce(new ApiError("boom", 500, { detail: "x" }))
      .mockRejectedValueOnce(new ApiError("boom", 500, { detail: "x" }))
      .mockResolvedValue({});
    await mount();
    const user = await openIt();
    type("Corrected stop");
    confirm();
    await within(screen.getByRole("dialog")).findByRole("alert");
    confirm();
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(2));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Resume duty" })).toBeEnabled(),
    );
    const [a, b] = mockPost.mock.calls.map((c) => c[1].request_id);
    expect(b).toBe(a);
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    await user.click(screen.getByRole("button", { name: BTN }));
    type("Corrected stop");
    confirm();
    await waitFor(() => expect(mockPost).toHaveBeenCalledTimes(3));
    expect(mockPost.mock.calls[2]![1].request_id).not.toBe(a);
  });

  const stale: [string, () => Json, string, boolean][] = [
    [
      "the stop is already gone",
      resumedBody,
      "This duty was already resumed. The list is up to date.",
      true,
    ],
    [
      "the stop moved",
      () =>
        body([
          company({
            duties: [duty({ stopped_from: "2027-05", next_due: null })],
          }),
        ]),
      "This duty was already resumed. The list is up to date.",
      false,
    ],
    [
      "the company turned inactive",
      () =>
        body([
          company({
            active: false,
            duties: [duty({ stopped_from: "2027-01", next_due: null })],
          }),
        ]),
      "This company is inactive: nothing to resume.",
      true,
    ],
  ];
  it.each(stale)(
    "on a stale page (%s) nothing is posted and the fresh read is drawn",
    async (_n, freshBody, message, noButton) => {
      mockGet
        .mockResolvedValueOnce(stoppedBody())
        .mockResolvedValue(freshBody());
      await mount();
      await openIt();
      type("Corrected stop");
      confirm();
      const note = await screen.findByText(message);
      expect(note.getAttribute("role")).toBe("status");
      expect(mockPost).not.toHaveBeenCalled();
      expect(screen.queryByRole("dialog")).toBeNull();
      await waitFor(() => expect(gets()).toBe(3));
      const row = within(screen.getByTestId("company-duties-101"));
      await waitFor(() =>
        expect(row.queryAllByRole("button")).toHaveLength(noButton ? 0 : 1),
      );
      expect(toast.success).not.toHaveBeenCalled();
    },
  );

  it("closes the dialog, with no post, when another client is opened", async () => {
    mockGet.mockImplementation((url: string) =>
      url === URL7 ? Promise.resolve(stoppedBody()) : new Promise(() => {}),
    );
    const view = await mount(7);
    await openIt();
    type("Corrected stop");
    view.again(9);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(heading()).toBeNull());
    expect(mockPost).not.toHaveBeenCalled();
    expect(screen.queryByText("Example One Ltd")).toBeNull();
  });

  it("does not post when the stop is read on a company the pre-read no longer lists", async () => {
    mockGet.mockResolvedValueOnce(stoppedBody()).mockResolvedValue(body([]));
    await mount();
    await openIt();
    type("Corrected stop");
    confirm();
    await screen.findByText("This company is inactive: nothing to resume.");
    expect(mockPost).not.toHaveBeenCalled();
  });
});
