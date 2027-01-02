import Link from "next/link";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import { FOCUS, Notice, StatePill } from "@/components/workspace/r19";
import { useTeamMemberOptions } from "@/hooks/useTeamMembers";

const KINDS = {
  access: "Wants to know which data we keep",
  copy: "Wants a copy of their data",
  correct: "Wants their data corrected",
  delete: "Wants their data deleted",
  withdraw_consent: "Withdraws a consent",
  restrict: "Wants us to stop using some data",
  object: "Objects to a decision made by a computer",
  other: "Another question about their data",
};
const STATUS = {
  received: "New",
  in_progress: "In progress",
  done: "Done",
  refused: "Refused",
};
const STEP: Record<string, string> = {
  received: "Request received",
  in_progress: "Started",
  identity_confirmed: "Identity confirmed",
  assigned: "Passed to",
  note: "Note",
  done: "Closed as done",
  refused: "Refused",
};

interface Step {
  at: string;
  actor: string;
  what: string;
  note: string | null;
}
export interface PrivacyRequest {
  reference: string;
  source: "website" | "portal";
  kind: keyof typeof KINDS;
  name: string;
  email: string | null;
  phone: string | null;
  language: string;
  on_behalf_of: "self" | "child" | "represented";
  details: string;
  client_id: number | null;
  client_name: string | null;
  assigned_to: string;
  status: keyof typeof STATUS;
  received_at: string;
  due_at: string;
  identity_checked_at: string | null;
  closed_at: string | null;
  events: Step[];
}

export const BUTTON = cn(
  "min-h-11 rounded border border-[var(--line-control)] px-3 py-2 text-sm text-[var(--tx-pure)] disabled:opacity-50 aria-disabled:opacity-50",
  FOCUS,
);

const LANGUAGES = new Intl.DisplayNames(["en"], { type: "language" });

const when = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Makassar",
  });

/** "12 hours left", "40 minutes left", "5 hours late": our 3 x 24 hours. */
export function timeLeft(due: string, now: number): string {
  const left = new Date(due).getTime() - now;
  const side = left < 0 ? "late" : "left";
  const minutes = Math.floor(Math.abs(left) / 60_000);
  if (minutes < 1) return `less than a minute ${side}`;
  const [count, unit] =
    minutes < 60 ? [minutes, "minute"] : [Math.floor(minutes / 60), "hour"];
  return `${count} ${unit}${count === 1 ? "" : "s"} ${side}`;
}

/** The address as a link: what follows a "?" in it must not become part of the message. */
const mailto = (email: string) =>
  `mailto:${encodeURIComponent(email).replace("%40", "@")}`;

export function RequestCard({
  request: r,
  now,
  children,
}: {
  request: PrivacyRequest;
  now: number;
  /** What can be done with it. */
  children?: ReactNode;
}) {
  const { options: team } = useTeamMemberOptions();
  const late = new Date(r.due_at).getTime() < now;
  // The server leaves the name out when the file was deleted after the match.
  const hasFile = r.client_id !== null && r.client_name !== null;
  const nameOf = (email: string) =>
    team.find((member) => member.value === email)?.label ?? email;

  return (
    <section
      aria-label={r.reference}
      className="space-y-4 rounded-lg border border-[var(--bz-border)] bg-[var(--bz-card)] p-4 text-sm text-[var(--tx-pure)] [overflow-wrap:anywhere]"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-base font-semibold">{KINDS[r.kind]}</h2>
        <StatePill
          tone={r.closed_at ? "ok" : late ? "you" : "wait"}
          label={
            r.closed_at
              ? `${STATUS[r.status]} · ${when(r.closed_at)}`
              : timeLeft(r.due_at, now)
          }
        />
      </div>

      <p className="text-[var(--tx-secondary)]">
        {r.reference} · {STATUS[r.status]}
        {!r.closed_at && ` · answer by ${when(r.due_at)}`} · followed by{" "}
        {nameOf(r.assigned_to)} · from the{" "}
        {r.source === "portal" ? "client portal" : "website"}
      </p>

      <p className="whitespace-pre-wrap">{r.details}</p>

      <p className="flex flex-wrap gap-x-4 gap-y-1">
        <span className="font-semibold">{r.name}</span>
        {r.on_behalf_of !== "self" && (
          <span>
            {r.on_behalf_of === "child"
              ? "asks for their child, or a minor they are guardian of"
              : "asks for a person they represent"}
          </span>
        )}
        {r.email && (
          // In a new tab: webmail would take the place of this page, and of the words in it.
          <a
            className={cn("underline", FOCUS)}
            href={mailto(r.email)}
            target="_blank"
            rel="noopener noreferrer"
          >
            {r.email}
          </a>
        )}
        {r.phone && <span>{r.phone}</span>}
        {r.language !== "en" && (
          <span>writes in {LANGUAGES.of(r.language)}</span>
        )}
        {hasFile && (
          <Link
            className={cn("underline", FOCUS)}
            href={`/clients/${r.client_id}`}
          >
            {r.source === "portal" ? "Client file" : "Maybe this client"}:{" "}
            {r.client_name}
          </Link>
        )}
      </p>

      {!r.closed_at && !r.identity_checked_at && (
        <Notice tone="wait">
          {hasFile ? (
            "Check who is asking before you send or change anything: write to the e-mail or the phone already in the client file, not to a new one."
          ) : (
            <>
              No single client file has these contacts: there may be none, or
              more than one. Look for the e-mail and the phone in{" "}
              <Link className={cn("underline", FOCUS)} href="/clients">
                Clients
              </Link>
              , which shows only the files you may open: if you find none, ask
              an admin too. Check who is asking before you send or change
              anything.
            </>
          )}
        </Notice>
      )}

      <details>
        <summary className={cn("cursor-pointer", FOCUS)}>
          What happened ({r.events.length})
        </summary>
        <ol className="mt-2 space-y-1 text-[var(--tx-secondary)]">
          {r.events.map((step) => (
            <li key={`${step.at}${step.what}`}>
              {when(step.at)} · {STEP[step.what] ?? step.what}
              {step.note &&
                `: ${step.what === "assigned" ? nameOf(step.note) : step.note}`}
              {step.actor.includes("@") && ` · ${nameOf(step.actor)}`}
            </li>
          ))}
        </ol>
      </details>

      {children}
    </section>
  );
}
