"use client";

import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { Masthead, Notice } from "@/components/workspace/r19";
import { readWhatsAppHealth, type Reading } from "@/lib/whatsapp-health";

const clock = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Makassar",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

export default function BotStatus({
  children,
  onRefresh,
  refreshing = false,
}: {
  children?: React.ReactNode;
  onRefresh?: () => void;
  refreshing?: boolean;
}) {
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
        const next = await readWhatsAppHealth(controller.signal);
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
            onClick={() => {
              refresh((n) => n + 1);
              onRefresh?.();
            }}
            disabled={busy || refreshing}
            className="inline-flex min-h-11 items-center gap-2 text-sm font-medium text-[var(--tx-pure)] disabled:opacity-60"
          >
            <RefreshCw aria-hidden="true" size={16} />
            {busy || refreshing ? "Checking…" : "Check now"}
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
      {children}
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
    </div>
  );
}
