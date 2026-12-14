/**
 * The accounting client that moves money or builds a query, through the real api client with
 * fetch mocked: method, URL, query and body on the wire. Data is invented.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/logger", () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));

import { ApiError } from "@/lib/api";
import { accountingApi } from "./accounting.api";

const fetchMock = vi.fn();

function answer(body: unknown, status = 200): void {
  fetchMock.mockImplementation(
    async () =>
      new Response(JSON.stringify(body), {
        status,
        headers: { "content-type": "application/json" },
      }),
  );
}

/** [method, url, parsed body] of the only request made. */
function sent(): [string, string, unknown] {
  expect(fetchMock).toHaveBeenCalledTimes(1);
  const [url, init] = fetchMock.mock.calls[0];
  return [
    init.method ?? "GET",
    url,
    init.body === undefined ? undefined : JSON.parse(init.body),
  ];
}

beforeEach(() => {
  fetchMock.mockReset();
  answer({ ok: true });
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

const confirmBody = {
  bank_txn_id: 41,
  practice_id: 10,
  invoice_id: 3,
  seen_balance_idr: 2500000,
  amount_applied_idr: 2500000,
};
const receipt = {
  company_key: "contoh",
  invoice_id: 3,
  amount_idr: 500000,
  movement_date: "2026-11-20",
  reference: "contoh ref",
  request_id: "11111111-2222-3333-4444-555555555555",
};

const writes: [string, () => Promise<unknown>, string, unknown][] = [
  [
    "confirm sends the payload as it is, the balance the screen showed included",
    () => accountingApi.confirm(confirmBody as never),
    "/api/crm/accounting/confirm",
    confirmBody,
  ],
  [
    "a cash receipt sends the caller's request_id verbatim",
    () => accountingApi.createCashReceipt(receipt),
    "/api/crm/accounting/cash-receipts",
    receipt,
  ],
  [
    "justify one debit",
    () => accountingApi.justifyOutgoing(14, { note: "contoh" } as never),
    "/api/crm/accounting/outgoings/14/justify",
    { note: "contoh" },
  ],
  [
    "the PNBP batch wraps the ids as txn_ids",
    () => accountingApi.justifyPnbpBatch([14, 12]),
    "/api/crm/accounting/outgoings/pnbp-batch",
    { txn_ids: [14, 12] },
  ],
  [
    "undo a batch encodes an id with a slash",
    () => accountingApi.undoOutgoingBatch("b/1 x"),
    "/api/crm/accounting/outgoings/batches/b%2F1%20x/undo",
    undefined,
  ],
  [
    "undo one justification",
    () => accountingApi.undoOutgoingJustification(14),
    "/api/crm/accounting/outgoings/14/undo",
    undefined,
  ],
  [
    "export sends no week unless asked",
    () => accountingApi.exportSheet(),
    "/api/crm/accounting/export-sheet",
    undefined,
  ],
  [
    "export of one week sends the week in the query",
    () => accountingApi.exportSheet("2026-W47"),
    "/api/crm/accounting/export-sheet?week_label=2026-W47",
    undefined,
  ],
];

const reads: [string, () => Promise<unknown>, string][] = [
  [
    "cash invoices, a company and an empty search send only the company",
    () => accountingApi.getCashInvoices("contoh", ""),
    "/api/crm/accounting/cash-invoices?company_key=contoh",
  ],
  [
    "cash invoices with a search encode it",
    () => accountingApi.getCashInvoices("contoh", "a&b c"),
    "/api/crm/accounting/cash-invoices?company_key=contoh&q=a%26b%20c",
  ],
  [
    "outgoings with nothing asked send no query",
    () => accountingApi.getOutgoings(),
    "/api/crm/accounting/outgoings",
  ],
  [
    "outgoings send company, limit, state and the period",
    () =>
      accountingApi.getOutgoings({
        companyKey: "contoh",
        limit: 1000,
        state: "to_justify" as never,
        period: { since: "2026-11-01" },
      }),
    "/api/crm/accounting/outgoings?company_key=contoh&limit=1000&state=to_justify&since=2026-11-01",
  ],
  [
    "the summary of the whole history sends no query",
    () => accountingApi.getSummary(),
    "/api/crm/accounting/summary",
  ],
  [
    "the summary of a period sends its two ends",
    () =>
      accountingApi.getSummary({
        periodStart: "2026-10-01",
        periodEnd: "2026-10-31",
      }),
    "/api/crm/accounting/summary?period_start=2026-10-01&period_end=2026-10-31",
  ],
  [
    "match candidates of one transfer",
    () => accountingApi.getMatchCandidates(41),
    "/api/crm/accounting/match-candidates/41",
  ],
];

describe("accounting client on the wire", () => {
  it.each(writes)("%s", async (_name, call, url, body) => {
    await call();
    expect(sent()).toEqual(["POST", url, body]);
  });

  it.each(reads)("reads %s", async (_name, call, url) => {
    answer({ marker: url });
    await expect(call()).resolves.toEqual({ marker: url });
    expect(sent()).toEqual(["GET", url, undefined]);
  });

  it("a 409 on confirm reaches the screen as an ApiError with its status, code and words", async () => {
    answer({ detail: "The invoice changed", code: "invoice_changed" }, 409);
    const error = await accountingApi
      .confirm(confirmBody as never)
      .catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      statusCode: 409,
      code: "invoice_changed",
      message: "The invoice changed",
    });
  });
});
