/**
 * getAgentChannel through the real api client with a mocked fetch: the period becomes the query.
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
  fetchMock.mockResolvedValue(json(200, { invoices: [], totals: {} }));
});
afterEach(() => {
  vi.unstubAllGlobals();
});

const lastUrl = () => String(fetchMock.mock.calls[0][0]);

describe("getAgentChannel", () => {
  it("sends since for the default period", async () => {
    await accountingApi.getAgentChannel({ since: "2026-11-01" });
    expect(lastUrl().endsWith("/api/crm/accounting/agent-channel?since=2026-11-01")).toBe(true);
  });

  it("sends month for a calendar month", async () => {
    await accountingApi.getAgentChannel({ month: "2026-10-01" });
    expect(lastUrl().endsWith("/api/crm/accounting/agent-channel?month=2026-10-01")).toBe(true);
  });

  it("sends no query for every date", async () => {
    await accountingApi.getAgentChannel();
    expect(lastUrl().endsWith("/api/crm/accounting/agent-channel")).toBe(true);
    expect(lastUrl()).not.toContain("?");
  });
});
