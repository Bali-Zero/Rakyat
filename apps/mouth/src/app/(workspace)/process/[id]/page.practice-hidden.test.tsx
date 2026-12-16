import {
  act,
  fireEvent,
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
  updatePractice: vi.fn(),
  getInvoiceCompanySuggestion: vi.fn(),
  deletePractice: vi.fn(),
  invalidateClient: vi.fn(),
  documentsChanged: vi.fn(),
  metrics: vi.fn(),
  toastSuccess: vi.fn(),
  toastError: vi.fn(),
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
  useToast: () => ({ success: mocks.toastSuccess, error: mocks.toastError }),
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
  RequiredDocumentsCard: ({
    onDocumentsChanged,
  }: {
    onDocumentsChanged?: () => void;
  }) => (
    <button data-testid="documents-change" onClick={onDocumentsChanged}>
      change documents
    </button>
  ),
}));

import { toast as sonnerToast } from "sonner";
import CaseDetailPage from "./page";

const NOW = "2026-11-29T12:00:00Z";
const SINCE = "2026-11-26T12:00:00Z";

const profile = {
  id: "user",
  email: "operator@example.test",
  name: "Operator",
  role: "admin",
};

const summary = {
  practice_id: 42,
  status: "waiting_documents",
  stage: { key: "documents" as const, since: SINCE, days: 3 },
  turn: {
    who: "client" as const,
    label: "Client's turn",
    detail: "1 document missing",
  },
  counts: { total: 1, ready: 0, to_check: 0, to_send: 1, to_prepare: 0 },
};

const facts = {
  code: "C1",
  stage: "new",
  stay: {
    initial_days: 60,
    options: [],
    extendable: true,
    max_total_days: 180,
    max_total_months: null,
  },
  entry: "single",
  sponsor: "conditional",
  usual_time: "6-8 business days",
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

type Served = {
  practice?: Practice;
  summary?: unknown;
};

function serve({ practice: served = practice(), summary: answer }: Served) {
  mocks.request.mockImplementation(async (path: string) => {
    if (path.endsWith("/summary")) {
      if (answer instanceof Error) throw answer;
      return { data: answer ?? summary, sentSub: "42" };
    }
    return { data: served, sentSub: "42" };
  });
}

function summaryCalls() {
  return mocks.request.mock.calls.filter(([path]) =>
    String(path).endsWith("/summary"),
  );
}

function showCockpit() {
  vi.stubEnv("NEXT_PUBLIC_PROCESS_COCKPIT", "preview");
  window.history.replaceState({}, "", "/process/42?cockpit=1");
}

async function drawCockpit(served: Served = {}) {
  showCockpit();
  serve(served);
  render(<CaseDetailPage />);
  return screen.findByTestId("practice-cockpit-header");
}

const steps = () => screen.getAllByTestId("practice-step");
const oldSteps = () =>
  [
    ...document.querySelectorAll('button[class*="group/step"]'),
  ] as HTMLElement[];

beforeEach(() => {
  vi.clearAllMocks();
  vi.stubEnv("NEXT_PUBLIC_PROCESS_COCKPIT", "off");
  window.history.replaceState({}, "", "/process/42");
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(NOW));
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
  mocks.updatePractice.mockResolvedValue(practice());
  mocks.deletePractice.mockResolvedValue(undefined);
  mocks.invalidateClient.mockResolvedValue(undefined);
  vi.spyOn(window, "confirm").mockReturnValue(true);
  serve({});
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllEnvs();
});

const NOTE =
  "Linked by the typed e-mail only, to be confirmed. Hidden from the client portal until the team confirms it.";

async function draw(extra: Partial<Practice>) {
  serve({ practice: practice(extra) });
  render(<CaseDetailPage />);
  await screen.findByRole("heading", { level: 1 });
}

describe("the hidden-from-client notice on the page", () => {
  it("shows the notice with the note for a hidden practice", async () => {
    await draw({ client_visible: false, internal_notes: NOTE });
    expect(
      await screen.findByTestId("practice-hidden-notice"),
    ).toHaveTextContent(NOTE);
  });

  it("shows the notice in the cockpit layout too", async () => {
    showCockpit();
    await draw({ client_visible: false, internal_notes: NOTE });
    expect(await screen.findByTestId("practice-hidden-notice")).toBeVisible();
  });

  it("shows nothing for a visible practice, and keeps the old notes out of the page", async () => {
    await draw({ client_visible: true, internal_notes: "old team note" });
    expect(screen.queryByTestId("practice-hidden-notice")).toBeNull();
    expect(screen.queryByText("old team note")).toBeNull();
  });

  it("showing it sends only client_visible and the notice goes away", async () => {
    await draw({ client_visible: false, internal_notes: NOTE });
    mocks.updatePractice.mockResolvedValue(practice({ client_visible: true }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Show it to the client" }),
    );
    await waitFor(() =>
      expect(screen.queryByTestId("practice-hidden-notice")).toBeNull(),
    );
    expect(mocks.updatePractice).toHaveBeenCalledTimes(1);
    expect(mocks.updatePractice).toHaveBeenCalledWith(42, {
      client_visible: true,
    });
  });

  it("keeps the notice when the saved answer still says hidden", async () => {
    await draw({ client_visible: false, internal_notes: NOTE });
    mocks.updatePractice.mockResolvedValue(practice({ client_visible: false }));
    const button = await screen.findByRole("button", {
      name: "Show it to the client",
    });
    fireEvent.click(button);
    await waitFor(() => expect(mocks.updatePractice).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(button).toBeEnabled());
    expect(screen.getByTestId("practice-hidden-notice")).toBeVisible();
  });

  it("offers no button to a reader who cannot edit the practice", async () => {
    await draw({
      client_visible: false,
      internal_notes: NOTE,
      can_edit_process: false,
    });
    expect(
      await screen.findByTestId("practice-hidden-notice"),
    ).toHaveTextContent(NOTE);
    expect(
      screen.queryByRole("button", { name: "Show it to the client" }),
    ).toBeNull();
  });
});

it("distinguishes the VOA refund from the existing CRM workflow and payment record", async () => {
  await drawCockpit({
    practice: practice({
      status: "on_process",
      payment_status: "paid",
      voa_stage: "refunded",
    }),
  });
  expect(screen.getByText(/Visa on Arrival · Payment refunded/i)).toBeVisible();
  expect(screen.getByText(/reconcile the CRM payment record/i)).toBeVisible();
  expect(mocks.updatePractice).not.toHaveBeenCalled();
});

it("clears the payment reminder after reconciliation but retains the recorded outcome", async () => {
  await drawCockpit({
    practice: practice({
      status: "on_process",
      payment_status: "unpaid",
      voa_stage: "refunded",
    }),
  });
  expect(screen.getByText(/Visa on Arrival · Payment refunded/i)).toBeVisible();
  expect(screen.queryByText(/reconcile the CRM payment record/i)).toBeNull();
});
