export type Reading = {
  status: "ok" | "degraded" | "fail";
  ts: number;
  queue_depth: number;
  last_event_seen_at: number | null;
};

function parseReading(body: Reading & { channel: string }): Reading {
  if (
    body?.channel !== "whatsapp" ||
    !["ok", "degraded", "fail"].includes(body.status) ||
    !Number.isFinite(body.ts) ||
    Math.abs(Date.now() - body.ts * 1000) > 90_000 ||
    !Number.isSafeInteger(body.queue_depth) ||
    body.queue_depth < 0 ||
    (body.last_event_seen_at !== null &&
      (!Number.isFinite(body.last_event_seen_at) ||
        body.last_event_seen_at < body.ts - 3660 ||
        body.last_event_seen_at > body.ts + 5))
  ) {
    throw new Error("Invalid channel reading");
  }
  return body;
}

export async function readWhatsAppHealth(
  signal: AbortSignal,
): Promise<Reading> {
  const response = await fetch("/api/channels/whatsapp/health", {
    cache: "no-store",
    signal,
  });
  if (!response.ok) throw new Error("Channel check unavailable");
  return parseReading(await response.json());
}
