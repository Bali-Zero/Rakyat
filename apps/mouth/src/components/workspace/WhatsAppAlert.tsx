"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useSessionIdentity } from "@/lib/auth/session-identity";
import { readWhatsAppHealth, type Reading } from "@/lib/whatsapp-health";

type Alert = Exclude<Reading["status"], "ok"> | "unknown";

const message: Record<Alert, string> = {
  fail: "WhatsApp replies may have stopped. Check for waiting customers.",
  degraded: "WhatsApp messages are backing up.",
  unknown: "WhatsApp status unavailable. Check the inbox directly.",
};

// The backend flags a missing poll after 90 seconds. Check independently
// of the unread list so that an empty queue or a read acknowledgement
// cannot hide an outage. Only run in a visible staff workspace.
function Monitor() {
  const [alert, setAlert] = useState<Alert | null>(null);
  useEffect(() => {
    let active: AbortController | undefined;
    let timeout: ReturnType<typeof setTimeout>;
    function cancel() {
      clearTimeout(timeout);
      active?.abort();
      active = undefined;
    }
    function check() {
      cancel();
      if (document.hidden) return;
      const request = new AbortController();
      active = request;
      timeout = setTimeout(() => {
        cancel();
        setAlert("unknown");
      }, 8000);
      void readWhatsAppHealth(request.signal).then(
        ({ status }) => {
          if (request !== active) return;
          clearTimeout(timeout);
          setAlert(status === "ok" ? null : status);
        },
        () => {
          if (request !== active) return;
          clearTimeout(timeout);
          setAlert("unknown");
        },
      );
    }
    check();
    const timer = setInterval(check, 30000);
    document.addEventListener("visibilitychange", check);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", check);
      cancel();
    };
  }, []);

  if (!alert) return null;
  return (
    <div
      role="alert"
      className="sticky top-[var(--bz-header-height,48px)] z-20 flex flex-wrap items-center gap-x-4 border-b border-[var(--bz-copper-text)] bg-[var(--bz-card)] px-5 py-2 text-sm text-[var(--tx-pure)]"
    >
      <strong>{message[alert]}</strong>
      <Link
        className="inline-flex min-h-11 items-center font-semibold underline"
        href="/bot"
      >
        Open WhatsApp assistant
      </Link>
    </div>
  );
}

export function WhatsAppAlert() {
  const identity = useSessionIdentity();
  return identity ? (
    <Monitor key={JSON.stringify([identity.sub, identity.epoch])} />
  ) : null;
}
