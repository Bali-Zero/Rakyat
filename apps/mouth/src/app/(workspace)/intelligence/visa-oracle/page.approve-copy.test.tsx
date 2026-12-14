/**
 * Approving only starts a team vote and adds nothing to the Knowledge Base, so
 * the page must not promise an ingest. Invented rows only.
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

const UNAVAILABLE =
  "The team vote ran on Telegram, which is retired, so nothing can be approved from this page for now.";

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
    screen.getAllByRole("button", { name: "Approve for Vote" })[0]!,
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

describe("Visa Oracle approve copy", () => {
  it("never mentions an ingest on the page", async () => {
    await open();
    expect(document.body.textContent).not.toMatch(/ingest/i);
  });

  it("says a vote is starting while the request is pending", async () => {
    vi.mocked(intelligenceApi.approveItem).mockReturnValue(
      new Promise(() => {}),
    );
    await open();
    await approveOne();
    await confirm();
    await waitFor(() =>
      expect(screen.getByText("Starting vote...")).toBeInTheDocument(),
    );
    expect(document.body.textContent).not.toMatch(/ingest/i);
  });

  it("asks to send one item to the team vote", async () => {
    await open();
    await approveOne();
    expect(confirmText()).toBe(
      "Send to the team vote? Nothing is added to the Knowledge Base by this click.",
    );
  });

  it("reports one item as sent to the vote, not as added", async () => {
    await open();
    await approveOne();
    await confirm();
    expect(h.success).toHaveBeenCalledWith(
      "Sent to team vote",
      "Nothing is added to the Knowledge Base by this click.",
    );
  });

  it("says the vote could not start when one approve fails", async () => {
    vi.mocked(intelligenceApi.approveItem).mockRejectedValue(new Error("boom"));
    await open();
    await approveOne();
    await confirm();
    expect(h.error).toHaveBeenCalledWith(
      "Vote could not start",
      `Nothing was added. ${UNAVAILABLE}`,
    );
  });

  it("asks to send the selection to the team vote", async () => {
    await open();
    await approveBoth();
    expect(confirmText()).toBe(
      "Approve 2 item(s)? This sends them to the team vote; nothing is added to the Knowledge Base by this click.",
    );
  });

  it("counts bulk successes as sent to the vote", async () => {
    await open();
    await approveBoth();
    await confirm();
    expect(h.success).toHaveBeenCalledWith(
      "Bulk send to vote completed",
      "2 sent to team vote, 0 failed.",
    );
  });

  it("says why nothing can be approved when the bulk send fails", async () => {
    vi.mocked(intelligenceApi.approveItem).mockRejectedValue(new Error("boom"));
    await open();
    await approveBoth();
    await confirm();
    expect(h.error).toHaveBeenCalledWith(
      "Bulk send to vote failed",
      `0 sent to team vote, 2 failed. Nothing was added. ${UNAVAILABLE}`,
    );
  });
});
