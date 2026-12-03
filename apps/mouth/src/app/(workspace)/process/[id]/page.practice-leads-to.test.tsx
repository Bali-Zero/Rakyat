/**
 * The block "What this leads to" on the practice page: mounted once in each look, last in the
 * side column (so the blocks above it keep their place), with the practice id, the right to edit
 * and the look; not mounted before the practice is loaded or without an id.
 */
import {
  act,
  cleanup,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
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
  wrongRefresh: vi.fn(),
  useInvalidateClient: vi.fn(),
  card: vi.fn(),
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
  useInvalidateClient: mocks.useInvalidateClient,
}));
vi.mock("./FinalDeliveryCard", () => ({ FinalDeliveryCard: () => null }));
vi.mock("./RequiredDocumentsCard", () => ({
  RequiredDocumentsCard: (props: { onSituationAnswered?: () => void }) => {
    mocks.card(props);
    return <div data-testid="documents-card" />;
  },
}));

import CaseDetailPage from "./page";
import leadsStyles from "./PracticeLeadsTo.module.css";

const GROUP_URL = "/api/crm/practices/42/case";
const SUBJECT_URL = "/api/crm/practices/42/subject-company";
const LEADS_URL = "/api/crm/practices/42/leads-to";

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

const subjectRead = { subject: null, candidates: [] };

const leadsRead = {
  questions: [
    {
      key: "zz_question",
      question: "Zz question?",
      fact_of: "company",
      answers: [
        { value: "yes", label: "Yes" },
        { value: "no", label: "No" },
      ],
      value: null,
      source: null,
    },
  ],
  links: [
    {
      id: 3,
      to: {
        key: "zz_group",
        label: "Zz service",
        types: [{ id: 9, code: "zz_type", name: "Zz type" }],
      },
      one_per: "case",
      period: null,
      earliest: null,
      needs_document_type: null,
      reason: "Zz reason.",
      source: "house",
      applies: "yes",
      waits_for: [],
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

const blocks = () => screen.queryAllByTestId("practice-leads-to");
const leadsGets = () =>
  mocks.get.mock.calls.filter(([url]) => url === LEADS_URL);
const SIDE = { name: "About this practice" };
const side = () => screen.getByRole("complementary", SIDE);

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
  mocks.wrongRefresh.mockResolvedValue(undefined);
  // Only the practice's client gets the refresh these tests count: a listener
  // bound to the refresh from before the practice loaded calls the other one.
  mocks.useInvalidateClient.mockImplementation((id?: number) =>
    id === 7 ? mocks.invalidateClient : mocks.wrongRefresh,
  );
  mocks.get.mockImplementation(async (url: string) => {
    if (url === GROUP_URL) return { case: group, proposal: null };
    if (url === SUBJECT_URL) return subjectRead;
    if (url === LEADS_URL) return leadsRead;
    throw new Error(`unexpected ${url}`);
  });
  serve();
});

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("the block What this leads to on the page", () => {
  it.each([
    ["cockpit", true],
    ["legacy", false],
  ])(
    "refreshes the client with a stable document listener in %s",
    async (_look, cockpit) => {
      if (cockpit) showCockpit();
      const view = render(<CaseDetailPage />);
      await screen.findByTestId("documents-card");
      const listener = mocks.card.mock.lastCall?.[0].onSituationAnswered;
      expect(typeof listener).toBe("function");
      const before = mocks.invalidateClient.mock.calls.length;
      act(() => listener());
      expect(mocks.invalidateClient).toHaveBeenCalledTimes(before + 1);
      expect(mocks.wrongRefresh).not.toHaveBeenCalled();
      // The card's other writes refresh the practice, never the client.
      const changed = mocks.card.mock.lastCall?.[0].onDocumentsChanged;
      expect(changed).not.toBe(listener);
      await act(async () => {
        changed?.();
      });
      expect(mocks.invalidateClient).toHaveBeenCalledTimes(before + 1);
      expect(mocks.wrongRefresh).not.toHaveBeenCalled();
      view.rerender(<CaseDetailPage />);
      expect(mocks.card.mock.lastCall?.[0].onSituationAnswered).toBe(listener);
    },
  );

  it("asks to invalidate the practice client, including before loading", async () => {
    render(<CaseDetailPage />);
    await screen.findByTestId("documents-card");
    const ids = mocks.useInvalidateClient.mock.calls.map(([id]) => id);
    expect(ids).toContain(undefined);
    expect(ids).toContain(7);
    expect(ids.every((id) => id === undefined || id === 7)).toBe(true);
    expect(ids).not.toContain(42);
  });

  it.each([
    ["cockpit", true],
    ["legacy", false],
  ])("invalidates the client after a write in %s", async (_look, cockpit) => {
    if (cockpit) showCockpit();
    mocks.put.mockResolvedValue({});
    render(<CaseDetailPage />);
    const block = await screen.findByTestId("practice-leads-to");
    const before = mocks.invalidateClient.mock.calls.length;
    await act(async () => {
      within(block).getByRole("button", { name: "Yes" }).click();
    });
    await waitFor(() =>
      expect(mocks.invalidateClient).toHaveBeenCalledTimes(before + 1),
    );
  });

  it("is drawn once, last in the side column, cockpit look", async () => {
    showCockpit();
    render(<CaseDetailPage />);
    const block = await screen.findByTestId("practice-leads-to");
    expect(blocks()).toHaveLength(1);
    expect(side().lastElementChild).toBe(block);
    expect(block.className).toContain(leadsStyles.cockpit);
    expect(within(block).getByText("Zz service")).toBeTruthy();
    expect(leadsGets()).toHaveLength(1);
  });

  it("is drawn once, last in the sidebar, legacy look", async () => {
    render(<CaseDetailPage />);
    const block = await screen.findByTestId("practice-leads-to");
    expect(blocks()).toHaveLength(1);
    expect(screen.queryByTestId("practice-cockpit-header")).toBeNull();
    expect(screen.queryByRole("complementary", SIDE)).toBeNull();
    expect(block.parentElement?.lastElementChild).toBe(block);
    expect(block.className).not.toContain(leadsStyles.cockpit);
    expect(leadsGets()).toHaveLength(1);
  });

  it.each([
    ["cockpit", true],
    ["legacy", false],
  ])("gives the id and the right to edit, %s look", async (_look, cockpit) => {
    if (cockpit) showCockpit();
    render(<CaseDetailPage />);
    const block = await screen.findByTestId("practice-leads-to");
    expect(leadsGets()).toEqual([[LEADS_URL]]);
    const yes = within(block).getByRole("button", { name: "Yes" });
    expect((yes as HTMLButtonElement).disabled).toBe(false);
    cleanup();
    vi.clearAllMocks();
    mocks.get.mockImplementation(async (url: string) => {
      if (url === GROUP_URL) return { case: group, proposal: null };
      if (url === LEADS_URL) return leadsRead;
      return subjectRead;
    });
    serve(practice({ can_edit_process: false }));
    mocks.session.mockReturnValue({ sub: "42", epoch: 1 });
    mocks.getProfile.mockResolvedValue(profile);
    mocks.isAdmin.mockReturnValue(true);
    mocks.team.mockReturnValue([]);
    mocks.catalog.mockResolvedValue({ categories: [] });
    mocks.getInvoiceCompanySuggestion.mockResolvedValue({
      autofill: true,
      suggested_company_id: null,
      companies: [],
    });
    render(<CaseDetailPage />);
    const readOnly = await screen.findByTestId("practice-leads-to");
    const no = within(readOnly).getByRole("button", { name: "Yes" });
    expect((no as HTMLButtonElement).disabled).toBe(true);
  });

  it.each([
    ["cockpit", true],
    ["legacy", false],
  ])("is not mounted before the load, %s look", async (_look, cockpit) => {
    if (cockpit) showCockpit();
    mocks.request.mockReturnValue(new Promise(() => {}));
    render(<CaseDetailPage />);
    await act(async () => {});
    expect(leadsGets()).toHaveLength(0);
    expect(blocks()).toHaveLength(0);
  });

  it.each([
    ["cockpit", true],
    ["legacy", false],
  ])("is not mounted without an id, %s look", async (_look, cockpit) => {
    if (cockpit) showCockpit();
    mocks.useParams.mockReturnValue({});
    render(<CaseDetailPage />);
    await act(async () => {});
    expect(leadsGets()).toHaveLength(0);
    expect(blocks()).toHaveLength(0);
  });

  it.each([
    ["cockpit", true],
    ["legacy", false],
  ])("draws nothing when its read fails, %s look", async (_look, cockpit) => {
    if (cockpit) showCockpit();
    mocks.get.mockImplementation(async (url: string) => {
      if (url === GROUP_URL) return { case: group, proposal: null };
      if (url === SUBJECT_URL) return subjectRead;
      throw new Error("offline");
    });
    render(<CaseDetailPage />);
    await screen.findByTestId("documents-card");
    await waitFor(() => expect(leadsGets()).toHaveLength(1));
    expect(blocks()).toHaveLength(0);
  });
});
