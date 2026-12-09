import React, { StrictMode } from "react";
import {
  cleanup,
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
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));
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

function ui(strict = true, both = false) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const tree = (
    <QueryClientProvider client={client}>
      {both ? <DueThisPeriod identity="viewer" /> : null}
      <ListsToTidy identity="viewer" />
    </QueryClientProvider>
  );
  return render(strict ? <StrictMode>{tree}</StrictMode> : tree);
}

beforeEach(() => vi.clearAllMocks());
afterEach(() => cleanup());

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

  it("draws only the sections with rows; a lone D keeps its letter; no write is offered", async () => {
    mocks.get.mockResolvedValue(desk({ to_review: [review()] }));
    ui();
    await screen.findByText("To review");
    expect(screen.queryByText("Practices without a period")).toBeNull();
    expect(screen.queryByText("Inactive company, open duty")).toBeNull();
    expect(screen.getByText("D")).toBeInTheDocument();
    expect(screen.getByText("1 period")).toBeInTheDocument();
    expect(screen.queryAllByRole("button")).toHaveLength(0);
  });
});

describe("the three lists", () => {
  it("B: words, fallbacks and the link; never a button", async () => {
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
    expect(
      screen.getByText("Set each period on the practice page."),
    ).toBeInTheDocument();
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
    expect(screen.queryAllByRole("button")).toHaveLength(0);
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
      within(rows[0]).getByText(
        "Release it on the practice page if it no longer applies.",
      ),
    ).toBeInTheDocument();
    expect(within(rows[0]).queryByText(/stays as its history/)).toBeNull();
    expect(
      within(rows[1]).getByText(
        "Completed practice: the period stays as its history.",
      ),
    ).toBeInTheDocument();
    expect(within(rows[1]).queryByText(/Release it on/)).toBeNull();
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
    expect(screen.queryAllByRole("button")).toHaveLength(0);
    expect(mocks.put).not.toHaveBeenCalled();
    expect(mocks.del).not.toHaveBeenCalled();
    expect(mocks.post).not.toHaveBeenCalled();
    expect(mocks.patch).not.toHaveBeenCalled();
  });
});
