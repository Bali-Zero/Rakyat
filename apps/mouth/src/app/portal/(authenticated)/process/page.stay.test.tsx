import React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { PortalMatter } from "@/lib/api/portal";
import type { PracticeBatonProps } from "@/components/portal/PracticeBaton";
const { profile, matters, documents } = vi.hoisted(() => ({
  profile: vi.fn(),
  matters: vi.fn(),
  documents: vi.fn(),
}));
vi.mock("next/dynamic", () => ({ default: () => () => null }));
vi.mock("@/components/portal", () => ({
  ProcessStepper: () => <div>Timeline</div>,
}));
vi.mock("@/components/portal/PracticeBaton", async () => {
  const actual = await vi.importActual<
    typeof import("@/components/portal/PracticeBaton")
  >("@/components/portal/PracticeBaton");
  return {
    ...actual,
    PracticeBaton: ({
      baton,
      compact,
      statusLabel,
      nextActionLabel,
    }: PracticeBatonProps) => (
      <div
        data-testid="baton"
        data-baton={baton ?? "derived"}
        data-compact={Boolean(compact)}
      >
        {statusLabel}
        {nextActionLabel}
      </div>
    ),
  };
});
vi.mock("@/hooks/usePortalProcessTimeline", () => ({
  usePortalProcessTimeline: () => ({ data: undefined, isLoading: false }),
}));
vi.mock("@/components/ui/dialog", () => ({
  Dialog: ({ open, children }: { open: boolean; children: React.ReactNode }) =>
    open ? <div>{children}</div> : null,
  DialogContent: ({ children }: { children: React.ReactNode }) => (
    <div role="dialog">{children}</div>
  ),
  DialogHeader: ({ children }: { children: React.ReactNode }) => (
    <>{children}</>
  ),
  DialogTitle: ({ children }: { children: React.ReactNode }) => (
    <h2>{children}</h2>
  ),
}));
vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ success: vi.fn(), error: vi.fn() }),
}));
vi.mock("@/lib/logger", () => ({
  logger: { error: vi.fn(), info: vi.fn(), warn: vi.fn(), debug: vi.fn() },
}));
// A browser west of UTC: the page's formatter runs in a fixed western zone unless the page names one.
vi.mock("@/lib/format/usePortalDateFormat", () => ({
  usePortalDateFormat: () => ({
    formatDate: (value: string, options?: Intl.DateTimeFormatOptions) =>
      new Intl.DateTimeFormat("en-US", {
        ...options,
        timeZone: options?.timeZone ?? "America/Los_Angeles",
      }).format(new Date(value)),
  }),
}));
vi.mock("@/lib/api", () => ({
  api: {
    portal: {
      getProfile: profile,
      listMatters: matters,
      getMyRequiredDocuments: documents,
    },
    crm: { uploadClientDocument: vi.fn() },
  },
}));
const matter: PortalMatter = {
  id: 1,
  title: "Zz Visit Visa",
  status: "completed",
  type: "visa",
  progress: 100,
  pending_docs: [],
  next_deadline: null,
  next_step: "Completed",
  stay: {
    entry_date: "2026-12-12",
    entry_confirmed: true,
    stay_days: 60,
    end_of_stay: "2027-02-09",
    extension: { from: "2027-01-26", service: "Zz C1 Extension", answer: null },
  },
};
type Stay = NonNullable<PortalMatter["stay"]>;
async function lines(stay: PortalMatter["stay"] | undefined) {
  matters.mockResolvedValue({ matters: [{ ...matter, stay }] });
  const { default: Page } = await import("./page");
  render(<Page />);
  await screen.findByText("Zz Visit Visa");
  const block = screen.queryByTestId("process-stay");
  return block
    ? Array.from(block.querySelectorAll("p")).map((p) => p.textContent)
    : null;
}
beforeEach(() => {
  vi.clearAllMocks();
  profile.mockResolvedValue({ id: 1, fullName: "Zz Client" });
  documents.mockResolvedValue([]);
});
describe("the clock after delivery, seen from a browser west of UTC", () => {
  it("says the entry day, the end of stay and the day the extension can be filed", async () => {
    expect(await lines(matter.stay)).toEqual([
      "Entry day: Dec 12, 2026",
      "The 60-day stay ends on Feb 9, 2027",
      "Zz C1 Extension can be filed from Jan 26, 2027",
    ]);
  });

  it("says we have not recorded the entry day yet", async () => {
    const stay: Stay = {
      ...(matter.stay as Stay),
      entry_date: null,
      entry_confirmed: null,
      end_of_stay: null,
      extension: { from: null, service: "Zz C1 Extension", answer: null },
    };
    expect(await lines(stay)).toEqual([
      "The entry day has not been recorded yet.",
    ]);
  });

  it("says a day the client proposed is not confirmed yet", async () => {
    const stay: Stay = { ...(matter.stay as Stay), entry_confirmed: false };
    expect((await lines(stay))?.[0]).toBe(
      "Entry day: Dec 12, 2026 (as you told us; not yet confirmed)",
    );
  });

  it("says the extension is opened, and no day to file it from", async () => {
    const stay: Stay = {
      ...(matter.stay as Stay),
      extension: {
        from: "2027-01-26",
        service: "Zz C1 Extension",
        answer: "opened",
      },
    };
    expect(await lines(stay)).toEqual([
      "Entry day: Dec 12, 2026",
      "The 60-day stay ends on Feb 9, 2027",
      "Zz C1 Extension: opened",
    ]);
  });

  it("says nothing of an extension that is not needed or not offered", async () => {
    const answered: Stay = {
      ...(matter.stay as Stay),
      extension: {
        from: "2027-01-26",
        service: "Zz C1 Extension",
        answer: "not_needed",
      },
    };
    const none: Stay = { ...(matter.stay as Stay), extension: null };
    const both = [
      "Entry day: Dec 12, 2026",
      "The 60-day stay ends on Feb 9, 2027",
    ];
    expect(await lines(answered)).toEqual(both);
    cleanup();
    expect(await lines(none)).toEqual(both);
  });

  it.each([
    ["a null stay", null],
    ["no stay key", undefined],
  ])("draws no block for %s", async (_name, stay) => {
    expect(await lines(stay)).toBeNull();
  });

  it("draws the block when the card is collapsed", async () => {
    matters.mockResolvedValue({ matters: [matter] });
    const { default: Page } = await import("./page");
    render(<Page />);
    await screen.findByText("Zz Visit Visa");
    expect(screen.getByText("View Timeline")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Zz Visit Visa/ }));

    expect(screen.queryByText("View Timeline")).toBeNull();
    expect(screen.getByTestId("process-stay")).toBeTruthy();
  });

  it("draws no block for a group built from documents only", async () => {
    matters.mockResolvedValue({ matters: [matter] });
    documents.mockResolvedValue([
      {
        id: 1,
        practice_id: 99,
        process_name: "Zz Other Service",
        process_status: "waiting_documents",
        document_type: "zz_paper",
        document_label: "Zz Paper",
        description: null,
        is_required: true,
        uploaded_by_client: false,
        status: "pending",
        client_notes: null,
      },
    ]);
    const { default: Page } = await import("./page");
    render(<Page />);
    await screen.findByText("Zz Other Service");
    expect(screen.getAllByTestId("process-stay")).toHaveLength(1);
  });

  it("draws no button in the block", async () => {
    await lines(matter.stay);
    expect(
      screen.getByTestId("process-stay").querySelectorAll("button, a, input"),
    ).toHaveLength(0);
  });
});
