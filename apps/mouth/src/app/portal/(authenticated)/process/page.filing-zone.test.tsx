import React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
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
        timeZone: "America/Los_Angeles",
        ...options,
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
  status: "on_process",
  type: "visa",
  progress: 60,
  pending_docs: [],
  next_deadline: null,
  next_step: "Wait for the authority's answer",
  filing: { filed_on: "2026-11-20", expected_by: "2026-12-02" },
};
beforeEach(() => {
  vi.clearAllMocks();
  profile.mockResolvedValue({ id: 1, fullName: "Zz Client" });
  documents.mockResolvedValue([]);
  matters.mockResolvedValue({ matters: [matter] });
});
describe("a filed practice seen from a browser west of UTC", () => {
  it("keeps the civil days of the filing", async () => {
    const { default: Page } = await import("./page");
    render(<Page />);
    await screen.findByText("Zz Visit Visa");
    expect(screen.getByTestId("process-filing").textContent).toBe(
      "Submitted on Nov 20, 2026 · an answer usually by Dec 2, 2026",
    );
  });
});
