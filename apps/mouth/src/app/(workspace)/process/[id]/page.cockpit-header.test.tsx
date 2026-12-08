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
});

describe("the cockpit header on the page", () => {
  it("draws one header in place of the old header and the old stepper, with no price chip", async () => {
    const header = await drawCockpit({
      practice: practice({ quoted_price: 1000, actual_price: 900 }),
    });
    expect(screen.getAllByTestId("practice-cockpit-header")).toHaveLength(1);
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(
      screen.getAllByRole("button", { name: "More options" }),
    ).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: "Back" })).toHaveLength(1);
    expect(screen.queryByTitle("Actual price")).toBeNull();
    expect(screen.queryByTitle("Quoted price (not yet invoiced)")).toBeNull();
    expect(within(header).queryByText("est")).toBeNull();
    expect(oldSteps()).toHaveLength(0);
    expect(steps()).toHaveLength(5);
    expect(within(header).getByRole("heading", { level: 1 })).toHaveTextContent(
      "Investor KITAS #42",
    );
  });

  it("draws the turn strip once, inside the header, before the facts card", async () => {
    const header = await drawCockpit({
      summary: { ...summary, facts },
    });
    const strip = await screen.findByTestId("practice-turn-strip");
    const card = await screen.findByTestId("practice-facts-strip");
    expect(screen.getAllByTestId("practice-turn-strip")).toHaveLength(1);
    expect(header.contains(strip)).toBe(true);
    expect(header.contains(card)).toBe(false);
    expect(strip.compareDocumentPosition(card)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
    expect(header).toHaveAttribute("data-turn-attached", "true");
  });

  it("draws no turn strip, and closes the block with the stages, without a turn", async () => {
    const header = await drawCockpit({
      summary: { ...summary, turn: null },
    });
    await waitFor(() => expect(summaryCalls()).toHaveLength(1));
    expect(screen.queryByTestId("practice-turn-strip")).toBeNull();
    expect(header).toHaveAttribute("data-turn-attached", "false");
  });

  it("draws the old header and the old stepper, and no new header, when the cockpit is not shown", async () => {
    serve({});
    render(<CaseDetailPage />);
    await screen.findByTestId("documents-change");
    expect(
      screen.getByRole("heading", { name: "KITAS APPLICATION #42" }),
    ).toBeTruthy();
    expect(screen.queryByTestId("practice-cockpit-header")).toBeNull();
    expect(screen.queryByTestId("practice-step")).toBeNull();
    expect(oldSteps()).toHaveLength(5);
    expect(summaryCalls()).toHaveLength(0);
  });

  it("draws the old look in preview mode without the cockpit switch", async () => {
    vi.stubEnv("NEXT_PUBLIC_PROCESS_COCKPIT", "preview");
    serve({});
    render(<CaseDetailPage />);
    await screen.findByTestId("documents-change");
    expect(screen.queryByTestId("practice-cockpit-header")).toBeNull();
    expect(oldSteps()).toHaveLength(5);
  });
});

describe("the cockpit header, what its buttons do", () => {
  it("opens the edit dialog from Edit", async () => {
    const header = await drawCockpit();
    fireEvent.click(within(header).getByRole("button", { name: "Edit" }));
    expect(
      await screen.findByRole("heading", { name: "Edit Process #42" }),
    ).toBeTruthy();
  });

  it("goes back from Back", async () => {
    const header = await drawCockpit();
    fireEvent.click(within(header).getByRole("button", { name: "Back" }));
    expect(mocks.back).toHaveBeenCalledTimes(1);
  });

  it("sends the status of a stage click and follows the answer", async () => {
    await drawCockpit({ practice: practice({ status: "inquiry" }) });
    expect(steps()[0]).toHaveAttribute("aria-current", "step");
    mocks.updatePractice.mockResolvedValue(
      practice({ status: "waiting_documents" }),
    );
    fireEvent.click(steps()[1]);
    await waitFor(() =>
      expect(mocks.updatePractice).toHaveBeenCalledWith(42, {
        status: "waiting_documents",
      }),
    );
    await waitFor(() =>
      expect(steps()[1]).toHaveAttribute("aria-current", "step"),
    );
    expect(steps()[0]).not.toHaveAttribute("aria-current");
    expect(steps()[0]).toHaveAttribute("data-state", "past");
  });

  it("enables Documents on an open inquiry and sends nothing when it is clicked", async () => {
    await drawCockpit({
      practice: practice({
        status: "inquiry",
        practice_type_code: "open_inquiry",
        practice_type_name: "Open inquiry",
      }),
    });
    expect(steps()[1]).toBeEnabled();
    fireEvent.click(steps()[1]);
    await waitFor(() =>
      expect(mocks.toastError).toHaveBeenCalledWith(
        "Select a service first",
        expect.any(String),
      ),
    );
    expect(mocks.updatePractice).not.toHaveBeenCalled();
  });

  it("disables Invoice without a quoted price, with the reason in its title", async () => {
    await drawCockpit({
      practice: practice({ status: "inquiry", quoted_price: undefined }),
    });
    expect(steps()[2]).toBeDisabled();
    expect(steps()[2]).toHaveAttribute(
      "title",
      `Invoice — ${QUOTED_PRICE_REQUIRED_TEXT_ID}`,
    );
    fireEvent.click(steps()[2]);
    expect(mocks.updatePractice).not.toHaveBeenCalled();
  });

  it("writes the address with the cockpit switch on Copy link, and says so", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });
    await drawCockpit();
    fireEvent.click(screen.getByRole("button", { name: "More options" }));
    fireEvent.click(screen.getByRole("button", { name: "Copy link" }));
    expect(writeText).toHaveBeenCalledTimes(1);
    expect(writeText.mock.calls[0][0]).toBe(window.location.href);
    expect(writeText.mock.calls[0][0]).toContain("?cockpit=1");
    expect(mocks.toastSuccess).toHaveBeenCalledWith(
      "Copied",
      "Process link copied to clipboard",
    );
  });

  it("sends nothing when the deletion is refused at the confirmation", async () => {
    vi.mocked(window.confirm).mockReturnValue(false);
    await drawCockpit();
    fireEvent.click(screen.getByRole("button", { name: "More options" }));
    fireEvent.click(screen.getByRole("button", { name: "Delete process" }));
    expect(window.confirm).toHaveBeenCalledTimes(1);
    await act(async () => {
      await Promise.resolve();
    });
    expect(mocks.deletePractice).not.toHaveBeenCalled();
    expect(mocks.push).not.toHaveBeenCalled();
    expect(sonnerToast.success).not.toHaveBeenCalled();
  });

  it("deletes after the confirmation and moves to /process", async () => {
    await drawCockpit();
    fireEvent.click(screen.getByRole("button", { name: "More options" }));
    fireEvent.click(screen.getByRole("button", { name: "Delete process" }));
    await waitFor(() => expect(mocks.push).toHaveBeenCalledWith("/process"));
    expect(mocks.deletePractice).toHaveBeenCalledWith(
      42,
      "operator@example.test",
    );
    expect(mocks.invalidateClient).toHaveBeenCalled();
    expect(sonnerToast.success).toHaveBeenCalledWith("Process deleted");
  });

  it("shows the failure toast and stays when the deletion fails", async () => {
    mocks.deletePractice.mockRejectedValue(new Error("refused"));
    await drawCockpit();
    fireEvent.click(screen.getByRole("button", { name: "More options" }));
    fireEvent.click(screen.getByRole("button", { name: "Delete process" }));
    await waitFor(() =>
      expect(sonnerToast.error).toHaveBeenCalledWith(
        "Failed to delete process",
      ),
    );
    expect(mocks.push).not.toHaveBeenCalled();
    expect(sonnerToast.success).not.toHaveBeenCalled();
  });
});

describe("the cockpit header, read only", () => {
  it("offers no Edit, no Delete process, and every stage disabled", async () => {
    const header = await drawCockpit({
      practice: practice({ can_edit_process: false }),
    });
    expect(within(header).queryByRole("button", { name: "Edit" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "More options" }));
    expect(screen.getByRole("button", { name: "Copy link" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Delete process" })).toBeNull();
    expect(steps().every((step) => (step as HTMLButtonElement).disabled)).toBe(
      true,
    );
  });
});

describe("the cockpit header, the age pill and the date", () => {
  it("draws both from the summary of this practice and this status", async () => {
    await drawCockpit();
    const pill = await screen.findByTestId("stage-age-pill");
    expect(pill).toHaveTextContent("3d in status");
    expect(pill).toHaveAttribute("title", "Since 26 Nov");
    expect(steps()[1]).toHaveTextContent("since 26 Nov");
    expect(steps()[0]).not.toHaveTextContent("since");
  });

  it("draws neither while the summary has not arrived, the header being drawn all the same", async () => {
    mocks.request.mockImplementation((path: string) =>
      path.endsWith("/summary")
        ? new Promise(() => {})
        : Promise.resolve({ data: practice(), sentSub: "42" }),
    );
    showCockpit();
    render(<CaseDetailPage />);
    await screen.findByTestId("practice-cockpit-header");
    await waitFor(() => expect(summaryCalls()).toHaveLength(1));
    expect(screen.queryByTestId("stage-age-pill")).toBeNull();
    expect(screen.queryByText(/since/)).toBeNull();
    expect(steps()).toHaveLength(5);
  });

  it("draws neither for a summary of another practice", async () => {
    await drawCockpit({ summary: { ...summary, practice_id: 99 } });
    await waitFor(() => expect(summaryCalls()).toHaveLength(1));
    await act(async () => {
      await Promise.resolve();
    });
    expect(screen.queryByTestId("stage-age-pill")).toBeNull();
    expect(screen.queryByText(/since/)).toBeNull();
    expect(screen.queryByTestId("practice-turn-strip")).toBeNull();
  });

  it("draws neither for a summary of another status", async () => {
    await drawCockpit({
      summary: {
        ...summary,
        status: "inquiry",
        stage: { key: "inquiry", since: "2026-11-01T12:00:00Z", days: 28 },
      },
    });
    await waitFor(() => expect(summaryCalls()).toHaveLength(1));
    await act(async () => {
      await Promise.resolve();
    });
    expect(screen.queryByTestId("stage-age-pill")).toBeNull();
    expect(screen.queryByText(/since/)).toBeNull();
  });

  it("draws neither when the read fails, and the header stays", async () => {
    await drawCockpit({ summary: new Error("refused") });
    await waitFor(() => expect(summaryCalls()).toHaveLength(1));
    await act(async () => {
      await Promise.resolve();
    });
    expect(screen.queryByTestId("stage-age-pill")).toBeNull();
    expect(screen.queryByText(/since/)).toBeNull();
    expect(screen.getByTestId("practice-cockpit-header")).toBeTruthy();
  });

  it("draws neither after a status change until the new summary arrives, then the new ones", async () => {
    let release: (value: unknown) => void = () => {};
    let reads = 0;
    showCockpit();
    mocks.request.mockImplementation((path: string) => {
      if (!path.endsWith("/summary"))
        return Promise.resolve({
          data: practice({ status: "inquiry" }),
          sentSub: "42",
        });
      reads += 1;
      if (reads === 1)
        return Promise.resolve({
          data: {
            ...summary,
            status: "inquiry",
            stage: { key: "inquiry", since: "2026-11-20T12:00:00Z", days: 9 },
          },
          sentSub: "42",
        });
      return new Promise((resolve) => {
        release = resolve;
      });
    });
    mocks.updatePractice.mockResolvedValue(
      practice({ status: "waiting_documents" }),
    );
    render(<CaseDetailPage />);
    expect(await screen.findByTestId("stage-age-pill")).toHaveTextContent(
      "1w in status",
    );
    fireEvent.click(steps()[1]);
    await waitFor(() => expect(reads).toBe(2));
    await waitFor(() =>
      expect(screen.queryByTestId("stage-age-pill")).toBeNull(),
    );
    expect(screen.queryByText(/since/)).toBeNull();
    expect(steps()[1]).toHaveAttribute("aria-current", "step");
    await act(async () => {
      release({ data: summary, sentSub: "42" });
      await Promise.resolve();
    });
    expect(await screen.findByTestId("stage-age-pill")).toHaveTextContent(
      "3d in status",
    );
    expect(steps()[1]).toHaveTextContent("since 26 Nov");
  });

  it("draws no pill for a stage of less than a day", async () => {
    await drawCockpit({
      summary: { ...summary, stage: { key: "documents", since: NOW, days: 0 } },
    });
    await waitFor(() => expect(summaryCalls()).toHaveLength(1));
    await screen.findByTestId("practice-turn-strip");
    expect(screen.queryByTestId("stage-age-pill")).toBeNull();
    expect(steps()[1]).toHaveTextContent("since 29 Nov");
  });
});

describe("the cockpit header, a cancelled practice", () => {
  it("draws the status pill and marks no stage current", async () => {
    await drawCockpit({
      practice: practice({ status: "cancelled" }),
      summary: { ...summary, status: "cancelled" },
    });
    expect(screen.getByTestId("status-pill")).toHaveTextContent("Cancelled");
    expect(steps().some((step) => step.hasAttribute("aria-current"))).toBe(
      false,
    );
    expect(steps().every((step) => step.dataset.state === "next")).toBe(true);
  });

  it("draws no status pill for a status that has a stage", async () => {
    await drawCockpit();
    expect(screen.queryByTestId("status-pill")).toBeNull();
  });
});

describe("the cockpit header, the title, the client and the owner", () => {
  it("takes the title from the type name, else from the code, else Process", async () => {
    await drawCockpit({
      practice: practice({ practice_type_name: "  Named  " }),
    });
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Named #42",
    );
  });

  it.each([
    ["blank", { practice_type_name: "   " }, "KITAS APPLICATION #42"],
    [
      "absent",
      { practice_type_name: undefined, practice_type_code: "" },
      "Process #42",
    ],
  ])("falls back for a %s type name", async (_, over, heading) => {
    await drawCockpit({ practice: practice(over as Partial<Practice>) });
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      heading,
    );
  });

  it("reads Client #id when the server removed the name", async () => {
    const header = await drawCockpit({
      practice: practice({ client_name: undefined }),
    });
    expect(header).toHaveTextContent("Client #7");
    expect(header).not.toHaveTextContent("(#7)");
  });

  it("reads the client's whole name, trimmed", async () => {
    const header = await drawCockpit({
      practice: practice({ client_name: "  I Wayan Example Putra " }),
    });
    expect(header).toHaveTextContent("Client I Wayan Example Putra (#7)");
  });

  it("takes the owner from assignee_name first, whole and trimmed", async () => {
    mocks.team.mockReturnValue([
      { value: "lead@example.test", label: "Team Label", avatar: null },
    ]);
    const header = await drawCockpit({
      practice: practice({
        assignee_name: "  Ni Made Sample Dewi ",
        assigned_to: "lead@example.test",
      }),
    });
    expect(header).toHaveTextContent("Owner Ni Made Sample Dewi");
    expect(header).not.toHaveTextContent("Team Label");
  });

  it("then from the team member's label", async () => {
    mocks.team.mockReturnValue([
      { value: "lead@example.test", label: "Team Label", avatar: null },
    ]);
    const header = await drawCockpit({
      practice: practice({
        assignee_name: "  ",
        assigned_to: "lead@example.test",
      }),
    });
    expect(header).toHaveTextContent("Owner Team Label");
  });

  it("then from the part of the address before the @", async () => {
    const header = await drawCockpit({
      practice: practice({
        assignee_name: null,
        assigned_to: "lead@example.test",
      }),
    });
    expect(header).toHaveTextContent("Owner lead");
    expect(header).not.toHaveTextContent("example.test");
  });

  it("reads No owner when there is none", async () => {
    const header = await drawCockpit({
      practice: practice({ assignee_name: null, assigned_to: null }),
    });
    expect(header).toHaveTextContent("No owner");
  });
});

describe("the cockpit header, parity with the old stepper", () => {
  const STATUSES = [
    "inquiry",
    "waiting_documents",
    "sending_invoice",
    "on_process",
    "completed",
    "cancelled",
    "waiting_payment",
    "quotation_sent",
    "in_progress",
    "submitted_to_gov",
    "approved",
    "some_unknown_word",
  ];
  const combos = STATUSES.flatMap((status) =>
    [true, false].flatMap((canEdit) =>
      [1000, undefined].map(
        (price) =>
          [status, canEdit, price] as [string, boolean, number | undefined],
      ),
    ),
  );

  it.each(combos)(
    "%s, canEdit=%s, price=%s: same label, disabled and title, same current stage",
    async (status, canEdit, price) => {
      const served = practice({
        status,
        can_edit_process: canEdit,
        quoted_price: price,
      });
      serve({ practice: served, summary: { ...summary, status } });

      const old = render(<CaseDetailPage />);
      await screen.findByTestId("documents-change");
      const before = oldSteps().map((button) => ({
        label: button.querySelector("span:last-of-type")?.textContent,
        disabled: (button as HTMLButtonElement).disabled,
        title: button.getAttribute("title"),
        current: (button.getAttribute("title") ?? "").startsWith("Current: "),
      }));
      old.unmount();
      expect(before).toHaveLength(5);

      showCockpit();
      render(<CaseDetailPage />);
      await screen.findByTestId("practice-cockpit-header");
      const after = steps().map((button) => ({
        label: button.childNodes[0]?.textContent,
        disabled: (button as HTMLButtonElement).disabled,
        title: button.getAttribute("title"),
        current: button.getAttribute("aria-current") === "step",
      }));
      expect(after).toEqual(before);
    },
  );
});

describe("why Processing is locked, written on the page (K140)", () => {
  const TEXT =
    "Processing dimulai otomatis setelah Accounting mengonfirmasi pembayaran lunas. Status pembayaran saat ini: ";

  const drawPage = async (cockpit: boolean, over: Partial<Practice>) => {
    if (cockpit) showCockpit();
    const served = practice({ status: "sending_invoice", ...over });
    serve({ practice: served });
    render(<CaseDetailPage />);
    await screen.findByTestId("documents-change");
  };

  describe.each([
    ["the old stepper", false],
    ["the cockpit header", true],
  ])("under %s", (_, cockpit) => {
    it.each([
      ["unpaid", "belum dibayar"],
      ["partial", "dibayar sebagian"],
      [undefined, "belum dibayar"],
    ])("says it and the payment status %s", async (payment, words) => {
      await drawPage(cockpit, {
        payment_status: payment as Practice["payment_status"],
      });
      const note = screen.getByTestId("processing-lock-note");
      expect(note).toBeVisible();
      expect(note).toHaveTextContent(`${TEXT}${words}.`);
      expect(note.closest("button")).toBeNull();
    });

    it("after an old payment was confirmed, does not promise an automatic start and says who starts it", async () => {
      await drawPage(cockpit, { payment_status: "paid" });
      const note = screen.getByTestId("processing-lock-note");
      expect(note).toHaveTextContent(
        "Pembayaran sudah tercatat lunas, tetapi kasus ini belum dimulai: pembayaran lama dikonfirmasi tanpa memulai kasus, dan pemilik kasus tidak bisa memulai Processing sendiri. Minta Accounting membatalkan konfirmasi itu di Done today, lalu mengonfirmasi lagi dengan pilihan Yes. Status pembayaran saat ini: tercatat lunas.",
      );
      expect(note).not.toHaveTextContent("dimulai otomatis");
      expect(note).not.toHaveTextContent("menunggu konfirmasi Accounting");
    });

    it("says it for a legacy status folded into the Invoice stage", async () => {
      await drawPage(cockpit, { status: "waiting_payment" });
      expect(screen.getByTestId("processing-lock-note")).toBeVisible();
    });

    it.each([
      "inquiry",
      "waiting_documents",
      "on_process",
      "completed",
      "cancelled",
    ])("says nothing for a practice in %s", async (status) => {
      await drawPage(cockpit, { status });
      expect(screen.queryByTestId("processing-lock-note")).toBeNull();
    });
  });
});

describe("why Done is locked until Accounting records it paid", () => {
  const drawPage = async (over: Partial<Practice>) => {
    serve({ practice: practice(over) });
    render(<CaseDetailPage />);
    await screen.findByTestId("documents-change");
  };

  it.each([
    ["on_process", "unpaid", "belum dibayar"],
    ["in_progress", "partial", "sebagian"],
    ["submitted_to_gov", "", "belum dibayar"],
    ["approved", "unpaid", "belum dibayar"],
  ])(
    "a %s practice with payment %s says so on the page",
    async (status, payment, words) => {
      await drawPage({ status, payment_status: payment });
      const note = screen.getByTestId("done-lock-note");
      expect(note).toBeVisible();
      expect(note).toHaveAttribute("role", "note");
      expect(note.querySelector("strong")).toHaveTextContent(words);
    },
  );

  it.each([
    ["on_process", "paid"],
    ["completed", "unpaid"],
    ["sending_invoice", "unpaid"],
  ])("a %s practice with payment %s says nothing", async (status, payment) => {
    await drawPage({ status, payment_status: payment });
    expect(screen.queryByTestId("done-lock-note")).toBeNull();
  });
});
