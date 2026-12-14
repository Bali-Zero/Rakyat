import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Practice } from "@/lib/api/crm/crm.types";
import { idleDays, ProcessTile } from "./ProcessTile";

const sample: Practice = {
  id: 41,
  client_id: 90,
  client_name: "Example Client",
  practice_type_id: 1,
  practice_type_name: "Tax filing",
  assignee_name: "Test Operator",
  assignee_department: "tax",
  status: "on_process",
  priority: "normal",
  payment_status: "paid",
  created_at: "2026-01-08",
};

function tile(patch: Partial<Practice> = {}) {
  const openClient = vi.fn();
  const openProcess = vi.fn();
  render(
    <ProcessTile
      practice={{ ...sample, ...patch }}
      updating={false}
      openClient={openClient}
      openProcess={openProcess}
      openMenu={vi.fn()}
      onContextMenu={vi.fn()}
      deliveryPeek={
        <details>
          <summary>Delivery documents</summary>
        </details>
      }
    />,
  );
  return { openClient, openProcess };
}

afterEach(() => vi.useRealTimers());

describe("ProcessTile", () => {
  it("distinguishes a recorded payment from the quote and fee", () => {
    tile({
      quoted_price: 500_000,
      actual_price: 450_000,
      paid_amount: 100_000,
      payment_status: "partial",
    });
    expect(screen.getByText("Received")).toBeVisible();
    expect(screen.getByText("Rp 100.000")).toBeVisible();
    expect(screen.getByText("Part paid")).toBeVisible();
  });

  it("shows a quoted figure with its own label when no receipt or agreed fee exists", () => {
    tile({ quoted_price: 500_000, paid_amount: 0, payment_status: "unpaid" });
    expect(screen.getByText("Quoted")).toBeVisible();
    expect(screen.getByText("Rp 500.000")).toBeVisible();
    expect(screen.queryByText("Received")).toBeNull();
  });

  it("shows the real close date and keeps both navigation targets accessible", () => {
    const { openClient, openProcess } = tile({
      status: "completed",
      completion_date: "2026-01-08T16:05:00Z",
      paid_amount: 100_000,
    });
    expect(screen.getByText("9 Jan 2026")).toBeVisible();
    expect(screen.getByText("Delivery documents")).toBeVisible();
    fireEvent.click(
      screen.getByRole("button", {
        name: "Example Client, open client profile",
      }),
    );
    expect(openClient).toHaveBeenCalledOnce();
    expect(openProcess).not.toHaveBeenCalled();
    fireEvent.click(
      screen.getByRole("button", { name: "Open process 41: Tax filing" }),
    );
    expect(openProcess).toHaveBeenCalledOnce();
  });

  it("counts expiry dates relative to the Bali work day, including just after midnight", () => {
    vi.useFakeTimers().setSystemTime(new Date("2026-01-08T16:05:00Z"));
    tile({ expiry_date: "2026-01-09", paid_amount: 100_000 });
    const signal = screen.getByText(/Expires today/);
    expect(signal).toHaveTextContent("Expires today · 9 Jan 2026");
    expect(screen.getByText("Received")).toBeVisible();
  });

  const noon = () =>
    vi.useFakeTimers().setSystemTime(new Date("2026-12-14T04:00:00Z"));
  const line = (text: string) =>
    screen.getByText(
      (_, el) => el?.tagName === "SPAN" && el.textContent === text,
    );

  it("keeps the amount on a completed tile and dates the close in the footer", () => {
    tile({
      status: "completed",
      actual_price: 450_000,
      completion_date: "2026-12-10T04:00:00Z",
      updated_at: "2026-12-11T04:00:00Z",
    });
    expect(screen.getByText("Service fee")).toBeVisible();
    expect(screen.getByText("Rp 450.000")).toBeVisible();
    expect(line("Completed 10 Dec 2026")).toBeVisible();
    expect(screen.queryByText(/^Updated/)).toBeNull();
  });

  it("dates the close on the face when a completed tile has no amount", () => {
    tile({
      status: "completed",
      completion_date: "2026-12-10T04:00:00Z",
      updated_at: "2026-12-11T04:00:00Z",
    });
    expect(screen.getByText("Completed")).toBeVisible();
    expect(screen.getByText("10 Dec 2026")).toBeVisible();
    expect(line("Updated 11 Dec 2026")).toBeVisible();
    expect(screen.queryByText(/^Completed \d/)).toBeNull();
  });

  it.each([
    ["2026-12-26", "Expires in 12d · 26 Dec 2026", "due"],
    ["2026-12-11", "Expired 3d ago · 11 Dec 2026", "urgent"],
  ])("keeps the amount and signals the %s expiry once", (date, text, state) => {
    noon();
    tile({ expiry_date: date, quoted_price: 500_000 });
    expect(screen.getByText("Quoted")).toBeVisible();
    expect(screen.getByText("Rp 500.000")).toBeVisible();
    const signals = screen.getAllByText(/Expire/);
    expect(signals).toHaveLength(1);
    expect(signals[0]).toHaveTextContent(text);
    expect(signals[0].closest("[data-state]")).toHaveAttribute(
      "data-state",
      state,
    );
  });

  it("dates a completed practice's past expiry without the alarm tone", () => {
    noon();
    tile({ status: "completed", expiry_date: "2026-12-11" });
    const signal = screen.getByText(/Expired/);
    expect(signal).toHaveTextContent("Expired 3d ago · 11 Dec 2026");
    expect(signal.closest("[data-state]")).toBeNull();
  });

  it("keeps the alarm tone on a past expiry when the status maps to no column", () => {
    noon();
    tile({ status: "cancelled", expiry_date: "2026-12-11" });
    expect(screen.getByText(/Expired/).closest("[data-state]")).toHaveAttribute(
      "data-state",
      "urgent",
    );
  });

  it.each([
    [8, "2026-12-06", "8d", "warning"],
    [13, "2026-12-01", "13d", "warning"],
    [14, "2026-11-30", "14d", "warning"],
    [15, "2026-11-29", "2w", "danger"],
    [18, "2026-11-26", "2w", "danger"],
  ])("flags %i idle days", (days, day, label, tone) => {
    noon();
    tile({ updated_at: `${day}T04:00:00Z` });
    const chip = screen.getByTitle(`No update for ${days} days`);
    expect(chip).toHaveAttribute("data-tone", tone);
    expect(chip).toHaveTextContent(label);
    expect(screen.getByText(`No update for ${days} days`)).toHaveClass(
      "sr-only",
    );
  });

  it("shows no idle chip at 7 days or on a completed tile", () => {
    noon();
    tile({ updated_at: "2026-12-07T04:00:00Z" });
    tile({ status: "completed", updated_at: "2026-11-01T04:00:00Z" });
    expect(screen.queryByTitle(/No update for/)).toBeNull();
  });

  it("counts idle days in Bali work days, and none without a date", () => {
    noon();
    const at = (updated_at?: string, status = "on_process") =>
      idleDays({ ...sample, status, updated_at });
    expect(at("2026-12-13T16:05:00Z")).toBe(0);
    expect(at("2026-12-13T15:55:00Z")).toBe(1);
    expect(at(undefined)).toBeNull();
    expect(at("not a date")).toBeNull();
    expect(at("2026-11-01T04:00:00Z", "completed")).toBeNull();
  });
});
