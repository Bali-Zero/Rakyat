"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { PrivacyRequestForm } from "@/components/privacy/PrivacyRequestForm";
import {
  REQUEST_COPY,
  type RequestKind,
} from "@/components/privacy/request-copy";
import { api } from "@/lib/api";

interface OwnRequest {
  reference: string;
  kind: RequestKind;
  status: "received" | "in_progress" | "done" | "refused";
  received_at: string;
  due_at: string;
  closed_at: string | null;
}

const STATUS: Record<OwnRequest["status"], string> = {
  received: "Received",
  in_progress: "In progress",
  done: "Answered",
  refused: "Refused, with the reason in our answer",
};

const day = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", {
    dateStyle: "long",
    timeStyle: "short",
    timeZone: "Asia/Makassar",
  });

/**
 * Privacy tab: a client asks to see, copy, correct or delete their data, and sees what became of
 * it. A person of the team answers every request; nothing is exported or deleted by itself.
 */
export function PrivacySettings() {
  const { data: requests = [], refetch } = useQuery({
    queryKey: [
      "portal",
      "privacy-requests",
      api.getUserProfile()?.id ?? "cookie-session",
      api.getPortalImpersonation(),
    ],
    queryFn: async () =>
      (await api.get<{ items: OwnRequest[] }>("/api/portal/privacy-requests"))
        .items,
  });

  return (
    <section className="max-w-lg space-y-6 text-[var(--bz-text-1)]">
      <div className="space-y-2">
        <h3 className="text-base font-semibold">Ask about your data</h3>
        <p className="text-sm text-[var(--bz-text-2)]">
          You can see, copy, correct or delete the personal data we keep about
          you. A person of our team answers within 3 x 24 hours. What we keep
          and why is in our{" "}
          <Link href="/privacy" className="underline">
            Privacy Policy
          </Link>
          .
        </p>
      </div>
      <PrivacyRequestForm portal onSent={() => void refetch()} />
      {requests.length > 0 && (
        <div className="space-y-2">
          <h3 className="text-base font-semibold">Your requests</h3>
          <ul className="divide-y divide-[var(--bz-border)] text-sm">
            {requests.map((r) => (
              <li key={r.reference} className="py-3">
                <p className="font-semibold">{REQUEST_COPY.en.kinds[r.kind]}</p>
                <p className="text-[var(--bz-text-2)]">
                  {r.reference} · {STATUS[r.status]} ·{" "}
                  {r.closed_at
                    ? day(r.closed_at)
                    : `we answer by ${day(r.due_at)}, Bali time`}
                </p>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
