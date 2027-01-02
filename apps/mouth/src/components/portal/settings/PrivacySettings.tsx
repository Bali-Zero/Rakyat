"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  baliTime,
  PrivacyRequestForm,
} from "@/components/privacy/PrivacyRequestForm";
import {
  REQUEST_COPY,
  type RequestKind,
} from "@/components/privacy/request-copy";
import { usePortalPreferences } from "@/hooks/usePortal";
import { api } from "@/lib/api";
import { Language } from "@/lib/schemas/settings";

interface OwnRequest {
  reference: string;
  kind: RequestKind;
  status: "received" | "in_progress" | "done" | "refused";
  received_at: string;
  due_at: string;
  closed_at: string | null;
}

/**
 * Privacy tab: a client asks to see, copy, correct or delete their data, and sees what became of
 * it, in the language they chose for the portal. A person of the team answers every request;
 * nothing is exported or deleted by itself.
 */
export function PrivacySettings() {
  const { data: preferences } = usePortalPreferences();
  const chosen = Language.safeParse(preferences?.language);
  const locale = chosen.success ? chosen.data : "en";
  const { title, kinds, portal: copy } = REQUEST_COPY[locale];
  const viewedAs = api.getPortalImpersonation();
  const {
    data: requests = [],
    isError,
    refetch,
  } = useQuery({
    queryKey: [
      "portal",
      "privacy-requests",
      api.getUserProfile()?.id ?? "cookie-session",
      viewedAs,
    ],
    queryFn: async () =>
      (await api.get<{ items: OwnRequest[] }>("/api/portal/privacy-requests"))
        .items,
  });

  return (
    <section
      lang={locale}
      className="max-w-lg space-y-6 text-[var(--bz-text-1)]"
    >
      <div className="space-y-2">
        <h3 className="text-base font-semibold">{title}</h3>
        <p className="text-sm text-[var(--bz-text-2)]">
          {copy.intro}{" "}
          <Link href="/privacy" className="underline">
            {copy.policy}
          </Link>
        </p>
      </div>
      {viewedAs === null ? (
        <PrivacyRequestForm
          portal
          locale={locale}
          onSettled={() => void refetch()}
        />
      ) : (
        <p className="text-sm">{copy.readOnly}</p>
      )}
      {isError && (
        <p role="alert" className="text-sm">
          {copy.loadFailed}{" "}
          <button
            type="button"
            className="min-h-11 underline"
            onClick={() => void refetch()}
          >
            {copy.tryAgain}
          </button>
        </p>
      )}
      {requests.length > 0 && (
        <div className="space-y-2">
          <h3 className="text-base font-semibold">{copy.mine}</h3>
          <ul className="divide-y divide-[var(--bz-border)] text-sm">
            {requests.map((r) => (
              <li key={r.reference} className="py-3">
                <p className="font-semibold">{kinds[r.kind]}</p>
                <p className="text-[var(--bz-text-2)]">
                  {r.reference} · {copy.status[r.status]} ·{" "}
                  {r.closed_at
                    ? baliTime(r.closed_at, locale)
                    : copy.answerBy.replace(
                        "{due}",
                        baliTime(r.due_at, locale),
                      )}
                </p>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
