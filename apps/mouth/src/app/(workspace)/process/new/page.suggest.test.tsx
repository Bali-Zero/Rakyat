import React from "react";
import { cleanup, render, screen } from "@testing-library/react";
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

const svc = (
  code: string,
  name: string,
  terms: string[],
  price: number | null = null,
) => ({
  code,
  name,
  description: null,
  base_price: price,
  typical_duration_days: null,
  match_terms: terms,
});

function catalog(extra: ReturnType<typeof svc>[] = []) {
  return {
    categories: [
      {
        code: "kitas",
        label: "KITAS",
        services: [
          svc(
            "zz_d12_1yr",
            "ZZ D12 One Year",
            ["zz d12 one year", "d12"],
            1500000,
          ),
          svc(
            "zz_d12_2yr",
            "ZZ D12 Two Years",
            ["zz d12 two years", "d12"],
            2500000,
          ),
          ...extra,
        ],
      },
      {
        code: "other",
        label: "Other",
        services: [
          svc("other_custom", "Custom", []),
          svc("zz_plain", "Plain", []),
        ],
      },
    ],
  };
}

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

const note = () =>
  screen.getByPlaceholderText(/Special requirements/) as HTMLTextAreaElement;
const price = () =>
  screen.getByPlaceholderText("Auto-filled from catalog") as HTMLInputElement;

describe("custom type suggestion on the New Process form", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockGetCatalog.mockResolvedValue(catalog());
  });
  afterEach(cleanup);

  it("is not shown while another service is chosen", async () => {
    const user = userEvent.setup();
    await open(user, "zz_plain");
    await user.type(note(), "D12");
    expect(screen.queryByTestId("custom-type-suggestion")).toBeNull();
  });

  it("is not shown for a blank note on Custom", async () => {
    const user = userEvent.setup();
    await open(user, "other_custom");
    expect(screen.queryByTestId("custom-type-suggestion")).toBeNull();
    await user.type(note(), "   ");
    expect(screen.queryByTestId("custom-type-suggestion")).toBeNull();
  });

  it("offers both D12 types for Custom and a note of D12", async () => {
    const user = userEvent.setup();
    await open(user, "other_custom");
    await user.type(note(), "D12");
    expect(screen.getByText("Looks like one of these")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "ZZ D12 One Year" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "ZZ D12 Two Years" }),
    ).toBeInTheDocument();
  });

  it("offers one type with a single button", async () => {
    const user = userEvent.setup();
    mockGetCatalog.mockResolvedValue({
      categories: [
        {
          code: "kitas",
          label: "KITAS",
          services: [svc("zz_one", "ZZ Only One", ["zz only one"], 900000)],
        },
        {
          code: "other",
          label: "Other",
          services: [svc("other_custom", "Custom", [])],
        },
      ],
    });
    await open(user, "other_custom");
    await user.type(note(), "please do zz only one");
    expect(screen.getByText("ZZ Only One")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Use that type" }),
    ).toBeInTheDocument();
  });

  it("says so, and offers no button, when more than four services match", async () => {
    const user = userEvent.setup();
    mockGetCatalog.mockResolvedValue(
      catalog(["a", "b", "c"].map((n) => svc("zz_" + n, "ZZ " + n, ["d12"]))),
    );
    await open(user, "other_custom");
    await user.type(note(), "D12");
    expect(
      screen.getByText("Several services match d12: pick one in Service"),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /ZZ D12/ })).toBeNull();
    expect(
      screen.getByTestId("custom-type-suggestion").querySelectorAll("button"),
    ).toHaveLength(0);
  });

  it("a button sets category, service and price as the selects do, and keeps the note", async () => {
    const user = userEvent.setup();
    await open(user, "other_custom");
    await user.type(note(), "D12 for the client");
    await user.click(screen.getByRole("button", { name: "ZZ D12 Two Years" }));
    const selects = screen.getAllByRole("combobox") as HTMLSelectElement[];
    expect(selects[0].value).toBe("kitas");
    expect(selects[1].value).toBe("zz_d12_2yr");
    expect(price().value).toBe("2500000");
    expect(note().value).toBe("D12 for the client");
    expect(screen.queryByTestId("custom-type-suggestion")).toBeNull();
  });

  it("the person can change the selects back to Custom", async () => {
    const user = userEvent.setup();
    await open(user, "other_custom");
    await user.type(note(), "D12");
    await user.click(screen.getByRole("button", { name: "ZZ D12 One Year" }));
    const selects = screen.getAllByRole("combobox") as HTMLSelectElement[];
    await user.selectOptions(selects[0], "other");
    await user.selectOptions(
      screen.getAllByRole("combobox")[1],
      "other_custom",
    );
    expect(screen.getByText("Looks like one of these")).toBeInTheDocument();
  });

  it("sends nothing on its own", async () => {
    const user = userEvent.setup();
    await open(user, "other_custom");
    await user.type(note(), "D12");
    await user.click(screen.getByRole("button", { name: "ZZ D12 One Year" }));
    expect(mockCreatePractice).not.toHaveBeenCalled();
  });
});
