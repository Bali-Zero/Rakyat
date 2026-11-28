import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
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
  documentsChanged: vi.fn(),
  metrics: vi.fn(),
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
  useTeamMemberOptions: () => ({ options: [] }),
}));
vi.mock("@/hooks/useClientDetail", () => ({
  useInvalidateClient: () => mocks.invalidateClient,
}));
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

import CaseDetailPage from "./page";

const profile = {
  id: "user",
  email: "operator@example.test",
  name: "Operator",
  role: "admin",
};
const summary = {
  practice_id: 42,
  status: "waiting_documents",
  stage: { key: "documents" as const, since: null, days: null },
  turn: {
    who: "client" as const,
    label: "Client's turn",
    detail: "1 document missing",
  },
  counts: { total: 1, ready: 0, to_check: 0, to_send: 1, to_prepare: 0 },
};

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
    quoted_price: undefined,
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

function summaryCalls() {
  return mocks.request.mock.calls.filter(([path]) =>
    String(path).endsWith("/summary"),
  );
}

async function renderPage() {
  render(<CaseDetailPage />);
  await screen.findByRole("heading", { name: "KITAS APPLICATION #42" });
}

describe("CaseDetailPage cockpit", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubEnv("NEXT_PUBLIC_PROCESS_COCKPIT", "off");
    window.history.replaceState({}, "", "/process/42");
    mocks.session.mockReturnValue({ sub: "42", epoch: 1 });
    mocks.useParams.mockReturnValue({ id: "42" });
    mocks.getProfile.mockResolvedValue(profile);
    mocks.isAdmin.mockReturnValue(true);
    mocks.getInvoiceCompanySuggestion.mockResolvedValue({
      autofill: true,
      suggested_company_id: null,
      companies: [],
    });
    mocks.updatePractice.mockResolvedValue(practice());
    mocks.deletePractice.mockResolvedValue(undefined);
    mocks.invalidateClient.mockResolvedValue(undefined);
    mocks.request.mockImplementation(async (path: string) => ({
      data: path.endsWith("/summary") ? summary : practice(),
      sentSub: "42",
    }));
  });

  it.each([
    [undefined, false, true],
    ["off", true, true],
    ["preview", false, true],
    ["preview", true, false],
  ])(
    "does not read when mode=%s preview=%s admin=%s",
    async (mode, preview, admin) => {
      if (mode === undefined) vi.stubEnv("NEXT_PUBLIC_PROCESS_COCKPIT", "");
      else vi.stubEnv("NEXT_PUBLIC_PROCESS_COCKPIT", mode);
      if (preview) window.history.replaceState({}, "", "/process/42?cockpit=1");
      mocks.isAdmin.mockReturnValue(admin);
      await renderPage();
      await waitFor(() => expect(mocks.getProfile).toHaveBeenCalled());
      expect(summaryCalls()).toHaveLength(0);
      expect(
        screen.queryByTestId("practice-turn-strip"),
      ).not.toBeInTheDocument();
      fireEvent.click(screen.getByTestId("documents-change"));
      expect(summaryCalls()).toHaveLength(0);
    },
  );

  it("waits for the admin profile before reading a preview summary", async () => {
    vi.stubEnv("NEXT_PUBLIC_PROCESS_COCKPIT", "preview");
    window.history.replaceState({}, "", "/process/42?cockpit=1");
    let resolveProfile: (value: typeof profile) => void = () => {};
    mocks.getProfile.mockImplementationOnce(
      () =>
        new Promise<typeof profile>((resolve) => {
          resolveProfile = resolve;
        }),
    );
    await renderPage();
    expect(summaryCalls()).toHaveLength(0);
    resolveProfile(profile);
    expect(
      await screen.findByTestId("practice-turn-strip"),
    ).toBeInTheDocument();
  });

  it("shows the server turn under the stepper and refreshes it after documents change", async () => {
    vi.stubEnv("NEXT_PUBLIC_PROCESS_COCKPIT", "preview");
    window.history.replaceState({}, "", "/process/42?cockpit=1");
    await renderPage();
    expect(await screen.findByTestId("practice-turn-strip")).toHaveTextContent(
      "Client's turn",
    );
    expect(screen.getByTestId("practice-turn-strip")).toHaveTextContent(
      "1 document missing",
    );
    expect(summaryCalls()).toHaveLength(1);
    fireEvent.click(screen.getByTestId("documents-change"));
    await waitFor(() => expect(summaryCalls()).toHaveLength(2));
  });

  it("leaves the page unchanged when the summary read fails", async () => {
    vi.stubEnv("NEXT_PUBLIC_PROCESS_COCKPIT", "preview");
    window.history.replaceState({}, "", "/process/42?cockpit=1");
    mocks.request.mockImplementation(async (path: string) => {
      if (path.endsWith("/summary")) throw new Error("refused");
      return { data: practice(), sentSub: "42" };
    });
    await renderPage();
    await waitFor(() => expect(summaryCalls()).toHaveLength(1));
    expect(screen.queryByTestId("practice-turn-strip")).not.toBeInTheDocument();
  });

  it("discards an older summary response after a document refresh", async () => {
    vi.stubEnv("NEXT_PUBLIC_PROCESS_COCKPIT", "preview");
    window.history.replaceState({}, "", "/process/42?cockpit=1");
    let releaseFirst: (value: {
      data: typeof summary;
      sentSub: string;
    }) => void = () => {};
    let reads = 0;
    mocks.request.mockImplementation((path: string) => {
      if (!path.endsWith("/summary"))
        return Promise.resolve({ data: practice(), sentSub: "42" });
      reads += 1;
      if (reads === 1) {
        return new Promise((resolve) => {
          releaseFirst = resolve;
        });
      }
      return Promise.resolve({
        data: { ...summary, turn: { ...summary.turn, label: "Our turn" } },
        sentSub: "42",
      });
    });
    await renderPage();
    await waitFor(() => expect(reads).toBe(1));
    fireEvent.click(screen.getByTestId("documents-change"));
    await screen.findByText("Our turn");
    expect(reads).toBe(2);
    // The first read answers last: it must not replace the newer one.
    await act(async () => {
      releaseFirst({ data: summary, sentSub: "42" });
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
    expect(screen.getByTestId("practice-turn-strip")).toHaveTextContent(
      "Our turn",
    );
    expect(screen.getByTestId("practice-turn-strip")).not.toHaveTextContent(
      "Client's turn",
    );
  });

  it("keeps the strip in place while a refresh is in flight, then shows the new turn", async () => {
    vi.stubEnv("NEXT_PUBLIC_PROCESS_COCKPIT", "preview");
    window.history.replaceState({}, "", "/process/42?cockpit=1");
    let releaseSecond: (value: {
      data: typeof summary;
      sentSub: string;
    }) => void = () => {};
    let reads = 0;
    mocks.request.mockImplementation((path: string) => {
      if (!path.endsWith("/summary"))
        return Promise.resolve({ data: practice(), sentSub: "42" });
      reads += 1;
      if (reads === 1) return Promise.resolve({ data: summary, sentSub: "42" });
      return new Promise((resolve) => {
        releaseSecond = resolve;
      });
    });
    await renderPage();
    expect(await screen.findByTestId("practice-turn-strip")).toHaveTextContent(
      "Client's turn",
    );
    fireEvent.click(screen.getByTestId("documents-change"));
    await waitFor(() => expect(reads).toBe(2));
    // No answer yet: the strip of before is still there, the page has not jumped.
    expect(screen.getByTestId("practice-turn-strip")).toHaveTextContent(
      "Client's turn",
    );
    await act(async () => {
      releaseSecond({
        data: {
          ...summary,
          turn: {
            who: "ours" as const,
            label: "Our turn",
            detail: "1 document to check",
          },
        } as unknown as typeof summary,
        sentSub: "42",
      });
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
    expect(screen.getByTestId("practice-turn-strip")).toHaveTextContent(
      "1 document to check",
    );
  });

  it("removes the strip when a refresh fails", async () => {
    vi.stubEnv("NEXT_PUBLIC_PROCESS_COCKPIT", "preview");
    window.history.replaceState({}, "", "/process/42?cockpit=1");
    let reads = 0;
    mocks.request.mockImplementation(async (path: string) => {
      if (!path.endsWith("/summary"))
        return { data: practice(), sentSub: "42" };
      reads += 1;
      if (reads === 1) return { data: summary, sentSub: "42" };
      throw new Error("refused");
    });
    await renderPage();
    await screen.findByTestId("practice-turn-strip");
    fireEvent.click(screen.getByTestId("documents-change"));
    await waitFor(() =>
      expect(
        screen.queryByTestId("practice-turn-strip"),
      ).not.toBeInTheDocument(),
    );
    expect(reads).toBe(2);
  });
});
