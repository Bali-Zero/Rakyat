"use client";

/**
 * PortalInviteOption — offer the portal invitation at the moment a case opens.
 *
 * The portal invitation is counted for a new case only when it is created
 * AFTER the client's first case of the period opened and its email actually
 * left (backend `impact_native._INVITATIONS`). Measured 2026-12-21 11:57 WITA:
 * 5 of 47 new-case clients since 15 Dec had one, because the only place to
 * send it was the client card, after the case was already saved. This control
 * puts the same invitation in the case form, so the consultant sends it on
 * the day the case opens without a second trip.
 *
 * It never decides on its own: it is a checkbox the consultant sees and can
 * untick. It renders nothing when the client can already sign in, and nothing
 * when the status read fails, because a failed read must not turn into an
 * offer to invite a client who may already have access (same rule as
 * `clients/[id]/components/PortalAccess.tsx`).
 */

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { PortalAccessStatus } from "@/lib/api/crm/crm.types";

type Props = {
  clientId: number;
  clientEmail: string | null | undefined;
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  /** Reports whether the invitation can be offered for this client. */
  onEligibleChange: (eligible: boolean) => void;
  disabled?: boolean;
};

type ReadState =
  | { kind: "loading" }
  | { kind: "failed" }
  | { kind: "ready"; status: PortalAccessStatus };

export function PortalInviteOption({
  clientId,
  clientEmail,
  checked,
  onCheckedChange,
  onEligibleChange,
  disabled,
}: Props) {
  const [read, setRead] = useState<ReadState>({ kind: "loading" });

  useEffect(() => {
    let cancelled = false;
    setRead({ kind: "loading" });
    (async () => {
      try {
        const status = await api.crm.getPortalStatus(clientId);
        if (!cancelled) setRead({ kind: "ready", status });
      } catch {
        if (!cancelled) setRead({ kind: "failed" });
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [clientId]);

  const email = (clientEmail ?? "").trim();
  const eligible =
    read.kind === "ready" && !read.status.has_portal_access && email.length > 0;

  useEffect(() => {
    onEligibleChange(eligible);
  }, [eligible, onEligibleChange]);

  if (read.kind !== "ready" || read.status.has_portal_access) return null;

  if (!email) {
    return (
      <p
        className="text-xs text-[var(--state-warning,var(--foreground-muted))]"
        data-testid="portal-invite-no-email"
      >
        This client has no email yet, so they cannot be invited to the portal.
        Add their email on the client card, then send the invitation from there.
      </p>
    );
  }

  return (
    <label
      className="flex items-start gap-2 text-sm text-[var(--foreground)]"
      data-testid="portal-invite-option"
    >
      <input
        type="checkbox"
        className="mt-0.5"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onCheckedChange(e.target.checked)}
      />
      <span>
        {read.status.pending_invite
          ? "Send a new portal invitation"
          : "Send the portal invitation"}{" "}
        to {email} when the case is created
      </span>
    </label>
  );
}
