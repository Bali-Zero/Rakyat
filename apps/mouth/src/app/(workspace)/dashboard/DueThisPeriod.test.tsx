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
  vi.resetAllMocks();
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
      `Stop from here: ${LABEL}`,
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

  it("never draws Resume, even with a stopped key in the read", async () => {
    const desk = {
      ...body([proposal()]),
      stopped: [
        { company_id: 7, duty_key: "monthly_tax", stopped_from: "2027-01" },
      ],
    };
    await drawn(desk);
    expect(screen.queryByRole("button", { name: /Resume/ })).toBeNull();
    const names = within(row())
      .getAllByRole("button")
      .map((b) => b.textContent);
    expect(names).toEqual(["Open", "Not needed", "Stop from here"]);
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

describe("Stop from here", () => {
  const OCT = proposal({
    period_key: "2026-10",
    title: "Monthly tax · October 2026",
    period_label: "October 2026",
    earlier_without_practice: 2,
  });
  const NOV = proposal({
    period_key: "2026-11",
    title: "Monthly tax · November 2026",
    period_label: "November 2026",
    earlier_without_practice: 2,
  });
  const DEC = proposal({ earlier_without_practice: 2 });
  const NOV_LABEL = "Monthly tax · November 2026 · Example One Ltd";
  const stopButton = (label = LABEL) => button(`Stop from here: ${label}`);
  const form = (label = LABEL) => {
    fireEvent.click(stopButton(label));
    return screen.getByRole("form", { name: `Stop from here ${label}` });
  };
  const type = (text: string) =>
    fireEvent.change(screen.getByLabelText("Reason"), {
      target: { value: text },
    });
  const confirm = (period = "December 2026") =>
    fireEvent.click(
      screen.getByRole("button", { name: `Stop from ${period}` }),
    );
  const recorded = { id: 5, already: false };
  const without = (...rows: unknown[]) => body(rows);
  /** The check read answers `check`; every other read answers `desk`. */
  const serve = (desk: unknown, check: unknown = desk) =>
    mocks.get.mockImplementation((url: string) =>
      url.includes("company_id=")
        ? typeof check === "function"
          ? (check as () => unknown)()
          : Promise.resolve(check)
        : Promise.resolve(desk),
    );

  it("offers Stop from here on every row with a linked client, named by its proposal", async () => {
    await drawn(body([DEC, NOV, OCT]));
    expect(
      screen.getAllByRole("button", { name: /^Stop from here:/ }),
    ).toHaveLength(3);
    for (const month of ["October", "November", "December"]) {
      const b = stopButton(`Monthly tax · ${month} 2026 · Example One Ltd`);
      expect(b).toHaveTextContent("Stop from here");
      expect(b.className).toContain("min-h-11");
      expect(b.className).toContain("focus-visible:ring-2");
    }
  });

  it("offers no Stop on a row whose company has no linked client, and says why", async () => {
    await drawn(
      body([
        proposal({ clients: [], client_id: null }),
        proposal({ company_id: 8, company_name: "Example Two Ltd" }),
      ]),
    );
    expect(
      within(row(0)).queryByRole("button", { name: /Stop from here/ }),
    ).toBeNull();
    expect(row(0)).toHaveTextContent(
      "Link a client to this company to stop this duty.",
    );
    expect(
      within(row(1)).getByRole("button", { name: /Stop from here/ }),
    ).toBeInTheDocument();
    expect(row(1)).not.toHaveTextContent("Link a client");
  });

  it("opens one editor that writes out the consequence and needs a reason", async () => {
    await drawn(body([proposal()]));
    fireEvent.click(button(`Not needed: ${LABEL}`));
    expect(
      screen.getByRole("form", { name: `Not needed ${LABEL}` }),
    ).toBeInTheDocument();
    form();
    expect(screen.getAllByRole("form")).toHaveLength(1);
    expect(
      screen.getByText(
        "Monthly tax of Example One Ltd will no longer be proposed from December 2026 on: this row and every later period leave the desk.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "The stop is shown on the Tax tab of Example Client, where Resume undoes it. No practice is opened or cancelled, and no one is notified.",
      ),
    ).toBeInTheDocument();
    const field = screen.getByLabelText("Reason");
    expect(field).toHaveFocus();
    const go = screen.getByRole("button", { name: "Stop from December 2026" });
    expect(go).toBeDisabled();
    type("   ");
    expect(go).toBeDisabled();
    type("a");
    expect(go).toBeEnabled();
    type(" ".repeat(10) + "x".repeat(490));
    expect(go).toBeEnabled();
    expect(screen.getByText("500/500")).toBeInTheDocument();
    expect(field).toHaveAccessibleDescription(
      /will no longer be proposed.*Tax tab of Example Client.*500\/500/,
    );
  });

  it("names the rows that stay and the periods that take their place", async () => {
    await drawn(body([DEC, NOV, OCT]));
    form(NOV_LABEL);
    expect(
      screen.getByText(
        "October 2026 stays on the desk. 2 earlier periods without a practice will take their place.",
      ),
    ).toBeInTheDocument();
    cleanup();
    await drawn(body([DEC, NOV, OCT]));
    form("Monthly tax · October 2026 · Example One Ltd");
    expect(screen.getByRole("form")).not.toHaveTextContent("stays on the desk");
    expect(screen.getByRole("form")).toHaveTextContent(
      "2 earlier periods without a practice will take their place.",
    );
    cleanup();
    await drawn(body([proposal({ earlier_without_practice: 0 })]));
    form();
    expect(screen.getByRole("form")).not.toHaveTextContent("earlier period");
    expect(screen.getByRole("form")).not.toHaveTextContent("stays");
    cleanup();
    await drawn(
      body([
        proposal({
          client_id: null,
          clients: [
            { client_id: 4, client_name: null },
            { client_id: 5, client_name: "Example Other" },
          ],
          earlier_without_practice: 1,
        }),
      ]),
    );
    form();
    expect(screen.getByRole("form")).toHaveTextContent(
      "1 earlier period without a practice will take its place.",
    );
    expect(screen.getByRole("form")).toHaveTextContent("Tax tab of Client #4");
  });

  it("checks the company's proposals, then sends the exact body with the trimmed reason", async () => {
    mocks.post.mockResolvedValue(recorded);
    await drawn(body([DEC, NOV, OCT]));
    form(NOV_LABEL);
    type("  ended the engagement ");
    confirm("November 2026");
    await waitFor(() => expect(mocks.success).toHaveBeenCalled());
    expect(mocks.get).toHaveBeenCalledWith("/api/crm/duties/due?company_id=7");
    expect(mocks.post).toHaveBeenCalledTimes(1);
    expect(mocks.post).toHaveBeenCalledWith("/api/crm/duties/decisions", {
      company_id: 7,
      duty_key: "monthly_tax",
      period_key: "2026-11",
      decision: "stop_from",
      reason: "ended the engagement",
      request_id: "00000000-0000-4000-8000-000000000001",
    });
    const checkOrder = mocks.get.mock.invocationCallOrder[1];
    expect(checkOrder).toBeLessThan(mocks.post.mock.invocationCallOrder[0]);
  });

  it.each([
    ["a 201", () => mocks.post.mockResolvedValue(recorded)],
    [
      "a 200 replay",
      () => mocks.post.mockResolvedValue({ id: 5, already: true }),
    ],
    ["a 2xx with no usable body", () => mocks.post.mockResolvedValue({})],
  ])(
    "after %s: toast, status line with the Tax tab link, one re-read",
    async (_n, arm) => {
      arm();
      await drawn(body([proposal({ add_to: { practice_id: 31 } }), NOV, OCT]));
      form(NOV_LABEL);
      type("reason");
      serve(
        without(OCT),
        body([proposal({ add_to: { practice_id: 31 } }), NOV, OCT]),
      );
      confirm("November 2026");
      await waitFor(() => expect(mocks.success).toHaveBeenCalled());
      expect(mocks.success).toHaveBeenCalledWith(
        "Stopped from November 2026: Monthly tax",
        { description: "Example One Ltd" },
      );
      const status = await screen.findByRole("status");
      expect(status).toHaveTextContent(
        "Stopped: Monthly tax of Example One Ltd from November 2026.",
      );
      const link = within(status).getByRole("link", {
        name: "Tax tab of Example Client",
      });
      expect(link).toHaveAttribute("href", "/clients/3?tab=tax");
      await waitFor(() => expect(link).toHaveFocus());
      await waitFor(() =>
        expect(screen.getAllByTestId("due-proposal")).toHaveLength(1),
      );
      expect(mocks.get).toHaveBeenCalledTimes(3);
      expect(mocks.post).toHaveBeenCalledTimes(1);
      expect(screen.queryByRole("form")).toBeNull();
    },
  );

  it("replaces an Open status line with a stop line", async () => {
    mocks.post
      .mockResolvedValueOnce({
        practice_id: 41,
        already: false,
        assigned_to: null,
      })
      .mockResolvedValueOnce(recorded);
    await drawn(body([DEC, NOV]));
    fireEvent.click(button(`Open: ${LABEL}`));
    fireEvent.click(screen.getByRole("button", { name: "Open practice" }));
    await screen.findByRole("link", { name: /Go to practice #41/ });
    form(NOV_LABEL);
    type("r");
    confirm("November 2026");
    await screen.findByRole("link", { name: "Tax tab of Example Client" });
    expect(screen.getAllByRole("status")).toHaveLength(1);
    expect(screen.queryByRole("link", { name: /Go to practice/ })).toBeNull();
  });

  it("sends nothing when the proposal left the company's read meanwhile", async () => {
    await drawn(body([DEC, NOV]));
    serve(body([DEC, NOV]), without(DEC));
    form(NOV_LABEL);
    type("r");
    confirm("November 2026");
    const status = await screen.findByRole("status");
    expect(status).toHaveTextContent(
      `${NOV_LABEL} is no longer on your desk. Nothing was stopped.`,
    );
    expect(within(status).queryByRole("link")).toBeNull();
    expect(mocks.post).not.toHaveBeenCalled();
    await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(3));
    await waitFor(() =>
      expect(
        screen.getByRole("heading", { name: "Due this period" }),
      ).toHaveFocus(),
    );
  });

  it.each([
    ["a 500", () => Promise.reject(refusal(500, "boom"))],
    ["a body the parser refuses", () => Promise.resolve({ proposals: "x" })],
  ])("sends nothing when the company's read fails (%s)", async (_n, fail) => {
    await drawn(body([DEC]));
    serve(body([DEC]), fail);
    form();
    type("my reason");
    confirm();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The desk could not be checked, so nothing was stopped. Try again.",
    );
    expect(mocks.post).not.toHaveBeenCalled();
    expect(mocks.get).toHaveBeenCalledTimes(2);
    expect(screen.getByLabelText("Reason")).toHaveValue("my reason");
  });

  it("answers a 404 check with the gone sentence and one re-read", async () => {
    await drawn(body([DEC]));
    serve(body([DEC]), () => Promise.reject(refusal(404, "Not found")));
    form();
    type("r");
    confirm();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This proposal is no longer on your desk.",
    );
    expect(mocks.post).not.toHaveBeenCalled();
    await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(3));
  });

  it.each([
    [
      "a 404",
      refusal(404, "Not found"),
      "This proposal is no longer on your desk.",
      true,
    ],
    [
      "a 409 company_not_found",
      conflict("company_not_found", "No such company."),
      "No such company.",
      true,
    ],
    [
      "a 409 duty_not_found",
      conflict("duty_not_found", "No such duty."),
      "No such duty.",
      true,
    ],
    [
      "a 422",
      refusal(422, [{ msg: "x" }]),
      "The reason must be 1 to 500 characters.",
      false,
    ],
    ["a 403", refusal(403, "CSRF failed"), "CSRF failed", false],
  ])("maps %s into the editor", async (_n, err, words, rereads) => {
    mocks.post.mockRejectedValue(err);
    await drawn(body([DEC]));
    form();
    type("keep me");
    confirm();
    expect(await screen.findByRole("alert")).toHaveTextContent(words);
    expect(screen.getByRole("form")).toBeInTheDocument();
    expect(screen.getByLabelText("Reason")).toHaveValue("keep me");
    expect(mocks.success).not.toHaveBeenCalled();
    await new Promise((r) => setTimeout(r, 20));
    expect(mocks.get).toHaveBeenCalledTimes(rereads ? 3 : 2);
  });

  it("makes a new id after request_id_reused", async () => {
    mocks.post.mockRejectedValueOnce(conflict("request_id_reused", "Id used."));
    mocks.post.mockResolvedValue(recorded);
    await drawn(body([DEC]));
    form();
    type("r");
    confirm();
    expect(await screen.findByRole("alert")).toHaveTextContent("Id used.");
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: /Stop from December/ }),
      ).toBeEnabled(),
    );
    confirm();
    await waitFor(() => expect(mocks.post).toHaveBeenCalledTimes(2));
    expect(mocks.post.mock.calls[0][1].request_id).toBe(
      "00000000-0000-4000-8000-000000000001",
    );
    expect(mocks.post.mock.calls[1][1].request_id).not.toBe(
      mocks.post.mock.calls[0][1].request_id,
    );
  });

  it.each([
    ["a 500", () => refusal(500, "boom")],
    ["status 0", () => new ApiError("net", 0)],
    ["a timeout", () => new Error("Request timeout")],
  ])(
    "keeps the id and skips the check on a retry after %s",
    async (_n, fail) => {
      mocks.post.mockRejectedValueOnce(fail());
      mocks.post.mockResolvedValue({ id: 5, already: true });
      await drawn(body([DEC]));
      form();
      type("r");
      confirm();
      expect(await screen.findByRole("alert")).toHaveTextContent(
        "The stop could not be confirmed. Try again: it is never recorded twice.",
      );
      const reads = mocks.get.mock.calls.length;
      expect(reads).toBe(2);
      await waitFor(() =>
        expect(
          screen.getByRole("button", { name: /Stop from December/ }),
        ).toBeEnabled(),
      );
      confirm();
      await waitFor(() => expect(mocks.success).toHaveBeenCalled());
      expect(mocks.post).toHaveBeenCalledTimes(2);
      expect(mocks.post.mock.calls[1][1].request_id).toBe(
        mocks.post.mock.calls[0][1].request_id,
      );
      await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(3));
      expect(
        mocks.get.mock.calls.filter(([u]) => String(u).includes("company_id=")),
      ).toHaveLength(1);
    },
  );

  it("makes a new id and checks again after Cancel and reopen", async () => {
    mocks.post.mockRejectedValueOnce(refusal(500, "boom"));
    mocks.post.mockResolvedValue(recorded);
    await drawn(body([DEC]));
    form();
    type("r");
    confirm();
    await screen.findByRole("alert");
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    form();
    type("r");
    confirm();
    await waitFor(() => expect(mocks.success).toHaveBeenCalled());
    expect(mocks.post.mock.calls[1][1].request_id).not.toBe(
      mocks.post.mock.calls[0][1].request_id,
    );
    expect(
      mocks.get.mock.calls.filter(([u]) => String(u).includes("company_id=")),
    ).toHaveLength(2);
  });

  it("sends one check and one request on two fast clicks, every action disabled meanwhile", async () => {
    let release: (v: unknown) => void = () => {};
    await drawn(body([DEC, NOV]));
    serve(body([DEC, NOV]), () => new Promise((r) => (release = r)));
    form();
    type("r");
    const go = screen.getByRole("button", { name: "Stop from December 2026" });
    fireEvent.click(go);
    fireEvent.click(go);
    for (const b of screen.getAllByRole("button")) expect(b).toBeDisabled();
    mocks.post.mockReturnValue(new Promise(() => {}));
    await act(async () => release(body([DEC, NOV])));
    expect(
      mocks.get.mock.calls.filter(([u]) => String(u).includes("company_id=")),
    ).toHaveLength(1);
    expect(mocks.post).toHaveBeenCalledTimes(1);
  });

  it("sends no request and says nothing when unmounted during the check", async () => {
    let release: (v: unknown) => void = () => {};
    mocks.get.mockResolvedValue(body([DEC]));
    const view = ui(false);
    await screen.findAllByTestId("due-proposal");
    serve(body([DEC]), () => new Promise((r) => (release = r)));
    form();
    type("r");
    confirm();
    view.unmount();
    await act(async () => release(body([DEC])));
    expect(mocks.post).not.toHaveBeenCalled();
    expect(mocks.success).not.toHaveBeenCalled();
  });

  it("says nothing when unmounted during the request", async () => {
    let release: (v: unknown) => void = () => {};
    mocks.post.mockReturnValue(new Promise((r) => (release = r)));
    mocks.get.mockResolvedValue(body([DEC]));
    const view = ui(false);
    await screen.findAllByTestId("due-proposal");
    form();
    type("r");
    confirm();
    await waitFor(() => expect(mocks.post).toHaveBeenCalled());
    view.unmount();
    await act(async () => release(recorded));
    expect(mocks.success).not.toHaveBeenCalled();
    expect(mocks.error).not.toHaveBeenCalled();
  });

  it("finishes a stop that was in flight when a read empties the section", async () => {
    let release: (v: unknown) => void = () => {};
    mocks.post.mockReturnValue(new Promise((r) => (release = r)));
    await drawn(body([DEC]));
    form();
    type("r");
    confirm();
    await waitFor(() => expect(mocks.post).toHaveBeenCalled());
    mocks.get.mockResolvedValue(body([]));
    await act(async () => {
      await lastClient.invalidateQueries();
    });
    await waitFor(() =>
      expect(screen.queryByTestId("due-proposal")).toBeNull(),
    );
    await act(async () => release(recorded));
    expect(mocks.success).toHaveBeenCalledWith(
      "Stopped from December 2026: Monthly tax",
      { description: "Example One Ltd" },
    );
  });

  it("closes on Escape and on Cancel, returns the focus to Stop from here, sends nothing", async () => {
    await drawn(body([DEC]));
    form();
    fireEvent.keyDown(screen.getByRole("form"), { key: "Escape" });
    expect(screen.queryByRole("form")).toBeNull();
    await waitFor(() => expect(stopButton()).toHaveFocus());
    form();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("form")).toBeNull();
    await waitFor(() => expect(stopButton()).toHaveFocus());
    expect(mocks.post).not.toHaveBeenCalled();
  });

  it("gives the focus back to Stop from here when Cancel lands in the task a refusal committed, before its effects ran", async () => {
    await drawn(body([DEC]), false);
    mocks.post.mockRejectedValue(refusal(500, "boom"));
    form();
    type("r");
    // Outside act the commit and its passive effects are separate tasks; a
    // mutation observer runs between them, which is where the person's click lands.
    const env = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean };
    const before = env.IS_REACT_ACT_ENVIRONMENT;
    env.IS_REACT_ACT_ENVIRONMENT = false;
    try {
      await new Promise<void>((done) => {
        const watch = new MutationObserver(() => {
          if (screen.queryByRole("alert") === null) return;
          watch.disconnect();
          fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
          done();
        });
        watch.observe(document.body, { childList: true, subtree: true });
        confirm();
      });
      await new Promise((r) => setTimeout(r, 50));
    } finally {
      env.IS_REACT_ACT_ENVIRONMENT = before;
    }
    expect(screen.queryByRole("form")).toBeNull();
    expect(stopButton()).toHaveFocus();
  });

  it("moves the focus once, and never from where the person has gone", async () => {
    await drawn(body([DEC]), false);
    form();
    const elsewhere = button(`Not needed: ${LABEL}`);
    // The person's focus leaves after the click handler ran, before React renders it.
    document.addEventListener("click", () => elsewhere.focus(), { once: true });
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("form")).toBeNull();
    expect(elsewhere).toHaveFocus();
    // The person lets go of the focus and an unrelated render follows: nothing moves it.
    act(() => elsewhere.blur());
    mocks.get.mockResolvedValue(body([{ ...DEC, overdue: true }]));
    await act(async () => {
      await lastClient.invalidateQueries();
      await new Promise((r) => setTimeout(r, 20));
    });
    expect(document.body).toHaveFocus();
    // A target is spent by its move: a later render does not move the focus again.
    form();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(stopButton()).toHaveFocus());
    act(() => stopButton().blur());
    mocks.get.mockResolvedValue(body([DEC]));
    await act(async () => {
      await lastClient.invalidateQueries();
      await new Promise((r) => setTimeout(r, 20));
    });
    expect(document.body).toHaveFocus();
  });

  it("does not hold the target of an accepted Stop when the focus rests outside the form", async () => {
    await drawn(body([DEC]), false);
    serve(body([DEC]));
    let release: (v: unknown) => void = () => {};
    mocks.post.mockReturnValue(new Promise((r) => (release = r)));
    form();
    type("r");
    confirm();
    await waitFor(() => expect(mocks.post).toHaveBeenCalledTimes(1));
    // The person goes to a control outside the form while the write runs.
    const outside = document.createElement("input");
    document.body.appendChild(outside);
    outside.focus();
    await act(async () => release(recorded));
    await waitFor(() => expect(mocks.success).toHaveBeenCalled());
    expect(screen.queryByRole("form")).toBeNull();
    expect(outside).toHaveFocus();
    act(() => outside.blur());
    outside.remove();
    mocks.get.mockResolvedValue(body([{ ...DEC, overdue: true }]));
    await act(async () => {
      await lastClient.invalidateQueries();
      await new Promise((r) => setTimeout(r, 20));
    });
    expect(document.body).toHaveFocus();
  });

  it("sends only not_needed and stop_from, never resume (source guard)", async () => {
    const { readFileSync } = await import("node:fs");
    const { join } = await import("node:path");
    const text = readFileSync(join(__dirname, "DueThisPeriod.tsx"), "utf8");
    const literals = [...text.matchAll(/decision:[^,;\n]*/g)].flatMap((m) =>
      [...m[0].matchAll(/"([a-z_]+)"/g)].map((q) => q[1]),
    );
    expect(new Set(literals)).toEqual(new Set(["not_needed", "stop_from"]));
    expect(text).not.toContain('"resume"');
    expect(text).not.toMatch(/crm\.api/);
  });

  it("gives the reason field the 420 px width only, in both editors", async () => {
    await drawn(body([DEC]));
    form();
    for (const cls of [screen.getByLabelText("Reason").className]) {
      expect(cls).toContain("max-w-[420px]");
      expect(cls).not.toContain("max-w-[320px]");
    }
    fireEvent.click(button(`Not needed: ${LABEL}`));
    const cls = screen.getByLabelText("Reason").className;
    expect(cls).toContain("max-w-[420px]");
    expect(cls).not.toContain("max-w-[320px]");
  });

  it("closes the Stop editor, and the desk stays, when a read finds the row with no client left", async () => {
    await drawn(body([DEC]));
    form();
    type("typed before the read");
    mocks.get.mockResolvedValue(
      body([
        proposal({ earlier_without_practice: 2, clients: [], client_id: null }),
      ]),
    );
    await act(async () => {
      await lastClient.invalidateQueries();
    });
    await waitFor(() =>
      expect(row(0)).toHaveTextContent(
        "Link a client to this company to stop this duty.",
      ),
    );
    expect(screen.getAllByTestId("due-proposal")).toHaveLength(1);
    expect(screen.queryByRole("form")).toBeNull();
    await waitFor(() =>
      expect(
        screen.getByRole("heading", { name: "Due this period" }),
      ).toHaveFocus(),
    );
    mocks.get.mockResolvedValue(body([DEC]));
    await act(async () => {
      await lastClient.invalidateQueries();
    });
    await waitFor(() => expect(stopButton()).toBeInTheDocument());
    expect(screen.queryByRole("form")).toBeNull();
    expect(mocks.post).not.toHaveBeenCalled();
  });

  it("says a stop that was in flight when a read emptied the row's clients, and the desk stays", async () => {
    await drawn(body([DEC]), false);
    serve(body([DEC]));
    let release: (v: unknown) => void = () => {};
    mocks.post.mockReturnValue(new Promise((r) => (release = r)));
    form();
    type("r");
    confirm();
    await waitFor(() => expect(mocks.post).toHaveBeenCalledTimes(1));
    serve(
      body([
        proposal({ earlier_without_practice: 2, clients: [], client_id: null }),
      ]),
      body([DEC]),
    );
    await act(async () => {
      await lastClient.invalidateQueries();
    });
    await waitFor(() =>
      expect(row(0)).toHaveTextContent(
        "Link a client to this company to stop this duty.",
      ),
    );
    expect(screen.queryByRole("form")).toBeNull();
    await act(async () => release(recorded));
    await waitFor(() => expect(mocks.success).toHaveBeenCalledTimes(1));
    expect(mocks.success).toHaveBeenCalledWith(
      "Stopped from December 2026: Monthly tax",
      { description: "Example One Ltd" },
    );
    expect(screen.getAllByTestId("due-proposal")).toHaveLength(1);
    const status = await screen.findByRole("status");
    expect(status).toHaveTextContent(
      "Stopped: Monthly tax of Example One Ltd from December 2026.",
    );
    await waitFor(() =>
      expect(
        within(status).getByRole("link", { name: "Tax tab of Example Client" }),
      ).toHaveFocus(),
    );
    expect(mocks.post).toHaveBeenCalledTimes(1);
  });

  it("keeps a Stop editor open when a read finds another company's row with no client", async () => {
    await drawn(
      body([
        DEC,
        proposal({
          company_id: 8,
          company_name: "Example Two Ltd",
          clients: [],
          client_id: null,
        }),
      ]),
    );
    form();
    type("still typing");
    await act(async () => {
      await lastClient.invalidateQueries();
    });
    await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(2));
    expect(
      screen.getByRole("form", { name: `Stop from here ${LABEL}` }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Reason")).toHaveValue("still typing");
  });

  it("keeps a Not needed editor open on a row with no client across a read", async () => {
    await drawn(body([proposal({ clients: [], client_id: null })]));
    fireEvent.click(button(`Not needed: ${LABEL}`));
    type("not needed here");
    await act(async () => {
      await lastClient.invalidateQueries();
    });
    await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(2));
    expect(
      screen.getByRole("form", { name: `Not needed ${LABEL}` }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Reason")).toHaveValue("not needed here");
  });

  it("opens Stop empty, with a new id, after a refused Not needed on the same row", async () => {
    mocks.post.mockRejectedValueOnce(refusal(500, "boom"));
    mocks.post.mockResolvedValueOnce(recorded);
    await drawn(body([DEC]));
    fireEvent.click(button(`Not needed: ${LABEL}`));
    type("the not needed reason");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The decision was not recorded. Try again.",
    );
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Save" })).toBeEnabled(),
    );
    form();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByLabelText("Reason")).toHaveValue("");
    type("the stop reason");
    confirm();
    await waitFor(() => expect(mocks.success).toHaveBeenCalled());
    const [first, second] = mocks.post.mock.calls.map(([, b]) => b);
    expect(first).toMatchObject({
      decision: "not_needed",
      reason: "the not needed reason",
    });
    expect(second).toMatchObject({
      decision: "stop_from",
      reason: "the stop reason",
    });
    expect(second.request_id).not.toBe(first.request_id);
  });

  it("opens Not needed empty, with a new id, after an unconfirmed Stop on the same row", async () => {
    mocks.post.mockRejectedValueOnce(refusal(500, "boom"));
    mocks.post.mockResolvedValueOnce(recorded);
    await drawn(body([DEC]));
    form();
    type("the stop reason");
    confirm();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The stop could not be confirmed. Try again: it is never recorded twice.",
    );
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: "Stop from December 2026" }),
      ).toBeEnabled(),
    );
    fireEvent.click(button(`Not needed: ${LABEL}`));
    expect(
      screen.getByRole("form", { name: `Not needed ${LABEL}` }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByLabelText("Reason")).toHaveValue("");
    type("the not needed reason");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(mocks.post).toHaveBeenCalledTimes(2));
    const [first, second] = mocks.post.mock.calls.map(([, b]) => b);
    expect(first.decision).toBe("stop_from");
    expect(second).toMatchObject({
      decision: "not_needed",
      reason: "the not needed reason",
    });
    expect(second.request_id).not.toBe(first.request_id);
  });

  it("stops a second company's row with that company's check, body, words and client", async () => {
    mocks.post.mockResolvedValue(recorded);
    const OTHER = proposal({
      company_id: 8,
      company_name: "Example Two Ltd",
      client_id: 4,
      clients: [{ client_id: 4, client_name: "Example Second Client" }],
      period_key: "2026-11",
      title: "Monthly tax · November 2026",
      period_label: "November 2026",
    });
    const OTHER_LABEL = "Monthly tax · November 2026 · Example Two Ltd";
    await drawn(body([DEC, NOV, OCT, OTHER]));
    form(OTHER_LABEL);
    expect(screen.getByRole("form")).toHaveTextContent(
      "Monthly tax of Example Two Ltd will no longer be proposed from November 2026 on",
    );
    expect(screen.getByRole("form")).not.toHaveTextContent("stays on the desk");
    expect(screen.getByRole("form")).toHaveTextContent(
      "Tax tab of Example Second Client",
    );
    type("r");
    confirm("November 2026");
    await waitFor(() => expect(mocks.success).toHaveBeenCalled());
    expect(
      mocks.get.mock.calls
        .map(([u]) => String(u))
        .filter((u) => u.includes("company_id=")),
    ).toEqual(["/api/crm/duties/due?company_id=8"]);
    expect(mocks.post).toHaveBeenCalledTimes(1);
    expect(mocks.post).toHaveBeenCalledWith("/api/crm/duties/decisions", {
      company_id: 8,
      duty_key: "monthly_tax",
      period_key: "2026-11",
      decision: "stop_from",
      reason: "r",
      request_id: expect.any(String),
    });
    const status = await screen.findByRole("status");
    expect(status).toHaveTextContent(
      "Stopped: Monthly tax of Example Two Ltd from November 2026.",
    );
    expect(
      within(status).getByRole("link", {
        name: "Tax tab of Example Second Client",
      }),
    ).toHaveAttribute("href", "/clients/4?tab=tax");
  });

  it("names the rows that stay in period order, with the plural", async () => {
    await drawn(body([DEC, NOV, OCT]));
    form();
    expect(screen.getByRole("form")).toHaveTextContent(
      "October 2026 and November 2026 stay on the desk. 1 earlier period without a practice will take its place.",
    );
  });

  it("lets Open replace a stop line", async () => {
    mocks.post.mockResolvedValueOnce(recorded).mockResolvedValueOnce({
      practice_id: 41,
      already: false,
      assigned_to: null,
    });
    await drawn(body([DEC, NOV]));
    form(NOV_LABEL);
    type("r");
    confirm("November 2026");
    await screen.findByRole("link", { name: "Tax tab of Example Client" });
    await waitFor(() => expect(button(`Open: ${LABEL}`)).toBeEnabled());
    fireEvent.click(button(`Open: ${LABEL}`));
    fireEvent.click(screen.getByRole("button", { name: "Open practice" }));
    await screen.findByRole("link", { name: /Go to practice #41/ });
    expect(screen.getAllByRole("status")).toHaveLength(1);
    expect(
      screen.queryByRole("link", { name: "Tax tab of Example Client" }),
    ).toBeNull();
  });
});
