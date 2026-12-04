"use client";

import {
  useEffect,
  useRef,
  useState,
  type MouseEvent as ReactMouseEvent,
} from "react";
import Link from "next/link";
import { MessageCircle } from "lucide-react";
import { useTeamPortalUnreadMessages } from "@/hooks/usePortalUnreadMessages";
import { requestPortalThread } from "@/lib/portal-thread-signal";

export function TeamPortalMessageAlerts() {
  const { data, isError, isFetching, refetch } = useTeamPortalUnreadMessages();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const isPending = data?.total_pending !== undefined;
  const count = isPending ? data?.total_pending : data?.total_unread;
  const clients = isPending ? data?.pending_by_client : data?.by_client;
  // Conversations assigned to someone else, sent only to a caller who sees the
  // whole book: oversight, never part of the caller's own reminder.
  const teamCount = data?.team_total_pending ?? 0;
  const teamClients = data?.team_pending_by_client ?? [];

  useEffect(() => {
    if (!open) return;
    const outside = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        trigger.current?.focus();
      }
    };
    document.addEventListener("mousedown", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("mousedown", outside);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  // A plain click navigates this tab. When the client's overview is already
  // the open page the router adds #portal-messages without a "hashchange",
  // so tell the vault card directly. A modified click opens another tab and
  // leaves this one alone.
  const openThread = (event: ReactMouseEvent, clientId: number) => {
    setOpen(false);
    const modified =
      event.metaKey || event.ctrlKey || event.shiftKey || event.altKey;
    if (!modified && event.button === 0) requestPortalThread(clientId);
  };

  if (!count && !teamCount && !isError) return null;

  return (
    <div ref={root} className="relative shrink-0">
      <button
        ref={trigger}
        type="button"
        aria-label={
          count
            ? isPending
              ? `${count} client${count === 1 ? "" : "s"} awaiting a reply`
              : `${count} unread client messages`
            : teamCount
              ? `${teamCount} team conversation${teamCount === 1 ? "" : "s"} awaiting a reply`
              : "Client messages unavailable"
        }
        aria-expanded={open}
        aria-controls={open ? "team-portal-messages" : undefined}
        onClick={() => setOpen(!open)}
        className={
          count
            ? "flex min-h-10 items-center gap-2 rounded-lg border border-[var(--bz-copper-text)] bg-[var(--bz-accent-warm)] px-3 text-sm font-semibold text-[var(--bz-on-warm)] focus-ring"
            : // The check failed and no message is known: say so plainly, in a
              // neutral style, instead of the "reply needed" look (report 17 Oct).
              "flex min-h-10 items-center gap-2 rounded-lg border border-[var(--bz-border)] px-3 text-sm text-[var(--tx-secondary)] focus-ring"
        }
      >
        <MessageCircle
          size={18}
          aria-hidden="true"
          className={
            isPending && count
              ? "motion-safe:animate-pulse motion-reduce:animate-none"
              : undefined
          }
        />
        <span role="status" aria-live="polite">
          {count
            ? `${count} ${isPending ? "to reply" : "new"}`
            : teamCount
              ? `${teamCount} in team`
              : "Messages unavailable"}
        </span>
        {count ? (
          <span className="hidden lg:inline">
            {isPending ? "client conversations" : "client messages"}
          </span>
        ) : teamCount ? (
          <span className="hidden lg:inline">awaiting a reply</span>
        ) : null}
      </button>
      {open && (
        <div
          id="team-portal-messages"
          className="fixed inset-x-3 top-14 z-50 mt-2 sm:absolute sm:inset-x-auto sm:right-0 sm:top-full sm:w-80 max-h-[70vh] overflow-y-auto rounded-xl border border-[var(--bz-border)] bg-[var(--surface-overlay)] p-3 shadow-xl text-[var(--tx-primary)]"
        >
          {count || !teamCount ? (
            <>
              <h2 className="font-semibold">
                {isPending ? "Awaiting your reply" : "Client messages"}
              </h2>
              <p className="mb-2 text-xs text-[var(--tx-secondary)]">
                {isPending
                  ? "The reminder stays until you reply."
                  : "Open a conversation to read and reply."}
              </p>
            </>
          ) : null}
          {isError && (
            <p role="alert" className="my-2 text-sm">
              {data
                ? "Message count may be out of date. "
                : "Cannot check messages. "}
              <button
                type="button"
                className="underline focus-ring"
                disabled={isFetching}
                onClick={() => void refetch()}
              >
                Retry
              </button>
            </p>
          )}
          {clients?.map((client) => (
            <Link
              key={client.client_id}
              href={`/clients/${client.client_id}?tab=overview#portal-messages`}
              prefetch={false}
              onClick={(event) => openThread(event, client.client_id)}
              className="flex min-h-12 items-center justify-between gap-3 border-t border-[var(--bz-border)] py-3 text-sm focus-ring"
            >
              <span className="min-w-0 break-words">{client.client_name}</span>
              <span className="shrink-0 font-semibold">
                {isPending
                  ? "Reply →"
                  : `${"unread_count" in client ? client.unread_count : 0} unread →`}
              </span>
            </Link>
          ))}
          {data &&
            (isPending
              ? (data.total_pending ?? 0) > (clients?.length ?? 0)
              : data.total_unread >
                data.by_client.reduce(
                  (sum, client) => sum + client.unread_count,
                  0,
                )) && (
              <p className="text-xs text-[var(--tx-secondary)]">
                {isPending
                  ? "Showing the 10 oldest conversations. More appear as you reply."
                  : "Showing the 10 conversations with most unread messages. More appear as these are read."}
              </p>
            )}
          {teamCount > 0 && (
            <section
              aria-labelledby="team-portal-messages-team"
              className={
                count
                  ? "mt-3 border-t border-[var(--bz-border)] pt-3"
                  : undefined
              }
            >
              <h3
                id="team-portal-messages-team"
                className="text-sm font-semibold text-[var(--tx-secondary)]"
              >
                Team
              </h3>
              <p className="mb-2 text-xs text-[var(--tx-secondary)]">
                Assigned to others. Not counted in your reminder.
              </p>
              {teamClients.map((client) => (
                <Link
                  key={client.client_id}
                  href={`/clients/${client.client_id}?tab=overview#portal-messages`}
                  prefetch={false}
                  onClick={(event) => openThread(event, client.client_id)}
                  className="flex min-h-12 items-center justify-between gap-3 border-t border-[var(--bz-border)] py-2 text-sm text-[var(--tx-secondary)] focus-ring"
                >
                  <span className="min-w-0 break-words">
                    {client.client_name}
                    <span className="block text-xs">
                      {client.assigned_to_name ?? "Unassigned"}
                    </span>
                  </span>
                  <span className="shrink-0">Open →</span>
                </Link>
              ))}
              {teamCount > teamClients.length && (
                <p className="text-xs text-[var(--tx-secondary)]">
                  Showing the 10 oldest conversations.
                </p>
              )}
            </section>
          )}
        </div>
      )}
    </div>
  );
}
