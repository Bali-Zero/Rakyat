import { readBodyWithLimit } from "@/lib/api/bounded-body";
import { NextRequest, NextResponse } from "next/server";

const EVENTS = new Set([
  "displayed",
  "channel_corrected",
  "supported",
  "whatsapp_opened",
]);
const REASONS = new Set([
  "filing_channel",
  "activity_boundary",
  "human_review",
  "other_no_path",
]);
const UUID =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

function backendBase(): string {
  return (
    process.env.NUZANTARA_API_URL?.trim() ||
    process.env.NEXT_PUBLIC_API_URL?.trim() ||
    "https://nuzantara-rag.fly.dev"
  )
    .replace(/\/+$/, "")
    .replace(/\/api$/, "");
}

export async function POST(request: NextRequest): Promise<NextResponse> {
  const empty = (status = 204, retryAfter?: string) =>
    new NextResponse(null, {
      status,
      headers: { "Cache-Control": "no-store", ...(retryAfter ? { "Retry-After": retryAfter } : {}) },
    });
  if (
    process.env.NEXT_PUBLIC_VISA_ORACLE_REFERRAL_METRICS_ENABLED !== "true" ||
    request.nextUrl.search
  )
    return empty();
  let body: unknown;
  try {
    body = JSON.parse(
      new TextDecoder("utf-8", { fatal: true }).decode(
        await readBodyWithLimit(request, 1024),
      ),
    );
  } catch {
    return empty();
  }
  if (
    body === null ||
    typeof body !== "object" ||
    Array.isArray(body) ||
    Object.keys(body).some(
      (key) =>
        !["event", "reason", "referral_key", "outcome_key"].includes(key),
    )
  ) {
    return empty();
  }
  const value = body as Record<string, unknown>;
  const hasOutcome = Object.prototype.hasOwnProperty.call(value, "outcome_key");
  if (
    typeof value.event !== "string" ||
    !EVENTS.has(value.event) ||
    typeof value.reason !== "string" ||
    !REASONS.has(value.reason) ||
    typeof value.referral_key !== "string" ||
    !UUID.test(value.referral_key) ||
    (hasOutcome &&
      (typeof value.outcome_key !== "string" ||
        !UUID.test(value.outcome_key))) ||
    (value.event === "supported" ? !hasOutcome : hasOutcome)
  ) {
    return empty();
  }

  const closedBody = hasOutcome
    ? {
        event: value.event,
        reason: value.reason,
        referral_key: value.referral_key,
        outcome_key: value.outcome_key,
      }
    : {
        event: value.event,
        reason: value.reason,
        referral_key: value.referral_key,
      };
  try {
    const upstream = await fetch(`${backendBase()}/api/visa-oracle/referral-events`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(closedBody),
      redirect: "error",
      credentials: "omit",
      signal: AbortSignal.timeout(3000),
    });
    if (upstream.status === 204) return empty();
    const retryAfter = upstream.headers.get("Retry-After");
    return empty(
      upstream.status === 429 ? 429 : 503,
      retryAfter && /^\d{1,6}$/.test(retryAfter) ? retryAfter : "5",
    );
  } catch {
    return empty(503, "5");
  }
}
