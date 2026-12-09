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
  success: vi.fn(),
  error: vi.fn(),
  roster: vi.fn(),
}));
vi.mock("@/lib/api", () => ({
  api: { get: mocks.get, post: mocks.post, put: mocks.put },
}));
vi.mock("sonner", () => ({
  toast: { success: mocks.success, error: mocks.error },
}));
vi.mock("@/hooks/useTeamMembers", async () => {
  const actual = await vi.importActual<typeof import("@/hooks/useTeamMembers")>(
    "@/hooks/useTeamMembers",
  );
  return { isTeamRole: actual.isTeamRole, useTeamMembers: mocks.roster };
});

import { DueThisPeriod } from "./DueThisPeriod";

const CONSULTANT = "consultant@example.test";
const NAME = "Example Consultant";
const TITLE = "Monthly tax · December 2026";
const LABEL = `${TITLE} · Example One Ltd`;

const date = (over: Record<string, unknown> = {}) => ({
  rule_id: "pph21_payment",
  rule_name: "Monthly return",
  due_date: "2027-01-15",
  overdue: false,
  condition: null,
  needs_review_reason: null,
  ...over,
});

const proposal = (over: Record<string, unknown> = {}) => ({
  company_id: 7,
  company_name: "Example One Ltd",
  duty_key: "monthly_tax",
  duty_label: "Monthly tax",
  unit: "month",
  period_key: "2026-12",
  period_label: "December 2026",
  title: TITLE,
  due_date: "2027-01-15",
  overdue: false,
  dates: [date()],
  consultant: { email: CONSULTANT, name: NAME },
  latest_claim: { practice_type_id: 99 },
  client_id: 3,
  clients: [{ client_id: 3, client_name: "Example Client" }],
  add_to: null,
  set_period_of: [],
  closure_on_file: [],
  earlier_without_practice: 0,
  ...over,
});

const body = (proposals: unknown[], types?: unknown[]) => ({
  as_of: "2026-12-09",
  duties: [
    {
      key: "monthly_tax",
      label: "Monthly tax",
      unit: "month",
      open_types: types ?? [
        { practice_type_id: 98, code: "basic", name: "Basic tier" },
        { practice_type_id: 99, code: "full", name: "Full tier" },
      ],
    },
  ],
  proposals,
  practices_without_period: [],
  inactive_company_open_duty: [],
  to_review: [],
});

const member = (email: string, name: string, over = {}) => ({
  email,
  full_name: name,
  role: "Tax Lead",
  department: "tax",
  ...over,
});

const refusal = (status: number, detail: unknown) =>
  new ApiError("refused", status, { detail });
const conflict = (code: string, message = "The API says so.", extra = {}) =>
  refusal(409, { code, message, ...extra });

let uuid = 0;
let lastClient: QueryClient;
function ui(strict = true, retry: number | false = false) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry, retryDelay: 0 } },
  });
  lastClient = client;
  const tree = (
    <QueryClientProvider client={client}>
      <DueThisPeriod identity="viewer" />
    </QueryClientProvider>
  );
  return render(strict ? <StrictMode>{tree}</StrictMode> : tree);
}

const row = (n = 0) => screen.getAllByTestId("due-proposal")[n];
const button = (
  name: string | RegExp,
  scope: HTMLElement | Document = document.body,
) => within(scope as HTMLElement).getByRole("button", { name });

async function drawn(desk: unknown, strict = true) {
  mocks.get.mockResolvedValue(desk);
  ui(strict);
  await screen.findAllByTestId("due-proposal");
}

beforeEach(() => {
  vi.clearAllMocks();
  uuid = 0;
  vi.spyOn(crypto, "randomUUID").mockImplementation(
    () =>
      `00000000-0000-4000-8000-${String(++uuid).padStart(12, "0")}` as `${string}-${string}-${string}-${string}-${string}`,
  );
  mocks.roster.mockReturnValue({ data: [] });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("reading", () => {
  it("reads once, with no query string, and draws nothing while in flight", async () => {
    let release: (v: unknown) => void = () => {};
    mocks.get.mockReturnValue(new Promise((r) => (release = r)));
    const { container } = ui();
    expect(container).toBeEmptyDOMElement();
    expect(mocks.get).toHaveBeenCalledTimes(1);
    expect(mocks.get).toHaveBeenCalledWith("/api/crm/duties/due");
    await act(async () => release(body([proposal()])));
    expect(await screen.findByTestId("due-proposal")).toBeInTheDocument();
  });

  it("draws nothing on a 404 (and does not retry) or with no proposal", async () => {
    mocks.get.mockRejectedValue(refusal(404, "Not found"));
    const first = ui();
    await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(1));
    await new Promise((r) => setTimeout(r, 20));
    expect(first.container).toBeEmptyDOMElement();
    expect(mocks.get).toHaveBeenCalledTimes(1);
    first.unmount();
    mocks.get.mockResolvedValue(body([]));
    const second = ui();
    await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(2));
    await new Promise((r) => setTimeout(r, 20));
    expect(second.container).toBeEmptyDOMElement();
  });

  it.each([
    ["a 500", () => Promise.reject(refusal(500, "boom"))],
    ["a network error", () => Promise.reject(new Error("offline"))],
    ["a malformed body", () => Promise.resolve({ proposals: "x" })],
  ])(
    "says it could not read on %s, and Retry reads again",
    async (_n, fail) => {
      mocks.get.mockImplementationOnce(fail);
      ui();
      expect(await screen.findByRole("alert")).toHaveTextContent(
        "What is due could not be read.",
      );
      mocks.get.mockResolvedValue(body([proposal()]));
      fireEvent.click(button("Retry"));
      expect(await screen.findByTestId("due-proposal")).toBeInTheDocument();
      expect(mocks.get).toHaveBeenCalledTimes(2);
    },
  );
});

describe("the line", () => {
  it("draws the words of the server", async () => {
    await drawn(
      body([
        proposal({ overdue: true, due_date: "2026-11-15" }),
        proposal({
          period_key: "2026-11",
          title: "Monthly tax · November 2026",
          company_name: null,
          company_id: 11,
          consultant: null,
          due_date: null,
          dates: [],
          earlier_without_practice: 2,
        }),
        proposal({
          company_id: 8,
          consultant: { email: CONSULTANT, name: null },
          client_id: null,
          clients: [
            { client_id: 3, client_name: "Example Client" },
            { client_id: 4, client_name: null },
          ],
          closure_on_file: [{ practice_id: 12 }, { hidden: true }],
          earlier_without_practice: 1,
          dates: [
            date({
              rule_name: "PPh 21",
              condition: {
                attrs: ["employees"],
                label: "if the company has employees",
              },
              overdue: true,
              needs_review_reason: "Check this date",
            }),
            date({
              rule_id: "lkpm_quarterly",
              rule_name: "PPN",
              condition: { attrs: [], label: "if PKP" },
            }),
          ],
        }),
        proposal({ company_id: 9, clients: [], client_id: null }),
      ]),
    );
    const rows = screen.getAllByTestId("due-proposal");
    expect(rows).toHaveLength(4);
    expect(rows[0]).toHaveAttribute("data-overdue", "true");
    expect(rows[0]).toHaveTextContent("Overdue · 15 Nov 2026");
    expect(rows[0]).toHaveTextContent(NAME);
    expect(rows[0]).toHaveTextContent("Client: Example Client");
    expect(rows[1]).toHaveTextContent("Company #11");
    expect(rows[1]).toHaveTextContent("Unassigned");
    expect(rows[1]).toHaveTextContent("No date");
    expect(rows[1]).toHaveTextContent("2 earlier periods without a practice");
    expect(rows[1]).not.toHaveTextContent("Dates (");
    expect(rows[2]).toHaveTextContent(CONSULTANT);
    expect(rows[2]).toHaveTextContent("Client to choose (2 linked)");
    expect(rows[2]).toHaveTextContent("1 earlier period without a practice");
    expect(
      within(rows[2]).getByRole("link", { name: /Closure on file \(#12\)/ }),
    ).toHaveAttribute("href", "/process/12");
    expect(rows[2]).toHaveTextContent(
      "Closure on file (a practice not visible to you)",
    );
    expect(rows[2]).toHaveTextContent(
      "PPh 21 · 15 Jan 2027 · overdue · if the company has employees",
    );
    expect(rows[2]).toHaveTextContent("Check this date");
    expect(rows[2]).toHaveTextContent("PPN · 15 Jan 2027 · if PKP");
    expect(rows[3]).toHaveTextContent("No client is linked to this company");
    expect(
      screen.getByRole("heading", { name: "Due this period" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText("4 due · 1 overdue · as of 9 Dec 2026"),
    ).toBeInTheDocument();
  });

  it("shows the earlier-periods note on the first row of its pair only", async () => {
    await drawn(
      body([
        proposal({ earlier_without_practice: 2 }),
        proposal({ period_key: "2026-11", earlier_without_practice: 2 }),
      ]),
    );
    expect(row(0)).toHaveTextContent("2 earlier periods");
    expect(row(1)).not.toHaveTextContent("earlier period");
  });

  it('draws "Due" for a future date', async () => {
    await drawn(body([proposal()]));
    expect(row()).toHaveTextContent("Due 15 Jan 2027");
  });
});

describe("the actions", () => {
  it("offers Add to before Open", async () => {
    await drawn(body([proposal({ add_to: { practice_id: 31 } })]));
    const names = within(row())
      .getAllByRole("button")
      .map((b) => b.getAttribute("aria-label"));
    expect(names).toEqual([
      `Add to #31: ${LABEL}`,
      `Open: ${LABEL}`,
      `Not needed: ${LABEL}`,
    ]);
  });

  it("draws nothing for a hidden add_to", async () => {
    await drawn(body([proposal({ add_to: { hidden: true } })]));
    expect(within(row()).queryByRole("button", { name: /Add to/ })).toBeNull();
    expect(row()).not.toHaveTextContent("#undefined");
  });

  it("replaces Open by Set the period of each visible practice", async () => {
    await drawn(
      body([
        proposal({ set_period_of: [{ practice_id: 5 }, { practice_id: 6 }] }),
      ]),
    );
    expect(button(`Set the period of #5: ${LABEL}`)).toBeInTheDocument();
    expect(button(`Set the period of #6: ${LABEL}`)).toBeInTheDocument();
    expect(within(row()).queryByRole("button", { name: /^Open:/ })).toBeNull();
  });

  it("says a hidden unlabelled practice exists, and offers no Open", async () => {
    await drawn(body([proposal({ set_period_of: [{ hidden: true }] })]));
    expect(row()).toHaveTextContent(
      "A practice of this company has no period yet (not visible to you).",
    );
    expect(
      within(row()).queryByRole("button", { name: /^Open|Set the period/ }),
    ).toBeNull();
  });

  it("offers no Open without a linked client or without an active service", async () => {
    await drawn(body([proposal({ clients: [], client_id: null })]));
    expect(within(row()).queryByRole("button", { name: /^Open:/ })).toBeNull();
    cleanup();
    await drawn(body([proposal()], []));
    expect(row()).toHaveTextContent("No active service for this duty");
    expect(within(row()).queryByRole("button", { name: /^Open:/ })).toBeNull();
  });

  it("never draws Stop from here or Resume, even for a stopped duty in the read", async () => {
    const desk = {
      ...body([proposal()]),
      stopped: [
        { company_id: 7, duty_key: "monthly_tax", stopped_from: "2027-01" },
      ],
    };
    await drawn(desk);
    expect(
      screen.queryByRole("button", { name: /Stop from here|Resume/ }),
    ).toBeNull();
    const names = within(row())
      .getAllByRole("button")
      .map((b) => b.textContent);
    expect(names).toEqual(["Open", "Not needed"]);
  });
});

describe("Open", () => {
  const openForm = () => {
    fireEvent.click(button(`Open: ${LABEL}`));
    return screen.getByRole("form", { name: `Open ${LABEL}` });
  };
  const created = { practice_id: 41, already: false, assigned_to: null };

  it("preselects the client and the tier of the last claim", async () => {
    await drawn(body([proposal()]));
    expect(mocks.roster).not.toHaveBeenCalled();
    openForm();
    expect(mocks.roster).toHaveBeenCalled();
    expect(screen.getByLabelText("Client")).toHaveValue("3");
    expect(screen.getByLabelText("Service")).toHaveValue("99");
    expect(screen.getByLabelText("Assign to")).toHaveValue("");
  });

  it("asks for the client and the service when none can be preselected", async () => {
    await drawn(
      body([
        proposal({ client_id: null, latest_claim: { practice_type_id: 55 } }),
      ]),
    );
    openForm();
    expect(screen.getByLabelText("Client")).toHaveValue("");
    expect(screen.getByLabelText("Service")).toHaveValue("");
    const submit = screen.getByRole("button", { name: "Open practice" });
    expect(submit).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Client"), {
      target: { value: "3" },
    });
    expect(submit).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Service"), {
      target: { value: "98" },
    });
    expect(submit).toBeEnabled();
  });

  it("offers the tax team to assign to, and Unassigned only on an unassigned proposal", async () => {
    mocks.roster.mockReturnValue({
      data: [
        member(CONSULTANT, NAME),
        member("other@example.test", "Other Member"),
        member("visa@example.test", "Visa Member", { department: "visa" }),
      ],
    });
    await drawn(
      body([proposal(), proposal({ company_id: 8, consultant: null })]),
    );
    fireEvent.click(within(row(0)).getByRole("button", { name: /^Open:/ }));
    let options = within(screen.getByLabelText("Assign to")).getAllByRole(
      "option",
    );
    expect(options.map((o) => o.textContent)).toEqual([NAME, "Other Member"]);
    fireEvent.click(within(row(0)).getByRole("button", { name: /^Open:/ }));
    fireEvent.click(within(row(1)).getByRole("button", { name: /^Open:/ }));
    options = within(screen.getByLabelText("Assign to")).getAllByRole("option");
    expect(options.map((o) => o.textContent)).toEqual([
      "Unassigned",
      NAME,
      "Other Member",
    ]);
  });

  it("sends the exact body, with no assigned_to when unchanged, and draws the status line", async () => {
    mocks.post.mockResolvedValue(created);
    await drawn(body([proposal()]));
    openForm();
    fireEvent.click(screen.getByRole("button", { name: "Open practice" }));
    await screen.findByRole("status");
    expect(mocks.post).toHaveBeenCalledWith("/api/crm/duties/open", {
      client_id: 3,
      company_id: 7,
      duty_key: "monthly_tax",
      period_key: "2026-12",
      practice_type_id: 99,
      request_id: "00000000-0000-4000-8000-000000000001",
    });
    expect(screen.getByRole("status")).toHaveTextContent(
      `Opened practice #41 · ${LABEL}`,
    );
    expect(
      screen.getByRole("link", { name: /Go to practice #41/ }),
    ).toHaveAttribute("href", "/process/41");
    expect(mocks.success).toHaveBeenCalledWith("Practice #41 opened", {
      description: TITLE,
    });
    await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(2));
    expect(screen.queryByRole("form")).toBeNull();
  });

  it("sends assigned_to only when the person picked another member, and also on a 200 replay", async () => {
    mocks.roster.mockReturnValue({
      data: [member("other@example.test", "Other Member")],
    });
    mocks.post.mockResolvedValue({
      ...created,
      already: true,
      assigned_to: "other@example.test",
    });
    await drawn(body([proposal()]));
    openForm();
    fireEvent.change(screen.getByLabelText("Assign to"), {
      target: { value: "other@example.test" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Open practice" }));
    await screen.findByRole("status");
    expect(mocks.post.mock.calls[0][1]).toMatchObject({
      assigned_to: "other@example.test",
    });
  });

  it("keeps the request id across a retry and makes a new one on reopening", async () => {
    mocks.post
      .mockRejectedValueOnce(refusal(500, "boom"))
      .mockResolvedValue(created);
    await drawn(body([proposal()]));
    openForm();
    fireEvent.click(screen.getByRole("button", { name: "Open practice" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The practice was not opened. Try again.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Open practice" }));
    await screen.findByRole("status");
    const [first, second] = mocks.post.mock.calls.map((c) => c[1].request_id);
    expect(second).toBe(first);
    fireEvent.click(button(`Open: ${LABEL}`));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    fireEvent.click(button(`Open: ${LABEL}`));
    mocks.post.mockResolvedValue(created);
    fireEvent.click(screen.getByRole("button", { name: "Open practice" }));
    await waitFor(() => expect(mocks.post).toHaveBeenCalledTimes(3));
    expect(mocks.post.mock.calls[2][1].request_id).not.toBe(first);
  });

  it.each([
    [
      "period_already_claimed with a holder",
      conflict(
        "period_already_claimed",
        "Another practice already holds this period.",
        {
          holder: { practice_id: 77 },
        },
      ),
      "Another practice already holds this period.",
      true,
    ],
    [
      "company_inactive",
      conflict("company_inactive"),
      "This company is inactive: nothing can be opened for it.",
      true,
    ],
    [
      "company_not_linked",
      conflict("company_not_linked", "Not linked."),
      "Not linked.",
      true,
    ],
    ...(
      [
        "type_not_claimer",
        "type_retired",
        "duty_not_found",
        "period_unit_mismatch",
        "company_not_found",
      ] as const
    ).map(
      (code) =>
        [
          code,
          conflict(code, `The API says ${code}.`),
          `The API says ${code}.`,
          true,
        ] as [string, Error, string, boolean],
    ),
    [
      "a 404 practice type string",
      refusal(404, "Practice type 'x' not found or retired"),
      "Practice type 'x' not found or retired",
      true,
    ],
    [
      "assignee_not_allowed",
      conflict("assignee_not_allowed"),
      "Assign the proposal's consultant or an active member of the tax team.",
      false,
    ],
    [
      "a 404",
      refusal(404, "Not found"),
      "This proposal is no longer on your desk.",
      true,
    ],
    [
      "a 422",
      refusal(422, [{ msg: "bad" }]),
      "The practice was not opened. Try again.",
      false,
    ],
    [
      "a 500",
      refusal(500, "boom"),
      "The practice was not opened. Try again.",
      false,
    ],
    [
      "a network error",
      new Error("offline"),
      "The practice was not opened. Try again.",
      false,
    ],
  ])(
    "shows the refusal inside the editor: %s",
    async (_n, err, words, rereads) => {
      mocks.post.mockRejectedValue(err);
      await drawn(body([proposal()]));
      openForm();
      fireEvent.click(screen.getByRole("button", { name: "Open practice" }));
      expect(await screen.findByRole("alert")).toHaveTextContent(words);
      await waitFor(() =>
        expect(mocks.get).toHaveBeenCalledTimes(rereads ? 2 : 1),
      );
      if (rereads) {
        expect(screen.queryByRole("alert")).not.toBeNull();
      }
      expect(mocks.get).toHaveBeenCalledTimes(rereads ? 2 : 1);
    },
  );

  it("links the holder, and never writes #undefined without one", async () => {
    mocks.post.mockRejectedValueOnce(
      conflict("period_already_claimed", "Held.", {
        holder: { practice_id: 77 },
      }),
    );
    await drawn(body([proposal()]));
    openForm();
    fireEvent.click(screen.getByRole("button", { name: "Open practice" }));
    expect(
      await screen.findByRole("link", { name: /Held by practice #77/ }),
    ).toHaveAttribute("href", "/process/77");
    mocks.post.mockRejectedValueOnce(
      conflict("period_already_claimed", "Held."),
    );
    fireEvent.click(screen.getByRole("button", { name: "Open practice" }));
    await waitFor(() =>
      expect(screen.queryByRole("link", { name: /Held by/ })).toBeNull(),
    );
    expect(screen.getByRole("alert")).not.toHaveTextContent("undefined");
  });

  it("keeps the choices on assignee_not_allowed", async () => {
    mocks.roster.mockReturnValue({
      data: [member("other@example.test", "Other Member")],
    });
    mocks.post.mockRejectedValue(conflict("assignee_not_allowed"));
    await drawn(body([proposal()]));
    openForm();
    fireEvent.change(screen.getByLabelText("Assign to"), {
      target: { value: "other@example.test" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Open practice" }));
    await screen.findByRole("alert");
    expect(screen.getByLabelText("Assign to")).toHaveValue(
      "other@example.test",
    );
    expect(screen.getByLabelText("Client")).toHaveValue("3");
    expect(mocks.get).toHaveBeenCalledTimes(1);
  });

  it("makes a new request id after request_id_reused", async () => {
    mocks.post
      .mockRejectedValueOnce(conflict("request_id_reused"))
      .mockResolvedValue(created);
    await drawn(body([proposal()]));
    openForm();
    fireEvent.click(screen.getByRole("button", { name: "Open practice" }));
    await screen.findByRole("alert");
    fireEvent.click(screen.getByRole("button", { name: "Open practice" }));
    await screen.findByRole("status");
    const [first, second] = mocks.post.mock.calls.map((c) => c[1].request_id);
    expect(second).not.toBe(first);
  });

  it("reads again when a 201 body fails its parser", async () => {
    mocks.post.mockResolvedValue({ already: false });
    await drawn(body([proposal()]));
    openForm();
    fireEvent.click(screen.getByRole("button", { name: "Open practice" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The practice was not opened",
    );
    await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(2));
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("sends one request on two fast clicks, and disables every action meanwhile", async () => {
    let release: (v: unknown) => void = () => {};
    mocks.post.mockReturnValue(new Promise((r) => (release = r)));
    await drawn(body([proposal({ add_to: { practice_id: 31 } })]), true);
    openForm();
    const submit = screen.getByRole("button", { name: "Open practice" });
    fireEvent.click(submit);
    fireEvent.click(submit);
    expect(mocks.post).toHaveBeenCalledTimes(1);
    expect(button(`Add to #31: ${LABEL}`)).toBeDisabled();
    expect(button(`Not needed: ${LABEL}`)).toBeDisabled();
    await act(async () => release(created));
    await screen.findByRole("status");
  });

  it("closes on Escape, returns the focus to its button, and sends nothing", async () => {
    await drawn(body([proposal()]));
    const opener = button(`Open: ${LABEL}`);
    openForm();
    fireEvent.keyDown(screen.getByLabelText("Client"), { key: "Escape" });
    expect(screen.queryByRole("form")).toBeNull();
    expect(opener).toHaveFocus();
    expect(mocks.post).not.toHaveBeenCalled();
  });

  it("opens one editor at a time", async () => {
    await drawn(body([proposal(), proposal({ company_id: 8 })]));
    fireEvent.click(within(row(0)).getByRole("button", { name: /^Open:/ }));
    fireEvent.click(
      within(row(1)).getByRole("button", { name: /^Not needed/ }),
    );
    expect(screen.getAllByRole("form")).toHaveLength(1);
  });
});

describe("Not needed", () => {
  const form = () => {
    fireEvent.click(button(`Not needed: ${LABEL}`));
    return screen.getByRole("form", { name: `Not needed ${LABEL}` });
  };
  const type = (text: string) =>
    fireEvent.change(screen.getByLabelText("Reason"), {
      target: { value: text },
    });

  it("needs a reason, counts it, and says what will happen", async () => {
    await drawn(body([proposal()]));
    form();
    const save = screen.getByRole("button", { name: "Save" });
    expect(save).toBeDisabled();
    type("   ");
    expect(save).toBeDisabled();
    type(" no payroll ");
    expect(save).toBeEnabled();
    expect(screen.getByText("12/500")).toBeInTheDocument();
    expect(screen.getByLabelText("Reason")).toHaveAttribute("maxLength", "500");
    expect(screen.getByLabelText("Reason")).toHaveAccessibleDescription(
      "12/500",
    );
    expect(
      screen.getByText(
        "December 2026 of Monthly tax will not be proposed again for Example One Ltd.",
      ),
    ).toBeInTheDocument();
  });

  it("sends the exact body with the trimmed reason, then reads again", async () => {
    mocks.post.mockResolvedValue({ id: 5, already: false });
    await drawn(body([proposal()]));
    form();
    type(" no payroll ");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(mocks.success).toHaveBeenCalled());
    expect(mocks.post).toHaveBeenCalledWith("/api/crm/duties/decisions", {
      company_id: 7,
      duty_key: "monthly_tax",
      period_key: "2026-12",
      decision: "not_needed",
      reason: "no payroll",
      request_id: "00000000-0000-4000-8000-000000000001",
    });
    expect(mocks.success).toHaveBeenCalledWith(
      `Not needed: ${TITLE}`,
      expect.anything(),
    );
    await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(2));
    expect(screen.queryByRole("form")).toBeNull();
  });

  it.each([
    [
      "a 404",
      refusal(404, "Not found"),
      "This proposal is no longer on your desk.",
    ],
    ["a 409", conflict("duty_not_found", "No such duty."), "No such duty."],
    [
      "a 500",
      refusal(500, "boom"),
      "The decision was not recorded. Try again.",
    ],
  ])("shows %s inside the editor", async (_n, err, words) => {
    mocks.post.mockRejectedValue(err);
    await drawn(body([proposal()]));
    form();
    type("reason");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(words);
    expect(screen.getByRole("form")).toBeInTheDocument();
  });

  it("sends one request on two fast clicks", async () => {
    mocks.post.mockReturnValue(new Promise(() => {}));
    await drawn(body([proposal()]));
    form();
    type("reason");
    const save = screen.getByRole("button", { name: "Save" });
    fireEvent.click(save);
    fireEvent.click(save);
    expect(mocks.post).toHaveBeenCalledTimes(1);
  });
});

describe("Add to and Set the period", () => {
  const url = "/api/crm/practices/31/periods";
  const put = { duty_key: "monthly_tax", period_key: "2026-12", company_id: 7 };

  it("puts the proposal's own period, then reads again", async () => {
    mocks.put.mockResolvedValue({ periods: [] });
    await drawn(body([proposal({ add_to: { practice_id: 31 } })]));
    fireEvent.click(button(`Add to #31: ${LABEL}`));
    await waitFor(() =>
      expect(mocks.success).toHaveBeenCalledWith("Period set on practice #31", {
        description: TITLE,
      }),
    );
    expect(mocks.put).toHaveBeenCalledWith(url, put);
    await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(2));
  });

  it("sets the period of an unlabelled practice the same way", async () => {
    mocks.put.mockResolvedValue({});
    await drawn(body([proposal({ set_period_of: [{ practice_id: 31 }] })]));
    fireEvent.click(button(`Set the period of #31: ${LABEL}`));
    await waitFor(() => expect(mocks.put).toHaveBeenCalledWith(url, put));
  });

  it("toasts the refusal and links the holder under the row", async () => {
    mocks.put.mockRejectedValue(
      conflict(
        "period_already_claimed",
        "Another practice already holds this period.",
        {
          holder: { practice_id: 77 },
        },
      ),
    );
    await drawn(body([proposal({ add_to: { practice_id: 31 } })]));
    fireEvent.click(button(`Add to #31: ${LABEL}`));
    await waitFor(() =>
      expect(mocks.error).toHaveBeenCalledWith(
        "Another practice already holds this period.",
      ),
    );
    expect(
      await screen.findByRole("link", { name: /Held by practice #77/ }),
    ).toHaveAttribute("href", "/process/77");
    expect(mocks.get).toHaveBeenCalledTimes(2);
  });

  it("toasts a 403 without reading again, and re-reads on practice_closed", async () => {
    mocks.put.mockRejectedValueOnce(
      refusal(
        403,
        "You don't have permission to change the periods of this practice",
      ),
    );
    await drawn(body([proposal({ add_to: { practice_id: 31 } })]));
    fireEvent.click(button(`Add to #31: ${LABEL}`));
    await waitFor(() => expect(mocks.error).toHaveBeenCalledTimes(1));
    expect(mocks.error).toHaveBeenCalledWith(
      "You don't have permission to change the periods of this practice",
    );
    expect(mocks.get).toHaveBeenCalledTimes(1);
    mocks.put.mockRejectedValueOnce(
      conflict("practice_closed", "The practice is closed."),
    );
    fireEvent.click(button(`Add to #31: ${LABEL}`));
    await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(2));
  });

  it("says the period was not set on a 500", async () => {
    mocks.put.mockRejectedValue(refusal(500, "boom"));
    await drawn(body([proposal({ add_to: { practice_id: 31 } })]));
    fireEvent.click(button(`Add to #31: ${LABEL}`));
    await waitFor(() =>
      expect(mocks.error).toHaveBeenCalledWith(
        "The period was not set. Try again.",
      ),
    );
  });

  it("sends one request on two fast clicks", async () => {
    mocks.put.mockReturnValue(new Promise(() => {}));
    await drawn(body([proposal({ add_to: { practice_id: 31 } })]), true);
    const add = button(`Add to #31: ${LABEL}`);
    fireEvent.click(add);
    fireEvent.click(add);
    expect(mocks.put).toHaveBeenCalledTimes(1);
  });
});

describe("regressions", () => {
  it("does not retry a 404 though retries are on, and retries a 500", async () => {
    mocks.get.mockRejectedValue(refusal(404, "Not found"));
    const first = ui(false, 2);
    await new Promise((r) => setTimeout(r, 50));
    expect(mocks.get).toHaveBeenCalledTimes(1);
    first.unmount();
    mocks.get.mockReset();
    mocks.get.mockRejectedValue(refusal(500, "boom"));
    ui(false, 1);
    await screen.findByRole("alert");
    expect(mocks.get).toHaveBeenCalledTimes(2);
  });

  it("finishes an Open that was in flight when a read empties the section", async () => {
    let release: (v: unknown) => void = () => {};
    mocks.post.mockReturnValue(new Promise((r) => (release = r)));
    await drawn(body([proposal()]));
    fireEvent.click(button(`Open: ${LABEL}`));
    fireEvent.click(screen.getByRole("button", { name: "Open practice" }));
    mocks.get.mockResolvedValue(body([]));
    await act(async () => {
      await lastClient.invalidateQueries();
    });
    await waitFor(() =>
      expect(screen.queryByTestId("due-proposal")).toBeNull(),
    );
    const reads = mocks.get.mock.calls.length;
    await act(async () =>
      release({ practice_id: 41, already: false, assigned_to: null }),
    );
    expect(mocks.success).toHaveBeenCalledWith("Practice #41 opened", {
      description: TITLE,
    });
    await waitFor(() => expect(mocks.get.mock.calls.length).toBe(reads + 1));
  });

  it("puts the focus on the heading when a set period removes the focused row", async () => {
    mocks.put.mockResolvedValue({});
    await drawn(
      body([
        proposal({ add_to: { practice_id: 31 } }),
        proposal({ company_id: 8 }),
      ]),
    );
    const add = button(`Add to #31: ${LABEL}`);
    add.focus();
    mocks.get.mockResolvedValue(body([proposal({ company_id: 8 })]));
    fireEvent.click(add);
    await waitFor(() =>
      expect(
        screen.getByRole("heading", { name: "Due this period" }),
      ).toHaveFocus(),
    );
  });

  it("drops the holder link at the next read after the refusal's own", async () => {
    mocks.put.mockRejectedValue(
      conflict("period_already_claimed", "Held.", {
        holder: { practice_id: 77 },
      }),
    );
    await drawn(body([proposal({ add_to: { practice_id: 31 } })]));
    fireEvent.click(button(`Add to #31: ${LABEL}`));
    await screen.findByRole("link", { name: /Held by practice #77/ });
    await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(2));
    await act(async () => {
      await lastClient.invalidateQueries();
    });
    await waitFor(() =>
      expect(screen.queryByRole("link", { name: /Held by/ })).toBeNull(),
    );
  });

  it("reads the backend's string rule ids, and refuses a malformed date without throwing", async () => {
    await drawn(body([proposal()]));
    expect(row()).toHaveTextContent("Monthly return · 15 Jan 2027");
    cleanup();
    mocks.get.mockResolvedValue({ ...body([proposal()]), as_of: "not-a-day" });
    ui();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "What is due could not be read.",
    );
  });
});

describe("lifetime", () => {
  it("sets no state and says nothing when unmounted during a write", async () => {
    let release: (v: unknown) => void = () => {};
    mocks.put.mockReturnValue(new Promise((r) => (release = r)));
    mocks.get.mockResolvedValue(
      body([proposal({ add_to: { practice_id: 31 } })]),
    );
    const view = ui(true);
    await screen.findAllByTestId("due-proposal");
    fireEvent.click(button(`Add to #31: ${LABEL}`));
    view.unmount();
    await act(async () => release({}));
    expect(mocks.success).not.toHaveBeenCalled();
    expect(mocks.get).toHaveBeenCalledTimes(1);
  });

  it("describes the summary and the buttons by their proposal", async () => {
    await drawn(body([proposal()]));
    expect(screen.getByText("Dates (1)")).toHaveAccessibleName(
      `Dates (1): ${LABEL}`,
    );
    expect(button(`Open: ${LABEL}`)).toBeInTheDocument();
  });
});

describe("follow-ups of the B3-7 signer", () => {
  it("says the read failed when a refresh fails after a read with no proposal, and Retry clears it", async () => {
    mocks.get.mockResolvedValue(body([]));
    ui();
    await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(1));
    await act(async () => {});
    expect(screen.queryByRole("alert")).toBeNull();
    mocks.get.mockRejectedValue(new Error("offline"));
    await act(async () => {
      await lastClient.invalidateQueries();
    });
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "What is due could not be read.",
    );
    expect(
      screen.getByRole("heading", { name: "Due this period" }),
    ).toBeInTheDocument();
    mocks.get.mockResolvedValue(body([]));
    fireEvent.click(button("Retry"));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
  });

  it("says nothing when a refresh fails after a 404 (no grant)", async () => {
    mocks.get.mockRejectedValue(refusal(404, "Not found"));
    const view = ui();
    await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(1));
    await act(async () => {});
    mocks.get.mockRejectedValue(new Error("offline"));
    await act(async () => {
      await lastClient.invalidateQueries();
    });
    expect(view.container).toBeEmptyDOMElement();
  });

  it("gives every button the copper focus ring", async () => {
    await drawn(body([proposal({ add_to: { practice_id: 31 } })]));
    const buttons = screen.getAllByRole("button");
    expect(buttons.length).toBeGreaterThan(1);
    for (const b of buttons) {
      expect(b).toHaveClass(
        "focus-visible:ring-2",
        "focus-visible:ring-[var(--bz-copper)]",
      );
    }
  });

  it("lets a write's re-read cancel an older read still in flight", async () => {
    const other = proposal({
      period_key: "2026-11",
      title: "Monthly tax · November 2026",
    });
    await drawn(body([proposal(), other]));
    let late: (v: unknown) => void = () => {};
    mocks.get.mockReturnValueOnce(new Promise((r) => (late = r)));
    void lastClient.invalidateQueries();
    await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(2));
    mocks.post.mockResolvedValue({ id: 5, already: false });
    mocks.get.mockResolvedValue(body([other]));
    fireEvent.click(button(`Not needed: ${LABEL}`));
    fireEvent.change(screen.getByLabelText("Reason"), {
      target: { value: "no payroll" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(3));
    await waitFor(() =>
      expect(screen.getAllByTestId("due-proposal")).toHaveLength(1),
    );
    await act(async () => late(body([proposal(), other])));
    expect(screen.getAllByTestId("due-proposal")).toHaveLength(1);
    expect(mocks.get).toHaveBeenCalledTimes(3);
  });
});
