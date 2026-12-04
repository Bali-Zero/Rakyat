import React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ClientRequiredDocument } from "@/lib/types/required-documents";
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
const paper: ClientRequiredDocument = {
  id: 1,
  practice_id: 1,
  process_name: "Zz Service",
  process_status: "waiting_documents",
  document_type: "zz_paper",
  document_label: "Zz Paper",
  description: "Zz Description",
  is_required: true,
  uploaded_by_client: false,
  status: "pending",
  client_notes: null,
  on_file: { from_service: "Zz Visit Visa" },
};
const asked: ClientRequiredDocument = {
  ...paper,
  id: 2,
  document_label: "Zz Asked Paper",
  on_file: null,
};
async function show(items: ClientRequiredDocument[]) {
  documents.mockResolvedValue(items);
  const { default: Page } = await import("./page");
  render(<Page />);
  await screen.findByText(items[0].document_label);
}
function row(label: string) {
  const el = screen.getByText(label).closest("[id^='doc-']");
  expect(el).not.toBeNull();
  return within(el as HTMLElement);
}
function count() {
  return screen
    .getByText("Pending Upload")
    .parentElement?.querySelector("p.text-2xl");
}
beforeEach(() => {
  vi.clearAllMocks();
  profile.mockResolvedValue({ id: 1, fullName: "Zz Client" });
  matters.mockResolvedValue({ matters: [] });
});
describe("on-file documents", () => {
  it("shows the proposal and opens its newer paper upload", async () => {
    const user = userEvent.setup();
    await show([paper]);
    const item = row("Zz Paper");
    expect(item.getByText("On file")).toHaveStyle({
      color: "var(--state-info)",
    });
    expect(item.queryByText("Pending")).toBeNull();
    expect(item.getByTestId("on-file-line")).toHaveTextContent(
      "We already have this from your Zz Visit Visa. We are checking it.",
    );
    expect(item.queryByRole("button", { name: "Upload" })).toBeNull();
    await user.click(
      item.getByRole("button", { name: "Send a newer one: Zz Paper" }),
    );
    expect(
      within(screen.getByRole("dialog")).getByText("Zz Paper"),
    ).toBeInTheDocument();
  });
  it.each([null, "  "])("uses fallback for %s", async (from_service) => {
    await show([{ ...paper, on_file: { from_service } }]);
    expect(screen.getByTestId("on-file-line")).toHaveTextContent(
      "We already have this from another of your services. We are checking it.",
    );
  });
  it("keeps existing rows for absent and null marks", async () => {
    const { on_file: _mark, ...unmarked } = paper;
    await show([unmarked, asked]);
    for (const label of ["Zz Paper", "Zz Asked Paper"]) {
      const item = row(label);
      expect(item.getByText("Pending")).toBeInTheDocument();
      expect(item.getByRole("button", { name: "Upload" })).toBeInTheDocument();
      expect(item.queryByTestId("on-file-line")).toBeNull();
    }
  });
  it("counts and guides only asked papers", async () => {
    const user = userEvent.setup();
    await show([paper, asked]);
    expect(count()).toHaveTextContent("1");
    expect(
      screen.getByText(/You have 1 document waiting to be uploaded/),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Upload document" }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.getByText("Document 1 of 1")).toBeInTheDocument();
    expect(dialog.getByText("Zz Asked Paper")).toBeInTheDocument();
    expect(dialog.queryByText("Zz Paper")).toBeNull();
  });
  it("has no banner when all pending papers are on file", async () => {
    await show([paper]);
    expect(count()).toHaveTextContent("0");
    expect(screen.queryByText(/waiting to be uploaded/)).toBeNull();
  });
  it("overrides both waiting chips", async () => {
    await show([paper]);
    const chips = screen.getAllByTestId("baton");
    expect(chips).toHaveLength(2);
    expect(chips[0]).toHaveAttribute("data-compact", "true");
    expect(chips[1]).toHaveAttribute("data-compact", "false");
    chips.forEach((chip) =>
      expect(chip).toHaveAttribute("data-baton", "our_turn"),
    );
    expect(chips[1]).toHaveTextContent(
      "We are checking papers we already have",
    );
    expect(chips[1]).not.toHaveTextContent("Upload:");
  });
  it("keeps derived chips and names the asked paper", async () => {
    await show([paper, asked]);
    const chips = screen.getAllByTestId("baton");
    chips.forEach((chip) =>
      expect(chip).toHaveAttribute("data-baton", "derived"),
    );
    expect(chips[1]).toHaveTextContent("Upload: Zz Asked Paper");
  });
  it("does not override another status", async () => {
    await show([{ ...paper, process_status: "on_process" }]);
    const chips = screen.getAllByTestId("baton");
    chips.forEach((chip) =>
      expect(chip).toHaveAttribute("data-baton", "derived"),
    );
    expect(chips[1]).not.toHaveTextContent(
      "We are checking papers we already have",
    );
  });
  it("keeps rejected papers asked even with a mark", async () => {
    const user = userEvent.setup();
    await show([{ ...paper, status: "rejected" }, asked]);
    expect(
      row("Zz Paper").getByRole("button", { name: "Re-upload" }),
    ).toBeInTheDocument();
    expect(row("Zz Paper").queryByTestId("on-file-line")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Upload document" }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.getByText("Document 1 of 2")).toBeInTheDocument();
    expect(dialog.getByText("Zz Paper")).toBeInTheDocument();
  });
});
