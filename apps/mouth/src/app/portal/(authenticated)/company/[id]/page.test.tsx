import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const { mockGetCompanyDetail, mockToastError } = vi.hoisted(() => ({
  mockGetCompanyDetail: vi.fn(),
  mockToastError: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  api: {
    portal: {
      getCompanyDetail: mockGetCompanyDetail,
    },
  },
}));

vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ error: mockToastError }),
}));

vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), info: vi.fn(), warn: vi.fn() },
}));

vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "42" }),
  useRouter: () => ({ push: vi.fn(), back: vi.fn() }),
}));

import type { ApiClientBase } from "@/lib/api/client";
import { PortalApi } from "@/lib/api/portal/portal.api";
import {
  BROWSER_ZONES,
  moveBrowserTo,
} from "@/app/(workspace)/clients/[id]/components/browserTimeZone.testutil";
import CompanyDetailPage from "./page";

const COMPANY = {
  id: 42,
  name: "PT Example Nusantara",
  type: "PT PMA",
  status: "active" as const,
  isPrimary: true,
  address: "JALAN TEST 1, KELURAHAN X, KECAMATAN Y, KABUPATEN BADUNG, BALI",
  nib: "9120107642215",
  npwp: "01.234.567.8-901.000",
  aktaNo: "AHU-TEST-01",
  aktaDate: "2020-03-15",
  skNumber: "SK-TEST-01",
  authorizedCapital: "Rp 10B",
  directors: ["Test Director"],
  shareholders: [{ name: "Test Shareholder", pct: 100 }],
  documents: [{ id: "doc1", name: "Akta.pdf" }],
  licenses: [
    {
      id: "l1",
      name: "NIB License",
      status: "active" as const,
      expiryDate: "2027-01-01",
      daysRemaining: 400,
    },
    {
      id: "l2",
      name: "Environment Permit",
      status: "expiring" as const,
      expiryDate: "2026-08-01",
      daysRemaining: 45,
    },
  ],
};

async function renderLoaded() {
  mockGetCompanyDetail.mockResolvedValue(COMPANY);
  const utils = render(<CompanyDetailPage />);
  await screen.findByRole("heading", {
    level: 1,
    name: /PT Example Nusantara/,
  });
  return utils;
}

describe("CompanyDetailPage (WS3 day pass)", () => {
  it("renders the editorial hero with token-driven text", async () => {
    await renderLoaded();

    const heading = screen.getByRole("heading", { level: 1 });
    expect(heading.className).toContain("text-[var(--kbli-text-primary)]");

    // Eyebrow reads the AA copper small-text step, not the dark-theme accent.
    const eyebrow = screen.getByText("Company Profile");
    expect(eyebrow.className).toContain("--bz-copper-text");
  });

  it("renders license cards on the theme surface with shared StatusBadge states", async () => {
    const { container } = await renderLoaded();

    // License section renders (licenses are below the fold — lazy chunk).
    const nibLicense = await screen.findByText("NIB License");
    const card = nibLicense.closest("div")?.parentElement
      ?.parentElement as HTMLElement;
    expect(card.style.background).toBe("var(--bz-card)");
    expect(card.style.borderColor).toBe("var(--bz-border)");
    expect(container.innerHTML).not.toContain("rgba(30,30,35,0.7)");

    // Statuses reuse the shared StatusBadge on --state-* tokens
    // (active → success, expiring → warning). "Active" also appears as a
    // hero StatusChip, so scope the query to the license card.
    const activeBadge = within(card).getByText("Active").closest("div");
    expect(activeBadge?.style.color).toBe("var(--state-success)");
    expect(activeBadge?.style.background).toContain("color-mix");
    const expiringBadge = screen.getByText("Expiring").closest("div");
    expect(expiringBadge?.style.color).toBe("var(--state-warning)");
  });

  it("renders hero status chips as hairline state-tone pills (no tint fills)", async () => {
    await renderLoaded();

    // Chips sit directly on paper, where a 12% tint fill sinks success/
    // warning fg below 4.5:1 — hairline border + bare state fg instead.
    const activeChip = screen.getByText("Active", {
      selector: "span.uppercase",
    });
    expect(activeChip.style.color).toBe("var(--state-success)");
    expect(activeChip.style.border).toContain("color-mix");
    expect(activeChip.style.background).toBe("");

    const typeChip = screen.getByText("PT PMA", { selector: "span.uppercase" });
    expect(typeChip.style.color).toBe(
      "var(--bz-copper-text, var(--tx-secondary))",
    );
  });

  it("drain guard: no hardcoded hex colors anywhere in the page output", async () => {
    const { container } = await renderLoaded();
    // Wait for the lazy sections so the guard covers the full tree.
    await screen.findByText("NIB License");
    expect(container.innerHTML).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
  });

  it("lists tied items under Licenses and untied ones under their own heading", async () => {
    mockGetCompanyDetail.mockResolvedValue({
      ...COMPANY,
      licenses: [
        {
          ...COMPANY.licenses[0],
          id: "t1",
          name: "Tied Permit",
          tied_to_company: true,
        },
        {
          ...COMPANY.licenses[1],
          id: "u1",
          name: "Untied Permit",
          tied_to_company: false,
        },
      ],
    });
    render(<CompanyDetailPage />);
    const licenses = await screen.findByText("Licenses");
    const untied = await screen.findByText("Not yet tied to a company");
    const tiedCard = screen.getByText("Tied Permit");
    const untiedCard = screen.getByText("Untied Permit");
    const after = (a: Node, b: Node) =>
      Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
    expect(after(licenses, tiedCard)).toBe(true);
    expect(after(tiedCard, untied)).toBe(true);
    expect(after(untied, untiedCard)).toBe(true);
  });

  it("draws no Licenses block when every item is untied", async () => {
    mockGetCompanyDetail.mockResolvedValue({
      ...COMPANY,
      licenses: [{ ...COMPANY.licenses[0], tied_to_company: false }],
    });
    render(<CompanyDetailPage />);
    expect(
      await screen.findByText("Not yet tied to a company"),
    ).toBeInTheDocument();
    expect(screen.queryByText("Licenses")).not.toBeInTheDocument();
  });

  it("draws no second heading when every item is tied", async () => {
    mockGetCompanyDetail.mockResolvedValue({
      ...COMPANY,
      licenses: [{ ...COMPANY.licenses[0], tied_to_company: true }],
    });
    render(<CompanyDetailPage />);
    expect(await screen.findByText("Licenses")).toBeInTheDocument();
    expect(
      screen.queryByText("Not yet tied to a company"),
    ).not.toBeInTheDocument();
  });

  it("keeps an item without the key under Licenses (older backend)", async () => {
    await renderLoaded();
    expect(await screen.findByText("Licenses")).toBeInTheDocument();
    expect(screen.getByText("NIB License")).toBeInTheDocument();
    expect(
      screen.queryByText("Not yet tied to a company"),
    ).not.toBeInTheDocument();
  });

  it("renders the not-found empty state for a missing company", async () => {
    mockGetCompanyDetail.mockResolvedValue(null);
    render(<CompanyDetailPage />);
    expect(await screen.findByText("Company not found")).toBeInTheDocument();
  });

  it("shows a toast when loading fails", async () => {
    mockGetCompanyDetail.mockRejectedValue(new Error("boom"));
    render(<CompanyDetailPage />);
    await screen
      .findByText("Company not found", {}, { timeout: 3000 })
      .catch(() => null);
    expect(mockToastError).toHaveBeenCalledWith(
      "Failed to load company details",
      "Please try again later",
    );
  });
});

// The body as the portal router sends it: license keys stay in snake_case.
const API_BODY = {
  id: 42,
  name: "PT Example Nusantara",
  type: "PT PMA",
  nib: "0000000000000",
  npwp: "00.000.000.0-000.000",
  kbli: "62019",
  status: "active",
  address: "JALAN TEST 1, KABUPATEN BADUNG, BALI",
  email: "staff@example.test",
  phone: null,
  aktaNo: "12",
  aktaDate: "2020-03-15",
  skNumber: "SK-TEST-01",
  taxOffice: null,
  companyStatus: null,
  investmentType: null,
  authorizedCapital: "10000000000",
  isPrimary: true,
  ownership: { role: "Director", is_primary: true, pct: null },
  licenses: [
    {
      id: 1,
      code: "a",
      name: "Dated Permit",
      status: "completed",
      expiry_date: "2027-06-15",
      tied_to_company: true,
    },
    {
      id: 2,
      code: "b",
      name: "Open Permit",
      status: "on_process",
      expiry_date: null,
      tied_to_company: true,
    },
    {
      id: 3,
      code: "c",
      name: "Unset Permit",
      status: null,
      expiry_date: null,
      tied_to_company: true,
    },
  ],
  documents: [],
  directors: [],
  shareholders: [],
};

describe("CompanyDetailPage fed by the real portal API client", () => {
  async function renderBody(overrides: Record<string, unknown> = {}) {
    const request = vi.fn().mockResolvedValue({
      success: true,
      data: { ...API_BODY, ...overrides },
    });
    const portal = new PortalApi({ request } as unknown as ApiClientBase);
    mockGetCompanyDetail.mockImplementation((id: number) =>
      portal.getCompanyDetail(id),
    );
    const utils = render(<CompanyDetailPage />);
    await screen.findByText("Dated Permit");
    return utils;
  }

  const card = (name: string) =>
    screen.getByText(name).parentElement!.parentElement as HTMLElement;

  // The year column of a timeline entry, found by its title.
  const yearOf = (title: string) =>
    screen.getByText(title).parentElement!.previousElementSibling!.textContent;

  it("prints the expiry date, and no Expires line without one", async () => {
    await renderBody();
    expect(card("Dated Permit")).toHaveTextContent("Expires 15 Jun 2027");
    expect(card("Open Permit")).not.toHaveTextContent("Expires");
  });

  // The first of January is the day that shows it: the day before is another year.
  it.each(BROWSER_ZONES)("writes the days of the papers in %s", async (tz) => {
    const browser = moveBrowserTo(tz);
    try {
      const { container } = await renderBody({
        aktaDate: "2020-01-01",
      });
      await screen.findByText("PT Example Nusantara Established");
      await screen.findByText("Incorporation Date");
      expect(card("Dated Permit")).toHaveTextContent("Expires 15 Jun 2027");
      expect(screen.getByText("Akta #12 \u00B7 1 Jan 2020")).toBeVisible();
      expect(yearOf("PT Example Nusantara Established")).toContain("2020");
      expect(yearOf("PT Example Nusantara Established")).toContain("January");
      expect(container).toHaveTextContent("Incorporated January 1, 2020");
      expect(container).not.toHaveTextContent("2019");
    } finally {
      browser.mockRestore();
    }
  });

  it("words the practice status and draws no badge for a null one", async () => {
    await renderBody();
    expect(card("Open Permit")).toHaveTextContent("In progress");
    expect(card("Unset Permit").textContent).toBe("Unset Permit");
  });

  it("shows the deed, decree, founding date and capital", async () => {
    const { container } = await renderBody();
    await screen.findByText("PT Example Nusantara Established");
    expect(await screen.findByText("Incorporation Date")).toBeInTheDocument();
    expect(screen.getByText("Akta #12 · 15 Mar 2020")).toBeInTheDocument();
    expect(screen.getByText("Decree no. SK-TEST-01")).toBeInTheDocument();
    expect(
      screen.getByText(
        /Ministry of Law \(Kemenkum, formerly Kemenkumham; decree no\. SK-TEST-01\)/,
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("Rp 10.000.000.000")).toBeInTheDocument();
    expect(container).toHaveTextContent("authorized capital Rp 10.000.000.000");
    expect(container).not.toHaveTextContent("10000000000");
  });

  it("gives the NIB entry no invented year", async () => {
    await renderBody();
    await screen.findByText("NIB Issued & OSS Platform Verified");
    expect(yearOf("NIB Issued & OSS Platform Verified")).toBe("—");
  });

  it("claims no founding date when the deed has none", async () => {
    const { container } = await renderBody({ aktaDate: null });
    await screen.findByText("Founding documents on record");
    expect(yearOf("Founding documents on record")).toBe("—");
    expect(
      screen.getByText("Akta #12 · Decree no. SK-TEST-01"),
    ).toBeInTheDocument();
    expect(container).not.toHaveTextContent("Established");
    expect(container).not.toHaveTextContent("Invalid Date");
  });

  it("keeps the dated entry when only the decree has a number", async () => {
    await renderBody({ aktaNo: null });
    await screen.findByText("PT Example Nusantara Established");
    expect(yearOf("PT Example Nusantara Established")).toBe("2020March");
    expect(
      screen.queryByText(/SK-TEST-01 · 15 Mar 2020/),
    ).not.toBeInTheDocument();
  });

  it("does not call a CV a Perseroan Terbatas", async () => {
    const { container } = await renderBody({ type: "CV" });
    await screen.findByText("PT Example Nusantara Established");
    expect(container).not.toHaveTextContent("Perseroan Terbatas");
    expect(container).not.toHaveTextContent("Human Rights");
  });

  // The person card holds the role twice: under the name and in the grid.
  const roleOf = async (person: string) =>
    (await screen.findByText(person)).nextElementSibling!.textContent;

  it("gives each officer the role on the company record", async () => {
    await renderBody({
      directors: ["Person A", "Person B", "Person C"],
      officers: [
        { name: "Person A", role: "director" },
        { name: "Person B", role: "commissioner" },
        { name: "Person C", role: "president_director" },
      ],
    });
    expect(await roleOf("Person A")).toBe("Director");
    expect(await roleOf("Person B")).toBe("Commissioner");
    expect(await roleOf("Person C")).toBe("President Director");
  });

  it("still lists the officers of an API without their roles", async () => {
    await renderBody({ directors: ["Person A"] });
    expect(await roleOf("Person A")).toBe("Director");
  });

  it("passes a free-text capital as it is", async () => {
    await renderBody({ authorizedCapital: "IDR 10 billion" });
    expect(await screen.findByText("IDR 10 billion")).toBeInTheDocument();
  });
});
