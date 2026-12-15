import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, onTestFinished, vi } from "vitest";
import type {
  Client,
  ClientCompanyLink,
  ClientDocument,
  ClientProfile,
} from "@/lib/api/crm/crm.types";
import type { ClientCompanyView } from "@/lib/types/client-company-view";

const {
  mockUpdateClient,
  mockSetClientCache,
  mockInvalidateClient,
  mockUseClientDetail,
  mockUseClientLeadsTo,
  mockUseBusinessStory,
  stableTimeline,
  stableSearchParams,
  mockUseSearchParams,
  mockRouterPush,
  mockRouterReplace,
  taxTabProps,
  overviewProps,
} = vi.hoisted(() => {
  const stableSearchParams = {
    get: vi.fn((_key: string): string | null => null),
  };
  return {
    taxTabProps: [] as Record<string, unknown>[],
    overviewProps: [] as Record<string, unknown>[],
    mockUpdateClient: vi.fn(),
    mockSetClientCache: vi.fn(),
    mockInvalidateClient: vi.fn(),
    mockUseClientDetail: vi.fn(),
    mockUseClientLeadsTo: vi.fn(),
    mockUseBusinessStory: vi.fn(),
    stableTimeline: [],
    stableSearchParams,
    // Indirection so ONE test (R8 gate C3) can simulate an in-place URL
    // change (a new `searchParams` reference, as real Next.js gives on
    // navigation) without touching the reference-stable default every
    // other test in this file relies on. Return type widened to a plain
    // `get` function (not `stableSearchParams`'s literal `Mock` type) so
    // that one test can swap in a plain closure.
    mockUseSearchParams: vi.fn(
      (): { get: (key: string) => string | null } => stableSearchParams,
    ),
    // R8 gate C6: stable across renders (unlike an inline `vi.fn()` in the
    // mock factory below, which would be a fresh instance every render) so
    // a test can assert "no navigation happened" after a click.
    mockRouterPush: vi.fn(),
    mockRouterReplace: vi.fn(),
  };
});

vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "7" }),
  useRouter: () => ({
    back: vi.fn(),
    push: mockRouterPush,
    replace: mockRouterReplace,
  }),
  useSearchParams: () => mockUseSearchParams(),
}));

vi.mock("@/lib/api", () => ({
  api: {
    getProfile: vi.fn().mockResolvedValue({
      email: "synthetic.team@example.test",
      role: "Tax Consultant",
    }),
    // K3b added a synchronous read for the ownership predicate (copper
    // stamp, masthead subtitle) — same shape as `getUserProfile` everywhere
    // else in kita. This mock did not carry it before; a component that now
    // calls it would throw "api.getUserProfile is not a function" on every
    // test in this file, which is why it is added here rather than guarded
    // with optional chaining in the component itself.
    // Role "Tax Consultant": a viewer `viewerCanCreateCompany` offers
    // "Add company" to (tax team may create a company).
    getUserProfile: vi.fn(() => ({
      email: "synthetic.team@example.test",
      role: "Tax Consultant",
    })),
    crm: {
      updateClient: mockUpdateClient,
      createInteraction: vi.fn(),
      deleteClient: vi.fn(),
      // Started at mount by the page (early-fetch), whatever the profile does.
      getClientAiSummary: vi
        .fn()
        .mockResolvedValue({ status: "not_generated" }),
      getClientWaCaseIntelligence: vi
        .fn()
        .mockResolvedValue({ status: "not_generated", cases: [] }),
      getPortalStatus: vi.fn().mockResolvedValue({ has_portal_access: false }),
      getPortalMessages: vi.fn().mockResolvedValue({ messages: [] }),
    },
  },
}));

vi.mock("@/hooks/useClientDetail", () => ({
  useClientDetail: mockUseClientDetail,
  useClientTimeline: () => ({ data: stableTimeline }),
  useDocumentCategories: () => ({ data: [] }),
  useClientLeadsTo: mockUseClientLeadsTo,
  useClientBusinessStory: mockUseBusinessStory,
  useInvalidateClient: () => mockInvalidateClient,
  useInvalidateClientProfile: () => vi.fn(),
  useSetClientCache: () => mockSetClientCache,
}));

vi.mock("@/hooks/useTeamMembers", () => ({
  useTeamMemberOptions: () => ({ options: [] }),
}));

vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), info: vi.fn(), warn: vi.fn(), debug: vi.fn() },
}));

vi.mock("sonner", () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

vi.mock("./components/OverviewTab", async (importOriginal) => ({
  // Real pure helper (section count); only the heavy component is stubbed.
  ...(await importOriginal<typeof import("./components/OverviewTab")>()),
  // Carries the real Passport card's region id so the Documents-tab hint
  // has something to scroll to.
  OverviewTab: (props: Record<string, unknown>) => {
    overviewProps.push(props);
    return (
      <div data-testid="OverviewTab">
        <section id="passport-card" aria-label="Passport" />
      </div>
    );
  },
}));
vi.mock("./components/DocumentsTab", () => ({
  DocumentsTab: () => <div data-testid="DocumentsTab" />,
}));
vi.mock("./components/ProcessTab", () => ({
  ProcessTab: () => <div data-testid="ProcessTab" />,
}));
vi.mock("./components/FamilyTab", () => ({
  FamilyTab: () => <div data-testid="FamilyTab" />,
}));
vi.mock("./components/ImmigrationTab", () => ({
  ImmigrationTab: () => <div data-testid="ImmigrationTab" />,
}));
vi.mock("./components/CompanyTab", () => ({
  CompanyTab: () => <div data-testid="CompanyTab" />,
}));
// Records its props instead of discarding them. A stub that renders and forgets
// cannot tell "the right list was forwarded" from "some same-shaped list was".
vi.mock("./components/TaxTab", () => ({
  TaxTab: (props: Record<string, unknown>) => {
    taxTabProps.push(props);
    return <div data-testid="TaxTab" />;
  },
}));
vi.mock("./components/PortalMessages", () => ({
  PortalMessages: () => <div data-testid="PortalMessages" />,
}));
vi.mock("./components/BusinessStoryPanel", () => ({
  BusinessStoryPanel: ({ n }: { n: number }) => (
    <div data-testid="BusinessStoryPanel">{n}</div>
  ),
}));
vi.mock("./components/modals/EditClientModal", () => ({
  EditClientModal: () => null,
}));
vi.mock("./components/modals/AddFamilyMemberModal", () => ({
  AddFamilyMemberModal: () => null,
}));
vi.mock("./components/modals/EditFamilyMemberModal", () => ({
  EditFamilyMemberModal: () => null,
}));
vi.mock("./components/modals/AddDocumentModal", () => ({
  AddDocumentModal: () => null,
}));
vi.mock("./components/modals/EditDocumentModal", () => ({
  EditDocumentModal: () => null,
}));
// Stubbed (not the real modal) so the Add-company click test can assert on a
// marker this module actually renders; the real modal's own suite covers it.
vi.mock("./components/modals/AddCompanyModal", () => ({
  AddCompanyModal: () => <div data-testid="AddCompanyModal" />,
}));

const makeCompanyLink = (): ClientCompanyLink => ({
  link_id: 701,
  company_id: 7001,
  company_name: "Synthetic PT Sejahtera",
  company_type: "PT PMA",
  role: "shareholder",
  is_primary: true,
  status: "active",
});

const makeProfile = (
  practiceStatus?: string,
  practicesCount = practiceStatus ? 1 : 0,
  companyLinks: ClientCompanyLink[] = [makeCompanyLink()],
): ClientProfile => ({
  client: {
    id: 7,
    uuid: "synthetic-client-7",
    full_name: "Synthetic Status Client",
    email: "synthetic.status@example.test",
    status: "active",
    client_type: "individual",
    created_at: "2026-07-27T00:00:00Z",
    updated_at: "2026-07-27T00:00:00Z",
  },
  family_members: [],
  documents: [],
  expiry_alerts: [],
  practices: practiceStatus
    ? [
        {
          id: 71,
          status: practiceStatus,
          practice_type_code: "SYNTHETIC",
          practice_type_name: "Synthetic Process",
        },
      ]
    : [],
  company_links: companyLinks,
  stats: {
    family_count: 0,
    documents_count: 0,
    practices_count: practicesCount,
    expired_count: 0,
    red_alerts: 0,
    yellow_alerts: 0,
  },
});

// R7a rework: zero company links, no company name, plus optional client-field
// overrides (a personal tax id is the finding-1 case).
const companyLessProfile = (overrides: Partial<Client> = {}): ClientProfile => {
  const profile = makeProfile(undefined, 0, []);
  return { ...profile, client: { ...profile.client, ...overrides } };
};

/**
 * Synthetic, and deliberately not the real table.
 *
 * The component takes the tax team as a prop precisely so the values are not
 * baked into the client bundle; a fixture that copied the production addresses
 * back into a "use client" test would not fail anything, but it would reintroduce
 * the habit this change exists to break.
 */
const makeDoc = (
  id: number,
  document_type: string,
  overrides: Partial<ClientDocument> = {},
): ClientDocument => ({
  id,
  client_id: 7,
  document_type,
  document_category: "personal" as ClientDocument["document_category"],
  status: "verified",
  ...overrides,
});

const CONSULTANTS = [
  { value: "consultant.one@example.test", label: "Consultant One" },
  { value: "consultant.two@example.test", label: "Consultant Two" },
];

describe("ClientDetailClient", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockUseClientLeadsTo.mockReturnValue({
      data: undefined,
      error: null,
      isLoading: false,
    });
    mockUseBusinessStory.mockReturnValue({
      data: [],
      error: null,
      isLoading: false,
    });
    // clearAllMocks keeps implementations: without this a deep-link test would
    // leak its ?tab= into every test that runs after it.
    stableSearchParams.get.mockImplementation(() => null);
    mockUseSearchParams.mockImplementation(() => stableSearchParams);
    taxTabProps.length = 0;
    overviewProps.length = 0;
    mockUseClientDetail.mockReturnValue({
      data: makeProfile(),
      isLoading: false,
      error: null,
    });
    mockInvalidateClient.mockResolvedValue(undefined);
    mockUpdateClient.mockResolvedValue({
      ...makeProfile().client,
      status: "inactive",
    });
  });

  it.each(["missing", "empty", "failed", "loading"])(
    "places service and following ordinals for a %s read",
    async (kind) => {
      mockUseClientDetail.mockReturnValue({
        data: companyLessProfile(),
        isLoading: false,
        error: null,
      });
      mockUseBusinessStory.mockReturnValue({
        data: [{}],
        error: null,
        isLoading: false,
      });
      const row = {
        company: null,
        to: { key: "zz", label: "Zz service" },
        reason: null,
        earliest: null,
        one_per: "case",
        period: null,
        state: "missing",
        from: [],
        has: [],
      };
      mockUseClientLeadsTo.mockReturnValue({
        data:
          kind === "missing"
            ? { practices: [], rows: [row] }
            : kind === "empty"
              ? { practices: [], rows: [] }
              : undefined,
        error: kind === "failed" ? new Error("Zz failure") : null,
        isLoading: kind === "loading",
      });
      const { ClientDetailClient } = await import("./ClientDetailClient");
      render(<ClientDetailClient taxConsultants={CONSULTANTS} />);
      const companySection = screen
        .getByRole("heading", { name: "Company & tax" })
        .closest("section");
      const storyOrdinal = Number(
        screen.getByTestId("BusinessStoryPanel").textContent,
      );
      expect(companySection?.querySelector("span")?.textContent).toBe(
        String(storyOrdinal + 1).padStart(2, "0"),
      );
      const services = screen.queryByRole("heading", {
        name: "Services this client may still need",
      });
      if (kind === "missing") {
        expect(services).toBeInTheDocument();
        expect(
          services?.closest("section")?.querySelector("span")?.textContent,
        ).toBe(String(storyOrdinal - 1).padStart(2, "0"));
      } else {
        expect(services).not.toBeInTheDocument();
      }
      const { overviewLedgerCount } = await import("./components/OverviewTab");
      const profile = companyLessProfile();
      const count = overviewLedgerCount(
        profile.documents,
        profile.attention,
        [],
        profile.attention_error,
        "2026-12-03",
      );
      expect(storyOrdinal).toBe(count + 1 + (kind === "missing" ? 1 : 0));
    },
  );

  it("places services after Overview and Company & tax next without a business story", async () => {
    const profile = companyLessProfile();
    mockUseClientDetail.mockReturnValue({
      data: profile,
      isLoading: false,
      error: null,
    });
    mockUseClientLeadsTo.mockReturnValue({
      data: {
        practices: [],
        rows: [
          {
            company: null,
            to: { key: "zz", label: "Zz service" },
            reason: null,
            earliest: null,
            one_per: "case",
            period: null,
            state: "missing",
            from: [],
            has: [],
          },
        ],
      },
      error: null,
      isLoading: false,
    });
    const { ClientDetailClient } = await import("./ClientDetailClient");
    const { overviewLedgerCount } = await import("./components/OverviewTab");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);
    const count = overviewLedgerCount(
      profile.documents,
      profile.attention,
      [],
      profile.attention_error,
      "2026-12-03",
    );
    const ordinal = (name: string) =>
      screen
        .getByRole("heading", { name })
        .closest("section")
        ?.querySelector("span")?.textContent;
    expect(ordinal("Services this client may still need")).toBe(
      String(count + 1).padStart(2, "0"),
    );
    expect(ordinal("Company & tax")).toBe(String(count + 2).padStart(2, "0"));
    expect(screen.queryByTestId("BusinessStoryPanel")).not.toBeInTheDocument();
  });

  it.each(["failed", "invalid", "success", "loading"])(
    "logs service read outcomes for %s",
    async (kind) => {
      const failure = new Error("Zz failure");
      mockUseClientLeadsTo.mockReturnValue({
        data:
          kind === "invalid"
            ? null
            : kind === "success"
              ? { practices: [], rows: [] }
              : undefined,
        error: kind === "failed" ? failure : null,
        isLoading: kind === "loading",
      });
      const { logger } = await import("@/lib/logger");
      const { ClientDetailClient } = await import("./ClientDetailClient");
      render(<ClientDetailClient taxConsultants={CONSULTANTS} />);
      const calls = vi
        .mocked(logger.error)
        .mock.calls.filter(
          ([message]) =>
            message === "Failed to load client services" ||
            message === "Failed to parse client services",
        );
      if (kind === "failed")
        expect(calls).toEqual([
          ["Failed to load client services", {}, failure],
        ]);
      else if (kind === "invalid")
        expect(calls).toEqual([["Failed to parse client services"]]);
      else expect(calls).toEqual([]);
    },
  );

  it("places services after Overview content and before the business story", async () => {
    mockUseClientLeadsTo.mockReturnValue({
      data: {
        practices: [],
        rows: [
          {
            company: null,
            to: { key: "zz", label: "Zz service" },
            reason: null,
            earliest: null,
            one_per: "case",
            period: null,
            state: "missing",
            from: [],
            has: [],
          },
        ],
      },
      error: null,
      isLoading: false,
    });
    mockUseBusinessStory.mockReturnValue({
      data: [{}],
      error: null,
      isLoading: false,
    });
    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);
    const overview = screen.getByTestId("OverviewTab");
    const services = screen.getByRole("heading", {
      name: "Services this client may still need",
    });
    const story = screen.getByTestId("BusinessStoryPanel");
    expect(
      overview.compareDocumentPosition(services) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      services.compareDocumentPosition(story) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("GUILT: moves a linked-company suggestion into Overview and keeps a no-company suggestion below", async () => {
    const profile = makeProfile("in_progress");
    profile.practices[0] = {
      ...profile.practices[0],
      practice_category: "company",
      subject_company_id: 7001,
      subject_company_name: "Synthetic PT Sejahtera",
    };
    mockUseClientDetail.mockReturnValue({
      data: profile,
      isLoading: false,
      error: null,
    });
    const linked = {
      company: { id: 7001, name: "Synthetic PT Sejahtera" },
      to: { key: "zz-linked", label: "Zz Linked Suggestion" },
      reason: null,
      earliest: null,
      one_per: "case",
      period: null,
      state: "missing",
      from: [],
      has: [],
      covered_periods: [],
    } as const;
    const personal = {
      ...linked,
      company: null,
      to: { key: "zz-personal", label: "Zz Personal Suggestion" },
    };
    mockUseClientLeadsTo.mockReturnValue({
      data: { practices: [], rows: [linked, personal] },
      error: null,
      isLoading: false,
    });

    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    expect(
      overviewProps[overviewProps.length - 1]?.companySuggestionRows,
    ).toEqual([linked]);
    expect(screen.queryByText("Zz Linked Suggestion")).toBeNull();
    expect(screen.getByText("Zz Personal Suggestion")).toBeInTheDocument();
  });

  it.each(["loading", "failed"])(
    "hands Overview the company practices and no suggestion for a %s read",
    async (kind) => {
      const profile = makeProfile("in_progress");
      profile.practices[0] = {
        ...profile.practices[0],
        practice_category: "company",
        subject_company_id: 7001,
        subject_company_name: "Synthetic PT Sejahtera",
      };
      mockUseClientDetail.mockReturnValue({
        data: profile,
        isLoading: false,
        error: null,
      });
      mockUseClientLeadsTo.mockReturnValue({
        data: undefined,
        error: kind === "failed" ? new Error("Zz failure") : null,
        isLoading: kind === "loading",
      });

      const { ClientDetailClient } = await import("./ClientDetailClient");
      render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

      const props = overviewProps[overviewProps.length - 1];
      expect(props?.companySuggestionRows).toEqual([]);
      const view = props?.companyView as ClientCompanyView;
      expect(view.byCompany.get(7001)?.open.map(({ id }) => id)).toEqual([71]);
      expect(
        screen.queryByRole("heading", {
          name: "Services this client may still need",
        }),
      ).not.toBeInTheDocument();
    },
  );

  it("keeps the suggestion rows drawn when a refetch fails after a successful read", async () => {
    const profile = makeProfile("in_progress");
    profile.practices[0] = {
      ...profile.practices[0],
      practice_category: "company",
      subject_company_id: 7001,
      subject_company_name: "Synthetic PT Sejahtera",
    };
    mockUseClientDetail.mockReturnValue({
      data: profile,
      isLoading: false,
      error: null,
    });
    const linked = {
      company: { id: 7001, name: "Synthetic PT Sejahtera" },
      to: { key: "zz-linked", label: "Zz Linked Suggestion" },
      reason: null,
      earliest: null,
      one_per: "case",
      period: null,
      state: "missing",
      from: [],
      has: [],
      covered_periods: [],
    } as const;
    // The query keeps `data` and sets `error` when a refetch fails after a success.
    mockUseClientLeadsTo.mockReturnValue({
      data: { practices: [], rows: [linked] },
      error: new Error("Zz refetch failure"),
      isLoading: false,
    });

    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    expect(
      overviewProps[overviewProps.length - 1]?.companySuggestionRows,
    ).toEqual([linked]);
  });

  it("GUILT: removes the lower service section and its ordinal when every suggestion moves", async () => {
    const profile = makeProfile("in_progress");
    profile.practices[0] = {
      ...profile.practices[0],
      practice_category: "company",
      subject_company_id: 7001,
      subject_company_name: "Synthetic PT Sejahtera",
    };
    mockUseClientDetail.mockReturnValue({
      data: profile,
      isLoading: false,
      error: null,
    });
    const linked = {
      company: { id: 7001, name: "Synthetic PT Sejahtera" },
      to: { key: "zz-linked", label: "Zz Linked Suggestion" },
      reason: null,
      earliest: null,
      one_per: "case",
      period: null,
      state: "missing",
      from: [],
      has: [],
      covered_periods: [],
    } as const;
    mockUseClientLeadsTo.mockReturnValue({
      data: { practices: [], rows: [linked] },
      error: null,
      isLoading: false,
    });
    mockUseBusinessStory.mockReturnValue({
      data: [{}],
      error: null,
      isLoading: false,
    });

    const { ClientDetailClient } = await import("./ClientDetailClient");
    const { overviewLedgerCount } = await import("./components/OverviewTab");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    expect(
      screen.queryByRole("heading", {
        name: "Services this client may still need",
      }),
    ).toBeNull();
    expect(
      overviewProps[overviewProps.length - 1]?.companySuggestionRows,
    ).toEqual([linked]);
    expect(Number(screen.getByTestId("BusinessStoryPanel").textContent)).toBe(
      overviewLedgerCount(
        [],
        undefined,
        profile.practices,
        undefined,
        "2026-12-03",
      ) + 1,
    );
  });

  it("INNOCENCE: an older profile keeps its company suggestion in the lower block", async () => {
    mockUseClientDetail.mockReturnValue({
      data: makeProfile("in_progress"),
      isLoading: false,
      error: null,
    });
    const linked = {
      company: { id: 7001, name: "Synthetic PT Sejahtera" },
      to: { key: "zz-linked", label: "Zz Linked Suggestion" },
      reason: null,
      earliest: null,
      one_per: "case",
      period: null,
      state: "missing",
      from: [],
      has: [],
      covered_periods: [],
    } as const;
    mockUseClientLeadsTo.mockReturnValue({
      data: { practices: [], rows: [linked] },
      error: null,
      isLoading: false,
    });

    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    expect(
      overviewProps[overviewProps.length - 1]?.companySuggestionRows,
    ).toEqual([]);
    expect(screen.getByText("Zz Linked Suggestion")).toBeInTheDocument();
  });

  it("INNOCENCE: a covered linked-company row stays in the lower covered count", async () => {
    const profile = makeProfile("in_progress");
    profile.practices[0] = {
      ...profile.practices[0],
      practice_category: "company",
      subject_company_id: 7001,
      subject_company_name: "Synthetic PT Sejahtera",
    };
    const covered = {
      company: { id: 7001, name: "Synthetic PT Sejahtera" },
      to: { key: "zz-covered", label: "Zz Covered Service" },
      reason: null,
      earliest: null,
      one_per: "case",
      period: null,
      state: "covered",
      from: [],
      has: [],
      covered_periods: [],
    } as const;
    mockUseClientDetail.mockReturnValue({
      data: profile,
      isLoading: false,
      error: null,
    });
    mockUseClientLeadsTo.mockReturnValue({
      data: {
        practices: [
          {
            id: 71,
            type: { code: "ZZ", name: "Zz Questions" },
            completed: false,
            company: covered.company,
            unanswered: 1,
            suggested: 0,
          },
        ],
        rows: [covered],
      },
      error: null,
      isLoading: false,
    });

    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    expect(
      overviewProps[overviewProps.length - 1]?.companySuggestionRows,
    ).toEqual([]);
    expect(
      screen.getByText(
        "1 service is already covered by a practice of this client.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", {
        name: "Answers that could change this list",
      }),
    ).toBeInTheDocument();
  });

  it("shows services only on Overview across the other tabs", async () => {
    mockUseClientLeadsTo.mockReturnValue({
      data: {
        practices: [],
        rows: [
          {
            company: null,
            to: { key: "zz", label: "Zz service" },
            reason: null,
            earliest: null,
            one_per: "case",
            period: null,
            state: "missing",
            from: [],
            has: [],
          },
        ],
      },
      error: null,
      isLoading: false,
    });
    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);
    expect(screen.getByText("Zz service")).toBeInTheDocument();
    for (const name of [
      /^Practices/,
      /^Immigration/,
      /^Company$/,
      /^Tax$/,
      /^Family/,
      /^Documents/,
    ]) {
      await userEvent.click(screen.getByRole("button", { name }));
      expect(
        screen.queryByRole("heading", {
          name: "Services this client may still need",
        }),
      ).not.toBeInTheDocument();
    }
  });

  it("logs a stable services error once across fresh hook results and rerenders", async () => {
    const failure = new Error("Zz failure");
    mockUseClientLeadsTo.mockImplementation(() => ({
      data: undefined,
      error: failure,
      isLoading: false,
    }));
    const { logger } = await import("@/lib/logger");
    const { ClientDetailClient } = await import("./ClientDetailClient");
    const view = render(<ClientDetailClient taxConsultants={CONSULTANTS} />);
    view.rerender(<ClientDetailClient taxConsultants={CONSULTANTS} />);
    view.rerender(<ClientDetailClient taxConsultants={CONSULTANTS} />);
    expect(
      vi
        .mocked(logger.error)
        .mock.calls.filter(
          ([message]) => message === "Failed to load client services",
        ),
    ).toEqual([["Failed to load client services", {}, failure]]);
  });

  it("selects a status with the mouse and patches the authoritative client", async () => {
    const user = userEvent.setup();
    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    await user.click(
      screen.getByRole("button", { name: "Change client status" }),
    );
    await user.click(screen.getByRole("button", { name: "inactive" }));

    await waitFor(() => {
      expect(mockUpdateClient).toHaveBeenCalledWith(
        7,
        { status: "inactive" },
        "synthetic.team@example.test",
      );
    });
    expect(mockSetClientCache).toHaveBeenCalledWith(
      expect.objectContaining({ id: 7, status: "inactive" }),
    );
  });

  it("counts only processes visible in the active and completed lists", async () => {
    mockUseClientDetail.mockReturnValue({
      data: makeProfile("cancelled", 1),
      isLoading: false,
      error: null,
    });
    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    expect(
      screen.getByRole("button", { name: "Practices (0)" }),
    ).toBeInTheDocument();
  });

  // R5 (kita client-profile redesign): the tab bar becomes a `<nav>` with its
  // own accessible name, matching v3 mock's `aria-label="Client sections"`.
  // GUILT: before R5 this was a bare `<div>` with no navigation landmark at
  // all, so this query found nothing.
  it("wraps the tab bar in a nav landmark named 'Client sections' (R5)", async () => {
    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    expect(
      screen.getByRole("navigation", { name: "Client sections" }),
    ).toBeInTheDocument();
  });

  // R5: aria-current="page" tracks whichever tab is active and only that
  // one — mirrors the mock's `.tab[aria-current="page"]` rule. GUILT: before
  // R5 no tab button carried aria-current at all. INNOCENCE: clicking a
  // different tab moves the attribute rather than leaving it on both.
  it("moves aria-current to the tab the viewer picks, and only that one (R5)", async () => {
    const user = userEvent.setup();
    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    const overviewTab = screen.getByRole("button", { name: "Overview" });
    const documentsTab = screen.getByRole("button", { name: /^Documents/ });
    expect(overviewTab).toHaveAttribute("aria-current", "page");
    expect(documentsTab).not.toHaveAttribute("aria-current");

    await user.click(documentsTab);

    expect(documentsTab).toHaveAttribute("aria-current", "page");
    expect(overviewTab).not.toHaveAttribute("aria-current");
  });

  // Owner 2026-11-03: the tab order is exact and there is NO Activity tab.
  // GUILT: before, the bar read Overview, Documents, Practices, Family,
  // Immigration, Company, Tax, Activity.
  it("renders the tabs in the owner's order with no Activity tab", async () => {
    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    const bar = screen.getByRole("navigation", { name: "Client sections" });
    const names = Array.from(bar.querySelectorAll("button")).map(
      (b) => b.textContent,
    );
    expect(names).toEqual([
      "Overview",
      "Practices (0)",
      "Immigration",
      "Company",
      "Tax",
      "Family (0)",
      "Documents (0)",
    ]);
    expect(screen.queryByRole("button", { name: /Activity/ })).toBeNull();
  });

  // The retired Activity keys are not tabs any more: a stale bookmark opens
  // Overview, never an empty panel and never a crash.
  it.each(["timeline", "whatsapp"])(
    "?tab=%s falls back to Overview and marks Overview current",
    async (tab) => {
      stableSearchParams.get.mockImplementation((key: string) =>
        key === "tab" ? tab : null,
      );
      const { ClientDetailClient } = await import("./ClientDetailClient");
      render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

      expect(await screen.findByTestId("OverviewTab")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Overview" })).toHaveAttribute(
        "aria-current",
        "page",
      );
    },
  );

  /**
   * Both refuter seats reached this independently, and they were right.
   *
   * Deleting `taxConsultants={taxConsultants}` at the TaxTab call site is caught
   * by the type checker, because the prop is required. SUBSTITUTING it is not:
   * this component already calls `useTeamMemberOptions()`, which yields the same
   * `{value, label}` shape, so `taxConsultants={teamMemberOptions}` would
   * typecheck, pass every other test, and pass the chunk guard — while feeding
   * the dropdown a client-fetched roster that disagrees with the values backend
   * migration 093 accepts. Identity of the forwarded array is the assertion.
   */
  it("forwards the server-supplied consultants to TaxTab, not some other same-shaped list", async () => {
    const user = userEvent.setup();
    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    await user.click(screen.getByRole("button", { name: "Tax" }));

    await waitFor(() => expect(taxTabProps.length).toBeGreaterThan(0));
    expect(taxTabProps[taxTabProps.length - 1].taxConsultants).toEqual(
      CONSULTANTS,
    );
  });

  // handleTabChange writes `?tab=<key>` for EVERY tab, so every key the page
  // can write must be a key the page can read back — a reload or a shared link
  // otherwise lands on Overview. The table is the whole TabType union.
  it.each([
    ["overview", "OverviewTab"],
    ["documents", "DocumentsTab"],
    ["process", "ProcessTab"],
    ["family", "FamilyTab"],
    ["visas", "ImmigrationTab"],
    ["company", "CompanyTab"],
    ["tax", "TaxTab"],
  ])("opens the %s tab from the ?tab= deep link", async (tab, testId) => {
    stableSearchParams.get.mockImplementation((key: string) =>
      key === "tab" ? tab : null,
    );
    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    expect(await screen.findByTestId(testId)).toBeInTheDocument();
  });

  // R8 gate B1: R7a's render-time fallback (`visibleTab`) can force
  // `activeTab` and `visibleTab` apart — a deep link to a hidden Company
  // tab renders Overview while `activeTab` and the URL still say
  // "company". The bare `if (alreadyActive) return;` (R8 gate C6) treated
  // that click as a no-op too, because `isActive` is computed against
  // `visibleTab` (agrees with the visible Overview button) — so the URL
  // kept lying and `activeTab` stayed stuck on "company", ready to jump
  // the panel back to Company the instant `showCompanyTab` turned true
  // (e.g. after "Add company" + `invalidateClient`). Clicking Overview is
  // the one reachable gesture that must still normalise both.
  it("R7a fallback: clicking Overview while ?tab=company still normalises the URL (R8 gate B1)", async () => {
    const user = userEvent.setup();
    mockUseClientDetail.mockReturnValue({
      data: companyLessProfile(),
      isLoading: false,
      error: null,
    });
    stableSearchParams.get.mockImplementation((key: string) =>
      key === "tab" ? "company" : null,
    );
    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    expect(await screen.findByTestId("OverviewTab")).toBeInTheDocument();
    const overview = screen.getByRole("button", { name: "Overview" });
    expect(overview).toHaveAttribute("aria-current", "page");

    await user.click(overview);

    // GUILT: with the bare `if (alreadyActive) return;` this is 0 calls —
    // the click that should normalise `activeTab`/the URL is swallowed.
    expect(mockRouterReplace).toHaveBeenCalledWith("/clients/7?tab=overview", {
      scroll: false,
    });
  });

  it("ignores a ?tab= value that is not a tab and stays on Overview", async () => {
    stableSearchParams.get.mockImplementation((key: string) =>
      key === "tab" ? "constructor" : null,
    );
    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    expect(await screen.findByTestId("OverviewTab")).toBeInTheDocument();
  });

  // R7a (kita client-profile redesign): a client with ZERO company links
  // loses the Company and Tax tab buttons, and a deep link to either falls
  // back to Overview with the active state agreeing. GUILT: before R7a both
  // buttons rendered and ?tab=company opened CompanyTab. The "no button"
  // assertion dies without the tab-bar filter; the fallback +
  // aria-current-on-Overview assertions die without the render-time
  // visibleTab guard.
  it.each([
    ["company", "Company"],
    ["tax", "Tax"],
  ])(
    "hides the %s tab and falls back to Overview when the client has no company links (R7a)",
    async (tab, name) => {
      mockUseClientDetail.mockReturnValue({
        data: companyLessProfile(),
        isLoading: false,
        error: null,
      });
      stableSearchParams.get.mockImplementation((key: string) =>
        key === "tab" ? tab : null,
      );
      const { ClientDetailClient } = await import("./ClientDetailClient");
      render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

      expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
      expect(await screen.findByTestId("OverviewTab")).toBeInTheDocument();
      expect(screen.queryByTestId(`${name}Tab`)).not.toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Overview" })).toHaveAttribute(
        "aria-current",
        "page",
      );
      // The actions the hidden tabs carried must survive on Overview: the
      // section renders with Add company and the tax-consultant select (the
      // client has no personal tax id, so the Tax tab is hidden too and the
      // select is not duplicated anywhere). Dies without the LedgerSection
      // block or its unconditional `!showTaxTab` guard.
      expect(
        screen.getByRole("heading", { name: "Company & tax" }),
      ).toBeInTheDocument();
      expect(
        screen.getByRole("button", { name: "Add company" }),
      ).toBeInTheDocument();
      expect(screen.getByLabelText("Tax consultant")).toBeInTheDocument();
    },
  );

  // Finding 1 (R7a rework): a client with a personal tax identifier but no
  // company keeps the Tax tab — TaxTab renders `client.npwp ?? client.tax_id`
  // and `client.nib`, and no other surface does, so hiding the tab would make
  // a stored fact invisible. GUILT: without the `showTaxTab` flag the Tax
  // button never renders here; the `?tab=tax` deep link falls back to
  // Overview; and the Overview section renders a second tax-consultant select
  // beside the one in TaxTab. All values synthetic.
  it.each([
    ["npwp", "00.000.000.0-000.000"],
    ["tax_id", "SYNTHETIC-TAX-0001"],
    ["nib", "0011223344556"],
  ] as const)(
    "keeps the Tax tab for a company-less client with a personal %s (R7a rework)",
    async (field, value) => {
      mockUseClientDetail.mockReturnValue({
        data: companyLessProfile({ [field]: value }),
        isLoading: false,
        error: null,
      });
      const { ClientDetailClient } = await import("./ClientDetailClient");
      const first = render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

      // Tax visible, Company still hidden.
      expect(screen.getByRole("button", { name: "Tax" })).toBeInTheDocument();
      expect(
        screen.queryByRole("button", { name: "Company" }),
      ).not.toBeInTheDocument();

      // Overview block: Add company yes, tax-consultant select NO — the
      // selector already lives in the now-visible Tax tab.
      expect(
        screen.getByRole("heading", { name: "Company & tax" }),
      ).toBeInTheDocument();
      expect(
        screen.getByRole("button", { name: "Add company" }),
      ).toBeInTheDocument();
      expect(screen.queryByLabelText("Tax consultant")).not.toBeInTheDocument();
      first.unmount();

      // ?tab=tax opens Tax.
      stableSearchParams.get.mockImplementation((key: string) =>
        key === "tab" ? "tax" : null,
      );
      const second = render(
        <ClientDetailClient taxConsultants={CONSULTANTS} />,
      );
      expect(await screen.findByTestId("TaxTab")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Tax" })).toHaveAttribute(
        "aria-current",
        "page",
      );
      second.unmount();

      // ?tab=company still falls back to Overview.
      stableSearchParams.get.mockImplementation((key: string) =>
        key === "tab" ? "company" : null,
      );
      render(<ClientDetailClient taxConsultants={CONSULTANTS} />);
      expect(await screen.findByTestId("OverviewTab")).toBeInTheDocument();
      expect(screen.queryByTestId("CompanyTab")).not.toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Overview" })).toHaveAttribute(
        "aria-current",
        "page",
      );
    },
  );

  // INNOCENCE: a client WITH a company link is unchanged — both buttons
  // render and both deep links open their tab, and the company-less
  // "Company & tax" section is NOT on Overview. Dies only if the tab filter
  // starts dropping buttons for linked clients too, or if the section stops
  // respecting `showCompanyTab`.
  it("keeps Company and Tax tabs and both deep links for a client with a company link (R7a)", async () => {
    const { ClientDetailClient } = await import("./ClientDetailClient");
    const first = render(<ClientDetailClient taxConsultants={CONSULTANTS} />);
    expect(screen.getByRole("button", { name: "Company" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Tax" })).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "Company & tax" }),
    ).not.toBeInTheDocument();
    first.unmount();

    stableSearchParams.get.mockImplementation((key: string) =>
      key === "tab" ? "company" : null,
    );
    const second = render(<ClientDetailClient taxConsultants={CONSULTANTS} />);
    expect(await screen.findByTestId("CompanyTab")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Company" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    second.unmount();

    stableSearchParams.get.mockImplementation((key: string) =>
      key === "tab" ? "tax" : null,
    );
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);
    expect(await screen.findByTestId("TaxTab")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Tax" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  // LOADING: while the profile query is unresolved the page is the spinner
  // (no tab bar exists to flicker, nothing carries aria-current), and a
  // ?tab=company deep link set during that phase must NOT have been bounced
  // to Overview — once the data lands WITH links, the deep link wins.
  // Dies without the render-time guard if the fallback lives in the URL
  // effect instead: the effect runs while `profile` is still undefined and
  // would reset activeTab to overview before the data arrives.
  it("does not bounce ?tab=company while the profile is still loading (R7a)", async () => {
    mockUseClientDetail.mockReturnValue({
      data: undefined,
      isLoading: true,
      error: null,
    });
    stableSearchParams.get.mockImplementation((key: string) =>
      key === "tab" ? "company" : null,
    );
    const { ClientDetailClient } = await import("./ClientDetailClient");
    const { rerender, container } = render(
      <ClientDetailClient taxConsultants={CONSULTANTS} />,
    );

    expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
    expect(container.querySelector('[aria-current="page"]')).toBeNull();

    // The profile arrives — WITH a company link. The deep link set during
    // the loading phase must now resolve to the Company tab.
    mockUseClientDetail.mockReturnValue({
      data: makeProfile(),
      isLoading: false,
      error: null,
    });
    rerender(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    expect(await screen.findByTestId("CompanyTab")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Company" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  // Parity: hiding the tabs must not orphan the two ACTIONS they carried
  // for a company-less client — linking the first company (AddCompanyModal)
  // and assigning the tax consultant (the control TaxTab renders). The modal
  // module is stubbed above, so the assertion is on a marker the stub really
  // renders; without the button the click query dies first.
  it("keeps add-company and tax-consultant reachable when the tabs are hidden (R7a)", async () => {
    mockUseClientDetail.mockReturnValue({
      data: companyLessProfile(),
      isLoading: false,
      error: null,
    });
    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    expect(
      screen.getByRole("button", { name: "Add company" }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Tax consultant")).toBeInTheDocument();
  });

  // The Overview select is a COPY of TaxTab's selector logic (TaxTab is owned
  // by another slice), so its behaviour is pinned here as the original's is in
  // TaxTab.consultants.test.tsx. Dies without the `updateClient` call, the
  // success toast, or the cache invalidation in `saveTaxConsultant`.
  it("Overview tax-consultant select saves through updateClient, confirms with the consultant's label and refreshes (R7a)", async () => {
    mockUpdateClient.mockClear();
    mockInvalidateClient.mockClear();
    mockUpdateClient.mockResolvedValueOnce({});
    mockUseClientDetail.mockReturnValue({
      data: companyLessProfile(),
      isLoading: false,
      error: null,
    });
    const { toast } = await import("sonner");
    vi.mocked(toast.success).mockClear();
    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    const select = screen.getByLabelText("Tax consultant") as HTMLSelectElement;
    expect(select.value).toBe("");
    await userEvent.selectOptions(select, "consultant.one@example.test");

    await waitFor(() =>
      expect(mockUpdateClient).toHaveBeenCalledWith(
        7,
        { tax_consultant: "consultant.one@example.test" },
        "synthetic.team@example.test",
      ),
    );
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith(
        "Tax consultant: Consultant One",
      ),
    );
    expect(mockInvalidateClient).toHaveBeenCalled();
    expect(select.value).toBe("consultant.one@example.test");
  });

  // GUILT/INNOCENCE: a stored consultant that is no longer offered is shown as a
  // disabled "Former staff" option in BOTH selects, so it cannot be re-selected
  // (which would re-save the historical value); a live option still saves.
  it("both Overview selects keep a retired consultant visible but not selectable, and a live one still saves", async () => {
    mockUpdateClient.mockClear();
    mockUpdateClient.mockResolvedValue({});
    mockUseClientDetail.mockReturnValue({
      data: companyLessProfile({ tax_consultant: "retired.tax@example.test" }),
      isLoading: false,
      error: null,
    });
    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    const selects = Array.from(document.querySelectorAll("select")).filter(
      (el) =>
        Array.from(el.options).some(
          (o) => o.value === "consultant.one@example.test",
        ),
    ) as HTMLSelectElement[];
    expect(selects.length).toBeGreaterThanOrEqual(1);
    for (const select of selects) {
      expect(select.value).toBe("retired.tax@example.test");
      const former = select.options[select.selectedIndex];
      expect(former.textContent).toBe("Former staff");
      expect(former.disabled).toBe(true);
      await userEvent.selectOptions(select, "retired.tax@example.test");
    }
    expect(mockUpdateClient).not.toHaveBeenCalled();

    await userEvent.selectOptions(selects[0], "consultant.one@example.test");
    await waitFor(() =>
      expect(mockUpdateClient).toHaveBeenCalledWith(
        7,
        { tax_consultant: "consultant.one@example.test" },
        "synthetic.team@example.test",
      ),
    );
  });

  // GUILT: a failed save must not leave the select showing a consultant the
  // server never stored. Dies without the `setTaxConsultantValue(previous)`
  // revert in the catch branch.
  it("Overview tax-consultant select reverts and reports when the save fails (R7a)", async () => {
    mockUpdateClient.mockClear();
    mockUpdateClient.mockRejectedValueOnce(new Error("synthetic failure"));
    mockUseClientDetail.mockReturnValue({
      data: companyLessProfile(),
      isLoading: false,
      error: null,
    });
    const { toast } = await import("sonner");
    vi.mocked(toast.error).mockClear();
    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    const select = screen.getByLabelText("Tax consultant") as HTMLSelectElement;
    await userEvent.selectOptions(select, "consultant.two@example.test");

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Failed to update tax consultant",
        { description: "synthetic failure" },
      ),
    );
    // The optimistic pick turns the client into a "tax client", which swaps
    // this inline select for the Team block's; the revert swaps it back. So
    // the node captured above is gone — query the live one.
    await waitFor(() =>
      expect(
        (screen.getByLabelText("Tax consultant") as HTMLSelectElement).value,
      ).toBe(""),
    );
  });

  // INNOCENCE (round-1 judgement call, pinned): `company_name` set with zero
  // links keeps BOTH tabs — CompanyTab's name-search fallback surfaces real
  // data that hiding would orphan. Dies if `showCompanyTab` stops reading
  // `client.company_name`.
  it("keeps Company and Tax tabs when only company_name is set with zero links (R7a rework)", async () => {
    mockUseClientDetail.mockReturnValue({
      data: companyLessProfile({ company_name: "Synthetic PT Sejahtera" }),
      isLoading: false,
      error: null,
    });
    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    expect(screen.getByRole("button", { name: "Company" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Tax" })).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "Company & tax" }),
    ).not.toBeInTheDocument();
  });

  // GUILT: the Add company control must actually open AddCompanyModal —
  // asserted on the stub's own test id, not an id nobody sets.
  it("opens AddCompanyModal when Add company is clicked (R7a rework)", async () => {
    const user = userEvent.setup();
    mockUseClientDetail.mockReturnValue({
      data: companyLessProfile(),
      isLoading: false,
      error: null,
    });
    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    await user.click(screen.getByRole("button", { name: "Add company" }));

    expect(await screen.findByTestId("AddCompanyModal")).toBeInTheDocument();
  });

  // GUILT: a role the backend 403s on POST /api/crm/companies is not offered
  // the button (would only end in "Failed to create company").
  it("hides Add company from a role that may not create a company", async () => {
    const { api } = await import("@/lib/api");
    vi.mocked(api.getUserProfile).mockReturnValue({
      email: "synthetic.team@example.test",
      role: "consultant",
    } as ReturnType<typeof api.getUserProfile>);
    onTestFinished(() => {
      vi.mocked(api.getUserProfile).mockReturnValue({
        email: "synthetic.team@example.test",
        role: "Tax Consultant",
      } as ReturnType<typeof api.getUserProfile>);
    });
    mockUseClientDetail.mockReturnValue({
      data: companyLessProfile(),
      isLoading: false,
      error: null,
    });
    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    expect(
      await screen.findByText("No company linked yet."),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Add company" }),
    ).not.toBeInTheDocument();
  });

  it("offers Add company to a role the server allows (pool member)", async () => {
    const { api } = await import("@/lib/api");
    vi.mocked(api.getUserProfile).mockReturnValue({
      email: "synthetic.team@example.test",
      role: "Reception",
    } as ReturnType<typeof api.getUserProfile>);
    onTestFinished(() => {
      vi.mocked(api.getUserProfile).mockReturnValue({
        email: "synthetic.team@example.test",
        role: "Tax Consultant",
      } as ReturnType<typeof api.getUserProfile>);
    });
    mockUseClientDetail.mockReturnValue({
      data: { ...companyLessProfile(), viewer_can_create_company: true },
      isLoading: false,
      error: null,
    });
    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    expect(
      await screen.findByRole("button", { name: "Add company" }),
    ).toBeInTheDocument();
  });

  it("hides Add company when the server says no, whatever the role", async () => {
    mockUseClientDetail.mockReturnValue({
      data: { ...companyLessProfile(), viewer_can_create_company: false },
      isLoading: false,
      error: null,
    });
    const { ClientDetailClient } = await import("./ClientDetailClient");
    render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

    expect(
      await screen.findByText("No company linked yet."),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Add company" }),
    ).not.toBeInTheDocument();
  });

  // Trigger: staff opened Documents, saw no passport and assumed it was lost —
  // the tab hides live passports (they live in Overview › Passport) silently.
  describe("Documents tab passport hint", () => {
    it("shows no hint when the client has no passport document", async () => {
      const user = userEvent.setup();
      mockUseClientDetail.mockReturnValue({
        data: { ...makeProfile(), documents: [makeDoc(1, "ktp")] },
        isLoading: false,
        error: null,
      });
      const { ClientDetailClient } = await import("./ClientDetailClient");
      render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

      await user.click(screen.getByRole("button", { name: "Documents (1)" }));

      expect(await screen.findByTestId("DocumentsTab")).toBeInTheDocument();
      expect(screen.queryByText(/passport document/i)).not.toBeInTheDocument();
      expect(
        screen.queryByRole("button", { name: "Open Passport" }),
      ).not.toBeInTheDocument();
    });

    it("names the hidden passport and links to Overview › Passport", async () => {
      const user = userEvent.setup();
      const scrollIntoView = vi.fn();
      const originalScrollIntoView = Element.prototype.scrollIntoView;
      Element.prototype.scrollIntoView = scrollIntoView;
      onTestFinished(() => {
        Element.prototype.scrollIntoView = originalScrollIntoView;
      });
      mockUseClientDetail.mockReturnValue({
        data: {
          ...makeProfile(),
          documents: [makeDoc(1, "ktp"), makeDoc(2, "Passport")],
        },
        isLoading: false,
        error: null,
      });
      const { ClientDetailClient } = await import("./ClientDetailClient");
      render(<ClientDetailClient taxConsultants={CONSULTANTS} />);

      // The tab count still leaves the passport out.
      await user.click(screen.getByRole("button", { name: "Documents (1)" }));

      expect(
        screen.getByText("1 passport document is shown in Overview › Passport"),
      ).toBeInTheDocument();

      await user.click(screen.getByRole("button", { name: "Open Passport" }));

      expect(screen.getByRole("button", { name: "Overview" })).toHaveAttribute(
        "aria-current",
        "page",
      );
      expect(mockRouterReplace).toHaveBeenLastCalledWith(
        "/clients/7?tab=overview",
        { scroll: false },
      );
      await waitFor(() => expect(scrollIntoView).toHaveBeenCalled());
      expect(scrollIntoView.mock.contexts[0]).toBe(
        screen.getByRole("region", { name: "Passport" }),
      );
    });
  });
});
