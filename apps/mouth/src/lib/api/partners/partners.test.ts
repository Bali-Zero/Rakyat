/**
 * Contract of the partner money-state mutations, through the real api client
 * with a mocked fetch: exact URL, POST method and JSON body are pinned, and a
 * 204 answer is asserted to resolve to {} (the client's empty-response value,
 * see client.ts), not to undefined.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  approveCommission,
  clawback,
  exportFinanceCsv,
  markPaid,
  waive,
} from "./partners";

const fetchMock = vi.fn();
const noContent = () => new Response(null, { status: 204 });
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => {
  vi.unstubAllGlobals();
});

const call = () => {
  const [url, init] = fetchMock.mock.calls[0];
  return { url: String(url), init: init as RequestInit };
};

describe("partners client", () => {
  it("approveCommission POSTs the approve path with an empty body", async () => {
    fetchMock.mockResolvedValue(noContent());

    await expect(approveCommission("synthetic-commission")).resolves.toEqual(
      {},
    );

    const { url, init } = call();
    expect(url).toBe("/api/partners/commissions/synthetic-commission/approve");
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual({});
  });

  it("markPaid POSTs the mark-paid path with paid_via and payment_reference", async () => {
    fetchMock.mockResolvedValue(noContent());

    await expect(
      markPaid("synthetic-commission", {
        paid_via: "synthetic-bank-transfer",
        payment_reference: "synthetic-payment-reference",
      }),
    ).resolves.toEqual({});

    const { url, init } = call();
    expect(url).toBe(
      "/api/partners/commissions/synthetic-commission/mark-paid",
    );
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual({
      paid_via: "synthetic-bank-transfer",
      payment_reference: "synthetic-payment-reference",
    });
  });

  it("clawback POSTs the clawback path with the reason and returns the body", async () => {
    fetchMock.mockResolvedValue(json(200, { id: "synthetic-clawback-id" }));

    await expect(
      clawback("synthetic-commission", { reason: "synthetic reason" }),
    ).resolves.toEqual({ id: "synthetic-clawback-id" });

    const { url, init } = call();
    expect(url).toBe("/api/partners/commissions/synthetic-commission/clawback");
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual({
      reason: "synthetic reason",
    });
  });

  it("waive POSTs the waive path with the reason", async () => {
    fetchMock.mockResolvedValue(noContent());

    await expect(
      waive("synthetic-commission", { reason: "synthetic reason" }),
    ).resolves.toEqual({});

    const { url, init } = call();
    expect(url).toBe("/api/partners/commissions/synthetic-commission/waive");
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual({
      reason: "synthetic reason",
    });
  });

  it("exports every finance status within the requested date range", () => {
    expect(exportFinanceCsv("2026-01-01", "2026-01-31")).toBe(
      "/api/partners/finance/export?from=2026-01-01&to=2026-01-31",
    );

    // @ts-expect-error Finance export requires both date bounds.
    exportFinanceCsv();
  });
});
