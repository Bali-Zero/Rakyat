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
  document_type: "zz_permit",
  document_label: "Zz Permit",
  description: "Zz Description",
  is_required: true,
  uploaded_by_client: false,
  status: "pending",
  client_notes: null,
  comes_from: {
    service: "Zz Sponsor Permit",
    person: "Zz Client",
    is_client: true,
  },
};
const asked: ClientRequiredDocument = {
  ...paper,
  id: 2,
  document_label: "Zz Asked Paper",
  comes_from: null,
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
describe("documents that come out of the case", () => {
  it("says where the paper comes from and lets the client send it anyway", async () => {
    const user = userEvent.setup();
    await show([paper]);
    const item = row("Zz Permit");
    expect(item.getByText("On its way")).toHaveStyle({
      color: "var(--state-info)",
    });
    expect(item.queryByText("Pending")).toBeNull();
    expect(item.getByTestId("comes-from-line")).toHaveTextContent(
      "This comes out of your Zz Sponsor Permit. We add it when it is ready.",
    );
    expect(item.queryByRole("button", { name: "Upload" })).toBeNull();
    await user.click(
      item.getByRole("button", { name: "Send it yourself: Zz Permit" }),
    );
    expect(
      within(screen.getByRole("dialog")).getByText("Zz Permit"),
    ).toBeInTheDocument();
  });
  it.each([
    [
      { service: "Zz Sponsor Permit", person: "Zz Spouse", is_client: false },
      "Zz Spouse's Zz Sponsor Permit",
    ],
    [
      { service: "Zz Sponsor Permit", person: null, is_client: false },
      "the Zz Sponsor Permit in your case",
    ],
    [
      { service: "Zz Sponsor Permit", person: " ", is_client: false },
      "the Zz Sponsor Permit in your case",
    ],
    [
      { service: null, person: "Zz Spouse", is_client: false },
      "another service in your case",
    ],
    [
      { service: "  ", person: null, is_client: true },
      "another service in your case",
    ],
  ])("names %o as %s", async (comes_from, words) => {
    await show([{ ...paper, comes_from }]);
    expect(screen.getByTestId("comes-from-line")).toHaveTextContent(
      `This comes out of ${words}. We add it when it is ready.`,
    );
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
    expect(dialog.queryByText("Zz Permit")).toBeNull();
  });
  it("makes both chips ours and names what the practice waits for", async () => {
    await show([paper]);
    expect(count()).toHaveTextContent("0");
    const chips = screen.getAllByTestId("baton");
    expect(chips).toHaveLength(2);
    chips.forEach((chip) =>
      expect(chip).toHaveAttribute("data-baton", "our_turn"),
    );
    expect(chips[1]).toHaveTextContent("Waiting for your Zz Sponsor Permit");
    expect(chips[1]).not.toHaveTextContent("Upload:");
  });
  it("says other services when the waits name more than one", async () => {
    await show([
      paper,
      {
        ...paper,
        id: 3,
        document_label: "Zz Tax Number",
        comes_from: {
          service: "Zz Stay Permit",
          person: null,
          is_client: true,
        },
      },
    ]);
    expect(screen.getAllByTestId("baton")[1]).toHaveTextContent(
      "Waiting for other services in your case",
    );
  });
  it("keeps derived chips while a paper is asked", async () => {
    await show([paper, asked]);
    const chips = screen.getAllByTestId("baton");
    chips.forEach((chip) =>
      expect(chip).toHaveAttribute("data-baton", "derived"),
    );
    expect(chips[1]).toHaveTextContent("Upload: Zz Asked Paper");
  });
  it("does not override another status", async () => {
    await show([{ ...paper, process_status: "on_process" }]);
    screen
      .getAllByTestId("baton")
      .forEach((chip) => expect(chip).toHaveAttribute("data-baton", "derived"));
    expect(screen.getAllByTestId("baton")[1]).not.toHaveTextContent(
      "Waiting for",
    );
  });
  it("checks a paper on file before it waits", async () => {
    await show([
      { ...paper, on_file: { from_service: "Zz Visit Visa" } },
      { ...paper, id: 3, document_label: "Zz Other Permit" },
    ]);
    const item = row("Zz Permit");
    expect(item.getByText("On file")).toBeInTheDocument();
    expect(item.queryByTestId("comes-from-line")).toBeNull();
    expect(row("Zz Other Permit").getByTestId("comes-from-line")).toBeTruthy();
    expect(screen.getAllByTestId("baton")[1]).toHaveTextContent(
      "We are checking papers we already have",
    );
  });
  it("keeps a rejected paper asked even when it comes from the case", async () => {
    const user = userEvent.setup();
    await show([{ ...paper, status: "rejected" }, asked]);
    const item = row("Zz Permit");
    expect(item.getByRole("button", { name: "Re-upload" })).toBeInTheDocument();
    expect(item.queryByTestId("comes-from-line")).toBeNull();
    expect(item.queryByText("On its way")).toBeNull();
    const chips = screen.getAllByTestId("baton");
    chips.forEach((chip) =>
      expect(chip).toHaveAttribute("data-baton", "derived"),
    );
    expect(chips[1]).toHaveTextContent("Upload: Zz Permit");
    await user.click(screen.getByRole("button", { name: "Upload document" }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.getByText("Document 1 of 2")).toBeInTheDocument();
    expect(dialog.getByText("Zz Permit")).toBeInTheDocument();
  });
  it("keeps existing rows for absent and null marks", async () => {
    const { comes_from: _mark, ...unmarked } = paper;
    await show([unmarked, asked]);
    for (const label of ["Zz Permit", "Zz Asked Paper"]) {
      const item = row(label);
      expect(item.getByText("Pending")).toBeInTheDocument();
      expect(item.getByRole("button", { name: "Upload" })).toBeInTheDocument();
      expect(item.queryByTestId("comes-from-line")).toBeNull();
    }
  });
});
