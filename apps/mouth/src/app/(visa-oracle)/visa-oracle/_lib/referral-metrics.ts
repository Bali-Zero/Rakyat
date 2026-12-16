export type ReferralEvent =
  "displayed" | "channel_corrected" | "supported" | "whatsapp_opened";
export type ReferralReason =
  "filing_channel" | "activity_boundary" | "human_review" | "other_no_path";

export interface ReferralMetric {
  event: ReferralEvent;
  reason: ReferralReason;
  referralKey: string;
  outcomeKey?: string;
}

const REFERRAL_EVENTS_URL = "/api/visa-oracle/referral-events";

// The backend accepts the original evaluation proof for at most 24 hours.
const MAX_RETRY_AGE_MS = 24 * 60 * 60 * 1000;
// Leave the in-flight keepalive request time to finish after the 10s handoff.
const REQUEST_TIMEOUT_MS = 30_000;

async function deliver(body: string): Promise<boolean> {
  const deadline = Date.now() + MAX_RETRY_AGE_MS;
  let backoff = 1000;
  while (Date.now() < deadline) {
    let delay = backoff;
    try {
      const response = await fetch(REFERRAL_EVENTS_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body,
        credentials: "omit",
        keepalive: true,
        signal: AbortSignal.timeout?.(REQUEST_TIMEOUT_MS),
      });
      if (response.status === 204) return true;
      if (response.status !== 429 && response.status < 500) return false;
      const retryAfter = response.headers.get("Retry-After");
      if (retryAfter && /^\d{1,6}$/.test(retryAfter)) {
        delay = Math.max(delay, Number(retryAfter) * 1000);
      }
    } catch {
      // A lost reply can follow a commit. The server deduplicates the same proof.
    }
    delay += Math.floor(Math.random() * 1000);
    if (Date.now() + delay >= deadline) break;
    await new Promise<void>((resolve) => setTimeout(resolve, delay));
    backoff = Math.min(backoff * 2, 60_000);
  }
  return false;
}

/** Retry within the current page's lifetime. No proof is written to the device. */
export function sendReferralMetric(metric: ReferralMetric): Promise<boolean> | undefined {
  if (process.env.NEXT_PUBLIC_VISA_ORACLE_REFERRAL_METRICS_ENABLED !== "true") {
    return;
  }
  const body: Record<string, string> = {
    event: metric.event,
    reason: metric.reason,
    referral_key: metric.referralKey,
  };
  if (metric.event === "supported" && metric.outcomeKey) {
    body.outcome_key = metric.outcomeKey;
  }
  return deliver(JSON.stringify(body));
}
