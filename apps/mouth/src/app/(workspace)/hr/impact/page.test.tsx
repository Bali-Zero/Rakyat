import React from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import Page from "./page";
import { shift, validFormat, type Statement } from "./Impact";

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", () => ({ api: { get, post } }));
vi.mock("@/lib/format/work-day", () => ({ workDayOf: () => "2026-12-14" }));

const pending = {
  id: 9, start_day: 11, pr: 41, metric: "portal", state: "pending" as const, digest: "a".repeat(64),
  totals: [40, 65, 50, 55], sizes: [100, 100, 100, 100], lift: 20, observed: 25,
  control: 5, amount: 150, submitted_at: "2026-12-01T00:00:00Z", reviewed_at: null,
};
const data: Statement = {
  owner: true, current: "2026-12", month: "2026-11", closed: true,
  days: [31, 30], lag: 0, signals: null, version: "test",
  rules: {
    portal: { label: "Self-service", unit: "completion", goal: "points", steps: [[10, 150]] },
    time: { label: "Time saved", unit: "minutes", goal: "hours", steps: [[20, 100]] },
  },
  records: [
    pending,
    { ...pending, id: 8, metric: "time", pr: 40, state: "verified", amount: 100, reviewed_at: "2026-12-02T00:00:00Z" },
  ],
};
const csv = "day,metric,pr,group,event_hash,value\r\n2026-11-12,portal,41,exposed," + "b".repeat(64) + ",1";

async function showClosed(info = data) {
  get.mockResolvedValueOnce({ ...info, closed: false, month: "2026-12", records: [] }).mockResolvedValueOnce(info);
  render(<Page/>);
  expect(await screen.findByText("In progress")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Previous month" }));
  await screen.findByText("November 2026");
}

describe("Private impact", () => {
  beforeAll(() => {
    HTMLDialogElement.prototype.showModal = function () { this.open = true; };
    HTMLDialogElement.prototype.close = function () { this.open = false; };
  });
  beforeEach(() => { get.mockReset(); post.mockReset(); });

  it("does not show amounts on denial", async () => {
    get.mockRejectedValueOnce({ statusCode: 404 });
    render(<Page/>);
    expect(await screen.findByText("Page unavailable")).toBeTruthy();
    expect(screen.queryByText(/Rp/)).toBeNull();
  });

  it("rolls over January and rejects extra fields locally", () => {
    expect(shift("2026-01", -1)).toBe("2025-12");
    expect(validFormat(csv, "portal", 41)).toBe(true);
    expect(validFormat(csv + ",extra", "portal", 41)).toBe(false);
    expect(validFormat(csv, "time", 41)).toBe(false);
    expect(validFormat(csv, "portal", 42)).toBe(false);
  });

  it("counts only verified amounts and hides stale data on session change", async () => {
    await showClosed();
    const hero = screen.getByRole("region", { name: "Verified bonus estimate" });
    expect(hero).toHaveTextContent("Rp 100");
    expect(hero).not.toHaveTextContent("Rp 150");
    expect(screen.getByText(/Activity data unavailable/)).toBeTruthy();
    get.mockRejectedValueOnce({ statusCode: 403 });
    await act(async () => { window.dispatchEvent(new Event("storage")); });
    expect(screen.queryByText(/Rp/)).toBeNull();
    expect(await screen.findByText("Page unavailable")).toBeTruthy();
  });

  it("requires independent evidence and confirmation and shows conflicts", async () => {
    await showClosed();
    fireEvent.click(screen.getByRole("button", { name: /Self-service/ }));
    const button = screen.getByRole("button", { name: "Verify matching evidence" });
    expect(button).toBeDisabled();
    expect(screen.getByText(/Days 11–30 in both months/)).toBeTruthy();
    expect(screen.getByText(/Control improvement/)).toHaveTextContent("+5");
    fireEvent.change(screen.getByLabelText("Independent export"), {
      target: { files: [{ size: csv.length, text: async () => csv }] },
    });
    expect(button).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox"));
    post.mockRejectedValueOnce({ statusCode: 409 });
    fireEvent.click(button);
    expect(await screen.findByRole("alert")).toHaveTextContent(/Evidence differs/);
    expect(post).toHaveBeenCalledWith("/api/hr/impact/2026-11", {
      metric: "portal", pr: 41, record: 9, start_day: 11, action: "verify", attested: true, rows: csv,
    });
  });

  it("does not allow self approval", async () => {
    await showClosed({ ...data, owner: false });
    fireEvent.click(screen.getByRole("button", { name: /Self-service/ }));
    expect(screen.queryByText("Verify matching evidence")).toBeNull();
    expect(screen.getByText("Waiting for independent review.")).toBeTruthy();
  });

  it("keeps team growth separate from an unscored month", async () => {
    const row = { matched: 100, writers: 15, settled: 0, handoffs: 100, matched_day: 20 };
    await showClosed({ ...data, owner: false, records: [], signals: [row, { ...row, matched: 120, matched_day: 25 }] });
    expect(screen.getByText("+20%")).toBeTruthy();
    expect(screen.getByText("No base")).toBeTruthy();
    expect(screen.getByText("+5 points")).toBeTruthy();
    expect(screen.getByText("No verified results")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Self-service/ }));
    expect(screen.getByRole("button", { name: "Send for review" })).toBeDisabled();
  });

  it("requires a second confirmation before returning a claim", async () => {
    await showClosed();
    fireEvent.click(screen.getByRole("button", { name: /Self-service/ }));
    fireEvent.click(screen.getByRole("button", { name: "Return for correction" }));
    expect(post).not.toHaveBeenCalled();
    get.mockResolvedValueOnce({ ...data, records: [] });
    fireEvent.click(screen.getByRole("button", { name: "Confirm return for correction" }));
    await waitFor(() => expect(post).toHaveBeenCalledOnce());
    await screen.findByText("No verified results");
  });
});
