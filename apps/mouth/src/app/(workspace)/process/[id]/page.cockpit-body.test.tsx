import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import type { Practice } from "@/lib/api/crm/crm.types";
import { beforeEach, describe, expect, it, vi } from "vitest";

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
  metrics: vi.fn(),
  teamOptions: [] as { value: string; label: string }[],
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
  useTeamMemberOptions: () => ({ options: mocks.teamOptions }),
}));
vi.mock("@/hooks/useClientDetail", () => ({
  useInvalidateClient: () => mocks.invalidateClient,
}));
vi.mock("./RequiredDocumentsCard", () => ({
  RequiredDocumentsCard: () => <div data-testid="documents-card" />,
}));

import CaseDetailPage from "./page";

function practice(overrides: Partial<Practice> = {}): Practice {
  return {
    id: 42,
    client_id: 7,
    client_name: "Fixture",
    client_email: "fixture@example.test",
    client_phone: "",
    client_lead: "",
    practice_type_id: 3,
    practice_type_code: "kitas_application",
    practice_type_name: "Investor KITAS",
    status: "waiting_documents",
    priority: "normal",
    payment_status: "unpaid",
    assigned_to: null,
    notes: "Saved note",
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

beforeEach(() => {
  vi.clearAllMocks();
  vi.unstubAllEnvs();
  window.history.replaceState({}, "", "/process/42");
  mocks.session.mockReturnValue({ sub: "42", epoch: 1 });
  mocks.useParams.mockReturnValue({ id: "42" });
  mocks.teamOptions = [];
  mocks.getProfile.mockResolvedValue({
    id: "user",
    email: "operator@example.test",
    name: "Operator",
    role: "admin",
  });
  mocks.isAdmin.mockReturnValue(true);
  mocks.getInvoiceCompanySuggestion.mockResolvedValue({
    autofill: true,
    suggested_company_id: null,
    companies: [],
  });
  mocks.updatePractice.mockResolvedValue(practice());
  mocks.deletePractice.mockResolvedValue(undefined);
  mocks.invalidateClient.mockResolvedValue(undefined);
  mocks.request.mockResolvedValue({ data: practice(), sentSub: "42" });
});

describe("CaseDetailPage cockpit body", () => {
  async function renderCockpit(served = practice()) {
    vi.stubEnv("NEXT_PUBLIC_PROCESS_COCKPIT", "preview");
    window.history.replaceState({}, "", "/process/42?cockpit=1");
    mocks.request.mockResolvedValue({ data: served, sentSub: "42" });
    render(<CaseDetailPage />);
    await screen.findByTestId("practice-client-card");
  }

  it("mounts the approved body with an empty company-picker slot", async () => {
    await renderCockpit();
    for (const id of [
      "practice-client-card",
      "practice-money-card",
      "practice-details-card",
      "practice-status-history-card",
      "practice-notes-card",
    ])
      expect(screen.getByTestId(id)).toBeInTheDocument();
    const main = screen.getByTestId("practice-main-column");
    expect(within(main).getByTestId("documents-card")).toBeInTheDocument();
    expect(within(main).getByTestId("practice-notes-card")).toBeInTheDocument();
    const side = screen.getByRole("complementary", {
      name: "About this practice",
    });
    expect(
      [...side.querySelectorAll("section")].map((card) => card.dataset.testid),
    ).toEqual([
      "practice-client-card",
      "practice-money-card",
      "practice-details-card",
      "practice-status-history-card",
    ]);
    expect(screen.queryByText("Client Information")).not.toBeInTheDocument();
    expect(screen.queryByText("Process Details")).not.toBeInTheDocument();
    const change = screen.getByRole("button", { name: "Change" });
    const slot = document.getElementById(change.getAttribute("aria-controls")!);
    expect(slot?.childNodes).toHaveLength(0);
  });

  it("toggles the company picker only inside its empty slot", async () => {
    await renderCockpit();
    const change = screen.getByRole("button", { name: "Change" });
    const slot = document.getElementById(change.getAttribute("aria-controls")!);
    fireEvent.click(change);
    expect(
      within(slot!).getByTestId("invoice-company-card"),
    ).toBeInTheDocument();
    fireEvent.click(change);
    expect(slot?.childNodes).toHaveLength(0);
  });

  it("saves notes, prices, and priority through the inherited update bodies", async () => {
    await renderCockpit(practice({ quoted_price: 100, actual_price: 200 }));
    fireEvent.click(screen.getByRole("button", { name: "Edit notes" }));
    fireEvent.change(screen.getByLabelText("Notes"), {
      target: { value: "New note" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(mocks.updatePractice).toHaveBeenCalledWith(42, {
        notes: "New note",
      }),
    );
    fireEvent.click(screen.getAllByTitle("Click to edit", { exact: true })[0]);
    fireEvent.change(screen.getByLabelText("Quoted price"), {
      target: { value: "123" },
    });
    fireEvent.keyDown(screen.getByLabelText("Quoted price"), { key: "Enter" });
    await waitFor(() =>
      expect(mocks.updatePractice).toHaveBeenCalledWith(42, {
        quoted_price: 123,
      }),
    );
    fireEvent.click(
      screen.getByRole("button", { name: /Normal.*cycle priority/ }),
    );
    await waitFor(() =>
      expect(mocks.updatePractice).toHaveBeenCalledWith(42, {
        priority: "high",
      }),
    );
  });

  it("trims contact fields and resolves a roster lead without exposing its address", async () => {
    mocks.teamOptions = [
      { value: "lead.person@example.test", label: "Lead Person" },
    ];
    await renderCockpit(
      practice({
        client_name: "   ",
        client_phone: " ",
        client_email: "",
        client_lead: "Lead.Person@Example.Test",
      }),
    );
    const card = screen.getByTestId("practice-client-card");
    expect(card).toHaveTextContent("Client #7");
    expect(card).toHaveTextContent("Contact details are shown");
    expect(card).toHaveTextContent("Lead Person");
    expect(card.textContent).not.toContain("@");
  });

  it("keeps the cockpit body read-only when editing is unavailable", async () => {
    await renderCockpit(practice({ can_edit_process: false }));
    expect(
      screen.queryByRole("button", { name: "Change" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Edit notes" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByTitle("Click to edit")).not.toBeInTheDocument();
  });

  it("keeps the base API calls when the cockpit is not shown", async () => {
    render(<CaseDetailPage />);
    await screen.findByText("Client Information");
    await waitFor(() => expect(mocks.getProfile).toHaveBeenCalled());
    expect(mocks.getProfile.mock.calls).toEqual([[]]);
    expect(mocks.request.mock.calls).toEqual([["/api/crm/practices/42"]]);
    expect(mocks.isAdmin.mock.calls).toEqual([[], []]);
    expect(mocks.getInvoiceCompanySuggestion.mock.calls).toEqual([
      [7, "kitas_application"],
    ]);
  });
});
