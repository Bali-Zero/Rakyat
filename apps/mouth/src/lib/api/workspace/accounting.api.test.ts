/**
 * Multipart client for the cashout PDF and the bank statement routes (fetch mocked).
 */

import { vi, describe, it, expect, beforeEach, afterEach } from "vitest";

const mockApi = vi.hoisted(() => ({
  getBaseUrl: vi.fn(() => "https://api.test"),
  getToken: vi.fn<() => string | null>(() => "tok-123"),
  getCsrfToken: vi.fn<() => string | null>(() => "csrf-456"),
  get: vi.fn(),
  post: vi.fn(),
}));
vi.mock("@/lib/api", () => ({ api: mockApi }));

import { accountingApi } from "./accounting.api";

const file = new File(["contoh"], "contoh.csv", { type: "text/csv" });
const fetchMock = vi.fn();

const ok = (body: unknown) =>
  ({ ok: true, json: async () => body }) as unknown as Response;
const fail = (status: number, statusText: string, body?: unknown) =>
  ({
    ok: false,
    status,
    statusText,
    json: async () => {
      if (body === undefined) throw new SyntaxError("not json");
      return body;
    },
  }) as unknown as Response;

beforeEach(() => {
  fetchMock.mockReset();
  mockApi.getToken.mockReturnValue("tok-123");
  mockApi.getCsrfToken.mockReturnValue("csrf-456");
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("temporary statement preview outage", () => {
  const unavailable = {
    error: "Proxy error",
    message: "Service temporarily unavailable",
  };
  const outage = () => fail(500, "Internal Server Error", unavailable);

  it("retries a read-only preview once after a delay with the same file and credentials", async () => {
    vi.useFakeTimers();
    fetchMock
      .mockResolvedValueOnce(outage())
      .mockResolvedValueOnce(ok({ rows: 2 }));
    await Promise.all([
      expect(accountingApi.previewBankStatement(file)).resolves.toEqual({
        rows: 2,
      }),
      vi.advanceTimersByTimeAsync(749).then(() => {
        expect(fetchMock).toHaveBeenCalledTimes(1);
        return vi.advanceTimersByTimeAsync(1);
      }),
    ]);

    expect(fetchMock).toHaveBeenCalledTimes(2);
    const [first, second] = fetchMock.mock.calls;
    expect(second).toEqual(first);
    expect(second[1].body.get("file")).toBe(file);
    expect(second[1].body.has("confirmed_account")).toBe(false);
  });

  it.each([
    [outage(), "Internal Server Error"],
    [
      fail(422, "Unprocessable Entity", { detail: "file is empty" }),
      "file is empty",
    ],
    [fail(413, "Too Large"), "Too Large"],
  ] as const)(
    "stops at the second response and reports %s",
    async (response, message) => {
      vi.useFakeTimers();
      fetchMock.mockResolvedValueOnce(outage()).mockResolvedValue(response);
      await Promise.all([
        expect(accountingApi.previewBankStatement(file)).rejects.toThrow(
          message,
        ),
        vi.advanceTimersByTimeAsync(3000),
      ]);
      expect(fetchMock).toHaveBeenCalledTimes(2);
    },
  );

  it.each([
    fail(500, "Internal Server Error"),
    fail(500, "Failed", { ...unavailable, detail: "file is empty" }),
    fail(500, "Failed", { ...unavailable, error: "Other" }),
    fail(500, "Failed", { ...unavailable, message: "Other" }),
    ...[403, 413, 422, 429, 503].map((status) =>
      fail(status, "Failed", unavailable),
    ),
  ])("does not replay other errors ($status)", async (response) => {
    fetchMock.mockResolvedValue(response);
    await expect(accountingApi.previewBankStatement(file)).rejects.toThrow();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("leaves transport rejections alone", async () => {
    fetchMock.mockRejectedValue(new TypeError("fetch failed"));
    await expect(accountingApi.previewBankStatement(file)).rejects.toThrow(
      "fetch failed",
    );
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it.each(["importBankStatement", "importCashout"] as const)(
    "never resubmits %s",
    async (method) => {
      fetchMock.mockResolvedValue(outage());
      const result =
        method === "importBankStatement"
          ? accountingApi.importBankStatement(file, "0000017")
          : accountingApi.importCashout(file);
      await expect(result).rejects.toThrow("Internal Server Error");
      expect(fetchMock).toHaveBeenCalledTimes(1);
    },
  );
});

it("puts a confirmed account only in the import form alongside the same file", async () => {
  fetchMock.mockResolvedValue(ok({}));
  await accountingApi.previewBankStatement(file);
  await accountingApi.importBankStatement(file, "0000017");
  const [[, preview], [url, save]] = fetchMock.mock.calls;
  expect(preview.body.has("confirmed_account")).toBe(false);
  expect(save.body.get("file")).toBe(file);
  expect(save.body.get("confirmed_account")).toBe("0000017");
  expect(url).not.toContain("0000017");
});

describe.each([
  ["previewBankStatement", "/api/crm/accounting/bank-statement/preview"],
  ["importBankStatement", "/api/crm/accounting/bank-statement/import"],
  ["importCashout", "/api/crm/accounting/import-cashout"],
] as const)("%s", (method, path) => {
  it("POSTs multipart field `file` with credentials and auth headers", async () => {
    fetchMock.mockResolvedValue(ok({ fine: true }));
    const res = await accountingApi[method](file);

    expect(res).toEqual({ fine: true });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe(`https://api.test${path}`);
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("include");
    expect(init.headers).toEqual({
      "X-CSRF-Token": "csrf-456",
      Authorization: "Bearer tok-123",
    });
    expect(init.body).toBeInstanceOf(FormData);
    expect(init.body.get("file")).toBe(file);
    expect([...init.body.keys()]).toEqual(["file"]);
  });

  it("omits the headers when there is no token or CSRF", async () => {
    mockApi.getToken.mockReturnValue(null);
    mockApi.getCsrfToken.mockReturnValue(null);
    fetchMock.mockResolvedValue(ok({}));
    await accountingApi[method](file);
    expect(fetchMock.mock.calls[0][1].headers).toEqual({});
  });

  it("surfaces the backend `detail` on 422", async () => {
    fetchMock.mockResolvedValue(
      fail(422, "Unprocessable Entity", { detail: "file is empty" }),
    );
    await expect(accountingApi[method](file)).rejects.toThrow("file is empty");
  });

  it("falls back to statusText on a non-JSON error body", async () => {
    fetchMock.mockResolvedValue(fail(413, "Payload Too Large"));
    await expect(accountingApi[method](file)).rejects.toThrow(
      "Payload Too Large",
    );
  });
});

it("searches by GET and preserves punctuation in the invoice query", async () => {
  const page = { results: [], more: 0 };
  mockApi.get.mockResolvedValueOnce(page);
  expect(await accountingApi.searchInvoices(7, "Elm & Cloud")).toBe(page);
  expect(mockApi.get).toHaveBeenCalledWith(
    "/api/crm/accounting/invoice-search?txn_id=7&q=Elm+%26+Cloud",
  );
});
