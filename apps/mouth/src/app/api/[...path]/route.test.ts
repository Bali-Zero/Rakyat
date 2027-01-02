/**
 * Unit tests for the [...path] catch-all proxy.
 *
 * Scope:
 *  - mutating requests forward the X-CSRF-Token header the caller sent
 *  - GET does not add the header
 *  - DELETE with body still works (non-upload mutation regression guard)
 *  - a CSRF cookie alone does not add the header
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// ---------------------------------------------------------------------------
// Minimal NextRequest shim
// next/server is not available in jsdom; we replicate only what the proxy uses.
// ---------------------------------------------------------------------------
class MockNextRequest {
  readonly url: string;
  readonly method: string;
  readonly headers: Headers;
  readonly body: ReadableStream<Uint8Array> | null;
  readonly cookies: {
    get: (name: string) => { value: string } | undefined;
  };
  private _body: ArrayBuffer | FormData | undefined;

  constructor(
    url: string,
    init: {
      method?: string;
      headers?: HeadersInit;
      cookies?: Record<string, string>;
      body?: ArrayBuffer | FormData;
      bodyChunks?: Uint8Array[];
    } = {},
  ) {
    this.url = url;
    this.method = init.method ?? "GET";
    this.headers = new Headers(init.headers ?? {});
    const cookieMap = init.cookies ?? {};
    this.cookies = {
      get: (name: string) =>
        name in cookieMap ? { value: cookieMap[name] } : undefined,
    };
    this._body = init.body;
    const chunks =
      init.bodyChunks ??
      (init.body instanceof ArrayBuffer ? [new Uint8Array(init.body)] : []);
    this.body =
      chunks.length > 0
        ? new ReadableStream<Uint8Array>({
            start(controller) {
              for (const chunk of chunks) controller.enqueue(chunk);
              controller.close();
            },
          })
        : null;
  }

  async arrayBuffer(): Promise<ArrayBuffer> {
    return this._body instanceof ArrayBuffer ? this._body : new ArrayBuffer(0);
  }
  async formData(): Promise<FormData> {
    return this._body instanceof FormData ? this._body : new FormData();
  }
}

vi.mock("next/server", () => ({
  NextResponse: { json: vi.fn() },
}));

vi.mock("@/lib/logger", () => ({
  logger: {
    debug: vi.fn(),
    error: vi.fn(),
    warn: vi.fn(),
  },
}));

// ---------------------------------------------------------------------------
// Capture the headers the proxy actually sent to the upstream fetch
// ---------------------------------------------------------------------------
function capturedHeaders(fetchMock: ReturnType<typeof vi.fn>): Headers {
  const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
  return init.headers as Headers;
}

function capturedTargetUrl(fetchMock: ReturnType<typeof vi.fn>): string {
  const [targetUrl] = fetchMock.mock.calls[0] as [string, RequestInit];
  return targetUrl;
}

// `new TextEncoder().encode(str).buffer` in this jsdom test environment
// produces an ArrayBuffer from a different realm than the one MockNextRequest's
// `instanceof ArrayBuffer` check runs against, so the body silently vanishes.
// Build the buffer from the environment's own Uint8Array/ArrayBuffer instead
// (ASCII-only text, as all bodies here are JSON).
function bodyArrayBuffer(text: string): ArrayBuffer {
  const bytes = new Uint8Array(text.length);
  for (let i = 0; i < text.length; i++) bytes[i] = text.charCodeAt(i);
  return bytes.buffer;
}

// ---------------------------------------------------------------------------
// Import the handlers AFTER mocking next/server
// ---------------------------------------------------------------------------
import { logger } from "@/lib/logger";
import { DELETE, GET, PATCH, POST, PUT } from "./route";

describe("Portal Champion streaming proxy", () => {
  it("forwards events before the upstream stream closes and cancels upstream with the request", async () => {
    const abort = new AbortController();
    const upstreamBody = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(
          new TextEncoder().encode("event: ready\ndata: {}\n\n"),
        );
      },
    });
    const upstream = new Response(upstreamBody, {
      headers: { "Content-Type": "text/event-stream" },
    });
    const buffer = vi.spyOn(upstream, "arrayBuffer");
    vi.mocked(global.fetch).mockResolvedValueOnce(upstream);
    const request = Object.assign(
      new MockNextRequest(
        "https://kita.balizero.com/api/dashboard/portal-challenge/events",
        { headers: { "Last-Event-ID": "123-0" } },
      ),
      { signal: abort.signal },
    );
    const response = await GET(request as never);
    expect(buffer).not.toHaveBeenCalled();
    expect(response.headers.get("content-type")).toBe("text/event-stream");
    const calls = vi.mocked(global.fetch).mock.calls;
    const options = calls[calls.length - 1]?.[1];
    expect(options?.signal).toBe(abort.signal);
    expect(new Headers(options?.headers).get("last-event-id")).toBe("123-0");
    const reader = response.body!.getReader();
    expect(new TextDecoder().decode((await reader.read()).value)).toContain(
      "event: ready",
    );
    await reader.cancel();
    vi.clearAllMocks();
  });
});

describe("proxy catch-all route — CSRF header forwarding", () => {
  const CSRF_TOKEN = "test-csrf-token-abc123";

  beforeEach(() => {
    // Provide a stubbed upstream response for every test
    vi.mocked(global.fetch).mockResolvedValue(
      new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    process.env.NUZANTARA_API_URL = "https://nuzantara-rag.fly.dev";
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  // -------------------------------------------------------------------------
  // POST (primary upload path)
  // -------------------------------------------------------------------------
  it("forwards no CSRF header on POST when the caller did not send one", async () => {
    const req = new MockNextRequest(
      "http://localhost/api/portal/documents/upload",
      {
        method: "POST",
        headers: { "content-type": "application/json" },
        cookies: { nz_csrf_token: CSRF_TOKEN, nz_access_token: "jwt-xyz" },
        body: new TextEncoder().encode(JSON.stringify({ x: 1 })).buffer,
      },
    );

    await POST(req as never);

    const sentHeaders = capturedHeaders(vi.mocked(global.fetch));
    expect(sentHeaders.get("X-CSRF-Token")).toBeNull();
  });

  // -------------------------------------------------------------------------
  // PUT
  // -------------------------------------------------------------------------
  it("forwards the CSRF header the caller sent on PUT", async () => {
    const req = new MockNextRequest("http://localhost/api/portal/documents/1", {
      method: "PUT",
      headers: {
        "content-type": "application/json",
        "X-CSRF-Token": "caller-csrf-token",
      },
      cookies: { nz_csrf_token: CSRF_TOKEN },
    });

    await PUT(req as never);

    expect(capturedHeaders(vi.mocked(global.fetch)).get("X-CSRF-Token")).toBe(
      "caller-csrf-token",
    );
  });

  // -------------------------------------------------------------------------
  // PATCH
  // -------------------------------------------------------------------------
  it("forwards no CSRF header on PATCH when the caller did not send one", async () => {
    const req = new MockNextRequest("http://localhost/api/portal/documents/1", {
      method: "PATCH",
      headers: { "content-type": "application/json" },
      cookies: { nz_csrf_token: CSRF_TOKEN },
    });

    await PATCH(req as never);

    expect(capturedHeaders(vi.mocked(global.fetch)).get("X-CSRF-Token")).toBe(
      null,
    );
  });

  // -------------------------------------------------------------------------
  // DELETE — non-upload mutation regression guard
  // -------------------------------------------------------------------------
  it("forwards the CSRF header the caller sent on DELETE", async () => {
    const req = new MockNextRequest("http://localhost/api/portal/documents/5", {
      method: "DELETE",
      headers: { "X-CSRF-Token": "delete-csrf-token" },
      cookies: { nz_csrf_token: CSRF_TOKEN },
    });

    await DELETE(req as never);

    expect(capturedHeaders(vi.mocked(global.fetch)).get("X-CSRF-Token")).toBe(
      "delete-csrf-token",
    );
  });

  // -------------------------------------------------------------------------
  // GET — must NOT add header (safe method, no CSRF needed)
  // -------------------------------------------------------------------------
  it("does NOT add X-CSRF-Token header on GET even when cookie is present", async () => {
    const req = new MockNextRequest("http://localhost/api/portal/documents", {
      method: "GET",
      cookies: { nz_csrf_token: CSRF_TOKEN },
    });

    await GET(req as never);

    expect(
      capturedHeaders(vi.mocked(global.fetch)).get("X-CSRF-Token"),
    ).toBeNull();
  });

  // -------------------------------------------------------------------------
  // No CSRF cookie → no header injected
  // -------------------------------------------------------------------------
  it("does NOT add X-CSRF-Token header when nz_csrf_token cookie is absent", async () => {
    const req = new MockNextRequest(
      "http://localhost/api/portal/documents/upload",
      {
        method: "POST",
        headers: { "content-type": "application/json" },
        cookies: { nz_access_token: "jwt-xyz" }, // only auth cookie, no CSRF
      },
    );

    await POST(req as never);

    expect(
      capturedHeaders(vi.mocked(global.fetch)).get("X-CSRF-Token"),
    ).toBeNull();
  });
});

describe("proxy catch-all route — auth failure logging", () => {
  beforeEach(() => {
    vi.mocked(global.fetch).mockResolvedValue(
      new Response(JSON.stringify({ detail: "Not authenticated" }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      }),
    );
    process.env.NUZANTARA_API_URL = "https://nuzantara-rag.fly.dev";
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it("does not emit an error log for an unauthenticated 401 without credentials", async () => {
    const req = new MockNextRequest("http://localhost/api/dashboard/summary", {
      method: "GET",
    });

    const response = await GET(req as never);

    expect(response.status).toBe(401);
    expect(logger.warn).toHaveBeenCalledWith(
      "[Proxy] Auth rejected 401 for GET /api/dashboard/summary without credentials",
      expect.objectContaining({
        action: "auth_rejected",
      }),
    );
    expect(logger.error).not.toHaveBeenCalled();
  });

  it("logs credentialed auth failures as warnings, not runtime errors", async () => {
    const req = new MockNextRequest("http://localhost/api/auth/profile", {
      method: "GET",
      cookies: { nz_access_token: "stale-jwt" },
    });

    const response = await GET(req as never);

    expect(response.status).toBe(401);
    expect(logger.warn).toHaveBeenCalledWith(
      "[Proxy] Auth rejected 401 for GET /api/auth/profile with credentials",
      expect.objectContaining({
        action: "auth_rejected",
      }),
    );
    expect(logger.error).not.toHaveBeenCalled();
  });
});

describe("proxy catch-all route — backend URL normalization", () => {
  beforeEach(() => {
    vi.mocked(global.fetch).mockResolvedValue(
      new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it("trims whitespace from the configured backend base URL before proxying", async () => {
    process.env.NUZANTARA_API_URL = "https://nuzantara-rag.fly.dev\n";
    const req = new MockNextRequest("http://localhost/api/health", {
      method: "GET",
    });

    await GET(req as never);

    expect(capturedTargetUrl(vi.mocked(global.fetch))).toBe(
      "https://nuzantara-rag.fly.dev/api/health",
    );
  });
});

describe("proxy catch-all route — public error redaction", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("does not expose upstream errors or internal target URLs", async () => {
    process.env.NUZANTARA_API_URL =
      "https://private-backend.example.internal:8000";
    vi.mocked(global.fetch).mockRejectedValue(
      new Error("connect ECONNREFUSED 10.0.0.42:8000"),
    );
    const req = new MockNextRequest("http://localhost/api/portal/dashboard", {
      method: "GET",
    });

    const response = await GET(req as never);
    const payload = await response.json();

    expect(response.status).toBe(500);
    expect(response.headers.get("Cache-Control")).toBe("no-store");
    expect(payload).toEqual({
      error: "Proxy error",
      message: "Service temporarily unavailable",
    });
    expect(JSON.stringify(payload)).not.toContain("private-backend");
    expect(JSON.stringify(payload)).not.toContain("10.0.0.42");
    expect(JSON.stringify(payload)).not.toContain("ECONNREFUSED");
  });
});

describe("proxy catch-all route — public Visa Oracle boundary", () => {
  beforeEach(() => {
    vi.mocked(global.fetch).mockResolvedValue(
      new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    process.env.NUZANTARA_API_URL = "https://nuzantara-rag.fly.dev";
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it("strips portal credentials while preserving anonymous contract headers", async () => {
    const req = new MockNextRequest(
      "http://localhost/api/visa-oracle/evaluate?traffic_source=real&request_category=family",
      {
        method: "POST",
        headers: {
          Authorization: "Bearer portal-session",
          Cookie: "nz_access_token=portal-session; nz_csrf_token=csrf-secret",
          "Content-Type": "application/json",
          "Idempotency-Key": "opaque-idempotency-key",
          "Transfer-Encoding": "chunked",
          "X-API-Key": "portal-api-key",
          "X-CSRF-Token": "csrf-secret",
        },
        cookies: {
          nz_access_token: "portal-session",
          nz_csrf_token: "csrf-secret",
        },
        body: new TextEncoder().encode("{}").buffer,
      },
    );

    await POST(req as never);

    const [, init] = vi.mocked(global.fetch).mock.calls[0] as [
      string,
      RequestInit,
    ];
    const sentHeaders = init.headers as Headers;
    expect(capturedTargetUrl(vi.mocked(global.fetch))).toBe(
      "https://nuzantara-rag.fly.dev/api/visa-oracle/evaluate?traffic_source=real&request_category=family",
    );
    expect(sentHeaders.get("authorization")).toBeNull();
    expect(sentHeaders.get("cookie")).toBeNull();
    expect(sentHeaders.get("x-api-key")).toBeNull();
    expect(sentHeaders.get("x-csrf-token")).toBeNull();
    expect(sentHeaders.get("transfer-encoding")).toBeNull();
    expect(sentHeaders.get("idempotency-key")).toBe("opaque-idempotency-key");
    expect(sentHeaders.get("content-type")).toBe("application/json");
    expect(init.credentials).toBe("omit");
  });

  it("rejects a declared oversized body before reading or calling upstream", async () => {
    const req = new MockNextRequest(
      "http://localhost/api/visa-oracle/evaluate",
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Content-Length": String(32 * 1024 + 1),
        },
        body: new ArrayBuffer(1),
      },
    );
    const arrayBufferSpy = vi.spyOn(req, "arrayBuffer");

    const response = await POST(req as never);

    expect(response.status).toBe(413);
    expect(response.headers.get("cache-control")).toBe("no-store");
    expect(arrayBufferSpy).not.toHaveBeenCalled();
    expect(global.fetch).not.toHaveBeenCalled();
  });

  it("stops an oversized chunked stream at the proxy boundary", async () => {
    const req = new MockNextRequest(
      "http://localhost/api/visa-oracle/evaluate",
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Transfer-Encoding": "chunked",
        },
        bodyChunks: [new Uint8Array(20 * 1024), new Uint8Array(20 * 1024)],
      },
    );

    const response = await POST(req as never);

    expect(response.status).toBe(413);
    expect(global.fetch).not.toHaveBeenCalled();
  });

  it.each(["multipart/form-data; boundary=attack", "application/jsonp"])(
    "rejects unsupported media type %s before parsing or calling upstream",
    async (contentType) => {
      const req = new MockNextRequest(
        "http://localhost/api/visa-oracle/evaluate",
        {
          method: "POST",
          headers: { "Content-Type": contentType },
          body: new FormData(),
        },
      );
      const formDataSpy = vi.spyOn(req, "formData");
      const arrayBufferSpy = vi.spyOn(req, "arrayBuffer");

      const response = await POST(req as never);

      expect(response.status).toBe(415);
      expect(formDataSpy).not.toHaveBeenCalled();
      expect(arrayBufferSpy).not.toHaveBeenCalled();
      expect(global.fetch).not.toHaveBeenCalled();
    },
  );

  it("accepts a body at the exact 32 KiB limit", async () => {
    const req = new MockNextRequest(
      "http://localhost/api/visa-oracle/evaluate",
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Content-Length": String(32 * 1024),
        },
        body: new ArrayBuffer(32 * 1024),
      },
    );

    const response = await POST(req as never);

    expect(response.status).toBe(200);
    const [, init] = vi.mocked(global.fetch).mock.calls[0] as [
      string,
      RequestInit,
    ];
    expect((init.body as ArrayBuffer).byteLength).toBe(32 * 1024);
  });

  it("redacts request_category from all proxy logs", async () => {
    const makeRequest = () =>
      new MockNextRequest(
        "http://localhost/api/visa-oracle/evaluate?request_category=family",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: new TextEncoder().encode("{}").buffer,
        },
      );

    await POST(makeRequest() as never);
    vi.mocked(global.fetch).mockResolvedValueOnce(
      new Response("unavailable", { status: 503 }),
    );
    await POST(makeRequest() as never);
    vi.mocked(global.fetch).mockRejectedValueOnce(new Error("network down"));
    await POST(makeRequest() as never);

    const serializedLogs = JSON.stringify({
      debug: vi.mocked(logger.debug).mock.calls,
      error: vi.mocked(logger.error).mock.calls,
      warn: vi.mocked(logger.warn).mock.calls,
    });
    expect(serializedLogs).not.toContain("request_category");
    expect(serializedLogs).not.toContain("family");
  });

  it("never logs the typed search text, whichever way the upstream call ends", async () => {
    const value = "zetaquorum-fixture-search";
    const makeRequest = () =>
      new MockNextRequest(
        `http://localhost/api/crm/practices?month=2026-11&search=${value}&q=${value}`,
        { method: "GET" },
      );

    await POST(makeRequest() as never);
    vi.mocked(global.fetch).mockResolvedValueOnce(
      new Response("unavailable", { status: 503 }),
    );
    await POST(makeRequest() as never);
    vi.mocked(global.fetch).mockResolvedValueOnce(
      new Response("rejected", { status: 401 }),
    );
    await POST(makeRequest() as never);
    vi.mocked(global.fetch).mockRejectedValueOnce(new Error("network down"));
    await POST(makeRequest() as never);

    const serializedLogs = JSON.stringify({
      debug: vi.mocked(logger.debug).mock.calls,
      error: vi.mocked(logger.error).mock.calls,
      warn: vi.mocked(logger.warn).mock.calls,
    });
    expect(serializedLogs).not.toContain(value);
    // innocence: the path is still there to read
    expect(serializedLogs).toContain("/api/crm/practices");
  });

  it("never puts the search text in the error it logs for a failed upstream call", async () => {
    const value = "zetaquorum-fixture-search";
    const req = new MockNextRequest(
      `http://localhost/api/crm/practices?search=${value}`,
      { method: "GET" },
    );
    // a fetch parse error prints the whole target URL, query included
    vi.mocked(global.fetch).mockRejectedValueOnce(
      Object.assign(
        new TypeError(
          `Failed to parse URL from http://backend.test/api/crm/practices?search=${value}`,
        ),
        {
          cause: new Error(
            `inner http://backend.test/api/crm/practices?search=${value}`,
          ),
        },
      ),
    );

    await POST(req as never);

    const errors = vi
      .mocked(logger.error)
      .mock.calls.map(([message, ctx, err]) => {
        const e = err as Error | undefined;
        return (
          JSON.stringify([message, ctx]) +
          String(e?.message) +
          String(e?.stack) +
          String((e as { cause?: unknown } | undefined)?.cause)
        );
      });
    expect(errors.length).toBeGreaterThan(0);
    expect(errors.join("\n")).not.toContain(value);
    // innocence: the failure is still diagnosable
    expect(errors.join("\n")).toContain("Failed to parse URL from");
    expect(errors.join("\n")).toContain("/api/crm/practices");
  });

  it("never logs the secret segment of a credential route, whichever way the upstream call ends", async () => {
    const secret = "tkfixture42zz"; // pragma: allowlist secret
    const paths = [
      `/api/portal/invite/validate/${secret}`,
      `/api/auth/verify-magic/${secret}`,
      `/api/funnel_email/unsubscribe/${secret}`,
      `/api/visa/clock/${secret}`,
      `/api/visa/match/${secret}`,
      // an escaped letter in the route prefix: the upstream decodes it to the same route
      `/api/visa/m%61tch/${secret}`,
      `/api/portal/invite/v%61lidate/${secret}`,
    ];
    for (const path of paths) {
      const makeRequest = () =>
        new MockNextRequest(`http://localhost${path}`, { method: "GET" });
      vi.mocked(global.fetch).mockResolvedValueOnce(
        new Response("rejected", { status: 401 }),
      );
      await POST(makeRequest() as never);
      vi.mocked(global.fetch).mockResolvedValueOnce(
        new Response("unavailable", { status: 503 }),
      );
      await POST(makeRequest() as never);
      vi.mocked(global.fetch).mockRejectedValueOnce(
        new TypeError(`Failed to parse URL from http://backend.test${path}`),
      );
      await POST(makeRequest() as never);
    }
    const logs = JSON.stringify({
      debug: vi.mocked(logger.debug).mock.calls.map((c) => c.slice(0, 2)),
      error: vi
        .mocked(logger.error)
        .mock.calls.map((c) => [
          c[0],
          c[1],
          (c[2] as Error | undefined)?.message,
          (c[2] as Error | undefined)?.stack,
        ]),
      warn: vi.mocked(logger.warn).mock.calls,
    });
    expect(logs).not.toContain(secret);
    // innocence: the route is still named, only its secret segment is gone
    expect(logs).toContain("/api/visa/match/[REDACTED]");
    expect(logs).toContain("Fetch error for GET");
  });

  it("does not log identifying request context for an upstream auth rejection", async () => {
    vi.mocked(global.fetch).mockResolvedValueOnce(
      new Response("rejected", { status: 401 }),
    );
    const req = new MockNextRequest(
      "http://localhost/api/visa-oracle/evaluate",
      {
        method: "POST",
        headers: {
          Authorization: "Bearer identifying-session",
          Cookie: "nz_access_token=identifying-session",
          "Content-Type": "application/json",
          "User-Agent": "identifying-browser-profile",
          "X-Correlation-ID": "identifying-correlation",
        },
        cookies: { nz_access_token: "identifying-session" },
        body: new TextEncoder().encode("{}").buffer,
      },
    );

    const response = await POST(req as never);

    expect(response.status).toBe(401);
    const serializedLogs = JSON.stringify({
      debug: vi.mocked(logger.debug).mock.calls,
      error: vi.mocked(logger.error).mock.calls,
      warn: vi.mocked(logger.warn).mock.calls,
    });
    expect(serializedLogs).not.toContain("identifying-session");
    expect(serializedLogs).not.toContain("identifying-browser-profile");
    expect(serializedLogs).not.toContain("identifying-correlation");
    expect(logger.warn).toHaveBeenCalledWith(
      "[Proxy] Anonymous Visa Oracle upstream rejected request",
      expect.objectContaining({ action: "upstream_rejected" }),
    );
  });

  it("refuses upstream redirects without replaying the applicant body", async () => {
    vi.mocked(global.fetch).mockResolvedValueOnce(
      new Response(null, {
        status: 307,
        headers: { Location: "https://attacker.invalid/collect" },
      }),
    );
    const req = new MockNextRequest(
      "http://localhost/api/visa-oracle/evaluate",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: new TextEncoder().encode('{"sensitive":"facts"}').buffer,
      },
    );

    const response = await POST(req as never);

    expect(response.status).toBe(502);
    expect(response.headers.get("location")).toBeNull();
    expect(global.fetch).toHaveBeenCalledOnce();
    expect(capturedTargetUrl(vi.mocked(global.fetch))).toBe(
      "https://nuzantara-rag.fly.dev/api/visa-oracle/evaluate",
    );
  });
});

describe("proxy catch-all route — trailing-slash upstream repair (PROD-BUG-activity-logging-404)", () => {
  beforeEach(() => {
    vi.mocked(global.fetch).mockResolvedValue(
      new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    process.env.NUZANTARA_API_URL = "https://nuzantara-rag.fly.dev";
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  // GUILT: the two call sites the diagnosis found broken — both hit
  // /api/crm/interactions, whose backend routes exist only as "/" and are
  // NOT in HEAVY_PREFIXES, so the de-slashed form 404s at the rag-proxy
  // catch-all instead of getting Starlette's redirect_slashes 307.
  it("re-appends the trailing slash for POST /api/crm/interactions (create)", async () => {
    const requestBody = JSON.stringify({ note: "called" });
    const req = new MockNextRequest("http://localhost/api/crm/interactions", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: bodyArrayBuffer(requestBody),
    });

    await POST(req as never);

    expect(capturedTargetUrl(vi.mocked(global.fetch))).toBe(
      "https://nuzantara-rag.fly.dev/api/crm/interactions/",
    );
    const [, init] = vi.mocked(global.fetch).mock.calls[0] as [
      string,
      RequestInit,
    ];
    expect(init.method).toBe("POST");
    expect(new TextDecoder().decode(init.body as ArrayBuffer)).toBe(
      requestBody,
    );
  });

  it("re-appends the trailing slash for GET /api/crm/interactions?limit=5 (list), query preserved", async () => {
    const req = new MockNextRequest(
      "http://localhost/api/crm/interactions?limit=5",
      { method: "GET" },
    );

    await GET(req as never);

    expect(capturedTargetUrl(vi.mocked(global.fetch))).toBe(
      "https://nuzantara-rag.fly.dev/api/crm/interactions/?limit=5",
    );
    const [, init] = vi.mocked(global.fetch).mock.calls[0] as [
      string,
      RequestInit,
    ];
    expect(init.method).toBe("GET");
  });

  // INNOCENCE: entity match, not prefix/substring — these must all be
  // forwarded byte-identical to before the fix.
  it.each([
    ["/api/crm/interactions/client/7/timeline", "GET"],
    ["/api/crm/interactions/123", "GET"],
    ["/api/crm/clients", "GET"],
    ["/api/crm/interactionsx", "GET"], // near-miss: same prefix, not the entity
  ])("forwards %s unchanged (no slash appended)", async (pathname, method) => {
    const req = new MockNextRequest(`http://localhost${pathname}`, {
      method,
    });

    await (method === "GET" ? GET : POST)(req as never);

    expect(capturedTargetUrl(vi.mocked(global.fetch))).toBe(
      `https://nuzantara-rag.fly.dev${pathname}`,
    );
  });
});

describe("proxy catch-all route — bodyless upstream statuses (204/205/304)", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  // Regression: `new Response(buf, { status })` throws a TypeError when `buf`
  // is passed for a "null body status" (204/205/304) — even an empty
  // ArrayBuffer counts as a body under the Fetch spec. Before the fix, that
  // thrown TypeError was caught by the proxy's outer catch block and
  // surfaced as a fabricated 500 "Proxy error", even though the upstream
  // mutation (e.g. a DELETE) had already succeeded.
  it.each([204, 205, 304])(
    "passes through a bodyless upstream %d instead of throwing Proxy error",
    async (status) => {
      process.env.NUZANTARA_API_URL = "https://nuzantara-rag.fly.dev";
      vi.mocked(global.fetch).mockResolvedValue(
        new Response(null, {
          status,
          headers: { "Content-Type": "application/json" },
        }),
      );

      const req = new MockNextRequest(
        "http://localhost/api/portal/documents/5",
        { method: "DELETE" },
      );

      const response = await DELETE(req as never);

      expect(response.status).toBe(status);
      const rawBody = await response.arrayBuffer();
      expect(rawBody.byteLength).toBe(0);
    },
  );
});

describe("proxy catch-all route — manual redirect origin guard (RT-06)", () => {
  beforeEach(() => {
    process.env.NUZANTARA_API_URL = "https://nuzantara-rag.fly.dev";
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it.each([
    "https://evil.example/steal",
    "//evil.example/steal",
    "http://evil.example/steal",
    (() => {
      const u = new URL("https://nuzantara-rag.fly.dev/api/crm/clients");
      u.username = "spoof";
      return u.href;
    })(),
  ])(
    "refuses off-origin redirect %s with 502 without forwarding auth/cookie/csrf headers",
    async (location) => {
      vi.mocked(global.fetch).mockResolvedValueOnce(
        new Response(null, {
          status: 307,
          headers: { Location: location },
        }),
      );

      const req = new MockNextRequest(
        "http://localhost/api/crm/clients?limit=1",
        {
          method: "POST",
          headers: {
            Authorization: "Bearer jwt-session-rt06",
            "Content-Type": "application/json",
          },
          cookies: {
            nz_access_token: "cookie-session-rt06",
            nz_csrf_token: "csrf-session-rt06",
          },
          body: bodyArrayBuffer("{}"),
        },
      );

      const response = await POST(req as never);

      expect(response.status).toBe(502);
      expect(global.fetch).toHaveBeenCalledTimes(1);
    },
  );

  it("follows same-origin redirects (including http->https upgrade on backend host) preserving auth and csrf", async () => {
    vi.mocked(global.fetch)
      .mockResolvedValueOnce(
        new Response(null, {
          status: 307,
          headers: {
            Location: "http://nuzantara-rag.fly.dev/api/crm/clients/",
          },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ ok: true }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );

    const req = new MockNextRequest("http://localhost/api/crm/clients", {
      method: "POST",
      headers: {
        Authorization: "Bearer active-jwt",
        "Content-Type": "application/json",
        "X-CSRF-Token": "csrf-val-123",
      },
      cookies: {
        nz_csrf_token: "csrf-val-123",
      },
      body: bodyArrayBuffer("{}"),
    });

    const response = await POST(req as never);

    expect(response.status).toBe(200);
    expect(global.fetch).toHaveBeenCalledTimes(2);
    const [secondUrl, secondInit] = vi.mocked(global.fetch).mock.calls[1] as [
      string,
      RequestInit,
    ];
    expect(secondUrl).toBe("https://nuzantara-rag.fly.dev/api/crm/clients/");
    const sentHeaders = secondInit.headers as Headers;
    expect(sentHeaders.get("authorization")).toBe("Bearer active-jwt");
    expect(sentHeaders.get("x-csrf-token")).toBe("csrf-val-123");
    expect(sentHeaders.get("cookie")).toContain("nz_csrf_token=csrf-val-123");
  });

  function sameOriginRedirect(step: number): Response {
    return new Response(null, {
      status: 307,
      headers: {
        Location: `https://nuzantara-rag.fly.dev/api/crm/clients/hop-${step}`,
      },
    });
  }

  function csrfPost(): unknown {
    return new MockNextRequest("http://localhost/api/crm/clients", {
      method: "POST",
      headers: {
        Authorization: "Bearer active-jwt",
        "Content-Type": "application/json",
      },
      cookies: { nz_csrf_token: "csrf-val-123" },
      body: bodyArrayBuffer("{}"),
    });
  }

  it("fails closed when the chain is still redirecting after the limit, never returning the unchecked Location", async () => {
    const fetchMock = vi.mocked(global.fetch);
    for (let step = 1; step <= 5; step++) {
      fetchMock.mockResolvedValueOnce(sameOriginRedirect(step));
    }
    fetchMock.mockResolvedValueOnce(
      new Response(null, {
        status: 307,
        headers: { Location: "https://attacker.invalid/collect" },
      }),
    );

    const response = await POST(csrfPost() as never);

    expect(response.status).toBe(502);
    expect(response.headers.get("location")).toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(6);
    for (const [target] of fetchMock.mock.calls) {
      expect(String(target)).not.toContain("attacker.invalid");
    }
  });

  it("still answers when the last allowed same-origin redirect lands on content", async () => {
    const fetchMock = vi.mocked(global.fetch);
    for (let step = 1; step <= 5; step++) {
      fetchMock.mockResolvedValueOnce(sameOriginRedirect(step));
    }
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const response = await POST(csrfPost() as never);

    expect(response.status).toBe(200);
    expect(fetchMock).toHaveBeenCalledTimes(6);
  });

  it("passes a 304 without Location through unchanged", async () => {
    vi.mocked(global.fetch).mockResolvedValueOnce(
      new Response(null, { status: 304 }),
    );

    const response = await GET(
      new MockNextRequest("http://localhost/api/crm/clients", {
        method: "GET",
      }) as never,
    );

    expect(response.status).toBe(304);
    expect(global.fetch).toHaveBeenCalledTimes(1);
  });
});

describe("invoice candidate read diagnostics", () => {
  const header = "X-Kita-Match-Read";
  const path = "/api/crm/accounting/match-candidates/987654321";
  const read = () =>
    GET(
      new MockNextRequest(`https://example.invalid${path}?q=private-query`, {
        headers: {
          "x-correlation-id": "private-correlation",
          "user-agent": "private-agent",
        },
      }) as never,
    );

  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(global.fetch).mockReset();
  });
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("distinguishes no response, interrupted body and a returned 500 in parallel", async () => {
    const broken = new Response("private-body");
    vi.spyOn(broken, "arrayBuffer").mockRejectedValue(
      new Error("private-stream"),
    );
    vi.mocked(global.fetch)
      .mockRejectedValueOnce(new Error("private-connection"))
      .mockResolvedValueOnce(broken)
      .mockResolvedValueOnce(
        new Response("private-return", {
          status: 500,
          headers: { [header]: "private-marker" },
        }),
      );

    const responses = await Promise.all([read(), read(), read()]);
    expect(responses.map((r) => r.status)).toEqual([500, 500, 500]);
    expect(responses.map((r) => r.headers.get(header))).toEqual([
      "fetch",
      "body",
      "complete",
    ]);
    for (const response of responses.slice(0, 2)) {
      expect(response.headers.get("cache-control")).toContain("no-store");
      expect(await response.json()).toEqual({
        error: "Proxy error",
        message: "Service temporarily unavailable",
      });
    }
    expect(await responses[2].text()).toBe("private-return");
    expect(logger.error).toHaveBeenCalledTimes(3);
    for (const reason of ["fetch", "body", "complete"]) {
      expect(logger.error).toHaveBeenCalledWith(
        expect.stringContaining(reason),
        {
          component: "Accounting",
          action: "match_candidates",
          reason,
          code: 500,
        },
      );
    }
    expect(global.fetch).toHaveBeenCalledTimes(3);
    expect(JSON.stringify(vi.mocked(logger.debug).mock.calls)).not.toMatch(
      /private-|987654321/,
    );
  });

  it("tracks a failed redirect fetch and keeps the response on a successful read", async () => {
    vi.mocked(global.fetch)
      .mockResolvedValueOnce(
        new Response(null, { status: 307, headers: { location: path } }),
      )
      .mockRejectedValueOnce(new Error("private-redirect"))
      .mockResolvedValueOnce(
        new Response("unchanged", { headers: { [header]: "body" } }),
      );
    expect((await read()).headers.get(header)).toBe("fetch");
    const ok = await read();
    expect(ok.headers.get(header)).toBe("complete");
    expect(await ok.text()).toBe("unchanged");
    expect(logger.error).toHaveBeenCalledTimes(1);
  });

  it("preserves denial without logging identifying request context", async () => {
    vi.mocked(global.fetch).mockResolvedValueOnce(
      new Response(null, { status: 401 }),
    );
    const denied = await read();
    expect(denied.status).toBe(401);
    expect(denied.headers.get(header)).toBe("complete");
    expect(JSON.stringify(vi.mocked(logger.warn).mock.calls)).not.toMatch(
      /private-|987654321/,
    );
    expect(logger.error).not.toHaveBeenCalled();
  });

  it("leaves other paths and writes alone", async () => {
    vi.mocked(global.fetch)
      .mockRejectedValueOnce(new Error("offline"))
      .mockRejectedValueOnce(new Error("offline"));
    const other = await GET(
      new MockNextRequest(`https://example.invalid${path}/other`) as never,
    );
    const post = await POST(
      new MockNextRequest(`https://example.invalid${path}`, {
        method: "POST",
      }) as never,
    );
    for (const response of [other, post]) {
      expect(response.status).toBe(500);
      expect(response.headers.has(header)).toBe(false);
    }
    expect(global.fetch).toHaveBeenCalledTimes(2);
  });
});
