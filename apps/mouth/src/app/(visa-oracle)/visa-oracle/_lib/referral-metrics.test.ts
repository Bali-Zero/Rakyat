import { afterEach, describe, expect, it, vi } from "vitest";
import { sendReferralMetric } from "./referral-metrics";

describe("sendReferralMetric", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it("does nothing while the public flag is off", () => {
    vi.stubEnv("NEXT_PUBLIC_VISA_ORACLE_REFERRAL_METRICS_ENABLED", "false");
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    sendReferralMetric({
      event: "displayed",
      reason: "human_review",
      referralKey: "11111111-1111-4111-8111-111111111111",
    });

    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("posts only the closed lookup-proof body to the first-party route", async () => {
    vi.stubEnv("NEXT_PUBLIC_VISA_ORACLE_REFERRAL_METRICS_ENABLED", "true");
    const fetchMock = vi.fn().mockResolvedValue(new Response());
    vi.stubGlobal("fetch", fetchMock);

    sendReferralMetric({
      event: "supported",
      reason: "human_review",
      referralKey: "11111111-1111-4111-8111-111111111111",
      outcomeKey: "22222222-2222-4222-8222-222222222222",
    });
    await Promise.resolve();

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/visa-oracle/referral-events",
      expect.objectContaining({
        method: "POST",
        credentials: "omit",
        body: JSON.stringify({
          event: "supported",
          reason: "human_review",
          referral_key: "11111111-1111-4111-8111-111111111111",
          outcome_key: "22222222-2222-4222-8222-222222222222",
        }),
      }),
    );
  });

  it("retries all 64 distinct events behind one 30-per-minute egress while the page is open", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(0);
    vi.stubEnv("NEXT_PUBLIC_VISA_ORACLE_REFERRAL_METRICS_ENABLED", "true");
    const byMinute = new Map<number, number>();
    const accepted: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (_url: string, request: RequestInit) => {
      const minute = Math.floor(Date.now() / 60_000);
      const used = byMinute.get(minute) ?? 0;
      if (used >= 30) {
        return new Response(null, { status: 429, headers: { "Retry-After": "60" } });
      }
      byMinute.set(minute, used + 1);
      accepted.push(JSON.parse(String(request.body)).referral_key);
      return new Response(null, { status: 204 });
    }));
    const keys = Array.from({ length: 64 }, (_, i) =>
      `11111111-1111-4111-8111-${String(i).padStart(12, "0")}`,
    );
    for (const referralKey of keys) {
      sendReferralMetric({ event: "displayed", reason: "human_review", referralKey });
    }
    await vi.advanceTimersByTimeAsync(59_999);
    expect(accepted).toHaveLength(30);
    await vi.advanceTimersByTimeAsync(63_001);
    expect(accepted.sort()).toEqual(keys);
  });

  it("can acknowledge a slow request after the visitor's ten-second handoff", async () => {
    vi.useFakeTimers();
    vi.stubEnv("NEXT_PUBLIC_VISA_ORACLE_REFERRAL_METRICS_ENABLED", "true");
    const timeout = vi.spyOn(AbortSignal, "timeout").mockImplementation((ms) => {
      const controller = new AbortController();
      setTimeout(() => controller.abort(), ms);
      return controller.signal;
    });
    try {
      const fetchMock = vi.fn((_url: string, { signal }: RequestInit) => new Promise<Response>((resolve, reject) => {
        signal?.addEventListener("abort", () => reject(new Error("timed out")), { once: true });
        setTimeout(() => resolve(new Response(null, { status: 204 })), 12_000);
      }));
      vi.stubGlobal("fetch", fetchMock);
      const delivery = sendReferralMetric({
        event: "whatsapp_opened", reason: "human_review",
        referralKey: "11111111-1111-4111-8111-111111111111",
      });
      await vi.advanceTimersByTimeAsync(12_000);
      expect(fetchMock).toHaveBeenCalledTimes(1);
      await expect(delivery).resolves.toBe(true);
    } finally {
      timeout.mockRestore();
    }
  });

  it("resends an identical proof after an unavailable database and a lost reply", async () => {
    vi.useFakeTimers();
    vi.stubEnv("NEXT_PUBLIC_VISA_ORACLE_REFERRAL_METRICS_ENABLED", "true");
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response(null, { status: 503, headers: { "Retry-After": "10" } }))
      .mockRejectedValueOnce(new TypeError("connection closed"))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);
    sendReferralMetric({
      event: "whatsapp_opened",
      reason: "human_review",
      referralKey: "11111111-1111-4111-8111-111111111111",
    });
    await vi.advanceTimersByTimeAsync(9_999);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(10_000);
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(new Set(fetchMock.mock.calls.map(([, request]) => request.body)).size).toBe(1);
  });
});
