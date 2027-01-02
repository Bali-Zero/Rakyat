"use client";

import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { Masthead, Notice } from "@/components/workspace/r19";

type Reading = {
  status: "ok" | "degraded" | "fail";
  ts: number;
  queue_depth: number;
  last_event_seen_at: number | null;
};

const clock = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Makassar",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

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

export default function BotStatus() {
  const [reading, setReading] = useState<Reading | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(true);
  const [revision, refresh] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setBusy(true);
    const timeout = setTimeout(() => controller.abort(), 8000);
    async function load() {
      try {
        const response = await fetch("/api/channels/whatsapp/health", {
          cache: "no-store",
          signal: controller.signal,
        });
        if (!response.ok) throw new Error("Channel check unavailable");
        const next = parseReading(await response.json());
        if (active) {
          setReading(next);
          setFailed(false);
        }
      } catch {
        if (active) {
          setReading(null);
          setFailed(true);
        }
      } finally {
        clearTimeout(timeout);
        if (active) setBusy(false);
      }
    }
    void load();
    const again = () => {
      if (!document.hidden) {
        setReading(null);
        refresh((n) => n + 1);
      }
    };
    const timer = setTimeout(() => refresh((n) => n + 1), 30000);
    document.addEventListener("visibilitychange", again);
    return () => {
      active = false;
      controller.abort();
      clearTimeout(timer);
      clearTimeout(timeout);
      document.removeEventListener("visibilitychange", again);
    };
  }, [revision]);

  const status = reading?.status;
  const warning = failed || status === "fail" || status === "degraded";
  return (
    <div className="mx-auto w-full max-w-[860px] px-4 py-6 md:px-6">
      <Masthead
        eyebrow="Client work"
        title="WhatsApp assistant"
        sub="Channel check every 30 seconds. All times are in Bali."
        actions={
          <button
            type="button"
            onClick={() => refresh((n) => n + 1)}
            disabled={busy}
            className="inline-flex min-h-11 items-center gap-2 text-sm font-medium text-[var(--tx-pure)] disabled:opacity-60"
          >
            <RefreshCw aria-hidden="true" size={16} />
            {busy ? "Checking…" : "Check now"}
          </button>
        }
      />
      <Notice
        role={warning ? "alert" : "status"}
        tone={warning ? "you" : "wait"}
      >
        {failed
          ? "No fresh reading. Check the WhatsApp inbox directly."
          : status === "fail"
            ? "Replies may have stopped. Check for waiting customers and take over any unanswered conversation."
            : status === "degraded"
              ? "Messages are backing up. Check the inbox for delayed replies."
              : status === "ok"
                ? "No fault reported. Confirm delivery in the conversation before closing a case."
                : "Checking the channel…"}
      </Notice>
      <dl className="my-7 divide-y divide-[var(--bz-border)] border-y border-[var(--bz-border)] text-sm">
        {[
          ["Last check", reading && clock.format(reading.ts * 1000)],
          ["Events awaiting processing in the past hour", reading?.queue_depth],
          [
            "Latest event across WhatsApp lines",
            reading &&
              (reading.last_event_seen_at === null
                ? "None in the past hour"
                : clock.format(reading.last_event_seen_at * 1000)),
          ],
        ].map(([label, value]) => (
          <div
            key={label}
            className="flex items-baseline justify-between gap-4 py-4"
          >
            <dt className="text-[var(--tx-secondary)]">{label}</dt>
            <dd className="text-right font-medium tabular-nums text-[var(--tx-pure)]">
              {value ?? "—"}
            </dd>
          </div>
        ))}
      </dl>
      <h2 className="text-base font-semibold text-[var(--tx-pure)]">
        When a person is needed
      </h2>
      <p className="mt-2 max-w-prose text-sm leading-6 text-[var(--tx-secondary)]">
        Check the Kita bell for assigned conversations. A new number may have no
        client record. Check the WhatsApp inbox for those messages too.
      </p>
    </div>
  );
}
