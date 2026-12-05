import { afterEach, describe, expect, it, vi } from "vitest";
import { sendReferralMetric } from "./referral-metrics";

describe("sendReferralMetric", () => {
  afterEach(() => vi.unstubAllEnvs());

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
});
