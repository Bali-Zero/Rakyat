import { cleanup, render, screen, within } from "@testing-library/react";
import type { Practice } from "@/lib/api/crm/crm.types";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { QUOTED_PRICE_REQUIRED_TEXT_ID } from "@/lib/api/crm/state-machine";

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
    noCard,
    cockpit,
  }: {
    noCard?: boolean;
    cockpit?: boolean;
  }) => (
    <div
      data-testid="documents-card"
      data-no-card={String(Boolean(noCard))}
      data-cockpit={String(Boolean(cockpit))}
    />
  ),
}));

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
  mocks.invalidateClient.mockResolvedValue(undefined);
  serve({});
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const custom = (overrides: Partial<Practice> = {}) =>
  practice({
    practice_type_code: "other_custom",
    practice_type_name: "Custom",
    title: "Example bespoke service",
    ...overrides,
  });

async function drawOld(served: Practice) {
  serve({ practice: served });
  render(<CaseDetailPage />);
  return screen.findByTestId("documents-card");
}

describe("a Custom practice with a service name, both headers", () => {
  it("cockpit header: Custom, the middle dot and the trimmed name", async () => {
    const header = await drawCockpit({
      practice: custom({ title: "  Example bespoke service  " }),
    });
    expect(within(header).getByRole("heading", { level: 1 })).toHaveTextContent(
      "Custom · Example bespoke service #42",
    );
  });

  it("cockpit header: plain Custom when the name is blank or absent", async () => {
    const header = await drawCockpit({ practice: custom({ title: "   " }) });
    expect(within(header).getByRole("heading", { level: 1 })).toHaveTextContent(
      /^Custom #42$/,
    );
  });

  it("cockpit header: a title on another type changes nothing", async () => {
    const header = await drawCockpit({
      practice: practice({ title: "Example stray title" }),
    });
    expect(within(header).getByRole("heading", { level: 1 })).toHaveTextContent(
      /^Investor KITAS #42$/,
    );
  });

  it("old header: the line under the title says Custom · name; other types keep their type name", async () => {
    await drawOld(custom());
    expect(screen.getByText("Custom · Example bespoke service")).toBeTruthy();
    cleanup();
    await drawOld(practice({ title: "Example stray title" }));
    expect(screen.getByText("Investor KITAS")).toBeTruthy();
    expect(screen.queryByText(/Example stray title/)).toBeNull();
  });

  it("old header: a Custom practice with no name keeps the type name", async () => {
    await drawOld(custom({ title: null }));
    expect(screen.getByText("Custom")).toBeTruthy();
  });

  it("renders a name that looks like markup as text", async () => {
    const header = await drawCockpit({
      practice: custom({ title: "<b>bold</b> example" }),
    });
    const heading = within(header).getByRole("heading", { level: 1 });
    expect(heading.querySelector("b")).toBeNull();
    expect(heading).toHaveTextContent("Custom · <b>bold</b> example");
  });
});

describe("the no-card sentence flag and the Expires cell", () => {
  it("passes noCard to every documents card of a Custom practice, in both layouts", async () => {
    await drawOld(custom());
    for (const card of screen.getAllByTestId("documents-card")) {
      expect(card).toHaveAttribute("data-no-card", "true");
    }
    expect(screen.getAllByTestId("documents-card")).toHaveLength(1);
    cleanup();
    await drawCockpit({ practice: custom() });
    const cards = await screen.findAllByTestId("documents-card");
    expect(cards.length).toBeGreaterThan(0);
    for (const card of cards) {
      expect(card).toHaveAttribute("data-no-card", "true");
    }
  });

  it("passes noCard=false for any other type", async () => {
    await drawOld(practice({ title: "Example stray title" }));
    expect(screen.getByTestId("documents-card")).toHaveAttribute(
      "data-no-card",
      "false",
    );
    cleanup();
    await drawCockpit({ practice: practice() });
    for (const card of await screen.findAllByTestId("documents-card")) {
      expect(card).toHaveAttribute("data-no-card", "false");
    }
  });

  it("cockpit: no Expires cell for Custom with an expiry date, one for any other type", async () => {
    await drawCockpit({ practice: custom({ expiry_date: "2027-03-01" }) });
    await screen.findAllByTestId("documents-card");
    expect(screen.queryByText("Expires")).toBeNull();
    cleanup();
    await drawCockpit({ practice: practice({ expiry_date: "2027-03-01" }) });
    expect(await screen.findByText("Expires")).toBeTruthy();
  });

  it("old layout: no Expiry Date for Custom with an expiry date, one for any other type", async () => {
    await drawOld(custom({ expiry_date: "2027-03-01" }));
    expect(screen.queryByText("Expiry Date")).toBeNull();
    cleanup();
    await drawOld(practice({ expiry_date: "2027-03-01" }));
    expect(screen.getByText("Expiry Date")).toBeTruthy();
  });

  it("a waiting-documents Custom practice whose summary facts are null draws no facts strip, filing window or stay clock", async () => {
    await drawCockpit({
      practice: custom(),
      summary: { ...summary, facts: null },
    });
    await screen.findAllByTestId("documents-card");
    expect(screen.queryByTestId("practice-facts-strip")).toBeNull();
    expect(screen.queryByText(/Usually .* working days/)).toBeNull();
    expect(screen.queryByTestId("stay-card")).toBeNull();
  });
});
