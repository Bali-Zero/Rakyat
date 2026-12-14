/**
 * The line that says which company the practice is about, on the practice page: mounted once in
 * each look, directly after the group strip, with the practice id and the right to edit; not
 * mounted before the practice is loaded.
 */
import { act, render, screen, waitFor, within } from "@testing-library/react";
import type { Practice } from "@/lib/api/crm/crm.types";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  back: vi.fn(),
  push: vi.fn(),
  useParams: vi.fn(),
  session: vi.fn(),
  getProfile: vi.fn(),
  request: vi.fn(),
  isAdmin: vi.fn(),
  get: vi.fn(),
  put: vi.fn(),
  updatePractice: vi.fn(),
  getInvoiceCompanySuggestion: vi.fn(),
  deletePractice: vi.fn(),
  invalidateClient: vi.fn(),
  metrics: vi.fn(),
  team: vi.fn(),
  catalog: vi.fn(),
}));

vi.mock("@/lib/auth/session-identity", async (load) => ({
  ...(await load<typeof import("@/lib/auth/session-identity")>()),
  useSessionIdentity: mocks.session,
  acceptResponse: (response: { sentSub: string }, identity: { sub: string }) =>
    response.sentSub === identity.sub && identity.sub === mocks.session()?.sub,
}));

vi.mock("next/navigation", () => ({
  useParams: mocks.useParams,
  useRouter: () => ({ back: mocks.back, push: mocks.push }),
}));

vi.mock("@/lib/api", () => ({
  api: {
    get: mocks.get,
    put: mocks.put,
    delete: vi.fn(),
    getProfile: mocks.getProfile,
    requestWithCredential: mocks.request,
    isAdmin: mocks.isAdmin,
    crm: {
      updatePractice: mocks.updatePractice,
      getInvoiceCompanySuggestion: mocks.getInvoiceCompanySuggestion,
      deletePractice: mocks.deletePractice,
      getPracticeTypesCatalog: mocks.catalog,
    },
  },
}));

vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ success: vi.fn(), error: vi.fn() }),
}));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock("@/lib/metrics/cases-metrics", () => ({
  casesMetrics: new Proxy({}, { get: () => mocks.metrics }),
}));
vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), info: vi.fn(), warn: vi.fn() },
}));
vi.mock("@/hooks/useTeamMembers", () => ({
  useTeamMemberOptions: () => ({ options: mocks.team() }),
}));
vi.mock("@/hooks/useClientDetail", () => ({
  useInvalidateClient: () => mocks.invalidateClient,
}));
vi.mock("./FinalDeliveryCard", () => ({ FinalDeliveryCard: () => null }));
vi.mock("./RequiredDocumentsCard", () => ({
  RequiredDocumentsCard: (props: { refreshToken?: number }) => (
    <div data-testid="documents-card" data-token={String(props.refreshToken)} />
  ),
}));

import CaseDetailPage from "./page";
import cockpitStyles from "./PracticeSubjectLine.module.css";

const GROUP_URL = "/api/crm/practices/42/case";
const SUBJECT_URL = "/api/crm/practices/42/subject-company";

const profile = {
  id: "user",
  email: "operator@example.test",
  name: "Operator",
  role: "admin",
};

const summary = {
  practice_id: 42,
  status: "waiting_documents",
  stage: { key: "documents" as const, since: "2026-11-26T12:00:00Z", days: 3 },
  turn: { who: "client" as const, label: "Client's turn", detail: "x" },
  counts: { total: 1, ready: 0, to_check: 0, to_send: 1, to_prepare: 0 },
};

const group = {
  id: 5,
  title: "Group A",
  done: 0,
  total: 2,
  members: [
    {
      practice_id: 42,
      practice_type_name: "Investor KITAS",
      status: "waiting_documents",
      state: "open",
      for: null,
      is_this: true,
    },
    {
      practice_id: 43,
      practice_type_name: "Company set-up",
      status: "waiting_documents",
      state: "open",
      for: null,
      is_this: false,
    },
  ],
};

const subjectRead = {
  subject: {
    company_id: 1,
    company_name: "Example One Ltd",
    linked: true,
    set_by: "staff@example.test",
    set_at: "2026-01-01T00:00:00+00:00",
  },
  candidates: [
    {
      company_id: 1,
      company_name: "Example One Ltd",
      role: "owner",
      is_subject: true,
    },
    {
      company_id: 2,
      company_name: "Example Two Ltd",
      role: null,
      is_subject: false,
    },
  ],
};

function practice(overrides: Partial<Practice> = {}): Practice {
  return {
    id: 42,
    client_id: 7,
    client_name: "Fixture Client",
    client_email: "fixture@example.test",
    client_phone: "",
    client_lead: "",
    practice_type_id: 3,
    practice_type_code: "kitas_application",
    practice_type_name: "Investor KITAS",
    status: "waiting_documents",
    priority: "normal",
    payment_status: "unpaid",
    quoted_price: 1000,
    actual_price: undefined,
    assigned_to: null,
    notes: "",
    created_at: "2026-01-01T00:00:00.000Z",
    updated_at: "2026-01-01T00:00:00.000Z",
    start_date: undefined,
    expiry_date: undefined,
    status_transitions: [],
    can_edit_process: true,
    can_manage_delivery: true,
    ...overrides,
  };
}

function serve(served: Practice = practice()) {
  mocks.request.mockImplementation(async (path: string) => {
    if (path.endsWith("/summary")) return { data: summary, sentSub: "42" };
    return { data: served, sentSub: "42" };
  });
}

function showCockpit() {
  vi.stubEnv("NEXT_PUBLIC_PROCESS_COCKPIT", "preview");
  window.history.replaceState({}, "", "/process/42?cockpit=1");
}

const lines = () => screen.queryAllByTestId("practice-subject-line");
const subjectGets = () =>
  mocks.get.mock.calls.filter(([url]) => url === SUBJECT_URL);

beforeEach(() => {
  vi.clearAllMocks();
  vi.stubEnv("NEXT_PUBLIC_PROCESS_COCKPIT", "off");
  window.history.replaceState({}, "", "/process/42");
  mocks.session.mockReturnValue({ sub: "42", epoch: 1 });
  mocks.useParams.mockReturnValue({ id: "42" });
  mocks.getProfile.mockResolvedValue(profile);
  mocks.isAdmin.mockReturnValue(true);
  mocks.team.mockReturnValue([]);
  mocks.catalog.mockResolvedValue({ categories: [] });
  mocks.getInvoiceCompanySuggestion.mockResolvedValue({
    autofill: true,
    suggested_company_id: null,
    companies: [],
  });
  mocks.invalidateClient.mockResolvedValue(undefined);
  mocks.get.mockImplementation(async (url: string) => {
    if (url === GROUP_URL) return { case: group, proposal: null };
    if (url === SUBJECT_URL) return subjectRead;
    throw new Error(`unexpected ${url}`);
  });
  serve();
});

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("the subject company line on the page", () => {
  it("is drawn once after the group strip, cockpit look", async () => {
    showCockpit();
    render(<CaseDetailPage />);
    const strip = await screen.findByTestId("practice-group-strip");
    const line = await screen.findByTestId("practice-subject-line");
    expect(lines()).toHaveLength(1);
    expect(strip.nextElementSibling).toBe(line);
    expect(line.className).toContain(cockpitStyles.cockpit);
    expect(line.textContent).toContain("About company: Example One Ltd");
    expect(subjectGets()).toHaveLength(1);
    expect(within(line).getByRole("button", { name: "Change" })).toBeTruthy();
  });

  it("is drawn once after the group strip, legacy look", async () => {
    render(<CaseDetailPage />);
    const strip = await screen.findByTestId("practice-group-strip");
    const line = await screen.findByTestId("practice-subject-line");
    expect(lines()).toHaveLength(1);
    expect(screen.queryByTestId("practice-cockpit-header")).toBeNull();
    expect(strip.nextElementSibling).toBe(line);
    expect(line.className).not.toContain(cockpitStyles.cockpit);
    expect(line.textContent).toContain("About company: Example One Ltd");
    expect(subjectGets()).toHaveLength(1);
  });

  it.each([
    ["cockpit", true],
    ["legacy", false],
  ])("gives the right to edit to the line, %s look", async (_look, cockpit) => {
    if (cockpit) showCockpit();
    serve(practice({ can_edit_process: false }));
    render(<CaseDetailPage />);
    const line = await screen.findByTestId("practice-subject-line");
    expect(line.textContent).toContain("About company: Example One Ltd");
    expect(within(line).queryByRole("button", { name: "Change" })).toBeNull();
  });

  it.each([
    ["cockpit", true],
    ["legacy", false],
  ])("is not mounted before the load, %s look", async (_look, cockpit) => {
    if (cockpit) showCockpit();
    mocks.request.mockReturnValue(new Promise(() => {}));
    render(<CaseDetailPage />);
    await act(async () => {});
    expect(subjectGets()).toHaveLength(0);
    expect(lines()).toHaveLength(0);
  });

  it.each([
    ["cockpit", true],
    ["legacy", false],
  ])("is not mounted without an id, %s look", async (_look, cockpit) => {
    if (cockpit) showCockpit();
    mocks.useParams.mockReturnValue({});
    render(<CaseDetailPage />);
    await act(async () => {});
    expect(subjectGets()).toHaveLength(0);
    expect(lines()).toHaveLength(0);
  });

  it.each([
    ["cockpit", true],
    ["legacy", false],
  ])("works when the read fails, %s look", async (_look, cockpit) => {
    if (cockpit) showCockpit();
    mocks.get.mockImplementation(async (url: string) => {
      if (url === GROUP_URL) return { case: group, proposal: null };
      throw new Error("offline");
    });
    render(<CaseDetailPage />);
    await screen.findByTestId("documents-card");
    await waitFor(() => expect(subjectGets()).toHaveLength(1));
    expect(lines()).toHaveLength(0);
  });
});

describe("what the page gives the subject company line", () => {
  const onlyOne = {
    subject: null,
    candidates: [
      {
        company_id: 1,
        company_name: "Example One Ltd",
        role: "owner",
        is_subject: false,
      },
    ],
  };

  function serveSubject(read: unknown) {
    mocks.get.mockImplementation(async (url: string) => {
      if (url === GROUP_URL) return { case: group, proposal: null };
      if (url === SUBJECT_URL) return read;
      throw new Error(`unexpected ${url}`);
    });
  }

  it.each([
    ["cockpit", true],
    ["legacy", false],
  ])(
    "gives category, type code and status: a company revision is proposed, %s look",
    async (_look, cockpit) => {
      if (cockpit) showCockpit();
      serve(
        practice({
          practice_category: "company",
          practice_type_code: "company_revision",
        }),
      );
      serveSubject(onlyOne);
      render(<CaseDetailPage />);
      const line = await screen.findByTestId("practice-subject-line");
      expect(line.getAttribute("data-state")).toBe("proposed");
      expect(
        within(line).getByRole("button", { name: "Confirm" }),
      ).toBeTruthy();
    },
  );

  it.each([
    ["cockpit", true],
    ["legacy", false],
  ])(
    "gives the type code and the client id: a set-up links to the client, %s look",
    async (_look, cockpit) => {
      if (cockpit) showCockpit();
      serve(
        practice({
          practice_category: "company",
          practice_type_code: "company_pt_pma",
        }),
      );
      serveSubject(onlyOne);
      render(<CaseDetailPage />);
      const line = await screen.findByTestId("practice-subject-line");
      expect(line.getAttribute("data-state")).toBe("being-created");
      expect(
        within(line)
          .getByRole("link", { name: "Open the client page" })
          .getAttribute("href"),
      ).toBe("/clients/7");
      expect(
        within(line).queryByRole("button", { name: "Confirm" }),
      ).toBeNull();
    },
  );

  it.each([
    ["cockpit", true],
    ["legacy", false],
  ])(
    "gives the status: a completed company practice has no proposal, %s look",
    async (_look, cockpit) => {
      if (cockpit) showCockpit();
      serve(
        practice({
          status: "completed",
          practice_category: "company",
          practice_type_code: "company_revision",
        }),
      );
      serveSubject(onlyOne);
      render(<CaseDetailPage />);
      const line = await screen.findByTestId("practice-subject-line");
      expect(line.getAttribute("data-state")).toBe("unset");
      expect(
        within(line).queryByRole("button", { name: "Confirm" }),
      ).toBeNull();
    },
  );

  it("proposes nothing for a practice that came without a category", async () => {
    serveSubject(onlyOne);
    render(<CaseDetailPage />);
    const line = await screen.findByTestId("practice-subject-line");
    expect(line.getAttribute("data-state")).toBe("unset");
    expect(within(line).queryByRole("button", { name: "Confirm" })).toBeNull();
    expect(subjectGets()).toHaveLength(1);
  });
});

describe("a change of the subject company refreshes the documents card", () => {
  const tokens = () =>
    screen.getAllByTestId("documents-card").map((c) => c.dataset.token);

  it.each([
    ["cockpit", true],
    ["legacy", false],
  ])(
    "raises the token of every card after a Save, %s look",
    async (_look, cockpit) => {
      if (cockpit) showCockpit();
      mocks.put.mockResolvedValue({
        ...subjectRead,
        subject: {
          ...subjectRead.subject,
          company_id: 2,
          company_name: "Example Two Ltd",
        },
      });
      render(<CaseDetailPage />);
      const line = await screen.findByTestId("practice-subject-line");
      const before = tokens();
      expect(before.length).toBeGreaterThan(0);
      expect(new Set(before).size).toBe(1);
      // the first load did not raise it
      const first = Number(before[0]);
      const { default: userEvent } =
        await import("@testing-library/user-event");
      await userEvent.click(
        within(line).getByRole("button", { name: "Change" }),
      );
      await userEvent.selectOptions(
        within(line).getByLabelText("Company this practice is about"),
        "2",
      );
      await userEvent.click(within(line).getByRole("button", { name: "Save" }));
      await waitFor(() => expect(mocks.put).toHaveBeenCalledTimes(1));
      await waitFor(() =>
        expect(tokens()).toEqual(before.map(() => String(first + 1))),
      );
      expect(screen.getAllByTestId("documents-card")).toHaveLength(
        before.length,
      );
    },
  );

  it("reads the practice summary again once after a Save, and not on first load", async () => {
    showCockpit();
    mocks.put.mockResolvedValue(subjectRead);
    render(<CaseDetailPage />);
    const line = await screen.findByTestId("practice-subject-line");
    await act(async () => {});
    const summaries = () =>
      mocks.request.mock.calls.filter(([path]) =>
        String(path).endsWith("/summary"),
      ).length;
    const before = summaries();
    expect(before).toBeGreaterThan(0);
    const { default: userEvent } = await import("@testing-library/user-event");
    await userEvent.click(within(line).getByRole("button", { name: "Change" }));
    await userEvent.selectOptions(
      within(line).getByLabelText("Company this practice is about"),
      "2",
    );
    await userEvent.click(within(line).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(summaries()).toBe(before + 1));
    await act(async () => {});
    expect(summaries()).toBe(before + 1);
  });

  it("does not raise it on a refused write", async () => {
    mocks.put.mockRejectedValue(new Error("offline"));
    render(<CaseDetailPage />);
    const line = await screen.findByTestId("practice-subject-line");
    const before = tokens();
    const { default: userEvent } = await import("@testing-library/user-event");
    await userEvent.click(within(line).getByRole("button", { name: "Change" }));
    await userEvent.selectOptions(
      within(line).getByLabelText("Company this practice is about"),
      "2",
    );
    await userEvent.click(within(line).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(mocks.put).toHaveBeenCalledTimes(1));
    await act(async () => {});
    expect(tokens()).toEqual(before);
  });
});
