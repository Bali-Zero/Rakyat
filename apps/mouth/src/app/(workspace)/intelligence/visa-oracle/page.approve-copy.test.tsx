/**
 * Owner decision 2026-12-15 (Q2): Approve ingests the item into the Knowledge Base
 * with one admin approver and records who approved. The page says exactly that and
 * no longer says a team vote runs on Telegram. Invented rows only.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import VisaOraclePage from "./page";
import { intelligenceApi, type StagingItem } from "@/lib/api/intelligence.api";

const h = vi.hoisted(() => ({
  success: vi.fn(),
  error: vi.fn(),
  confirm: vi.fn(),
}));

vi.mock("@/lib/api/intelligence.api");
vi.mock("@/lib/logger");
vi.mock("@/components/ui/toast", () => ({
  useToast: () => ({ success: h.success, error: h.error }),
}));
vi.mock("sonner", () => ({
  toast: Object.assign(h.confirm, { dismiss: vi.fn() }),
}));

const ITEMS = ["Alpha notice", "Beta notice"].map(
  (title, i) =>
    ({
      id: `v-${i}`,
      type: "visa",
      title,
      status: "pending",
      detected_at: "2025-01-02T11:00:00Z",
      source: "https://example.test/rule",
      detection_type: "NEW",
    }) as StagingItem,
);

async function open() {
  vi.mocked(intelligenceApi.getPendingItems).mockResolvedValue({
    items: ITEMS,
    count: ITEMS.length,
  });
  render(<VisaOraclePage />);
  await screen.findByText("Alpha notice");
}

const approveOne = () =>
  userEvent.click(
    screen.getAllByRole("button", { name: "Approve & Ingest" })[0]!,
  );

async function approveBoth() {
  for (const { title } of ITEMS) {
    await userEvent.click(
      screen.getByRole("button", { name: `Select ${title}` }),
    );
  }
  await userEvent.click(screen.getByRole("button", { name: /Approve \(2\)/ }));
}

const confirmText = () => h.confirm.mock.calls[0]![0];
const confirm = () =>
  act(async () => h.confirm.mock.calls[0]![1].action.onClick());

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(intelligenceApi.approveItem).mockResolvedValue({
    success: true,
    message: "ok",
    id: "x",
  });
});

const NOT_ADDED = "Nothing was added; the item is still waiting for approval.";
const UNKNOWN =
  "Approval did not complete. Reload to see whether the item was added.";
const failure = (status: number, code?: string) =>
  Object.assign(new Error("failed"), { status, code });
// A refusal before any write: the guard (422).
const refused = () => failure(422);
const NOT_CONFIRMED =
  "The knowledge base did not confirm the write. The item may or may not have been added; it is still waiting for approval. Approving it again is safe: it overwrites the same entry.";
const notConfirmed = () =>
  Object.assign(new Error(NOT_CONFIRMED), {
    status: 502,
    code: "ingest_not_confirmed",
  });

describe("Visa Oracle approve copy", () => {
  it("never mentions a vote or Telegram on the page", async () => {
    await open();
    expect(document.body.textContent).not.toMatch(/vote|telegram/i);
  });

  it("says the item is being ingested while the request is pending", async () => {
    vi.mocked(intelligenceApi.approveItem).mockReturnValue(
      new Promise(() => {}),
    );
    await open();
    await approveOne();
    await confirm();
    await waitFor(() =>
      expect(screen.getByText("Ingesting...")).toBeInTheDocument(),
    );
  });

  it("asks to add one item to the Knowledge Base and says the approver is recorded", async () => {
    await open();
    await approveOne();
    expect(confirmText()).toBe(
      "Approve and add this item to the Knowledge Base? Your name is recorded as the approver.",
    );
  });

  it("calls approve for the item and reports who approved", async () => {
    vi.mocked(intelligenceApi.approveItem).mockResolvedValue({
      success: true,
      message: "ok",
      id: "v-0",
      already_approved: false,
      approved_by: "admin.one@example.test",
    });
    await open();
    await approveOne();
    await confirm();
    expect(intelligenceApi.approveItem).toHaveBeenCalledWith("visa", "v-0");
    expect(h.success).toHaveBeenCalledWith(
      "Approved and added",
      "Added to the Knowledge Base. Approved by admin.one@example.test.",
    );
    expect(screen.queryByText("Alpha notice")).not.toBeInTheDocument();
  });

  it("says nothing was added again when the item was already approved", async () => {
    vi.mocked(intelligenceApi.approveItem).mockResolvedValue({
      success: true,
      message: "ok",
      id: "v-0",
      already_approved: true,
      approved_by: "admin.one@example.test",
    });
    await open();
    await approveOne();
    await confirm();
    expect(h.success).toHaveBeenCalledWith(
      "Already approved",
      "Nothing was added again. Approved by admin.one@example.test.",
    );
  });

  it("says nothing was added and the item still waits when the guard refused it", async () => {
    vi.mocked(intelligenceApi.approveItem).mockRejectedValue(refused());
    await open();
    await approveOne();
    await confirm();
    expect(h.error).toHaveBeenCalledWith("Approval failed", NOT_ADDED);
    expect(screen.getByText("Alpha notice")).toBeInTheDocument();
  });

  it("tells a non-admin that only an admin can approve", async () => {
    vi.mocked(intelligenceApi.approveItem).mockRejectedValue(
      Object.assign(new Error("Forbidden"), { status: 403 }),
    );
    await open();
    await approveOne();
    await confirm();
    expect(h.error).toHaveBeenCalledWith(
      "Admin only",
      "Only an admin can approve an item. Nothing was added.",
    );
  });

  it("asks to add the selection to the Knowledge Base", async () => {
    await open();
    await approveBoth();
    expect(confirmText()).toBe(
      "Approve 2 item(s)? Each one is added to the Knowledge Base and your name is recorded as the approver.",
    );
  });

  it("counts bulk successes as approved and added", async () => {
    await open();
    await approveBoth();
    await confirm();
    expect(h.success).toHaveBeenCalledWith(
      "Bulk approval completed",
      "2 approved and added, 0 failed.",
    );
  });

  it("says the failed items were not added when the bulk guard refuses them", async () => {
    vi.mocked(intelligenceApi.approveItem).mockRejectedValue(refused());
    await open();
    await approveBoth();
    await confirm();
    expect(h.error).toHaveBeenCalledWith(
      "Bulk approval failed",
      "0 approved and added, 2 failed. 2 failed item(s) were not added and are still waiting for approval.",
    );
  });

  it("says only an admin can approve when the bulk approve is refused", async () => {
    vi.mocked(intelligenceApi.approveItem).mockRejectedValue(
      Object.assign(new Error("Forbidden"), { status: 403 }),
    );
    await open();
    await approveBoth();
    await confirm();
    expect(h.error).toHaveBeenCalledWith(
      "Bulk approval failed",
      "0 approved and added, 2 failed. Only an admin can approve an item.",
    );
  });
  const coded = (code: string, message: string) =>
    Object.assign(new Error(message), { status: 409, code });
  const ADDED =
    "The item WAS added to the knowledge base, but its approval could not be recorded (it is now rejected). An operator must check it.";
  const OLD_FLOW =
    "This item was approved by the old flow and was never added to the knowledge base. Nothing was ingested now.";

  it("says the item WAS added when the approval could not be recorded", async () => {
    vi.mocked(intelligenceApi.approveItem).mockRejectedValue(
      coded("ingested_not_recorded", ADDED),
    );
    await open();
    await approveOne();
    await confirm();
    expect(h.error).toHaveBeenCalledWith("Added, approval not recorded", ADDED);
    expect(h.error).not.toHaveBeenCalledWith("Approval failed", NOT_ADDED);
  });

  it("says an item approved by the old flow is not in the knowledge base", async () => {
    vi.mocked(intelligenceApi.approveItem).mockRejectedValue(
      coded("approved_without_ingest", OLD_FLOW),
    );
    await open();
    await approveOne();
    await confirm();
    expect(h.error).toHaveBeenCalledWith("Not in the Knowledge Base", OLD_FLOW);
  });

  it.each([
    ["a guard hit (422)", failure(422)],
    ["an item_busy 409", failure(409, "item_busy")],
  ])("says nothing was added for %s", async (_name, error) => {
    vi.mocked(intelligenceApi.approveItem).mockRejectedValue(error);
    await open();
    await approveOne();
    await confirm();
    expect(h.error).toHaveBeenCalledWith("Approval failed", NOT_ADDED);
  });

  it.each([
    ["an uncoded 500", failure(500)],
    ["an uncoded 502", failure(502)],
    [
      "a 502 coded ingest_refused (no longer sent)",
      failure(502, "ingest_refused"),
    ],
    ["an uncoded 409", failure(409)],
    ["a network error", new TypeError("Failed to fetch")],
    ["an unknown code", failure(500, "something_new")],
  ])("never says nothing was added for %s", async (_name, error) => {
    vi.mocked(intelligenceApi.approveItem).mockRejectedValue(error);
    await open();
    await approveOne();
    await confirm();
    expect(h.error).toHaveBeenCalledWith("Approval failed", UNKNOWN);
    expect(h.error).not.toHaveBeenCalledWith("Approval failed", NOT_ADDED);
  });

  it("tells the bulk result which failed items WERE added", async () => {
    vi.mocked(intelligenceApi.approveItem)
      .mockRejectedValueOnce(coded("ingested_not_recorded", ADDED))
      .mockRejectedValueOnce(refused());
    await open();
    await approveBoth();
    await confirm();
    expect(h.error).toHaveBeenCalledWith(
      "Bulk approval failed",
      "0 approved and added, 2 failed. 1 failed item(s) WERE added to the Knowledge Base but their approval was not recorded; an operator must check them. 1 failed item(s) were not added and are still waiting for approval.",
    );
  });

  it("tells the bulk result which failed items were approved by the old flow", async () => {
    vi.mocked(intelligenceApi.approveItem).mockRejectedValue(
      coded("approved_without_ingest", OLD_FLOW),
    );
    await open();
    await approveBoth();
    await confirm();
    expect(h.error).toHaveBeenCalledWith(
      "Bulk approval failed",
      "0 approved and added, 2 failed. 2 failed item(s) were approved by the old flow and were never added to the Knowledge Base.",
    );
  });

  it("does not claim nothing was added when a bulk failure is uncoded", async () => {
    vi.mocked(intelligenceApi.approveItem).mockRejectedValue(failure(500));
    await open();
    await approveBoth();
    await confirm();
    expect(h.error).toHaveBeenCalledWith(
      "Bulk approval failed",
      "0 approved and added, 2 failed. 2 failed item(s) did not complete. Reload to see whether they were added.",
    );
  });

  it("single: says the write was not confirmed with its message, not that nothing was added", async () => {
    vi.mocked(intelligenceApi.approveItem).mockRejectedValue(notConfirmed());
    await open();
    await approveOne();
    await confirm();
    expect(h.error).toHaveBeenCalledWith(
      "Approval not confirmed",
      NOT_CONFIRMED,
    );
    expect(h.error).not.toHaveBeenCalledWith("Approval failed", NOT_ADDED);
  });

  it("bulk: one refusal and one network failure never say the unknown item was not added", async () => {
    vi.mocked(intelligenceApi.approveItem)
      .mockRejectedValueOnce(refused())
      .mockRejectedValueOnce(new TypeError("Failed to fetch"));
    await open();
    await approveBoth();
    await confirm();
    expect(h.error).toHaveBeenCalledWith(
      "Bulk approval failed",
      "0 approved and added, 2 failed. 1 failed item(s) were not added and are still waiting for approval. 1 failed item(s) did not complete. Reload to see whether they were added.",
    );
  });

  it("bulk: one failure of each class is counted in its own sentence", async () => {
    vi.mocked(intelligenceApi.approveItem)
      .mockRejectedValueOnce(notConfirmed())
      .mockRejectedValueOnce(coded("ingested_not_recorded", ADDED));
    await open();
    await approveBoth();
    await confirm();
    expect(h.error).toHaveBeenCalledWith(
      "Bulk approval failed",
      "0 approved and added, 2 failed. 1 failed item(s) WERE added to the Knowledge Base but their approval was not recorded; an operator must check them. 1 failed item(s) were not confirmed by the Knowledge Base; they may or may not have been added and are still waiting for approval. Approving them again is safe.",
    );
  });
});
