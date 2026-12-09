// Client tax tab, "Company duties": one read per client, drawn per company and duty,
// read only. Synthetic fixtures only (invented companies, @example.test authors).
import React from "react";
import { render, screen, waitFor, within, act } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import type { Client } from "@/lib/api/crm/crm.types";
import { ApiError } from "@/lib/api/error-handler";

const { mockGet } = vi.hoisted(() => ({ mockGet: vi.fn() }));
vi.mock("@/lib/api", () => ({
  api: {
    getProfile: vi.fn().mockResolvedValue({ email: "tester@example.test" }),
    crm: { updateClient: vi.fn() },
    get: mockGet,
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
