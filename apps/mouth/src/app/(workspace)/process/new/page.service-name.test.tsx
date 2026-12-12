import React from "react";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { mockGetCatalog, mockCreatePractice } = vi.hoisted(() => ({
  mockGetCatalog: vi.fn(),
  mockCreatePractice: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => ({
    get: (key: string) => (key === "client_id" ? "7" : null),
  }),
}));

vi.mock("@/lib/api", () => ({
  api: {
    getProfile: vi
      .fn()
      .mockResolvedValue({ email: "synthetic.team@example.test" }),
    isAdmin: vi.fn(() => true),
    crm: {
      getPracticeTypesCatalog: mockGetCatalog,
      getClient: vi.fn().mockResolvedValue({
        id: 7,
        full_name: "Synthetic Process Client",
        email: "synthetic.process@example.test",
        status: "active",
        client_type: "individual",
      }),
      getFamilyMembers: vi.fn().mockResolvedValue([]),
      getClientPractices: vi.fn().mockResolvedValue([]),
      createPractice: mockCreatePractice,
      getInvoiceCompanySuggestion: vi.fn().mockResolvedValue({
        autofill: true,
        suggested_company_id: null,
        companies: [],
      }),
      searchInvoiceCompanies: vi.fn().mockResolvedValue({ companies: [] }),
      getClients: vi.fn().mockResolvedValue({ clients: [] }),
    },
  },
}));

vi.mock("@/hooks/useTeamMembers", () => ({
  useTeamMemberOptions: () => ({ options: [] }),
}));

vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ success: vi.fn(), error: vi.fn(), warning: vi.fn() }),
}));

vi.mock("@/components/partners/ReferrerDropdown", () => ({
  ReferrerDropdown: () => null,
}));

vi.mock("@/lib/api/partners/partners", () => ({ createReferral: vi.fn() }));

vi.mock("@/lib/metrics/cases-metrics", () => ({
  casesMetrics: new Proxy({}, { get: () => vi.fn() }),
}));

vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), info: vi.fn(), warn: vi.fn(), debug: vi.fn() },
}));

const svc = (code: string, name: string) => ({
  code,
  name,
  description: null,
  base_price: null,
  typical_duration_days: null,
  match_terms: [],
});

const CATALOG = {
  categories: [
    {
      code: "other",
      label: "Other",
      services: [svc("other_custom", "Custom"), svc("zz_plain", "Plain")],
    },
  ],
};

async function open(user: ReturnType<typeof userEvent.setup>, service: string) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const { default: NewPracticePage } = await import("./page");
  render(
    <QueryClientProvider client={queryClient}>
      <NewPracticePage />
    </QueryClientProvider>,
  );
  await screen.findByText("Synthetic Process Client");
  const selects = await screen.findAllByRole("combobox");
  await user.selectOptions(selects[0], "other");
  await user.selectOptions(selects[1], service);
}

const nameField = () => screen.queryByLabelText("Service name");
const notes = () =>
  screen.getByPlaceholderText(/Special requirements/) as HTMLTextAreaElement;
const create = (user: ReturnType<typeof userEvent.setup>) =>
  user.click(screen.getByRole("button", { name: "Create Process" }));

describe("service name of a Custom practice on the New Process form", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockGetCatalog.mockResolvedValue(CATALOG);
    mockCreatePractice.mockResolvedValue({ id: 71 });
  });
  afterEach(cleanup);

  it("is shown only while the service is Custom, with a real label", async () => {
    const user = userEvent.setup();
    await open(user, "zz_plain");
    expect(nameField()).toBeNull();
    await user.selectOptions(
      screen.getAllByRole("combobox")[1],
      "other_custom",
    );
    const field = nameField() as HTMLInputElement;
    expect(field).toBeInTheDocument();
    expect(field.maxLength).toBe(120);
    expect(field).toHaveAttribute("aria-required", "true");
    expect(field).not.toHaveAttribute("aria-invalid");
  });

  it.each([
    ["blank", "   "],
    ["too short", "ab"],
  ])("refuses a %s name and says why under the field", async (_n, typed) => {
    const user = userEvent.setup();
    await open(user, "other_custom");
    if (typed) await user.type(nameField() as HTMLInputElement, typed);
    await create(user);
    const message = await screen.findByText("Enter the name of the service");
    expect(message).toHaveAttribute("id", "service-name-error");
    expect(nameField()).toHaveAttribute("aria-invalid", "true");
    expect(nameField()).toHaveAttribute(
      "aria-describedby",
      "service-name-error",
    );
    expect(mockCreatePractice).not.toHaveBeenCalled();
  });

  it("sends the trimmed name as title and keeps the notes as notes", async () => {
    const user = userEvent.setup();
    await open(user, "other_custom");
    await user.type(
      nameField() as HTMLInputElement,
      "  Example bespoke service  ",
    );
    await user.type(notes(), "an example note");
    await create(user);
    await waitFor(() => expect(mockCreatePractice).toHaveBeenCalled());
    const sent = mockCreatePractice.mock.calls[0][0];
    expect(sent).toMatchObject({
      practice_type_code: "other_custom",
      title: "Example bespoke service",
      notes: "an example note",
    });
  });

  it("accepts exactly 3 characters", async () => {
    const user = userEvent.setup();
    await open(user, "other_custom");
    await user.type(nameField() as HTMLInputElement, "abc");
    await create(user);
    await waitFor(() => expect(mockCreatePractice).toHaveBeenCalled());
    expect(mockCreatePractice.mock.calls[0][0].title).toBe("abc");
  });

  it("sends no title after a name was typed and the service was switched away", async () => {
    const user = userEvent.setup();
    await open(user, "other_custom");
    await user.type(nameField() as HTMLInputElement, "Example bespoke service");
    await user.selectOptions(screen.getAllByRole("combobox")[1], "zz_plain");
    expect(nameField()).toBeNull();
    await create(user);
    await waitFor(() => expect(mockCreatePractice).toHaveBeenCalled());
    const sent = mockCreatePractice.mock.calls[0][0];
    expect(sent.practice_type_code).toBe("zz_plain");
    expect(sent).not.toHaveProperty("title");
  });
});
