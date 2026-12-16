import React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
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
async function show(items: PortalMatter[]) {
  matters.mockResolvedValue({ matters: items });
  const { default: Page } = await import("./page");
  render(<Page />);
  await screen.findByText(items[0].title);
}
beforeEach(() => {
  vi.clearAllMocks();
  document.cookie = "bz_lang=en; path=/";
  profile.mockResolvedValue({ id: 1, fullName: "Zz Client" });
  documents.mockResolvedValue([]);
});
describe("a practice filed with the authority", () => {
  it("says when it was submitted and when an answer usually comes", async () => {
    await show([matter]);
    expect(screen.getByTestId("process-filing").textContent).toBe(
      "Submitted on Nov 20, 2026 · an answer usually by Dec 2, 2026",
    );
  });

  it("says only when it was submitted when no answer day is known", async () => {
    await show([
      { ...matter, filing: { filed_on: "2027-01-06", expected_by: null } },
    ]);
    expect(screen.getByTestId("process-filing").textContent).toBe(
      "Submitted on Jan 6, 2027",
    );
  });

  it("writes the days in the client's language", async () => {
    document.cookie = "bz_lang=it; path=/";
    await show([matter]);
    // The language is read from the cookie in an effect, after the first render.
    await waitFor(() =>
      expect(screen.getByTestId("process-filing").textContent).toBe(
        "Submitted on 20 nov 2026 · an answer usually by 2 dic 2026",
      ),
    );
  });

  it.each([
    ["a null filing", { ...matter, filing: null }],
    ["no filing key", { ...matter, filing: undefined }],
  ])("draws no line for %s", async (_name, item) => {
    await show([item]);
    expect(screen.queryByTestId("process-filing")).toBeNull();
  });

  it("names the filing on its own practice only", async () => {
    await show([
      matter,
      { ...matter, id: 2, title: "Zz Second Visa", filing: null },
    ]);
    expect(screen.getAllByTestId("process-filing")).toHaveLength(1);
    expect(
      screen
        .getByText("Zz Visit Visa")
        .closest("div.text-left")
        ?.querySelector("[data-testid='process-filing']"),
    ).not.toBeNull();
  });
});
