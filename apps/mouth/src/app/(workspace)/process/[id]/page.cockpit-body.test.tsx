import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import type { Practice } from "@/lib/api/crm/crm.types";
import { formatLongSpan } from "@/lib/utils/format-date";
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
vi.mock("./FilingCard", () => ({
  FilingCard: (props: { practiceId: number; canEdit: boolean }) => (
    <div
      data-testid="filing-card"
      data-practice={props.practiceId}
      data-can-edit={String(props.canEdit)}
    />
  ),
}));

vi.mock("./StayCard", () => ({
  StayCard: (props: {
    practiceId: number;
    canEdit: boolean;
    onChanged: () => void;
  }) => (
    <button
      type="button"
      data-testid="stay-card"
      data-practice={props.practiceId}
      data-can-edit={String(props.canEdit)}
      onClick={props.onChanged}
    />
  ),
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

  it("passes a trimmed nationality to the Client card and omits empty values", async () => {
    await renderCockpit(practice({ client_nationality: "  Italian  " }));
    const clientCard = screen.getByTestId("practice-client-card");
    expect(
      within(clientCard).getByText("Nationality", { exact: true }),
    ).toBeInTheDocument();
    expect(
      within(clientCard).getByText("Italian", { exact: true }),
    ).toBeInTheDocument();

    cleanup();
    await renderCockpit(practice({ client_nationality: undefined }));
    expect(
      within(screen.getByTestId("practice-client-card")).queryByText(
        "Nationality",
        { exact: true },
      ),
    ).not.toBeInTheDocument();

    cleanup();
    await renderCockpit(practice({ client_nationality: "   " }));
    expect(
      within(screen.getByTestId("practice-client-card")).queryByText(
        "Nationality",
        { exact: true },
      ),
    ).not.toBeInTheDocument();
  });

  it("passes the practice phone to the Client card's own contact value", async () => {
    await renderCockpit(practice({ client_phone: " +62 812 555 0101 " }));
    const card = screen.getByTestId("practice-client-card");
    const phone = within(card).getByRole("link", { name: "+62 812 555 0101" });
    expect(phone.closest("dd")).toHaveTextContent("+62 812 555 0101");
  });

  it("uses the practice client name as the client-page link text", async () => {
    await renderCockpit(practice({ client_name: "Maya Example" }));
    expect(
      within(screen.getByTestId("practice-client-card")).getByRole("link", {
        name: "Maya Example",
      }),
    ).toHaveAttribute("href", "/clients/7");
  });

  it("passes the expiry date to the Details card and omits an absent expiry", async () => {
    const now = vi
      .spyOn(Date, "now")
      .mockReturnValue(new Date("2026-12-13T00:00:00.000Z").getTime());
    await renderCockpit(practice({ expiry_date: "2027-01-12T00:00:00Z" }));
    const detailsCard = screen.getByTestId("practice-details-card");
    expect(
      within(detailsCard).getByText("Expires", { exact: true }),
    ).toBeInTheDocument();
    expect(detailsCard).toHaveTextContent("January 12, 2027");
    expect(detailsCard).toHaveTextContent("30d left");
    now.mockRestore();

    cleanup();
    await renderCockpit(practice({ expiry_date: undefined }));
    expect(
      within(screen.getByTestId("practice-details-card")).queryByText(
        "Expires",
        { exact: true },
      ),
    ).not.toBeInTheDocument();
  });

  it("uses the page's long-span formatter for expiries beyond a year", async () => {
    const now = new Date("2026-12-13T00:00:00.000Z").getTime();
    const days = 366;
    const nowSpy = vi.spyOn(Date, "now").mockReturnValue(now);
    try {
      await renderCockpit(
        practice({
          expiry_date: new Date(now + days * 86_400_000).toISOString(),
        }),
      );
      const card = screen.getByTestId("practice-details-card");
      expect(card).toHaveTextContent(`${formatLongSpan(days)} left`);
      expect(card).not.toHaveTextContent(`${days}d left`);
    } finally {
      nowSpy.mockRestore();
    }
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

  it("saves a picked invoice company, closes its picker, and returns focus to Change", async () => {
    mocks.getInvoiceCompanySuggestion.mockResolvedValue({
      autofill: true,
      suggested_company_id: null,
      companies: [{ id: 81, company_name: "PT Example Invoice" }],
    });
    mocks.updatePractice.mockResolvedValue(
      practice({
        invoice_company_id: 81,
        invoice_company_name: "PT Example Invoice",
      }),
    );
    await renderCockpit();
    const change = screen.getByRole("button", { name: "Change" });
    const slot = document.getElementById(change.getAttribute("aria-controls")!);
    fireEvent.click(change);
    fireEvent.change(await screen.findByRole("combobox"), {
      target: { value: "81" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(mocks.updatePractice).toHaveBeenCalledWith(42, {
        invoice_company_id: 81,
      }),
    );
    await waitFor(() => expect(slot?.childNodes).toHaveLength(0));
    expect(screen.getByTestId("practice-money-card")).toHaveTextContent(
      "PT Example Invoice",
    );
    expect(change).toHaveFocus();
  });

  it("keeps the invoice picker open and Invoice to unchanged when its save fails", async () => {
    mocks.getInvoiceCompanySuggestion.mockResolvedValue({
      autofill: true,
      suggested_company_id: null,
      companies: [{ id: 81, company_name: "PT Example Invoice" }],
    });
    mocks.updatePractice.mockRejectedValue(new Error("save failed"));
    await renderCockpit();
    const change = screen.getByRole("button", { name: "Change" });
    const slot = document.getElementById(change.getAttribute("aria-controls")!);
    fireEvent.click(change);
    fireEvent.change(await screen.findByRole("combobox"), {
      target: { value: "81" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(mocks.updatePractice).toHaveBeenCalledWith(42, {
        invoice_company_id: 81,
      }),
    );
    expect(
      within(slot!).getByTestId("invoice-company-card"),
    ).toBeInTheDocument();
    expect(screen.getByTestId("practice-money-card")).toHaveTextContent(
      "The client",
    );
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
    fireEvent.click(screen.getAllByTitle("Click to edit", { exact: true })[1]);
    expect(screen.getByLabelText("Final price")).toHaveValue(200);
    fireEvent.keyDown(screen.getByLabelText("Final price"), { key: "Escape" });
    fireEvent.click(
      screen.getByRole("button", { name: /Normal.*cycle priority/ }),
    );
    await waitFor(() =>
      expect(mocks.updatePractice).toHaveBeenCalledWith(42, {
        priority: "high",
      }),
    );
  });

  it("closes a price editor on Escape without saving the price", async () => {
    await renderCockpit(practice({ actual_price: 200, quoted_price: 100 }));
    const finalPriceButton = screen.getAllByTitle("Click to edit", {
      exact: true,
    })[1];
    fireEvent.click(finalPriceButton);
    fireEvent.change(screen.getByLabelText("Final price"), {
      target: { value: "999" },
    });
    fireEvent.keyDown(screen.getByLabelText("Final price"), { key: "Escape" });

    expect(screen.queryByLabelText("Final price")).not.toBeInTheDocument();
    const restoredPriceButton = screen.getAllByTitle("Click to edit", {
      exact: true,
    })[1];
    expect(restoredPriceButton).toHaveTextContent("200");
    expect(mocks.updatePractice).not.toHaveBeenCalledWith(42, {
      actual_price: 999,
    });

    fireEvent.click(screen.getAllByTitle("Click to edit", { exact: true })[0]);
    expect(screen.getByLabelText("Quoted price")).toBeInTheDocument();
  });

  it("unmounts the invoice picker when a merged update removes edit rights", async () => {
    mocks.updatePractice.mockResolvedValue(
      practice({ can_edit_process: false, priority: "high" }),
    );
    await renderCockpit();
    const change = screen.getByRole("button", { name: "Change" });
    const slot = document.getElementById(change.getAttribute("aria-controls")!);
    fireEvent.click(change);
    await screen.findByTestId("invoice-company-card");

    fireEvent.click(
      screen.getByRole("button", { name: /Normal.*cycle priority/ }),
    );
    await waitFor(() =>
      expect(mocks.updatePractice).toHaveBeenCalledWith(42, {
        priority: "high",
      }),
    );
    await waitFor(() => expect(slot?.childNodes).toHaveLength(0));
  });

  it("cancelling notes restores their saved value before the next edit", async () => {
    await renderCockpit();
    fireEvent.click(screen.getByRole("button", { name: "Edit notes" }));
    fireEvent.change(screen.getByLabelText("Notes"), {
      target: { value: "Unsaved note" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByTestId("practice-notes-card")).toHaveTextContent(
      "Saved note",
    );
    fireEvent.click(screen.getByRole("button", { name: "Edit notes" }));
    expect(screen.getByLabelText("Notes")).toHaveValue("Saved note");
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

  it("uses the address local part when the matching roster label is an address", async () => {
    mocks.teamOptions = [
      {
        value: "lead.person@example.test",
        label: "lead.person@example.test",
      },
    ];
    await renderCockpit(
      practice({
        client_email: undefined,
        client_lead: "Lead.Person@Example.Test",
      }),
    );
    const card = screen.getByTestId("practice-client-card");
    expect(card).toHaveTextContent("Lead.Person");
    expect(card.textContent).not.toContain("@");
  });

  it("uses the address local part when no roster entry matches the lead", async () => {
    await renderCockpit(
      practice({
        client_email: undefined,
        client_lead: "Lead.Person@Example.Test",
      }),
    );
    const card = screen.getByTestId("practice-client-card");
    expect(card).toHaveTextContent("Lead.Person");
    expect(card.textContent).not.toContain("@");
  });

  it("omits the Lead row when the stored lead is only whitespace", async () => {
    await renderCockpit(practice({ client_lead: "   " }));
    expect(
      within(screen.getByTestId("practice-client-card")).queryByText("Lead", {
        exact: true,
      }),
    ).not.toBeInTheDocument();
  });

  it("omits a lead with no local part and never exposes its address", async () => {
    await renderCockpit(
      practice({ client_email: undefined, client_lead: "@example.test" }),
    );
    const card = screen.getByTestId("practice-client-card");
    expect(within(card).queryByText("Lead", { exact: true })).toBeNull();
    expect(card.textContent).not.toContain("@");
  });

  it("keeps the newest saved status history over a later older response", async () => {
    const first = {
      from: "waiting_documents",
      to: "sending_invoice",
      by: "Member One",
      at: "2026-11-20T10:00:00.000Z",
    };
    const second = {
      from: "sending_invoice",
      to: "on_process",
      by: "Member Two",
      at: "2026-11-21T10:00:00.000Z",
    };
    const third = {
      from: "on_process",
      to: "completed",
      by: "Member Three",
      at: "2026-11-22T10:00:00.000Z",
    };
    const history = [second, first];
    mocks.updatePractice
      .mockResolvedValueOnce(
        practice({ notes: "First save", status_history: [third, ...history] }),
      )
      .mockResolvedValueOnce(
        practice({ notes: "Second save", status_history: [first] }),
      );
    await renderCockpit(practice({ status_history: history }));
    const card = screen.getByTestId("practice-status-history-card");
    expect(within(card).getAllByRole("listitem")).toHaveLength(2);
    expect(within(card).getAllByRole("listitem")[0]).toHaveTextContent(
      "Member Two",
    );
    expect(within(card).getAllByRole("listitem")[1]).toHaveTextContent(
      "Member One",
    );

    fireEvent.click(screen.getByRole("button", { name: "Edit notes" }));
    fireEvent.change(screen.getByLabelText("Notes"), {
      target: { value: "First save" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(within(card).getAllByRole("listitem")).toHaveLength(3),
    );
    expect(within(card).getAllByRole("listitem")[0]).toHaveTextContent(
      "Member Three",
    );

    fireEvent.click(screen.getByRole("button", { name: "Edit notes" }));
    fireEvent.change(screen.getByLabelText("Notes"), {
      target: { value: "Second save" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(mocks.updatePractice).toHaveBeenCalledWith(42, {
        notes: "Second save",
      }),
    );
    expect(within(card).getAllByRole("listitem")).toHaveLength(3);
  });

  it("uses status history to distinguish awaiting payment from not invoiced", async () => {
    const served = practice({
      status: "waiting_documents",
      payment_status: "unpaid",
      status_history: [
        {
          from: "waiting_documents",
          to: "sending_invoice",
          by: "Member One",
          at: "2026-11-20T10:00:00.000Z",
        },
      ],
    });
    await renderCockpit(served);
    expect(screen.getByTestId("practice-money-card")).toHaveTextContent(
      "Awaiting payment",
    );
  });

  it("shows Not invoiced yet without a status history", async () => {
    await renderCockpit(
      practice({
        status: "waiting_documents",
        payment_status: "unpaid",
        status_history: [],
      }),
    );
    expect(screen.getByTestId("practice-money-card")).toHaveTextContent(
      "Not invoiced yet",
    );
  });

  it("keeps the cockpit body read-only when editing is unavailable", async () => {
    await renderCockpit(practice({ can_edit_process: false }));
    for (const id of [
      "practice-client-card",
      "practice-money-card",
      "practice-details-card",
      "practice-status-history-card",
      "practice-notes-card",
    ])
      expect(screen.getByTestId(id)).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Change" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Edit notes" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByTitle("Click to edit")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /cycle priority/ }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByTestId("invoice-company-card"),
    ).not.toBeInTheDocument();
  });

  it("passes the practice facts to their own cockpit card rows", async () => {
    const email = "case.contact@example.test";
    await renderCockpit(
      practice({
        actual_price: 242000,
        client_email: email,
        completion_date: "2026-03-13T12:00:00.000Z",
        created_at: "2026-01-11T12:00:00.000Z",
        payment_status: "paid",
        priority: "urgent",
        quoted_price: 121000,
        start_date: "2026-02-12T12:00:00.000Z",
      }),
    );
    const valueAfter = (card: HTMLElement, label: string) => {
      const term = within(card).getByText(label, { exact: true });
      expect(term.tagName).toBe("DT");
      const definition = term.nextElementSibling;
      expect(definition?.tagName).toBe("DD");
      return definition as HTMLElement;
    };

    const details = screen.getByTestId("practice-details-card");
    expect(valueAfter(details, "Created")).toHaveTextContent(
      "January 11, 2026",
    );
    expect(valueAfter(details, "Started")).toHaveTextContent(
      "February 12, 2026",
    );
    expect(valueAfter(details, "Completed")).toHaveTextContent(
      "March 13, 2026",
    );
    expect(
      within(details).getByRole("button", {
        name: /Urgent.*cycle priority/,
      }),
    ).toHaveTextContent("Urgent");

    const client = screen.getByTestId("practice-client-card");
    const emailRow = valueAfter(client, "Email");
    expect(within(emailRow).getByRole("link", { name: email })).toHaveAttribute(
      "href",
      `mailto:${email}`,
    );

    const money = screen.getByTestId("practice-money-card");
    expect(valueAfter(money, "Quoted price")).toHaveTextContent("121.000");
    expect(valueAfter(money, "Final price")).toHaveTextContent("242.000");
    expect(valueAfter(money, "Payment")).toHaveTextContent("Paid");

    cleanup();
    await renderCockpit(practice({ payment_status: "partial" }));
    expect(
      valueAfter(screen.getByTestId("practice-money-card"), "Payment"),
    ).toHaveTextContent("Partly paid");
  });

  it("disables note actions and shows saving while a note save is pending", async () => {
    let resolveUpdate!: (updated: Practice) => void;
    const pendingUpdate = new Promise<Practice>((resolve) => {
      resolveUpdate = resolve;
    });
    mocks.updatePractice.mockReturnValueOnce(pendingUpdate);
    await renderCockpit();

    fireEvent.click(screen.getByRole("button", { name: "Edit notes" }));
    fireEvent.change(screen.getByLabelText("Notes"), {
      target: { value: "Saved after wait" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(mocks.updatePractice).toHaveBeenCalledWith(42, {
        notes: "Saved after wait",
      }),
    );

    const notes = screen.getByTestId("practice-notes-card");
    expect(within(notes).getByRole("button", { name: "Save" })).toBeDisabled();
    expect(
      within(notes).getByRole("button", { name: "Cancel" }),
    ).toBeDisabled();
    expect(
      within(notes).getByTestId("notes-saving-spinner"),
    ).toBeInTheDocument();

    resolveUpdate(practice({ notes: "Saved after wait" }));
    await waitFor(() =>
      expect(within(notes).queryByLabelText("Notes")).not.toBeInTheDocument(),
    );
    expect(notes).toHaveTextContent("Saved after wait");
  });

  it("disables priority cycling while its update is pending and then shows the new priority", async () => {
    let resolveUpdate!: (updated: Practice) => void;
    const pendingUpdate = new Promise<Practice>((resolve) => {
      resolveUpdate = resolve;
    });
    mocks.updatePractice.mockReturnValueOnce(pendingUpdate);
    await renderCockpit();

    const priority = screen.getByRole("button", {
      name: /Normal.*cycle priority/,
    });
    fireEvent.click(priority);
    await waitFor(() =>
      expect(mocks.updatePractice).toHaveBeenCalledWith(42, {
        priority: "high",
      }),
    );
    expect(priority).toBeDisabled();

    resolveUpdate(practice({ priority: "high" }));
    await waitFor(() => expect(priority).toBeEnabled());
    expect(
      screen.getByRole("button", { name: /High.*cycle priority/ }),
    ).toHaveTextContent("High");
  });

  it("shows price saving in place of Save until the saved price closes its editor", async () => {
    let resolveUpdate!: (updated: Practice) => void;
    const pendingUpdate = new Promise<Practice>((resolve) => {
      resolveUpdate = resolve;
    });
    mocks.updatePractice.mockReturnValueOnce(pendingUpdate);
    await renderCockpit(
      practice({ actual_price: 242000, quoted_price: 121000 }),
    );

    fireEvent.click(screen.getAllByTitle("Click to edit", { exact: true })[0]);
    fireEvent.change(screen.getByLabelText("Quoted price"), {
      target: { value: "123000" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(mocks.updatePractice).toHaveBeenCalledWith(42, {
        quoted_price: 123000,
      }),
    );

    const money = screen.getByTestId("practice-money-card");
    expect(within(money).getByLabelText("Saving")).toBeInTheDocument();
    expect(
      within(money).queryByRole("button", { name: "Save" }),
    ).not.toBeInTheDocument();

    resolveUpdate(practice({ actual_price: 242000, quoted_price: 123000 }));
    await waitFor(() =>
      expect(
        within(money).queryByLabelText("Quoted price"),
      ).not.toBeInTheDocument(),
    );
    expect(
      within(money).getByText("Quoted price", { exact: true })
        .nextElementSibling,
    ).toHaveTextContent("123.000");
  });

  it("keeps the base API calls when the cockpit is not shown", async () => {
    render(<CaseDetailPage />);
    await screen.findByText("Client Information");
    for (const id of [
      "practice-client-card",
      "practice-money-card",
      "practice-details-card",
      "practice-status-history-card",
      "practice-notes-card",
    ])
      expect(screen.queryByTestId(id)).not.toBeInTheDocument();
    expect(screen.getByText("Client Information")).toBeInTheDocument();
    expect(screen.getByText("Process Details")).toBeInTheDocument();
    await waitFor(() => expect(mocks.getProfile).toHaveBeenCalled());
    expect(mocks.getProfile.mock.calls).toEqual([[]]);
    expect(mocks.request.mock.calls).toEqual([["/api/crm/practices/42"]]);
    expect(mocks.isAdmin.mock.calls).toEqual([[], []]);
    expect(mocks.getInvoiceCompanySuggestion.mock.calls).toEqual([
      [7, "kitas_application"],
    ]);
  });
});

describe("CaseDetailPage filing card", () => {
  async function renderLook(served: Practice, cockpit: boolean) {
    if (cockpit) {
      vi.stubEnv("NEXT_PUBLIC_PROCESS_COCKPIT", "preview");
      window.history.replaceState({}, "", "/process/42?cockpit=1");
    }
    mocks.request.mockResolvedValue({ data: served, sentSub: "42" });
    render(<CaseDetailPage />);
  }

  it.each([true, false])(
    "draws the card on an On Process practice (cockpit %s) with the delivery right",
    async (cockpit) => {
      await renderLook(
        practice({ status: "on_process", payment_status: "paid" }),
        cockpit,
      );
      const card = await screen.findByTestId("filing-card");
      expect(card.getAttribute("data-practice")).toBe("42");
      expect(card.getAttribute("data-can-edit")).toBe("true");
    },
  );

  it("gives no form to a caller who may edit the practice but not manage its delivery", async () => {
    await renderLook(
      practice({
        status: "on_process",
        can_edit_process: true,
        can_manage_delivery: false,
      }),
      true,
    );
    const card = await screen.findByTestId("filing-card");
    expect(card.getAttribute("data-can-edit")).toBe("false");
  });

  it.each(["waiting_documents", "inquiry", "completed", "sending_invoice"])(
    "draws no card on a %s practice",
    async (status) => {
      await renderLook(practice({ status }), true);
      await screen.findByTestId("practice-client-card");
      expect(screen.queryByTestId("filing-card")).toBeNull();
    },
  );
});

describe("CaseDetailPage clock card", () => {
  async function renderLook(served: Practice) {
    vi.stubEnv("NEXT_PUBLIC_PROCESS_COCKPIT", "preview");
    window.history.replaceState({}, "", "/process/42?cockpit=1");
    mocks.request.mockResolvedValue({ data: served, sentSub: "42" });
    render(<CaseDetailPage />);
  }

  it("draws the card on a completed practice with the delivery right and refreshes the client when it opens an extension", async () => {
    await renderLook(practice({ status: "completed" }));
    const card = await screen.findByTestId("stay-card");
    expect(card.getAttribute("data-practice")).toBe("42");
    expect(card.getAttribute("data-can-edit")).toBe("true");
    mocks.invalidateClient.mockClear();
    card.click();
    expect(mocks.invalidateClient).toHaveBeenCalledTimes(1);
  });

  it("gives no action to a caller who may not manage the delivery", async () => {
    await renderLook(
      practice({ status: "completed", can_manage_delivery: false }),
    );
    const card = await screen.findByTestId("stay-card");
    expect(card.getAttribute("data-can-edit")).toBe("false");
  });

  it.each(["on_process", "waiting_documents", "inquiry", "sending_invoice"])(
    "draws no card on a %s practice",
    async (status) => {
      await renderLook(practice({ status }));
      await screen.findByTestId("practice-client-card");
      expect(screen.queryByTestId("stay-card")).toBeNull();
    },
  );
});
