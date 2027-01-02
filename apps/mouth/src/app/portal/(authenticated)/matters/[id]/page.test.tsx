import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { mockUseParams, mockUsePortalMatter } = vi.hoisted(() => ({
  mockUseParams: vi.fn(),
  mockUsePortalMatter: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useParams: mockUseParams,
}));

vi.mock("@/hooks", () => ({
  usePortalMatter: mockUsePortalMatter,
}));

vi.mock("@/components/portal", () => ({
  PortalBackButton: ({ label }: { label?: string }) => (
    <a href="/portal/matters">{label ?? "Back"}</a>
  ),
  HandlerStrip: ({ handler }: { handler: { name: string } }) => (
    <div>{handler.name}</div>
  ),
  QuickUploadSheet: ({
    open,
    practiceId,
    documentType,
    documentLabel,
    onClose,
  }: {
    open: boolean;
    practiceId: number | string;
    documentType: string;
    documentLabel: string;
    onClose: () => void;
  }) =>
    open ? (
      <div role="dialog" aria-label={documentLabel}>
        <a
          href={`/portal/vault?practice=${encodeURIComponent(String(practiceId))}&type=${encodeURIComponent(documentType)}`}
        >
          Open full Vault
        </a>
        <button type="button" onClick={onClose}>
          Close upload sheet
        </button>
      </div>
    ) : null,
}));

import PortalMatterDetailPage from "./page";
import {
  BROWSER_ZONES,
  moveBrowserTo,
} from "@/app/(workspace)/clients/[id]/components/browserTimeZone.testutil";

describe("PortalMatterDetailPage", () => {
  it("renders approved client-safe intelligence without raw source details", () => {
    mockUseParams.mockReturnValue({ id: "9" });
    mockUsePortalMatter.mockReturnValue({
      data: {
        id: 9,
        title: "Company Setup",
        type: "company",
        progress: 60,
        pending_docs: ["Company registry"],
        next_deadline: null,
        next_step: "Review filing date",
        status_label: "In progress",
        description: "We are working on this now.",
        approved_intelligence: {
          available: true,
          status: "approved",
          company_name: "PT Safe Client Story",
          summary: "The company profile is approved for client review.",
          last_reviewed_at: "2026-05-17T00:00:00+00:00",
          facts: [
            {
              category: "identity",
              label: "Company status",
              detail: "The company profile is approved for client review.",
              confidence: "confirmed",
            },
          ],
          missing_items: ["Upload the current company registry."],
          next_steps: ["Confirm the next filing date."],
        },
      },
      isLoading: false,
      isError: false,
      error: null,
    });

    render(<PortalMatterDetailPage />);

    expect(screen.getByText("Company Setup")).toBeInTheDocument();
    expect(
      screen.getByText("The file · what we know for certain"),
    ).toBeInTheDocument();
    expect(screen.getByText("PT Safe Client Story")).toBeInTheDocument();
    expect(
      screen.getAllByText("The company profile is approved for client review."),
    ).toHaveLength(2);
    expect(
      screen.getByText("Upload the current company registry."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Confirm the next filing date."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/drive\.google\.com/i)).not.toBeInTheDocument();
    expect(
      screen.queryByText(/\bKG\b|\bOCR\b|source_file_ids/i),
    ).not.toBeInTheDocument();
  });

  it("renders a pending state when no approved intelligence is available", () => {
    mockUseParams.mockReturnValue({ id: "10" });
    mockUsePortalMatter.mockReturnValue({
      data: {
        id: 10,
        title: "Visa Renewal",
        type: "visa",
        progress: 30,
        pending_docs: [],
        next_deadline: null,
        next_step: null,
        status_label: "Waiting for documents",
        description: "We are waiting for the documents listed below.",
        approved_intelligence: {
          available: false,
          status: "pending",
          company_name: null,
          summary: null,
          last_reviewed_at: null,
          facts: [],
          missing_items: [],
          next_steps: [],
        },
      },
      isLoading: false,
      isError: false,
      error: null,
    });

    render(<PortalMatterDetailPage />);

    expect(screen.getByText("Visa Renewal")).toBeInTheDocument();
    expect(screen.getByText("No approved summary yet")).toBeInTheDocument();
  });

  it("keeps failures client-safe and retries the real matter query", () => {
    const refetch = vi.fn();
    mockUseParams.mockReturnValue({ id: "9" });
    mockUsePortalMatter.mockReturnValue({
      data: undefined,
      isLoading: false,
      isError: true,
      error: new Error("workspace snapshot table detail"),
      refetch,
    });

    render(<PortalMatterDetailPage />);

    expect(screen.getByText("Unable to load matter")).toBeInTheDocument();
    expect(
      screen.getByText(
        "We could not verify this matter. Check your connection and try again.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("workspace snapshot table detail"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText("No approved summary yet"),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it("uses semantic day-theme tokens (WS3), never dark hardcoded colors", () => {
    mockUseParams.mockReturnValue({ id: "9" });
    mockUsePortalMatter.mockReturnValue({
      data: {
        id: 9,
        title: "Company Setup",
        type: "company",
        progress: 60,
        pending_docs: ["Company registry"],
        next_deadline: null,
        next_step: "Review filing date",
        status_label: "In progress",
        description: "We are working on this now.",
        approved_intelligence: {
          available: true,
          status: "approved",
          company_name: "PT Safe Client Story",
          summary: "The company profile is approved for client review.",
          last_reviewed_at: "2026-05-17T00:00:00+00:00",
          facts: [
            {
              category: "identity",
              label: "Company status",
              detail: "The company profile is approved for client review.",
              confidence: "confirmed",
            },
          ],
          missing_items: [],
          next_steps: [],
        },
      },
      isLoading: false,
      isError: false,
      error: null,
    });

    const { container } = render(<PortalMatterDetailPage />);

    // Day masthead: serif headline in --tx-pure, no white-on-paper gradient.
    const heading = screen.getByRole("heading", { level: 1 });
    expect(heading.style.fontFamily).toBe("var(--font-serif)");
    expect(heading.className).toContain("text-[var(--tx-pure)]");
    expect(container.querySelector(".lux-text-gradient")).toBeNull();

    // Panels sit on the warm-paper card surface + hairline border (was
    // hardcoded dark rgba(30,30,35,0.7) / rgba(255,255,255,0.05)).
    const panels = container.querySelectorAll("section, aside");
    const panelStyles = Array.from(panels).map(
      (el) => (el as HTMLElement).style.background,
    );
    expect(panelStyles).toContain("var(--bz-card)");
    expect(container.innerHTML).not.toContain("rgba(30,30,35");
    expect(container.innerHTML).not.toContain("rgba(255,255,255,0.05)");

    // Status/approval badges read --state-success (was emerald-300/500,
    // 1.6–2.2:1 on paper).
    const badges = container.querySelectorAll('[class*="--state-success"]');
    expect(badges.length).toBeGreaterThanOrEqual(2);
    expect(container.innerHTML).not.toContain("text-emerald-300");
    expect(container.innerHTML).not.toContain("bg-emerald-500/10");

    // Drain guard: no hardcoded hex colors anywhere in the page output.
    expect(container.innerHTML).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
  });

  it("keeps legacy pending_docs when missing_docs is present and separates optional slots", () => {
    mockUseParams.mockReturnValue({ id: "11" });
    mockUsePortalMatter.mockReturnValue({
      data: {
        id: 11,
        title: "PT PMA Setup",
        type: "company",
        progress: 40,
        pending_docs: ["Sponsor letter", "Passport copy"],
        missing_docs: [
          {
            slot_id: 101,
            document_type: "passport",
            document_label: "Passport copy",
            status: "pending",
            is_required: true,
          },
          {
            slot_id: 102,
            document_type: "photo",
            document_label: "Optional ID Photo",
            status: "pending",
            is_required: false,
          },
        ],
        next_deadline: null,
        next_step: "Upload documents",
        status_label: "Waiting for documents",
        description: "We are waiting for documents.",
        approved_intelligence: {
          available: false,
          status: "pending",
          company_name: null,
          summary: null,
          last_reviewed_at: null,
          facts: [],
          missing_items: [],
          next_steps: [],
        },
      },
      isLoading: false,
      isError: false,
      error: null,
    });

    render(<PortalMatterDetailPage />);

    expect(screen.getByText("We need from you")).toBeInTheDocument();
    expect(screen.getByText("Sponsor letter")).toBeInTheDocument();
    expect(screen.getAllByText("Passport copy")).toHaveLength(1);
    expect(screen.getByText("Optional documents")).toBeInTheDocument();
    expect(screen.getByText("Optional ID Photo")).toBeInTheDocument();
    const uploadButtons = screen.getAllByRole("button", { name: /^Upload$/i });
    expect(uploadButtons).toHaveLength(2);
    fireEvent.click(uploadButtons[0]);
    const dialog = screen.getByRole("dialog", { name: "Passport copy" });
    expect(dialog).toBeInTheDocument();
    expect(
      dialog.querySelector('a[href="/portal/vault?practice=11&type=passport"]'),
    ).not.toBeNull();
  });
});

describe("the next deadline of a matter", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  function deadline(next_deadline: string) {
    mockUseParams.mockReturnValue({ id: "9" });
    mockUsePortalMatter.mockReturnValue({
      data: {
        id: 9,
        title: "Company Setup",
        type: "company",
        progress: 60,
        pending_docs: [],
        next_deadline,
        next_step: null,
        status_label: "In progress",
        description: "We are working on this now.",
        approved_intelligence: {
          available: false,
          status: "pending",
          facts: [],
          missing_items: [],
          next_steps: [],
        },
      },
      isLoading: false,
      isError: false,
      error: null,
    });
    const view = render(<PortalMatterDetailPage />);
    const box = screen.getByText("Next deadline").nextElementSibling;
    const text = [...(box?.children ?? [])].map((el) => el.textContent);
    view.unmount();
    return text;
  }

  it.each([
    ["the first minute of the day before", "2026-12-30T16:00:00Z", "Tomorrow"],
    ["the last minute of the day before", "2026-12-31T15:59:00Z", "Tomorrow"],
    ["the first minute of the day", "2026-12-31T16:00:00Z", "Today"],
    ["the last minute of the day", "2027-01-01T15:59:00Z", "Today"],
    ["the first minute after it", "2027-01-01T16:00:00Z", "Overdue"],
    ["two days before", "2026-12-30T04:00:00Z", "2 days"],
  ])("counts the days of Bali: %s", (_when, now, word) => {
    vi.setSystemTime(new Date(now));
    expect(deadline("2027-01-01")[1]).toBe(word);
    expect(deadline("2027-01-01T00:00:00+00:00")[1]).toBe(word);
  });

  it.each(BROWSER_ZONES)("writes its day in %s", (tz) => {
    vi.setSystemTime(new Date("2026-12-30T04:00:00Z"));
    const browser = moveBrowserTo(tz);
    try {
      expect(deadline("2027-01-01T00:00:00+00:00")[0]).toBe("Jan 1, 2027");
    } finally {
      browser.mockRestore();
    }
  });
});
