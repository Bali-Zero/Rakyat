"use client";

/**
 * Proof-reminder alert (R12): the signed-in person's open practices that still
 * have no proof, with the date the proof must be uploaded by. Renders nothing
 * while loading, on any error, or when the list is empty, so it can never
 * block the dashboard.
 */

import React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { bonusDayLabel, bonusMonthLabel } from "@/lib/hr/bonus-run-format";
import type { ProofReminder } from "@/types/hr";
import {
  acceptResponse,
  useSessionIdentity,
} from "@/lib/auth/session-identity";
import { FOCUS } from "./r19";

/** Same family as the delivery desk (/api/hr/me/delivery-desk). */
export const PROOF_REMINDER_PATH = "/api/hr/me/proof-reminder";

export function ProofReminderBanner({
  identity,
  memberId,
}: {
  identity: string;
  /** Another member's reminder, for an allowed viewer; absent = the viewer's own. */
  memberId?: string;
}) {
  const session = useSessionIdentity();
  const { data, isError } = useQuery<ProofReminder>({
    queryKey: [
      "hr-proof-reminder",
      identity,
      memberId ?? "me",
      memberId ? `${session?.sub}:${session?.epoch}` : "",
    ],
    queryFn: async () => {
      if (!memberId) return api.request<ProofReminder>(PROOF_REMINDER_PATH);
      // Another member's reminder: bound to the viewer's session, and it must
      // name the member asked for. Anything else is an error, so nothing shows.
      const res = await api.requestWithCredential<
        ProofReminder & { team_member_id?: string }
      >(`/api/hr/people/${encodeURIComponent(memberId)}/proof-reminder`);
      if (!acceptResponse(res, session) || res.data.team_member_id !== memberId)
        throw new Error("unbound member reminder");
      return res.data;
    },
    staleTime: memberId ? 0 : 60_000,
    gcTime: memberId ? 0 : undefined,
    retry: false,
    enabled: Boolean(identity) && (!memberId || Boolean(session)),
  });
  if (isError || !data?.practices?.length) return null;
  if (!data.bonus_month || !data.proofs_until) return null;
  const n = data.practices.length;

  return (
    <section
      role="region"
      aria-label="Proof reminder"
      data-testid="proof-reminder-banner"
      className="mb-4 border border-[var(--bz-copper)] bg-[var(--bz-kita-ink-fill)] p-4 text-[var(--bz-surface)]"
    >
      <p className="text-sm font-bold">
        {n === 1 ? "1 practice has" : `${n} practices have`} no proof yet.
        Upload the proof by {bonusDayLabel(data.proofs_until)} to count for{" "}
        {bonusMonthLabel(data.bonus_month)}.
      </p>
      <ul className="mt-2 flex flex-col gap-1 text-sm">
        {data.practices.map((p) => (
          <li key={p.id}>
            <Link
              href={`/process/${p.id}`}
              className={`underline hover:opacity-90 ${FOCUS}`}
            >
              {p.client} · {p.service}
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
