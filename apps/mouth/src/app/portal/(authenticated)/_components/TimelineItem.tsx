"use client";

/**
 * TimelineItem — extracted from the portal home so the timeline section
 * can be dynamic-imported, trimming the portal home's initial bundle.
 *
 * SAETTA-R19P W3 (2026-09-13): concept-F "RAPI" presentation pass. The card,
 * the icon chip and the coloured relative-date pills are gone: each event is
 * one entry on the page's hairline spine with a single 9px dot — copper and
 * filled when the event came from the client (a document, a message they
 * sent), hollow slate when it came from the team. Same props, same copy,
 * same reply handler.
 */

import React from "react";
import { ChevronRight } from "lucide-react";
import { cn } from "@/lib/utils";
import type { TimelineEntry } from "@/lib/api/types/timeline.types";
import { usePortalDateFormat } from "@/lib/format/usePortalDateFormat";
import { daysPhrase, deadlineState } from "@/lib/portal/deadline-days";
import {
  PROFILE_UPDATED_LABEL,
  legacyProfileFields,
} from "@/lib/portal/legacy-profile-event";

/**
 * Message direction as the portal timeline reports it. The backend sends
 * "sent" (client -> team) and "received" (team -> client); the older
 * "client_to_team" / "team_to_client" values are still accepted.
 */
const CLIENT_SENT_STATUSES = new Set(["sent", "client_to_team"]);
const TEAM_SENT_STATUSES = new Set(["received", "team_to_client"]);

function isMessageFromClient(entry: TimelineEntry): boolean {
  return (
    entry.type === "message" && CLIENT_SENT_STATUSES.has(entry.status ?? "")
  );
}

function isMessageFromTeam(entry: TimelineEntry): boolean {
  return entry.type === "message" && TEAM_SENT_STATUSES.has(entry.status ?? "");
}

/** Events the client themself produced: uploads and messages they sent. */
function isClientEvent(entry: TimelineEntry): boolean {
  if (entry.type === "document") return true;
  return isMessageFromClient(entry);
}

function relativeLabel(occurredAt: string): string | null {
  const dl = deadlineState(occurredAt);
  if (!dl || dl.kind === "today") return dl ? "Today" : null;
  if (dl.kind === "future") return `In ${dl.days}d`;
  if (dl.days <= 7) return `${dl.days}d ago`;
  if (dl.days <= 30) return `${Math.floor(dl.days / 7)}w ago`;
  return null;
}

/** Deadline copy is rebuilt from the date: the backend text can carry a negative count. */
function deadlineDescription(occurredAt: string): string | undefined {
  const dl = deadlineState(occurredAt);
  if (!dl) return undefined;
  if (dl.kind === "overdue") return `Overdue by ${daysPhrase(dl.days)}`;
  if (dl.kind === "today") return "Due today";
  return `Due in ${daysPhrase(dl.days)}`;
}

export function TimelineItem({
  entry,
  isLast,
}: {
  entry: TimelineEntry;
  isLast: boolean;
}) {
  const { formatDate, formatDay } = usePortalDateFormat();
  // Only calendar tax deadlines (ids "deadline-...") are rebuilt from their date;
  // persisted events (ids "event-...", also typed "deadline") keep their own copy.
  const isTaxDeadline =
    entry.type === "deadline" && entry.id.startsWith("deadline-");
  // A tax deadline is a day; everything else here happened at an hour.
  const write = isTaxDeadline ? formatDay : formatDate;
  const isFuture = deadlineState(entry.occurredAt)?.kind === "future";
  const fromClient = isClientEvent(entry);
  const relative = isTaxDeadline ? null : relativeLabel(entry.occurredAt);
  // A pre-DAI-217 profile notification carries raw field keys; show the
  // system label and the field names instead (no values: it never had any).
  const legacyFields =
    entry.type === "message" && entry.description
      ? legacyProfileFields(entry.description)
      : null;
  const title = legacyFields ? PROFILE_UPDATED_LABEL : entry.title;
  const description = legacyFields
    ? legacyFields.length > 0
      ? `${legacyFields.join(", ")}.`
      : undefined
    : isTaxDeadline
      ? (deadlineDescription(entry.occurredAt) ?? entry.description)
      : entry.description;

  const _isLast = isLast; // retained for API compatibility
  void _isLast;

  return (
    <div className={cn("relative", isLast ? "pb-0" : "pb-[18px]")}>
      <div
        aria-hidden="true"
        className={cn(
          "absolute -left-[21px] top-[9px] h-[9px] w-[9px] rounded-full border-[1.5px]",
          fromClient
            ? "border-[var(--bz-copper)] bg-[var(--bz-copper)]"
            : "border-[var(--state-info)] bg-[var(--bz-base)]",
        )}
      />

      <div
        className="text-[11px] font-semibold uppercase tracking-[0.12em] tabular-nums text-[var(--tx-secondary)]"
        title={write(entry.occurredAt, {
          weekday: "long",
          month: "long",
          day: "numeric",
          year: "numeric",
        })}
      >
        {write(entry.occurredAt, { month: "short", day: "numeric" })}
        {relative ? ` · ${relative}` : ""}
        {isFuture && " · Upcoming"}
      </div>

      <h3 className="font-semibold text-[var(--tx-pure)]">{title}</h3>
      {description && (
        <p className="text-[13px] text-[var(--tx-secondary)] line-clamp-2">
          {description}
        </p>
      )}

      {isMessageFromTeam(entry) && (
        <button
          type="button"
          onClick={() => {
            window.location.href = "/portal/chat";
          }}
          className="mt-1.5 inline-flex w-fit cursor-pointer items-center text-[11px] font-semibold uppercase tracking-[0.12em] text-[var(--bz-copper-text)] transition-colors hover:text-[var(--tx-pure)]"
        >
          Reply <ChevronRight className="w-3 h-3 ml-1" />
        </button>
      )}
    </div>
  );
}
