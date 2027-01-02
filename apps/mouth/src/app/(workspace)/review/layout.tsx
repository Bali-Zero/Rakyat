"use client";

import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { Notice } from "@/components/workspace/r19/Notice";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";
import { isGlobalAdmin } from "@/lib/auth/owner";
import { isWorkspaceAdminRole } from "@/lib/auth/workspace-admin";

const messages = {
  whatsapp: [
    "No new documents from WhatsApp in 40 hours.",
    "Could not verify WhatsApp arrivals.",
  ],
  drive: [
    "No new documents from Drive in 24 hours.",
    "Could not verify Drive arrivals.",
  ],
  dropbox: [
    "No successful Dropbox copy in 30 hours.",
    "Could not verify the Dropbox copy.",
  ],
  book: [
    "The Pro client list has not synced in the last hour. Check it before assigning documents.",
    "Could not verify the client list on the Pro. Check it before assigning documents.",
  ],
};

function warnings(result: unknown): string[] {
  const values = (result ?? {}) as Record<string, unknown>;
  return Object.entries(messages).flatMap(([key, [stale, unknown]]) => {
    if (values[key] === "fresh") return [];
    return [values[key] === "stale" ? stale : unknown];
  });
}

function IntakeWarning() {
  const [lines, setLines] = useState<string[]>([]);

  useEffect(() => {
    let disposed = false;
    let pending = false;
    async function refresh() {
      if (disposed || pending || document.hidden) return;
      pending = true;
      try {
        const response = await api.get<unknown>(
          "/api/intake/review/health/arrivals",
        );
        if (!disposed) setLines(warnings(response));
      } catch (error) {
        if (disposed) return;
        const denied =
          error instanceof ApiError && [401, 403].includes(error.status);
        if (denied) disposed = true;
        setLines(
          denied
            ? []
            : ["Could not check document arrivals or the Pro client list."],
        );
      } finally {
        pending = false;
      }
    }

    void refresh();
    const timer = window.setInterval(refresh, 300_000);
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      disposed = true;
      window.clearInterval(timer);
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, []);

  if (!lines.length) return null;
  return (
    <div className="mx-auto max-w-5xl px-4 pt-6">
      <Notice
        tone="wait"
        role="status"
        className="border-[var(--state-warning)]"
      >
        <p className="font-semibold text-[var(--tx-pure)]">
          The review queue may be incomplete
        </p>
        <ul className="mt-1 list-disc space-y-1 pl-5">
          {lines.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      </Notice>
    </div>
  );
}

export default function ReviewLayout({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const viewer = api.getUserProfile();
  const supervisor =
    isWorkspaceAdminRole(viewer?.role) || isGlobalAdmin(viewer?.email);
  return (
    <>
      {pathname === "/review" && supervisor && (
        <IntakeWarning key={viewer?.email} />
      )}
      {children}
    </>
  );
}
