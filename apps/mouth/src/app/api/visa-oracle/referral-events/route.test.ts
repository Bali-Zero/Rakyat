import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { POST } from "./route";

describe("POST /api/visa-oracle/referral-events", () => {
  beforeEach(() =>
    vi.stubEnv("NEXT_PUBLIC_VISA_ORACLE_REFERRAL_METRICS_ENABLED", "true"),
  );
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it.each(["unconfigured", "oversized"])("ignores %s input", async (kind) => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    if (kind === "unconfigured")
      vi.stubEnv("NEXT_PUBLIC_VISA_ORACLE_REFERRAL_METRICS_ENABLED", "");
    const body = JSON.stringify({
      event: "displayed",
      reason: "human_review",
      referral_key: "11111111-1111-4111-8111-111111111111",
    });
    const request = new NextRequest(
      "http://localhost/api/visa-oracle/referral-events",
      {
        method: "POST",
        body: (kind === "oversized" ? " ".repeat(1100) : "") + body,
      },
    );
    expect(request.headers.get("content-length")).toBeNull();
    expect((await POST(request)).status).toBe(204);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("rejects unknown browser fields before any upstream request", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const response = await POST(
      new NextRequest("http://localhost/api/visa-oracle/referral-events", {
        method: "POST",
        body: JSON.stringify({
          event: "displayed",
          reason: "human_review",
          referral_key: "11111111-1111-4111-8111-111111111111",
          answers: "never-forwarded",
        }),
      }),
    );
    expect(response.status).toBe(204);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it.each([
    [429, "38", 429, "38"],
    [500, null, 503, "5"],
    [200, null, 503, "5"],
    [null, null, 503, "5"],
  ] as const)("preserves retryable delivery for upstream %s", async (status, delay, expected, retry) => {
    const upstream = status === null
      ? vi.fn().mockRejectedValue(new Error("unavailable"))
      : vi.fn().mockResolvedValue(new Response(null, {
          status,
          headers: delay ? { "Retry-After": delay } : {},
        }));
    vi.stubGlobal("fetch", upstream);
    const response = await POST(new NextRequest("http://localhost/api/visa-oracle/referral-events", {
      method: "POST",
      body: JSON.stringify({
        event: "displayed",
        reason: "human_review",
        referral_key: "11111111-1111-4111-8111-111111111111",
      }),
    }));
    expect(response.status).toBe(expected);
    expect(response.headers.get("Retry-After")).toBe(retry);
    expect(await response.text()).toBe("");
  });

  it("forwards the validated closed body only", async () => {
    vi.stubEnv("NUZANTARA_API_URL", " ");
    vi.stubEnv("NEXT_PUBLIC_API_URL", "https://example.test/api/");
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);
    const response = await POST(
      new NextRequest("http://localhost/api/visa-oracle/referral-events", {
        method: "POST",
        body: JSON.stringify({
          event: "supported",
          reason: "human_review",
          referral_key: "11111111-1111-4111-8111-111111111111",
          outcome_key: "22222222-2222-4222-8222-222222222222",
        }),
      }),
    );
    expect(response.status).toBe(204);
    expect(fetchMock).toHaveBeenCalledWith(
      "https://example.test/api/visa-oracle/referral-events",
      expect.objectContaining({
        redirect: "error",
        body: JSON.stringify({
          event: "supported",
          reason: "human_review",
          referral_key: "11111111-1111-4111-8111-111111111111",
          outcome_key: "22222222-2222-4222-8222-222222222222",
        }),
      }),
    );
  });
});
