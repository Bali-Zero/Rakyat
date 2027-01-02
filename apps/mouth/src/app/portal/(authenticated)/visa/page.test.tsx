import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { mockGetVisaStatus, mockLoggerError, mockToastError } = vi.hoisted(
  () => ({
    mockGetVisaStatus: vi.fn(),
    mockLoggerError: vi.fn(),
    mockToastError: vi.fn(),
  }),
);

vi.mock("@/lib/api", () => ({
  api: {
    portal: {
      getVisaStatus: mockGetVisaStatus,
    },
  },
}));

vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ error: mockToastError }),
}));

vi.mock("@/lib/logger", () => ({
  logger: { error: mockLoggerError, info: vi.fn(), warn: vi.fn() },
}));

import VisaPage from "./page";

function visaFixture(daysRemaining: number) {
  return {
    current: {
      type: "KITAS Investor",
      status: "active" as const,
      issueDate: "2025-01-15",
      expiryDate: "2027-01-15",
      daysRemaining,
      permitNumber: "IMM-TEST-0001",
      sponsor: "PT Example Sponsor",
    },
    documents: [
      {
        id: "d1",
        name: "Passport Scan",
        type: "passport",
        category: "identity",
        status: "verified" as const,
        uploadDate: "2025-01-10",
        size: "1.2 MB",
      },
      {
        id: "d2",
        name: "Sponsor Letter",
        type: "letter",
        category: "legal",
        status: "expired" as const,
        uploadDate: "2024-06-01",
        size: "320 KB",
      },
    ],
    history: [
      {
        id: "h1",
        type: "VITAS",
        period: "2024 — 2025",
        status: "completed" as const,
      },
      {
        id: "h2",
        type: "KITAS Work",
        period: "2023 — 2024",
        status: "expired" as const,
      },
    ],
  };
}

async function renderLoaded(daysRemaining = 200) {
  mockGetVisaStatus.mockResolvedValue(visaFixture(daysRemaining));
  const utils = render(<VisaPage />);
  await screen.findByText("KITAS Investor");
  return utils;
}

describe("VisaPage (WS3 day pass)", () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it("renders the day masthead: copper rule + Cormorant serif in --tx-pure", async () => {
    const { container } = await renderLoaded();

    const heading = screen.getByRole("heading", { level: 1 });
    expect(heading).toHaveTextContent("Immigration Status");
    expect(heading.style.fontFamily).toBe("var(--font-serif)");
    expect(heading.className).toContain("text-[var(--tx-pure)]");
    expect(
      container.querySelector(
        '[aria-hidden="true"].bg-\\[var\\(--bz-copper\\)\\]',
      ),
    ).not.toBeNull();
  });

  it("renders cards on theme surfaces, not the dark rgba glass", async () => {
    const { container } = await renderLoaded();

    const currentVisa = screen
      .getByText("Current Visa")
      .closest("section") as HTMLElement;
    expect(currentVisa.style.background).toBe("var(--bz-card)");
    expect(currentVisa.style.borderColor).toBe("var(--bz-border)");
    expect(container.innerHTML).not.toContain("rgba(30,30,35,0.7)");
    expect(container.innerHTML).not.toContain("rgba(255,255,255,0.05)");
  });

  it("maps statuses to the semantic --state-* tokens", async () => {
    await renderLoaded(200);

    // Visa status pill → shared StatusBadge (active → success).
    const activeBadge = screen.getByText("Active").closest("div");
    expect(activeBadge?.style.color).toBe("var(--state-success)");
    expect(activeBadge?.style.background).toContain("color-mix");

    // Expiry chip on the card: >60d → success tint (AA-verified on cards).
    const expiryChip = screen.getByText(/200d left/);
    expect(expiryChip.style.color).toBe("var(--state-success)");
    expect(expiryChip.style.background).toContain("color-mix");

    // History chips sit inside --glass-rim wells, where a 12% tint fill
    // sinks success/warning fg below 4.5:1 — hairline border + bare state
    // fg instead (no fill).
    const completedChip = screen.getByText("completed");
    expect(completedChip.style.color).toBe("var(--state-success)");
    expect(completedChip.style.border).toContain("color-mix");
    expect(completedChip.style.background).toBe("");
    // "expired" appears on both a document chip and a history chip — both
    // must read the danger token.
    for (const expiredChip of screen.getAllByText("expired")) {
      expect(expiredChip.style.color).toBe("var(--state-danger)");
    }

    // Document status chips: same well pattern (verified → success,
    // expired → danger).
    const verifiedChip = screen.getByText("verified");
    expect(verifiedChip.style.color).toBe("var(--state-success)");
    expect(verifiedChip.style.border).toContain("color-mix");
  });

  it("reads the days-remaining banner from state tokens (valid → success)", async () => {
    const { container } = await renderLoaded(200);

    const banner = screen.getByText("days remaining").closest("div")
      ?.parentElement?.parentElement as HTMLElement;
    expect(banner.style.background).toContain("var(--state-success)");
    expect(banner.style.borderColor).toContain("var(--state-success)");
    expect(container.innerHTML).not.toContain("rgba(16,185,129");
    expect(container.innerHTML).not.toContain("rgba(239,68,68");
  });

  it("flags the renewal alert in danger tones when <= 60 days remain", async () => {
    await renderLoaded(30);

    const chip = screen.getByText(/30d left/);
    expect(chip.style.color).toBe("var(--state-warning)");

    const banner = screen.getByText("days remaining").closest("div")
      ?.parentElement?.parentElement as HTMLElement;
    expect(banner.style.background).toContain("var(--state-danger)");
    expect(banner.className).toContain("animate-pulse");
    expect(
      screen.getByText(/expires in less than 2 months/),
    ).toBeInTheDocument();
  });

  it("shows 'Expires today' on day 0, never 'Expired 0d ago' or '0 days since expiry'", async () => {
    await renderLoaded(0);

    expect(screen.getAllByText("Expires today")).toHaveLength(2);
    expect(screen.queryByText("Expired 0d ago")).not.toBeInTheDocument();
    expect(screen.queryByText("days since expiry")).not.toBeInTheDocument();
    expect(
      screen.getByText(/Your visa expires today/),
    ).toBeInTheDocument();
  });

  it("uses singular grammar for 1 day remaining and 1 day since expiry", async () => {
    const oneLeft = await renderLoaded(1);
    expect(screen.getByText("day remaining")).toBeInTheDocument();
    oneLeft.unmount();

    await renderLoaded(-1);
    expect(screen.getByText("day since expiry")).toBeInTheDocument();
  });

  it("counts days since expiry for a permit already expired, never negative days remaining", async () => {
    await renderLoaded(-12);

    expect(screen.getByText("Expired 12d ago")).toBeInTheDocument();
    expect(screen.getByText("12")).toBeInTheDocument();
    expect(screen.getByText("days since expiry")).toBeInTheDocument();
    expect(screen.queryByText("days remaining")).not.toBeInTheDocument();
    expect(screen.queryByText("-12")).not.toBeInTheDocument();
    expect(screen.getByText(/Your visa has expired/)).toBeInTheDocument();
    expect(
      screen.queryByText(/expires in less than 2 months/),
    ).not.toBeInTheDocument();
  });

  it("drain guard: no hardcoded hex colors anywhere in the page output", async () => {
    const { container } = await renderLoaded();
    expect(container.innerHTML).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
  });

  it("renders the shared empty state when no visa info exists", async () => {
    mockGetVisaStatus.mockResolvedValue(null);
    render(<VisaPage />);
    expect(await screen.findByText("No visa information")).toBeInTheDocument();
  });

  it("the empty visa state offers one next step and Ask the team", async () => {
    mockGetVisaStatus.mockResolvedValue(null);
    render(<VisaPage />);
    await screen.findByText("No visa information");
    expect(
      screen.getByRole("link", { name: "Upload your passport" }),
    ).toHaveAttribute("href", "/portal/vault");
    expect(screen.getByRole("link", { name: "Ask the team" })).toHaveAttribute(
      "href",
      "/portal/messages",
    );
  });

  it("no current visa still says what will show and offers the next step", async () => {
    mockGetVisaStatus.mockResolvedValue({
      ...visaFixture(200),
      current: null,
    });
    render(<VisaPage />);
    await screen.findByText("No active visa information");
    expect(
      screen.getByText(/When your team files a visa or KITAS for you/),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Upload your passport" }),
    ).toHaveAttribute("href", "/portal/vault");
    expect(screen.getByRole("link", { name: "Ask the team" })).toHaveAttribute(
      "href",
      "/portal/messages",
    );
  });

  it("treats the superuser client-selection response as a neutral state", async () => {
    mockGetVisaStatus.mockRejectedValue(
      new Error("Superuser: select a client via ?as_client=<id>"),
    );
    render(<VisaPage />);

    expect(
      await screen.findByText("Select a client to view visa information"),
    ).toBeInTheDocument();
    expect(mockToastError).not.toHaveBeenCalled();
    expect(mockLoggerError).not.toHaveBeenCalled();
    expect(
      screen.getByRole("button", { name: "Try again" }),
    ).toBeInTheDocument();
  });

  it("settles a missing client as a safe account-link state with retry", async () => {
    mockGetVisaStatus
      .mockRejectedValueOnce(
        Object.assign(new Error("Client not found"), { statusCode: 404 }),
      )
      .mockResolvedValueOnce(visaFixture(200));
    render(<VisaPage />);

    expect(
      await screen.findByText("Client profile connection needed"),
    ).toBeInTheDocument();
    expect(screen.queryByText("Client not found")).not.toBeInTheDocument();
    expect(mockToastError).not.toHaveBeenCalled();
    expect(mockLoggerError).not.toHaveBeenCalled();
    expect(mockGetVisaStatus).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    expect(await screen.findByText("KITAS Investor")).toBeInTheDocument();
    expect(mockGetVisaStatus).toHaveBeenCalledTimes(2);
  });

  it("shows a contact toast when loading fails with 403", async () => {
    mockGetVisaStatus.mockRejectedValue(new Error("Forbidden"));
    render(<VisaPage />);
    await screen.findByText("Visa information unavailable");
    expect(mockToastError).toHaveBeenCalledWith(
      "Failed to load visa information",
      "Your account needs verification.",
      expect.objectContaining({
        label: "Contact your team",
        onClick: expect.any(Function),
      }),
    );
    expect(mockLoggerError).toHaveBeenCalledTimes(1);
    expect(
      screen.getByRole("button", { name: "Try again" }),
    ).toBeInTheDocument();
  });

  it("shows a chat toast when loading fails with non-403", async () => {
    mockGetVisaStatus.mockRejectedValue(new Error("Network error"));
    render(<VisaPage />);
    await screen.findByText("Visa information unavailable");
    expect(mockToastError).toHaveBeenCalledWith(
      "Failed to load visa information",
      "Please try again later",
      expect.objectContaining({
        label: "Chat with your team",
        onClick: expect.any(Function),
      }),
    );
    expect(mockLoggerError).toHaveBeenCalledTimes(1);
    expect(
      screen.getByRole("button", { name: "Try again" }),
    ).toBeInTheDocument();
  });
});
