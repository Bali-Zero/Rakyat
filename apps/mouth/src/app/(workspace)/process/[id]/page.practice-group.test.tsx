/**
 * The group of practices on the practice page: mounted directly under the header
 * of the cockpit look and directly under the header block of the legacy look.
 */
import { act, render, screen, waitFor } from "@testing-library/react";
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
  groupGet: vi.fn(),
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
    get: mocks.groupGet,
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
  RequiredDocumentsCard: () => <div data-testid="documents-card" />,
}));

import CaseDetailPage from "./page";
import styles from "./PracticeGroupStrip.module.css";

const GROUP_URL = "/api/crm/practices/42/case";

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

const strips = () => screen.queryAllByTestId("practice-group-strip");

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
  mocks.groupGet.mockResolvedValue({ case: group, proposal: null });
  serve();
});

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("the group of practices on the page", () => {
  it("is drawn once, directly under the cockpit header", async () => {
    showCockpit();
    render(<CaseDetailPage />);
    const header = await screen.findByTestId("practice-cockpit-header");
    const strip = await screen.findByTestId("practice-group-strip");
    expect(strips()).toHaveLength(1);
    expect(header.nextElementSibling).toBe(strip);
    expect(strip.className).toContain(styles.strip);
    expect(strip.className).not.toContain("rounded-[10px]");
    const heading = screen.getByRole("heading", { name: "Part of: Group A" });
    expect(heading).toBeTruthy();
    expect(mocks.groupGet).toHaveBeenCalledWith(GROUP_URL);
  });

  it("is drawn once, directly under the stepper of the legacy header", async () => {
    render(<CaseDetailPage />);
    const strip = await screen.findByTestId("practice-group-strip");
    expect(strips()).toHaveLength(1);
    expect(screen.queryByTestId("practice-cockpit-header")).toBeNull();
    const stepper = document.querySelector(
      'button[class*="group/step"]',
    )?.parentElement;
    expect(stepper).toBeTruthy();
    expect(stepper?.nextElementSibling).toBe(strip);
    expect(strip.className).not.toContain(styles.strip);
    expect(strip.className).toContain("rounded-[10px]");
    expect(mocks.groupGet).toHaveBeenCalledWith(GROUP_URL);
  });

  it.each([
    ["cockpit", true],
    ["legacy", false],
  ])("gives the proposal to a writer, %s look", async (_look, cockpit) => {
    if (cockpit) showCockpit();
    mocks.groupGet.mockResolvedValue({
      case: null,
      proposal: {
        declined: false,
        cases: [],
        candidates: [
          {
            practice_id: 43,
            practice_type_name: "Company set-up",
            status: "waiting_documents",
            for: null,
          },
        ],
      },
    });
    render(<CaseDetailPage />);
    const open = await screen.findByRole("button", { name: "Group them" });
    expect(open).toBeTruthy();
  });

  it.each([
    ["cockpit", true],
    ["legacy", false],
  ])("hides the proposal from a reader, %s look", async (_look, cockpit) => {
    if (cockpit) showCockpit();
    serve(practice({ can_edit_process: false }));
    mocks.groupGet.mockResolvedValue({
      case: null,
      proposal: {
        declined: false,
        cases: [],
        candidates: [
          {
            practice_id: 43,
            practice_type_name: "Company set-up",
            status: "waiting_documents",
            for: null,
          },
        ],
      },
    });
    render(<CaseDetailPage />);
    await waitFor(() => expect(mocks.groupGet).toHaveBeenCalledWith(GROUP_URL));
    await screen.findByTestId("documents-card");
    expect(strips()).toHaveLength(0);
  });

  it.each([
    ["cockpit", true],
    ["legacy", false],
  ])("draws no group without an id, %s look", async (_look, c) => {
    if (c) showCockpit();
    mocks.useParams.mockReturnValue({});
    render(<CaseDetailPage />);
    await act(async () => {});
    expect(mocks.groupGet).not.toHaveBeenCalled();
    expect(strips()).toHaveLength(0);
  });

  it.each([
    ["cockpit", true],
    ["legacy", false],
  ])("draws the page when the read fails, %s look", async (_look, cockpit) => {
    if (cockpit) showCockpit();
    mocks.groupGet.mockRejectedValue(new Error("offline"));
    render(<CaseDetailPage />);
    await screen.findByTestId("documents-card");
    await waitFor(() =>
      expect(
        mocks.groupGet.mock.calls.filter(([url]) => url === GROUP_URL),
      ).toHaveLength(1),
    );
    expect(strips()).toHaveLength(0);
  });
});
