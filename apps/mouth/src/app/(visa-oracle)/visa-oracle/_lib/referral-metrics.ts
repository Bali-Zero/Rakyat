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

/** Browser-only, best-effort measurement. It deliberately shares the
 * evaluation client's first-party relative API policy and never carries
 * interview data, visitor identity, or a key in a URL. */
export function sendReferralMetric(metric: ReferralMetric): void {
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
  void fetch(REFERRAL_EVENTS_URL, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    credentials: "omit",
    keepalive: true,
  }).catch(() => {
    // Measurement must never affect a verdict, consent, or a handoff.
  });
}
