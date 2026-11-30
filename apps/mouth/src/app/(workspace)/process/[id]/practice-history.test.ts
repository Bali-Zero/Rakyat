import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { PracticeStatusChange } from "@/lib/api/crm/crm.types";
import {
  expiryNote,
  historyLine,
  paymentPill,
  statusLabel,
} from "./practice-history";

const atNoon = "2026-11-26T12:00:00Z";
const entry = (
  overrides: Partial<PracticeStatusChange> = {},
): PracticeStatusChange => ({
  from: "inquiry",
  to: "waiting_documents",
  at: atNoon,
  by: "Rani",
  ...overrides,
});

describe("practice history helpers", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-06-15T12:00:00Z"));
  });

  afterEach(() => vi.useRealTimers());

  it.each([
    ["inquiry", "Inquiry"],
    ["waiting_documents", "Documents"],
    ["sending_invoice", "Invoice"],
    ["on_process", "Processing"],
    ["completed", "Done"],
    ["cancelled", "Cancelled"],
    ["waiting_payment", "Waiting payment"],
    [null, "—"],
    ["", "—"],
  ])("labels %s", (status, label) => {
    expect(statusLabel(status)).toBe(label);
  });

  it("formats history lines, omitting repeated or absent origins and trimming the actor", () => {
    expect(historyLine(entry({ by: "  Rani  " }))).toEqual({
      date: "26 Nov",
      text: "Inquiry → Documents",
      by: "Rani",
      iso: atNoon,
    });
    expect(historyLine(entry({ from: null }))).toMatchObject({
      text: "Documents",
    });
    expect(
      historyLine(
        entry({ from: "waiting_documents", to: "waiting_documents" }),
      ),
    ).toMatchObject({
      text: "Documents",
    });
  });

  it("shows a history year only outside the viewer's current year", () => {
    expect(historyLine(entry({ at: "2026-01-02T12:00:00Z" })).date).toBe(
      "2 Jan",
    );
    expect(historyLine(entry({ at: "2025-01-02T12:00:00Z" })).date).toBe(
      "2 Jan 2025",
    );
  });

  it("marks an unparsable history time without an ISO value", () => {
    expect(historyLine(entry({ at: "not a date", by: "  " }))).toMatchObject({
      date: "—",
      by: null,
      iso: null,
    });
  });

  it.each([
    ["inquiry", "Not invoiced yet"],
    ["waiting_documents", "Not invoiced yet"],
    ["sending_invoice", "Awaiting payment"],
    ["on_process", "Awaiting payment"],
    ["completed", "Awaiting payment"],
    ["cancelled", "Unpaid"],
    ["legacy_stage", "Unpaid"],
  ])("derives unpaid payment pills for %s", (status, label) => {
    expect(paymentPill(status, "unpaid")).toEqual({
      tone: label === "Awaiting payment" ? "need" : "wait",
      label,
    });
    expect(paymentPill(status, "unknown")).toEqual({
      tone: label === "Awaiting payment" ? "need" : "wait",
      label,
    });
    expect(paymentPill(status, "paid")).toEqual({
      tone: "done",
      label: "Paid",
    });
    expect(paymentPill(status, "partial")).toEqual({
      tone: "warn",
      label: "Partly paid",
    });
  });

  it("knows when a waiting practice has previously reached invoicing", () => {
    expect(
      paymentPill("waiting_documents", "unpaid", [
        entry({ from: "sending_invoice", to: "on_process" }),
      ]),
    ).toEqual({ tone: "need", label: "Awaiting payment" });
    expect(
      paymentPill("waiting_documents", "unpaid", [
        entry({ from: "inquiry", to: "waiting_documents" }),
      ]),
    ).toEqual({ tone: "wait", label: "Not invoiced yet" });
  });

  it.each(["inquiry", "waiting_documents"])(
    "marks an unpaid %s practice as awaiting payment when history starts at invoicing",
    (status) => {
      expect(
        paymentPill(status, "unpaid", [
          entry({ from: "sending_invoice", to: status }),
        ]),
      ).toEqual({ tone: "need", label: "Awaiting payment" });
    },
  );

  it("uses the viewer's local day in a history line", () => {
    const getDate = vi.spyOn(Date.prototype, "getDate").mockReturnValue(27);
    try {
      expect(historyLine(entry({ at: "2026-03-10T12:00:00Z" })).date).toMatch(
        /^27 Mar$/,
      );
    } finally {
      getDate.mockRestore();
    }
  });

  it("labels only exact lower-case stage keys", () => {
    expect(statusLabel("ON_PROCESS")).toBe("ON PROCESS");
    expect(statusLabel("Inquiry")).toBe("Inquiry");
    expect(statusLabel("inquiry")).toBe("Inquiry");
  });

  it("uses ceiling day arithmetic for expiry notes", () => {
    const now = Date.parse("2026-06-15T12:00:00Z");
    const dateAfter = (days: number) =>
      new Date(now + days * 86_400_000).toISOString();
    expect(expiryNote(dateAfter(-12), now, (days) => `${days}d`)).toBe(
      "Expired 12d ago",
    );
    expect(expiryNote(dateAfter(0), now, (days) => `${days}d`)).toBe(
      "Expires today",
    );
    expect(
      expiryNote(
        new Date(now + 29 * 3_600_000).toISOString(),
        now,
        (days) => `${days}d`,
      ),
    ).toBe("2d left");
    expect(expiryNote(dateAfter(30), now, (days) => `${days}d`)).toBe(
      "30d left",
    );
    const longSpan = () => "1y 1d";
    expect(expiryNote(dateAfter(365), now, longSpan)).toBe("365d left");
    expect(expiryNote(dateAfter(366), now, longSpan)).toBe("1y 1d left");
    expect(expiryNote("not a date", now, (days) => `${days}d`)).toBeNull();
  });
});
