/**
 * The set-aside calls through the real api client with a mocked fetch: URL, method, body, and
 * the label that is null on any failure.
 */

import { vi, describe, it, expect, beforeEach, afterEach } from "vitest";
import { accountingApi } from "./accounting.api";

const fetchMock = vi.fn();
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

describe("set-aside API", () => {
  it("setAsideTransaction POSTs the id and the reason", async () => {
    fetchMock.mockResolvedValue(
      json(200, {
        bank_txn_id: 7,
        reconciled_status: "set_aside",
        reconciliation_log_id: 4,
      }),
    );
    await expect(
      accountingApi.setAsideTransaction(7, "Client of AGENT"),
    ).resolves.toMatchObject({ reconciled_status: "set_aside" });
    const { url, init } = call();
    expect(url).toContain("/api/crm/accounting/set-aside-transaction");
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual({
      bank_txn_id: 7,
      reason: "Client of AGENT",
    });
  });

  it("getSetAsideLabel returns the label the API gives", async () => {
    fetchMock.mockResolvedValue(json(200, { label: " AGENT " }));
    await expect(accountingApi.getSetAsideLabel()).resolves.toBe("AGENT");
    const { url, init } = call();
    expect(url.endsWith("/api/crm/accounting/set-aside-label")).toBe(true);
    expect((init.method ?? "GET").toUpperCase()).toBe("GET");
  });

  it.each([
    [
      "a null label",
      () => fetchMock.mockResolvedValue(json(200, { label: null })),
    ],
    [
      "a blank label",
      () => fetchMock.mockResolvedValue(json(200, { label: "  " })),
    ],
    [
      "a 404",
      () => fetchMock.mockResolvedValue(json(404, { detail: "Not Found" })),
    ],
    ["a 500", () => fetchMock.mockResolvedValue(json(500, { detail: "boom" }))],
    ["a network failure", () => fetchMock.mockRejectedValue(new Error("down"))],
  ])("getSetAsideLabel is null on %s", async (_name, arrange) => {
    arrange();
    await expect(accountingApi.getSetAsideLabel()).resolves.toBeNull();
  });
});
