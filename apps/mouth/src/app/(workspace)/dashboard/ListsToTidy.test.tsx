import React, { StrictMode } from "react";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api/error-handler";

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  del: vi.fn(),
  patch: vi.fn(),
  success: vi.fn(),
  error: vi.fn(),
}));
vi.mock("@/lib/api", () => ({
  api: {
    get: mocks.get,
    post: mocks.post,
    put: mocks.put,
    delete: mocks.del,
    patch: mocks.patch,
  },
}));
vi.mock("sonner", () => ({
  toast: { success: mocks.success, error: mocks.error },
}));
vi.mock("@/hooks/useTeamMembers", async () => {
  const actual = await vi.importActual<typeof import("@/hooks/useTeamMembers")>(
    "@/hooks/useTeamMembers",
  );
  return {
    isTeamRole: actual.isTeamRole,
    useTeamMembers: () => ({ data: [] }),
  };
});

import { DueThisPeriod } from "./DueThisPeriod";
import { ListsToTidy } from "./ListsToTidy";

const duties = [
  { key: "monthly_tax", label: "Monthly tax", unit: "month", open_types: [] },
  {
    key: "annual_company_tax",
    label: "Annual tax",
    unit: "year",
    open_types: [],
  },
];

const without = (over: Record<string, unknown> = {}) => ({
  practice_id: 11,
  practice_type_name: "Tax service",
  client_id: 3,
  client_name: "Example Client",
  company_id: 7,
  company_name: "Example One Ltd",
  assigned_to: "consultant@example.test",
  duty_keys: ["monthly_tax"],
  suggested_period_key: "2026-12",
  ...over,
});
const inactive = (over: Record<string, unknown> = {}) => ({
  practice_id: 12,
  company_id: 8,
  company_name: "Example Two Ltd",
  assigned_to: null,
  claims: [
    { claim_id: 21, duty_key: "monthly_tax", period_key: "2026-11" },
    { claim_id: 22, duty_key: "annual_company_tax", period_key: "FY2026" },
  ],
  ...over,
});
const review = (over: Record<string, unknown> = {}) => ({
  claim_id: 31,
  practice_id: 13,
  duty_key: "monthly_tax",
  duty_label: "Monthly tax",
  period_key: "2026-10",
  company_id: 7,
  company_name: "Example One Ltd",
  state: "open",
  assigned_to: "consultant@example.test",
  reasons: ["type_not_claimer"],
  fiscal_year_end_at_claim: null,
  fiscal_year_end: "12-31",
  ...over,
});
const desk = (over: Record<string, unknown> = {}) => ({
  as_of: "2026-12-09",
  duties,
  proposals: [],
  practices_without_period: [],
  inactive_company_open_duty: [],
  to_review: [],
  ...over,
});

let lastClient: QueryClient;
function ui(strict = true, both = false) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  lastClient = client;
  const tree = (
    <QueryClientProvider client={client}>
      {both ? <DueThisPeriod identity="viewer" /> : null}
      <ListsToTidy identity="viewer" />
    </QueryClientProvider>
  );
  return render(strict ? <StrictMode>{tree}</StrictMode> : tree);
}

beforeEach(() => {
  vi.resetAllMocks();
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-09T05:00:00Z"));
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("what it draws", () => {
  it("draws nothing while loading", () => {
    mocks.get.mockReturnValue(new Promise(() => {}));
    const { container } = ui();
    expect(container).toBeEmptyDOMElement();
  });

  it("draws nothing on a 404, a failed first read or three empty lists", async () => {
    mocks.get.mockRejectedValue(
      new ApiError("no", 404, { detail: "Not found" }),
    );
    const a = ui();
    await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(1));
    await new Promise((r) => setTimeout(r, 20));
    expect(a.container).toBeEmptyDOMElement();
    a.unmount();
    mocks.get.mockRejectedValue(new Error("offline"));
    const b = ui();
    await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(2));
    await new Promise((r) => setTimeout(r, 20));
    expect(b.container).toBeEmptyDOMElement();
    b.unmount();
    mocks.get.mockResolvedValue(desk());
    const c = ui();
    await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(3));
    await new Promise((r) => setTimeout(r, 20));
    expect(c.container).toBeEmptyDOMElement();
  });

  it("shares one read with Due this period", async () => {
    mocks.get.mockResolvedValue(desk({ to_review: [review()] }));
    ui(true, true);
    await screen.findAllByTestId("to-review-row");
    expect(mocks.get).toHaveBeenCalledTimes(1);
    expect(mocks.get).toHaveBeenCalledWith("/api/crm/duties/due");
  });

  it("draws only the sections with rows; a lone D keeps its letter; only its open row offers a button", async () => {
    mocks.get.mockResolvedValue(desk({ to_review: [review()] }));
    ui();
    await screen.findByText("To review");
    expect(screen.queryByText("Practices without a period")).toBeNull();
    expect(screen.queryByText("Inactive company, open duty")).toBeNull();
    expect(screen.getByText("D")).toBeInTheDocument();
    expect(screen.getByText("1 period")).toBeInTheDocument();
    expect(screen.getAllByRole("button")).toHaveLength(1);
  });

  it("draws the three lists in the order B, C, D with their three letters", async () => {
    mocks.get.mockResolvedValue(
      desk({
        practices_without_period: [without()],
        inactive_company_open_duty: [inactive()],
        to_review: [review()],
      }),
    );
    ui();
    await screen.findByText("To review");
    const titles = screen
      .getAllByRole("heading", { level: 2 })
      .map((h) => h.textContent);
    expect(titles).toEqual([
      "Practices without a period",
      "Inactive company, open duty",
      "To review",
    ]);
    const [b, c, d] = ["B", "C", "D"].map((l) => screen.getByText(l));
    const after = (x: HTMLElement, y: HTMLElement) =>
      x.compareDocumentPosition(y) & Node.DOCUMENT_POSITION_FOLLOWING;
    expect(after(b, c)).toBeTruthy();
    expect(after(c, d)).toBeTruthy();
  });
});

describe("the three lists", () => {
  it("B: words, fallbacks, one Set period and one link per row", async () => {
    mocks.get.mockResolvedValue(
      desk({
        practices_without_period: [
          without(),
          without({
            practice_id: 14,
            client_id: null,
            client_name: null,
            company_id: null,
            company_name: null,
            assigned_to: null,
            duty_keys: ["monthly_tax", "annual_company_tax"],
            suggested_period_key: null,
          }),
          without({
            practice_id: 15,
            client_name: null,
            company_name: null,
            suggested_period_key: null,
          }),
        ],
      }),
    );
    ui();
    const rows = await screen.findAllByTestId("without-period-row");
    expect(rows).toHaveLength(3);
    expect(screen.getByText("3 open practices")).toBeInTheDocument();
    expect(rows[0]).toHaveTextContent("Tax service");
    expect(rows[0]).toHaveTextContent("Example One Ltd · Example Client");
    expect(rows[0]).toHaveTextContent("consultant@example.test");
    expect(rows[0]).toHaveTextContent("#11");
    expect(rows[1]).toHaveTextContent("No company · No client");
    expect(rows[1]).toHaveTextContent("Unassigned");
    expect(rows[2]).toHaveTextContent("Company #7 · Client #3");
    for (const [at, id] of [
      [0, 11],
      [1, 14],
      [2, 15],
    ] as const) {
      expect(
        within(rows[at]).getByRole("link", { name: `Go to practice #${id}` }),
      ).toHaveAttribute("href", `/process/${id}`);
    }
    expect(
      screen.getAllByRole("button", { name: /^Set period of #/ }),
    ).toHaveLength(3);
    expect(
      screen.getByRole("button", {
        name: "Set period of #14: Tax service · No company",
      }),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("Set each period on the practice page."),
    ).toBeNull();
  });

  it("C: the company, its claims by label and period, a link and no button", async () => {
    mocks.get.mockResolvedValue(
      desk({ inactive_company_open_duty: [inactive()] }),
    );
    ui();
    const row = await screen.findByTestId("inactive-company-row");
    expect(screen.getByText("C")).toBeInTheDocument();
    expect(screen.getByText("1 practice")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Open practices holding a period on a company marked inactive.",
      ),
    ).toBeInTheDocument();
    expect(row).toHaveTextContent("Example Two Ltd");
    expect(row).toHaveTextContent(
      "Monthly tax · November 2026, Annual tax · FY2026",
    );
    expect(row).toHaveTextContent("Unassigned");
    expect(
      within(row).getByRole("link", { name: /Go to practice #12/ }),
    ).toHaveAttribute("href", "/process/12");
    expect(screen.queryAllByRole("button")).toHaveLength(0);
  });

  it("D: the reasons in words and in order, an unknown code, a completed practice", async () => {
    mocks.get.mockResolvedValue(
      desk({
        to_review: [
          review({
            reasons: ["type_not_claimer", "fiscal_year_end_changed"],
            fiscal_year_end_at_claim: "03-31",
          }),
          review({
            claim_id: 32,
            practice_id: 16,
            state: "done",
            company_name: null,
            reasons: ["fiscal_year_end_changed", "something_new"],
          }),
        ],
      }),
    );
    ui();
    const rows = await screen.findAllByTestId("to-review-row");
    expect(
      within(rows[0]).getByRole("link", { name: /Go to practice #13/ }),
    ).toHaveAttribute("href", "/process/13");
    expect(
      within(rows[0]).getByRole("button", {
        name: "Release Monthly tax · October 2026 of #13",
      }),
    ).toBeInTheDocument();
    expect(within(rows[0]).queryByText(/Release it on/)).toBeNull();
    expect(within(rows[0]).queryByText(/stays as its history/)).toBeNull();
    expect(
      within(rows[1]).getByText(
        "Completed practice: the period stays as its history.",
      ),
    ).toBeInTheDocument();
    expect(within(rows[1]).queryByRole("button")).toBeNull();
    expect(screen.getByText("2 periods")).toBeInTheDocument();
    expect(rows[0]).toHaveTextContent("Monthly tax · October 2026");
    expect(rows[0]).toHaveTextContent("Example One Ltd · practice #13");
    const first = within(rows[0])
      .getAllByText(/./)
      .map((n) => n.textContent);
    const at = (text: string) => first.findIndex((t) => t?.includes(text));
    expect(at("This service no longer covers this duty")).toBeGreaterThan(-1);
    expect(
      at(
        "Recorded under the year end 31 March; the company's is now 31 December",
      ),
    ).toBeGreaterThan(at("This service no longer covers this duty"));
    expect(rows[1]).toHaveTextContent("Completed");
    expect(rows[1]).toHaveTextContent("Company #7 · practice #16");
    expect(rows[1]).toHaveTextContent(
      "Recorded under another year end; the company's is now 31 December",
    );
    expect(rows[1]).toHaveTextContent("Needs review (something_new)");
    expect(
      within(rows[1]).getByRole("link", { name: /Go to practice #16/ }),
    ).toHaveAttribute("href", "/process/16");
    expect(screen.getAllByRole("button")).toHaveLength(1);
    expect(mocks.post).not.toHaveBeenCalled();
    expect(mocks.patch).not.toHaveBeenCalled();
  });
});

// ── B3-8b: Set period (with the company choice) and Release ──────────────────

const QUARTERLY = {
  key: "investment_report",
  label: "Investment report",
  unit: "quarter",
  open_types: [],
};
const cand = (
  id: number,
  name: string,
  over: Record<string, unknown> = {},
) => ({
  company_id: id,
  company_name: name,
  role: null,
  is_subject: false,
  ...over,
});
const subjectOf = (over: Record<string, unknown> = {}) => ({
  subject: null,
  candidates: [cand(7, "Example One Ltd"), cand(9, "Example Three Ltd")],
  ...over,
});
const subjectSet = (id: number, name: string, linked = true) => ({
  company_id: id,
  company_name: name,
  linked,
  set_by: "consultant@example.test",
  set_at: "2026-12-01T00:00:00Z",
});
const companiesOf = (
  list: [number, string, boolean?][] = [
    [7, "Example One Ltd"],
    [9, "Example Three Ltd"],
  ],
) => ({
  client_id: 3,
  companies: list.map(([id, name, active = true]) => ({
    company_id: id,
    company_name: name,
    active,
    duties: [],
  })),
});

interface World {
  desk: unknown;
  subject: unknown;
  companies: unknown;
}
let world: World;
const gets = (needle: string) =>
  mocks.get.mock.calls.filter((c) => String(c[0]).includes(needle)).length;
const deskGets = () => gets("/api/crm/duties/due");
function answer(value: unknown) {
  if (value instanceof Error) throw value;
  return value;
}
function serve(over: Partial<World> = {}) {
  world = {
    desk: desk({
      practices_without_period: [without()],
      to_review: [review()],
    }),
    subject: subjectOf(),
    companies: companiesOf(),
    ...over,
  };
  mocks.get.mockImplementation(async (url: string) => {
    if (url === "/api/crm/duties/due") return answer(world.desk);
    if (url.endsWith("/subject-company")) return answer(world.subject);
    if (url.startsWith("/api/crm/duties/companies?client_id="))
      return answer(world.companies);
    throw new Error(`unexpected ${url}`);
  });
}

const OK = { claims: [], duties: [] };
const LABEL = "Set period of #11: Tax service · Example One Ltd";
const RELEASE = "Release Monthly tax · October 2026 of #13";
const conflict = (code: string, message = "The API says so.", more = {}) =>
  new ApiError("Conflict", 409, { detail: { code, message, ...more } });
const refused = (status: number, detail: string) =>
  new ApiError("Refused", status, { detail });

async function openSet(name = LABEL) {
  await screen.findAllByTestId("without-period-row");
  fireEvent.click(screen.getByRole("button", { name }));
}
const company = async () =>
  (await screen.findByLabelText("Company")) as HTMLSelectElement;
const period = () =>
  screen.getByLabelText("Period of Monthly tax") as HTMLSelectElement;
const save = () =>
  screen.getByRole("button", { name: "Save" }) as HTMLButtonElement;
const optionTexts = (select: HTMLElement) =>
  within(select)
    .getAllByRole("option")
    .map((o) => o.textContent);
const settle = () => act(async () => {});

describe("Set period: the editor", () => {
  it("opens with the suggestion chosen, the period select focused, and exactly two company reads", async () => {
    serve();
    ui();
    await screen.findAllByTestId("without-period-row");
    expect(gets("/subject-company")).toBe(0);
    expect(gets("/api/crm/duties/companies")).toBe(0);
    fireEvent.click(screen.getByRole("button", { name: LABEL }));
    await company();
    expect(period().value).toBe("2026-12");
    expect(optionTexts(period())).toHaveLength(13);
    expect(document.activeElement).toBe(period());
    expect(screen.getByRole("button", { name: LABEL })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    expect(gets("/api/crm/practices/11/subject-company")).toBe(1);
    expect(gets("/api/crm/duties/companies?client_id=3")).toBe(1);
    expect(mocks.get).toHaveBeenCalledTimes(3);
  });

  it("names the other duties of a bundle and takes the monthly one as the primary", async () => {
    serve({
      desk: desk({
        practices_without_period: [
          without({ duty_keys: ["annual_company_tax", "monthly_tax"] }),
        ],
      }),
    });
    ui();
    await openSet();
    await company();
    expect(period()).toBeInTheDocument();
    expect(
      screen.getByText(
        "Other duties of this service are added on the practice page: Annual tax.",
      ),
    ).toBeInTheDocument();
  });

  it("asks for a period when the type claims a quarterly duty only", async () => {
    serve({
      desk: {
        ...desk({
          practices_without_period: [
            without({
              duty_keys: ["investment_report"],
              suggested_period_key: null,
            }),
          ],
        }),
        duties: [...duties, QUARTERLY],
      },
    });
    ui();
    await openSet();
    await company();
    const select = screen.getByLabelText(
      "Period of Investment report",
    ) as HTMLSelectElement;
    expect(optionTexts(select)[0]).toBe("Choose a period");
    expect(select.value).toBe("");
    expect(optionTexts(select)).toHaveLength(13);
    expect(save()).toBeDisabled();
    fireEvent.change(select, { target: { value: "2026-Q4" } });
    expect(save()).toBeEnabled();
  });

  it("keeps an older suggestion as the first option, and never preselects a future one", async () => {
    serve({
      desk: desk({
        practices_without_period: [
          without({ suggested_period_key: "2025-06" }),
          without({ practice_id: 15, suggested_period_key: "2027-02" }),
        ],
      }),
    });
    ui();
    await openSet();
    await company();
    expect(period().value).toBe("2025-06");
    expect(within(period()).getAllByRole("option")[0]).toHaveValue("2025-06");
    fireEvent.click(
      screen.getByRole("button", {
        name: "Set period of #15: Tax service · Example One Ltd",
      }),
    );
    await waitFor(() => expect(period().value).toBe(""));
    expect(optionTexts(period())[0]).toBe("Choose a period");
    expect(within(period()).queryByText("2027-02")).toBeNull();
    expect(gets("/api/crm/practices/15/subject-company")).toBe(1);
  });
});

describe("Set period: the company", () => {
  it("prefills the invoice company by name and sends it, with exactly three keys", async () => {
    serve({
      desk: desk({
        practices_without_period: [without(), without({ practice_id: 15 })],
        to_review: [review()],
      }),
    });
    mocks.put.mockImplementation(async () => {
      world.desk = desk({
        practices_without_period: [without({ practice_id: 15 })],
        to_review: [review()],
      });
      return OK;
    });
    ui();
    await openSet();
    const select = await company();
    expect(select.value).toBe("7");
    expect(select).toHaveAccessibleDescription(
      /Prefilled with the invoice company/,
    );
    expect(
      screen.getByText(
        "Prefilled with the invoice company. Change it if the taxes belong to another company.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "The period is recorded for Example One Ltd, and the practice becomes about this company.",
      ),
    ).toBeInTheDocument();
    fireEvent.click(save());
    await waitFor(() => expect(mocks.success).toHaveBeenCalled());
    expect(mocks.put).toHaveBeenCalledTimes(1);
    expect(mocks.put).toHaveBeenCalledWith("/api/crm/practices/11/periods", {
      duty_key: "monthly_tax",
      period_key: "2026-12",
      company_id: 7,
    });
    expect(mocks.success).toHaveBeenCalledWith("Period set on practice #11", {
      description: "Monthly tax · December 2026 · Example One Ltd",
    });
    await waitFor(() =>
      expect(screen.getAllByTestId("without-period-row")).toHaveLength(1),
    );
    expect(deskGets()).toBe(2);
    expect(screen.queryByRole("form")).toBeNull();
    await waitFor(() =>
      expect(document.activeElement).toBe(
        screen.getByRole("heading", { name: "Practices without a period" }),
      ),
    );
  });

  it("sends another active linked company when the person changes it", async () => {
    serve();
    mocks.put.mockResolvedValue(OK);
    ui();
    await openSet();
    const select = await company();
    expect(optionTexts(select)).toEqual([
      "Example One Ltd",
      "Example Three Ltd",
    ]);
    fireEvent.change(select, { target: { value: "9" } });
    expect(screen.queryByText(/Prefilled with the invoice company/)).toBeNull();
    expect(
      screen.getByText(
        "The period is recorded for Example Three Ltd, and the practice becomes about this company.",
      ),
    ).toBeInTheDocument();
    fireEvent.click(save());
    await waitFor(() => expect(mocks.success).toHaveBeenCalled());
    expect(mocks.put).toHaveBeenCalledWith("/api/crm/practices/11/periods", {
      duty_key: "monthly_tax",
      period_key: "2026-12",
      company_id: 9,
    });
    expect(mocks.success).toHaveBeenCalledWith("Period set on practice #11", {
      description: "Monthly tax · December 2026 · Example Three Ltd",
    });
  });

  it("offers neither an inactive company nor a candidate the second read does not know", async () => {
    serve({
      subject: subjectOf({
        candidates: [
          cand(7, "Example One Ltd"),
          cand(9, "Example Three Ltd"),
          cand(10, "Example Four Ltd"),
        ],
      }),
      companies: companiesOf([
        [7, "Example One Ltd"],
        [9, "Example Three Ltd", false],
      ]),
    });
    ui();
    await openSet();
    expect(optionTexts(await company())).toEqual(["Example One Ltd"]);
  });

  it("starts empty and disables Save when the invoice company is inactive, then lets another be chosen", async () => {
    serve({
      companies: companiesOf([
        [7, "Example One Ltd", false],
        [9, "Example Three Ltd"],
      ]),
    });
    mocks.put.mockResolvedValue(OK);
    ui();
    await openSet();
    const select = await company();
    expect(select.value).toBe("");
    expect(optionTexts(select)).toEqual([
      "Choose a company",
      "Example Three Ltd",
    ]);
    expect(
      screen.getByText(
        "The invoice company Example One Ltd cannot be used: it is inactive.",
      ),
    ).toBeInTheDocument();
    expect(save()).toBeDisabled();
    fireEvent.change(select, { target: { value: "9" } });
    expect(save()).toBeEnabled();
    fireEvent.click(save());
    await waitFor(() => expect(mocks.put).toHaveBeenCalled());
    expect(mocks.put.mock.calls[0][1]).toEqual({
      duty_key: "monthly_tax",
      period_key: "2026-12",
      company_id: 9,
    });
  });

  it("says when the invoice company is not linked to the client", async () => {
    serve({
      subject: subjectOf({ candidates: [cand(9, "Example Three Ltd")] }),
      companies: companiesOf([[9, "Example Three Ltd"]]),
    });
    ui();
    await openSet();
    const select = await company();
    expect(select.value).toBe("");
    expect(
      screen.getByText(
        "The invoice company Example One Ltd cannot be used: it is not linked to this client.",
      ),
    ).toBeInTheDocument();
    expect(save()).toBeDisabled();
  });

  it("makes the company mandatory on a row with no company", async () => {
    serve({
      desk: desk({
        practices_without_period: [
          without({ practice_id: 14, company_id: null, company_name: null }),
        ],
      }),
    });
    mocks.put.mockResolvedValue(OK);
    ui();
    await openSet("Set period of #14: Tax service · No company");
    const select = await company();
    expect(select.value).toBe("");
    expect(screen.queryByText(/The invoice company/)).toBeNull();
    expect(save()).toBeDisabled();
    fireEvent.change(select, { target: { value: "9" } });
    expect(save()).toBeEnabled();
    fireEvent.click(save());
    await waitFor(() => expect(mocks.put).toHaveBeenCalled());
    expect(mocks.put).toHaveBeenCalledWith("/api/crm/practices/14/periods", {
      duty_key: "monthly_tax",
      period_key: "2026-12",
      company_id: 9,
    });
  });

  it("shows a subject that is linked and active as fixed, and sends it", async () => {
    serve({
      subject: subjectOf({
        subject: subjectSet(7, "Example One Ltd"),
        candidates: [cand(7, "Example One Ltd", { is_subject: true })],
      }),
    });
    mocks.put.mockResolvedValue(OK);
    ui();
    await openSet();
    await screen.findByText("Company: Example One Ltd");
    expect(screen.queryByLabelText("Company")).toBeNull();
    expect(
      screen.getByText(
        "This practice is about Example One Ltd. To record the period for another company, change the company on the practice page.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getAllByRole("link", { name: "Go to practice #11" }),
    ).toHaveLength(2);
    fireEvent.click(save());
    await waitFor(() => expect(mocks.put).toHaveBeenCalled());
    expect(mocks.put.mock.calls[0][1]).toEqual({
      duty_key: "monthly_tax",
      period_key: "2026-12",
      company_id: 7,
    });
  });

  it.each([
    [
      "unlinked",
      subjectOf({
        subject: subjectSet(7, "Example One Ltd", false),
        candidates: [],
      }),
      companiesOf(),
      "This practice is about Example One Ltd, which is no longer linked to this client: change the company on the practice page.",
    ],
    [
      "inactive",
      subjectOf({ subject: subjectSet(7, "Example One Ltd") }),
      companiesOf([[7, "Example One Ltd", false]]),
      "This practice is about Example One Ltd, which is inactive: change the company on the practice page.",
    ],
  ])(
    "draws no Save for a subject that is %s",
    async (_n, subject, companies, text) => {
      serve({ subject, companies });
      ui();
      await openSet();
      await screen.findByText(text);
      expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
      expect(screen.queryByLabelText("Company")).toBeNull();
      expect(mocks.put).not.toHaveBeenCalled();
    },
  );

  it("draws no select and no Save when no active company is linked, and reads no companies without a client", async () => {
    serve({
      subject: subjectOf({ candidates: [] }),
      companies: companiesOf([]),
    });
    ui();
    await openSet();
    await screen.findByText(
      "No active company is linked to this client: link one on the client page.",
    );
    expect(screen.queryByLabelText("Company")).toBeNull();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    cleanup();
    vi.clearAllMocks();
    serve({
      desk: desk({
        practices_without_period: [
          without({ client_id: null, client_name: null }),
        ],
      }),
      subject: subjectOf({ candidates: [] }),
    });
    ui();
    await openSet("Set period of #11: Tax service · Example One Ltd");
    await screen.findByText(
      "No active company is linked to this client: link one on the client page.",
    );
    expect(gets("/api/crm/duties/companies")).toBe(0);
  });

  it("says a company read failed or did not parse, keeps Save disabled, and Retry reads both again", async () => {
    serve({ subject: new Error("offline") });
    ui();
    await openSet();
    await screen.findByText("The companies could not be read.");
    expect(save()).toBeDisabled();
    world.subject = { subject: 3, candidates: [] };
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await screen.findByText("The companies could not be read.");
    expect(gets("/subject-company")).toBe(2);
    expect(gets("/api/crm/duties/companies")).toBe(2);
    world.subject = subjectOf();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect((await company()).value).toBe("7");
    expect(gets("/subject-company")).toBe(3);
    expect(gets("/api/crm/duties/companies")).toBe(3);
    expect(save()).toBeEnabled();
  });
});

describe("Set period: refusals", () => {
  const holder = { holder: { practice_id: 5 } };
  it.each([
    [
      "a held period with its holder",
      conflict("period_already_claimed", "Held elsewhere.", holder),
      "Held elsewhere.",
      true,
      2,
      1,
    ],
    [
      "a held period without a holder",
      conflict("period_already_claimed", "Held elsewhere."),
      "Held elsewhere.",
      false,
      2,
      1,
    ],
    [
      "company_not_linked",
      conflict("company_not_linked", "Not linked."),
      "Not linked.",
      false,
      2,
      2,
    ],
    [
      "company_not_found",
      conflict("company_not_found", "No such company."),
      "No such company.",
      false,
      2,
      2,
    ],
    [
      "company_mismatch",
      conflict("company_mismatch", "Another company."),
      "Another company.",
      false,
      2,
      2,
    ],
    [
      "company_required",
      conflict("company_required", "A company is required."),
      "A company is required.",
      false,
      2,
      1,
    ],
    [
      "period_claimed",
      conflict("period_claimed", "Claimed meanwhile."),
      "Claimed meanwhile.",
      false,
      2,
      1,
    ],
    [
      "practice_closed",
      conflict("practice_closed", "The practice is closed."),
      "The practice is closed.",
      false,
      2,
      1,
    ],
    [
      "type_not_claimer",
      conflict("type_not_claimer", "Not this service."),
      "Not this service.",
      false,
      2,
      1,
    ],
    [
      "a 404",
      refused(404, "Practice not found"),
      "Practice not found",
      false,
      2,
      1,
    ],
    [
      "a 403",
      refused(
        403,
        "You don't have permission to change the periods of this practice",
      ),
      "You don't have permission to change the periods of this practice",
      false,
      1,
      1,
    ],
    [
      "a 500",
      new ApiError("boom", 500, {}),
      "The period was not set. Try again.",
      false,
      1,
      1,
    ],
  ])(
    "%s: the words in the editor, the choice kept, and the reads counted",
    async (_n, err, words, hasHolder, desks, subjects) => {
      serve();
      mocks.put.mockRejectedValue(err);
      ui();
      await openSet();
      await company();
      fireEvent.click(save());
      expect(await screen.findByRole("alert")).toHaveTextContent(words);
      await waitFor(() => expect(deskGets()).toBe(desks));
      await settle();
      expect(screen.getByRole("form")).toBeInTheDocument();
      expect(period().value).toBe("2026-12");
      expect(
        screen.queryByRole("link", { name: "Held by practice #5" }) !== null,
      ).toBe(hasHolder);
      expect(screen.queryByText(/undefined/)).toBeNull();
      expect(gets("/subject-company")).toBe(subjects);
      expect(gets("/api/crm/duties/companies")).toBe(subjects);
    },
  );

  it("turns the field into the subject case after company_mismatch", async () => {
    serve();
    mocks.put.mockImplementation(async () => {
      world.subject = subjectOf({
        subject: subjectSet(9, "Example Three Ltd"),
        candidates: [cand(9, "Example Three Ltd", { is_subject: true })],
      });
      throw conflict("company_mismatch", "Another company.");
    });
    ui();
    await openSet();
    await company();
    fireEvent.click(save());
    await screen.findByText("Company: Example Three Ltd");
    expect(screen.getByRole("alert")).toHaveTextContent("Another company.");
  });

  it("falls back to Choose a company when the link ended meanwhile", async () => {
    serve();
    mocks.put.mockImplementation(async () => {
      world.subject = subjectOf({ candidates: [cand(9, "Example Three Ltd")] });
      world.companies = companiesOf([[9, "Example Three Ltd"]]);
      throw conflict("company_not_linked", "Not linked.");
    });
    ui();
    await openSet();
    await company();
    fireEvent.click(save());
    await screen.findByRole("alert");
    await waitFor(async () => expect((await company()).value).toBe(""));
    expect(save()).toBeDisabled();
  });

  it("closes the editor and says the refusal in a toast when the re-read no longer holds the row", async () => {
    serve();
    mocks.put.mockImplementation(async () => {
      world.desk = desk({ to_review: [review()] });
      throw conflict("practice_closed", "The practice is closed.");
    });
    ui();
    await openSet();
    await company();
    fireEvent.click(save());
    await waitFor(() =>
      expect(mocks.error).toHaveBeenCalledWith("The practice is closed."),
    );
    expect(screen.queryByRole("form")).toBeNull();
    expect(screen.queryByTestId("without-period-row")).toBeNull();
  });

  it("keeps the holder link through a re-read and clears it on a new choice and on a new Save", async () => {
    serve();
    mocks.put.mockRejectedValueOnce(
      conflict("period_already_claimed", "Held elsewhere.", holder),
    );
    ui();
    await openSet();
    await company();
    fireEvent.click(save());
    await screen.findByRole("link", { name: "Held by practice #5" });
    await waitFor(() => expect(deskGets()).toBe(2));
    await settle();
    expect(
      screen.getByRole("link", { name: "Held by practice #5" }),
    ).toBeInTheDocument();
    fireEvent.change(period(), { target: { value: "2026-11" } });
    expect(
      screen.queryByRole("link", { name: "Held by practice #5" }),
    ).toBeNull();
    mocks.put.mockRejectedValueOnce(
      conflict("period_already_claimed", "Held elsewhere.", holder),
    );
    fireEvent.click(save());
    await screen.findByRole("link", { name: "Held by practice #5" });
    mocks.put.mockReturnValueOnce(new Promise(() => {}));
    fireEvent.click(save());
    await waitFor(() =>
      expect(
        screen.queryByRole("link", { name: "Held by practice #5" }),
      ).toBeNull(),
    );
  });
});

describe("Set period: keys, focus and lifetime", () => {
  it("closes on Cancel and on Escape and gives the focus back to Set period; Escape does nothing while busy", async () => {
    serve();
    let release: (v: unknown) => void = () => {};
    mocks.put.mockReturnValue(new Promise((r) => (release = r)));
    ui();
    await openSet();
    await company();
    await settle();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("form")).toBeNull();
    await waitFor(() =>
      expect(document.activeElement).toBe(
        screen.getByRole("button", { name: LABEL }),
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: LABEL }));
    await company();
    await settle();
    fireEvent.keyDown(screen.getByRole("form"), { key: "Escape" });
    expect(screen.queryByRole("form")).toBeNull();
    await waitFor(() =>
      expect(document.activeElement).toBe(
        screen.getByRole("button", { name: LABEL }),
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: LABEL }));
    await company();
    await settle();
    fireEvent.click(save());
    await waitFor(() => expect(mocks.put).toHaveBeenCalledTimes(1));
    fireEvent.keyDown(screen.getByRole("form"), { key: "Escape" });
    expect(screen.getByRole("form")).toBeInTheDocument();
    await act(async () => release(OK));
  });

  it("gives the focus back to Set period when Cancel lands in the task the company read committed, before its effects ran", async () => {
    serve();
    const base = mocks.get.getMockImplementation()!;
    let land: (v: unknown) => void = () => {};
    mocks.get.mockImplementation((url: string) =>
      url.endsWith("/11/subject-company")
        ? new Promise((r) => (land = r))
        : base(url),
    );
    ui(false);
    await openSet();
    await settle();
    // Outside act the commit and its passive effects are separate tasks; a
    // mutation observer runs between them, which is where the person's click lands.
    const env = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean };
    const before = env.IS_REACT_ACT_ENVIRONMENT;
    env.IS_REACT_ACT_ENVIRONMENT = false;
    try {
      await new Promise<void>((done) => {
        const watch = new MutationObserver(() => {
          if (screen.queryByLabelText("Company") === null) return;
          watch.disconnect();
          fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
          done();
        });
        watch.observe(document.body, { childList: true, subtree: true });
        land(subjectOf());
      });
      await new Promise((r) => setTimeout(r, 50));
    } finally {
      env.IS_REACT_ACT_ENVIRONMENT = before;
    }
    expect(screen.queryByRole("form")).toBeNull();
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: LABEL }),
    );
  });

  it("moves the focus once, and never from where the person has gone", async () => {
    serve({
      desk: desk({
        practices_without_period: [without()],
        to_review: [review()],
        inactive_company_open_duty: [inactive()],
      }),
    });
    ui(false);
    await openSet();
    await company();
    await settle();
    const elsewhere = screen.getByRole("button", { name: RELEASE });
    // The person's focus leaves after the click handler ran, before React renders it.
    document.addEventListener("click", () => elsewhere.focus(), { once: true });
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await settle();
    expect(screen.queryByRole("form")).toBeNull();
    expect(document.activeElement).toBe(elsewhere);
    // The person lets go of the focus and an unrelated render follows: nothing moves it.
    act(() => elsewhere.blur());
    world.desk = desk({
      practices_without_period: [without(), without({ practice_id: 15 })],
      to_review: [review()],
      inactive_company_open_duty: [inactive()],
    });
    await act(async () => {
      await lastClient.invalidateQueries();
      await new Promise((r) => setTimeout(r, 20));
    });
    expect(document.activeElement).toBe(document.body);
    // A target is spent by its move: a later render does not move the focus again.
    fireEvent.click(screen.getByRole("button", { name: LABEL }));
    await company();
    await settle();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    const opener = screen.getByRole("button", { name: LABEL });
    await waitFor(() => expect(document.activeElement).toBe(opener));
    act(() => opener.blur());
    world.desk = desk({
      practices_without_period: [without()],
      to_review: [review()],
      inactive_company_open_duty: [inactive()],
    });
    await act(async () => {
      await lastClient.invalidateQueries();
      await new Promise((r) => setTimeout(r, 20));
    });
    expect(document.activeElement).toBe(document.body);
  });

  it("drops the company reads that arrive after Cancel, after another row's editor opened, and after unmount", async () => {
    serve({
      desk: desk({
        practices_without_period: [without(), without({ practice_id: 15 })],
      }),
    });
    const base = mocks.get.getMockImplementation()!;
    const late: Record<string, (v: unknown) => void> = {};
    mocks.get.mockImplementation((url: string) =>
      url.endsWith("/11/subject-company")
        ? new Promise((r) => (late.eleven = r))
        : base(url),
    );
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    const view = ui();
    await openSet();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await act(async () => late.eleven(subjectOf()));
    expect(screen.queryByRole("form")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: LABEL }));
    fireEvent.click(
      screen.getByRole("button", {
        name: "Set period of #15: Tax service · Example One Ltd",
      }),
    );
    const select = await company();
    await act(async () =>
      late.eleven(subjectOf({ candidates: [cand(9, "Example Three Ltd")] })),
    );
    expect(optionTexts(select)).toEqual([
      "Example One Ltd",
      "Example Three Ltd",
    ]);
    expect(
      screen.getByRole("form", { name: "Set period of #15" }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: LABEL }));
    view.unmount();
    await act(async () => late.eleven(subjectOf()));
    expect(error).not.toHaveBeenCalled();
    error.mockRestore();
  });

  it("does one write at a time: every control is disabled while one runs and a second click starts nothing", async () => {
    serve();
    let release: (v: unknown) => void = () => {};
    mocks.put.mockReturnValue(new Promise((r) => (release = r)));
    ui();
    await openSet();
    await company();
    fireEvent.click(save());
    fireEvent.click(save());
    await waitFor(() => expect(mocks.put).toHaveBeenCalledTimes(1));
    for (const b of screen.getAllByRole("button")) expect(b).toBeDisabled();
    expect(screen.getByLabelText("Company")).toBeDisabled();
    await act(async () => release(OK));
    expect(mocks.put).toHaveBeenCalledTimes(1);
  });

  it("says nothing and sets no state when unmounted during the write", async () => {
    serve();
    let release: (v: unknown) => void = () => {};
    mocks.put.mockReturnValue(new Promise((r) => (release = r)));
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    const view = ui();
    await openSet();
    await company();
    fireEvent.click(save());
    view.unmount();
    await act(async () => release(OK));
    expect(mocks.success).not.toHaveBeenCalled();
    expect(deskGets()).toBe(1);
    expect(error).not.toHaveBeenCalled();
    error.mockRestore();
  });

  it("does not hold the target of an accepted Save when the focus rests outside the form", async () => {
    serve();
    let release: (v: unknown) => void = () => {};
    mocks.put.mockReturnValue(new Promise((r) => (release = r)));
    ui(false);
    await openSet();
    await company();
    await settle();
    fireEvent.click(save());
    await waitFor(() => expect(mocks.put).toHaveBeenCalledTimes(1));
    // The person goes to a control outside the form while the write runs.
    const outside = document.createElement("input");
    document.body.appendChild(outside);
    outside.focus();
    await act(async () => release(OK));
    await settle();
    expect(screen.queryByRole("form")).toBeNull();
    expect(document.activeElement).toBe(outside);
    act(() => outside.blur());
    outside.remove();
    world.desk = desk({
      practices_without_period: [without(), without({ practice_id: 15 })],
      to_review: [review()],
    });
    await act(async () => {
      await lastClient.invalidateQueries();
      await new Promise((r) => setTimeout(r, 20));
    });
    expect(document.activeElement).toBe(document.body);
  });
});

describe("Release", () => {
  const twoRows = () =>
    desk({
      to_review: [
        review(),
        review({ claim_id: 33, practice_id: 17, period_key: "2026-09" }),
      ],
    });

  it("sends the DELETE with no body, says it, reads again and moves the focus to the heading of D", async () => {
    serve({ desk: twoRows() });
    mocks.del.mockImplementation(async () => {
      world.desk = desk({
        to_review: [
          review({ claim_id: 33, practice_id: 17, period_key: "2026-09" }),
        ],
      });
      return OK;
    });
    ui();
    await screen.findAllByTestId("to-review-row");
    fireEvent.click(screen.getByRole("button", { name: RELEASE }));
    await waitFor(() => expect(mocks.success).toHaveBeenCalled());
    expect(mocks.del).toHaveBeenCalledWith("/api/crm/practices/13/periods/31");
    expect(mocks.success).toHaveBeenCalledWith("Period released", {
      description: "Monthly tax · October 2026 · practice #13",
    });
    await waitFor(() =>
      expect(screen.getAllByTestId("to-review-row")).toHaveLength(1),
    );
    expect(deskGets()).toBe(2);
    await waitFor(() =>
      expect(document.activeElement).toBe(
        screen.getByRole("heading", { name: "To review" }),
      ),
    );
  });

  it("offers Release on an open row only; a completed one keeps its note", async () => {
    serve({
      desk: desk({
        to_review: [
          review(),
          review({ claim_id: 32, practice_id: 16, state: "done" }),
        ],
      }),
    });
    ui();
    const rows = await screen.findAllByTestId("to-review-row");
    expect(
      within(rows[0]).getByRole("button", { name: RELEASE }),
    ).toBeInTheDocument();
    expect(within(rows[1]).queryByRole("button")).toBeNull();
    expect(
      within(rows[1]).getByText(
        "Completed practice: the period stays as its history.",
      ),
    ).toBeInTheDocument();
  });

  it.each([
    [
      "practice_closed",
      conflict("practice_closed", "The practice is closed."),
      "The practice is closed.",
      2,
    ],
    ["a 404", refused(404, "Claim not found"), "Claim not found", 2],
    [
      "a 403",
      refused(
        403,
        "You don't have permission to change the periods of this practice",
      ),
      "You don't have permission to change the periods of this practice",
      1,
    ],
    [
      "a 500",
      new ApiError("boom", 500, {}),
      "The period was not released. Try again.",
      1,
    ],
  ])(
    "%s: the words in a toast and the re-read counted",
    async (_n, err, words, desks) => {
      serve({ desk: twoRows() });
      mocks.del.mockRejectedValue(err);
      ui();
      await screen.findAllByTestId("to-review-row");
      fireEvent.click(screen.getByRole("button", { name: RELEASE }));
      await waitFor(() => expect(mocks.error).toHaveBeenCalledWith(words));
      await waitFor(() => expect(deskGets()).toBe(desks));
      await settle();
      expect(mocks.success).not.toHaveBeenCalled();
      expect(screen.getAllByTestId("to-review-row")).toHaveLength(2);
    },
  );

  it("lets its re-read cancel an older read still in flight", async () => {
    serve({ desk: twoRows() });
    await act(async () => {});
    ui();
    await screen.findAllByTestId("to-review-row");
    let late: (v: unknown) => void = () => {};
    mocks.get.mockImplementationOnce(() => new Promise((r) => (late = r)));
    void lastClient.invalidateQueries();
    await waitFor(() => expect(deskGets()).toBe(2));
    mocks.del.mockImplementation(async () => {
      world.desk = desk({
        to_review: [
          review({ claim_id: 33, practice_id: 17, period_key: "2026-09" }),
        ],
      });
      return OK;
    });
    fireEvent.click(screen.getByRole("button", { name: RELEASE }));
    await waitFor(() => expect(deskGets()).toBe(3));
    await waitFor(() =>
      expect(screen.getAllByTestId("to-review-row")).toHaveLength(1),
    );
    await act(async () => late(twoRows()));
    expect(screen.getAllByTestId("to-review-row")).toHaveLength(1);
    expect(deskGets()).toBe(3);
  });

  it("disables Set period while a Release runs, and ends with its toast when a re-read empties D", async () => {
    serve({
      desk: desk({
        practices_without_period: [without()],
        to_review: [review()],
      }),
    });
    let release: (v: unknown) => void = () => {};
    mocks.del.mockReturnValue(new Promise((r) => (release = r)));
    ui();
    await screen.findAllByTestId("to-review-row");
    fireEvent.click(screen.getByRole("button", { name: RELEASE }));
    await waitFor(() => expect(mocks.del).toHaveBeenCalledTimes(1));
    expect(screen.getByRole("button", { name: LABEL })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: RELEASE }));
    expect(mocks.del).toHaveBeenCalledTimes(1);
    world.desk = desk({ practices_without_period: [without()] });
    await act(async () => {
      await lastClient.invalidateQueries();
    });
    await waitFor(() =>
      expect(screen.queryByTestId("to-review-row")).toBeNull(),
    );
    await act(async () => release(OK));
    expect(mocks.success).toHaveBeenCalledWith("Period released", {
      description: "Monthly tax · October 2026 · practice #13",
    });
  });

  it("says nothing when unmounted during the Release", async () => {
    serve();
    let release: (v: unknown) => void = () => {};
    mocks.del.mockReturnValue(new Promise((r) => (release = r)));
    const view = ui();
    await screen.findAllByTestId("to-review-row");
    fireEvent.click(screen.getByRole("button", { name: RELEASE }));
    view.unmount();
    await act(async () => release(OK));
    expect(mocks.success).not.toHaveBeenCalled();
    expect(deskGets()).toBe(1);
  });
});

describe("the controls", () => {
  it("names every button and link uniquely, and gives every button the touch size and the copper ring", async () => {
    serve({
      desk: desk({
        practices_without_period: [without(), without({ practice_id: 15 })],
        inactive_company_open_duty: [inactive()],
        to_review: [
          review(),
          review({ claim_id: 32, practice_id: 16, state: "done" }),
        ],
      }),
    });
    ui();
    await screen.findAllByTestId("to-review-row");
    const buttons = screen.getAllByRole("button");
    expect(buttons).toHaveLength(3);
    for (const b of buttons) {
      expect(b).toHaveClass(
        "min-h-11",
        "focus-visible:ring-2",
        "focus-visible:ring-[var(--bz-copper)]",
      );
    }
    const names = [...buttons, ...screen.getAllByRole("link")].map(
      (n) => n.getAttribute("aria-label") ?? n.textContent,
    );
    expect(new Set(names).size).toBe(names.length);
    expect(screen.getAllByRole("link")).toHaveLength(5);
  });
});

describe("Set period: what the B3-8b signer asked to pin", () => {
  it("l1 says a refused Set period in a toast when the re-read answers 404", async () => {
    serve();
    mocks.put.mockImplementation(async () => {
      world.desk = refused(404, "Not found");
      throw conflict("practice_closed", "The practice is closed.");
    });
    ui();
    await openSet();
    await company();
    fireEvent.click(save());
    await waitFor(() =>
      expect(mocks.error).toHaveBeenCalledWith("The practice is closed."),
    );
    expect(mocks.error).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("form")).toBeNull();
  });

  it("l2 drops the old company reads of the same row after Cancel and reopen, and after Retry", async () => {
    serve();
    const base = mocks.get.getMockImplementation()!;
    let subjects = 0;
    let old: (v: unknown) => void = () => {};
    mocks.get.mockImplementation((url: string) => {
      if (!url.endsWith("/11/subject-company")) return base(url);
      subjects++;
      if (subjects === 1) return new Promise((r) => (old = r));
      if (subjects === 2) return Promise.reject(new Error("offline"));
      return base(url);
    });
    ui(false);
    await openSet();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    fireEvent.click(screen.getByRole("button", { name: LABEL }));
    fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
    const select = await company();
    expect(optionTexts(select)).toEqual([
      "Example One Ltd",
      "Example Three Ltd",
    ]);
    await act(async () =>
      old(subjectOf({ candidates: [cand(9, "Example Old Ltd")] })),
    );
    expect(optionTexts(await company())).toEqual([
      "Example One Ltd",
      "Example Three Ltd",
    ]);
    expect((await company()).value).toBe("7");
  });

  it("l2b drops the old reads after a plain Cancel and reopen", async () => {
    serve();
    const base = mocks.get.getMockImplementation()!;
    let subjects = 0;
    let old: (v: unknown) => void = () => {};
    mocks.get.mockImplementation((url: string) => {
      if (!url.endsWith("/11/subject-company")) return base(url);
      subjects++;
      return subjects === 1 ? new Promise((r) => (old = r)) : base(url);
    });
    ui(false);
    await openSet();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    fireEvent.click(screen.getByRole("button", { name: LABEL }));
    const select = await company();
    await act(async () =>
      old(subjectOf({ candidates: [cand(9, "Example Old Ltd")] })),
    );
    expect(optionTexts(select)).toEqual([
      "Example One Ltd",
      "Example Three Ltd",
    ]);
    expect(select.value).toBe("7");
  });

  it("l3 does not reopen the editor when its row leaves list B and returns", async () => {
    serve();
    ui(false);
    await openSet();
    await company();
    const listed = world.desk;
    world.desk = desk({ to_review: [review()] });
    await act(async () => {
      await lastClient.invalidateQueries();
    });
    await waitFor(() =>
      expect(screen.queryByTestId("without-period-row")).toBeNull(),
    );
    world.desk = listed;
    await act(async () => {
      await lastClient.invalidateQueries();
    });
    await screen.findAllByTestId("without-period-row");
    expect(
      screen.queryByRole("form", { name: "Set period of #11" }),
    ).toBeNull();
    expect(screen.getByRole("button", { name: LABEL })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    expect(gets("/subject-company")).toBe(1);
    expect(gets("/api/crm/duties/companies")).toBe(1);
  });

  it("l4 reads no company after a successful Save and its re-read", async () => {
    serve();
    mocks.put.mockResolvedValue(OK);
    ui(false);
    await openSet();
    await company();
    const before = [
      gets("/subject-company"),
      gets("/api/crm/duties/companies"),
    ];
    expect(before).toEqual([1, 1]);
    const reads = deskGets();
    fireEvent.click(save());
    await waitFor(() => expect(deskGets()).toBe(reads + 1));
    await settle();
    expect(screen.queryByRole("form")).toBeNull();
    expect([
      gets("/subject-company"),
      gets("/api/crm/duties/companies"),
    ]).toEqual(before);
  });
});
