import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import BotStatus from "./BotStatus";

function response(fields: Record<string, unknown> = {}) {
  return {
    ok: true,
    json: async () => ({
      channel: "whatsapp",
      ts: Date.now() / 1000,
      queue_depth: 0,
      last_event_seen_at: null,
      status: "ok",
      ...fields,
    }),
  };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("WhatsApp status", () => {
  it("shows a quiet hour without claiming delivery", async () => {
    const fetcher = vi.fn().mockResolvedValue(response());
    vi.stubGlobal("fetch", fetcher);
    render(<BotStatus />);
    expect(await screen.findByText(/Confirm delivery/)).toBeInTheDocument();
    expect(screen.getByText("None in the past hour")).toBeInTheDocument();
    expect(fetcher).toHaveBeenCalledWith(
      "/api/channels/whatsapp/health",
      expect.objectContaining({ cache: "no-store" }),
    );
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it("shows failure even with zero events waiting", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(response({ status: "fail" })),
    );
    render(<BotStatus />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Replies may have stopped",
    );
    expect(screen.getByText("0")).toBeInTheDocument();
  });

  it("removes the last good reading after a failed refresh", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(response())
        .mockRejectedValueOnce(new Error()),
    );
    render(<BotStatus />);
    fireEvent.click(await screen.findByRole("button", { name: "Check now" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No fresh reading",
    );
    expect(screen.queryByText(/No fault/)).not.toBeInTheDocument();
    expect(screen.queryByText("0")).not.toBeInTheDocument();
  });

  it.each([
    { ts: 1000 },
    { channel: "other" },
    { status: "unknown" },
    { queue_depth: -1 },
  ])("rejects an invalid response %j", async (fields) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response(fields)));
    render(<BotStatus />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No fresh reading",
    );
  });
});
