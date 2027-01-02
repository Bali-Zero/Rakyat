"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";
import { cn } from "@/lib/utils";
import {
  EmptyState,
  FIELD,
  FOCUS,
  Masthead,
  Notice,
  StatePill,
} from "@/components/workspace/r19";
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
  status: "received" | "in_progress" | "done" | "refused";
  received_at: string;
  due_at: string;
  identity_checked_at: string | null;
  closed_at: string | null;
  events: Step[];
}
type Change = {
  status?: "in_progress" | "done" | "refused";
  identity_confirmed?: true;
  assigned_to?: string;
  note?: string;
};

const LIST = ["crm", "privacy-requests"] as const;
const BUTTON = cn(
  "min-h-11 rounded border border-[var(--line-control)] px-3 py-2 text-sm text-[var(--tx-pure)] disabled:opacity-50",
  FOCUS,
);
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

const when = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Makassar",
  });

/** "12 hours left", "40 minutes left", "5 hours late": the 3 x 24 hours of the law. */
export function timeLeft(due: string, now = Date.now()): string {
  const minutes = Math.round((new Date(due).getTime() - now) / 60_000);
  const size = Math.abs(minutes);
  const unit = size < 60 ? "minute" : "hour";
  const count = size < 60 ? size : Math.floor(size / 60);
  return `${count} ${unit}${count === 1 ? "" : "s"} ${minutes < 0 ? "late" : "left"}`;
}

export default function PrivacyRequestsPage() {
  const queryClient = useQueryClient();
  const [state, setState] = useState<"open" | "closed">("open");
  const {
    data,
    isPending,
    isError,
    refetch,
    hasNextPage,
    isFetchingNextPage,
    fetchNextPage,
  } = useInfiniteQuery({
    queryKey: [...LIST, state],
    queryFn: ({ pageParam }) =>
      api.get<{ items: PrivacyRequest[]; more: boolean }>(
        `/api/crm/privacy-requests?state=${state}&offset=${pageParam}`,
      ),
    initialPageParam: 0,
    getNextPageParam: (last, pages) =>
      last.more ? pages.reduce((n, p) => n + p.items.length, 0) : undefined,
    refetchOnWindowFocus: true,
  });
  const requests = data?.pages.flatMap((page) => page.items) ?? [];

  return (
    <div className="space-y-5 p-4 md:p-6">
      <Masthead
        eyebrow="Compliance"
        title="Data requests"
        sub="People asking to see, correct or delete their own data. The law gives us 3 x 24 hours to answer."
      />
      <div role="group" aria-label="Which requests" className="flex gap-2">
        {(["open", "closed"] as const).map((value) => (
          <StatePill
            key={value}
            tone="ink"
            label={value === "open" ? "Open" : "Closed"}
            pressed={state === value}
            onClick={() => setState(value)}
          />
        ))}
      </div>
      {isError ? (
        <Notice role="alert">
          Could not load the requests.{" "}
          <button
            type="button"
            className={cn("underline", FOCUS)}
            onClick={() => void refetch()}
          >
            Try again
          </button>
        </Notice>
      ) : isPending ? (
        <p role="status" className="text-sm text-[var(--tx-secondary)]">
          Loading requests…
        </p>
      ) : requests.length === 0 ? (
        <EmptyState>
          {state === "open"
            ? "Nobody is waiting for an answer about their data."
            : "No closed requests yet."}
        </EmptyState>
      ) : (
        <ul aria-label="Data requests" className="space-y-4">
          {requests.map((request) => (
            <RequestCard
              key={request.reference}
              request={request}
              onChanged={() =>
                queryClient.invalidateQueries({ queryKey: ["crm"] })
              }
            />
          ))}
        </ul>
      )}
      {hasNextPage && (
        <button
          type="button"
          className={BUTTON}
          disabled={isFetchingNextPage}
          onClick={() => void fetchNextPage()}
        >
          Show more
        </button>
      )}
    </div>
  );
}

function RequestCard({
  request: r,
  onChanged,
}: {
  request: PrivacyRequest;
  onChanged: () => void;
}) {
  const { options: team } = useTeamMemberOptions();
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const late = !r.closed_at && new Date(r.due_at).getTime() < Date.now();
  const nameOf = (email: string) =>
    team.find((member) => member.value === email)?.label ?? email;

  async function change(step: Change) {
    setSaving(true);
    setProblem(null);
    try {
      await api.patch(`/api/crm/privacy-requests/${r.reference}`, step);
      onChanged();
    } catch (failure) {
      setProblem(
        (failure instanceof ApiError && failure.detail) ||
          "Not saved. Please try again.",
      );
    } finally {
      setSaving(false);
    }
  }

  function answer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const note = String(new FormData(event.currentTarget).get("note")).trim();
    const pressed = (event.nativeEvent as SubmitEvent)
      .submitter as HTMLButtonElement | null;
    const status = pressed?.value as "done" | "refused" | "";
    void change(status ? { status, note } : { note });
  }

  return (
    <li className="space-y-4 rounded-lg border border-[var(--bz-border)] bg-[var(--bz-card)] p-4 text-sm text-[var(--tx-pure)]">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-base font-semibold">{KINDS[r.kind]}</h2>
        <StatePill
          tone={r.closed_at ? "ok" : late ? "you" : "wait"}
          label={
            r.closed_at
              ? `${STATUS[r.status]} · ${when(r.closed_at)}`
              : `${timeLeft(r.due_at)} · by ${when(r.due_at)}`
          }
        />
      </div>

      <p className="text-[var(--tx-secondary)]">
        {r.reference} · {STATUS[r.status]} · followed by {nameOf(r.assigned_to)}{" "}
        · from the {r.source === "portal" ? "client portal" : "website"}
      </p>

      <p className="whitespace-pre-wrap break-words">{r.details}</p>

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
          <a className={cn("underline", FOCUS)} href={`mailto:${r.email}`}>
            {r.email}
          </a>
        )}
        {r.phone && <span>{r.phone}</span>}
        {r.language !== "en" && <span>writes in {r.language}</span>}
        {r.client_id && (
          <Link
            className={cn("underline", FOCUS)}
            href={`/clients/${r.client_id}`}
          >
            {r.source === "portal" ? "Client file" : "Maybe this client"}:{" "}
            {r.client_name ?? r.client_id}
          </Link>
        )}
      </p>

      {!r.closed_at && !r.identity_checked_at && (
        <Notice tone="wait">
          Check who is asking before you send or change anything: write to the
          e-mail or the phone already in the client file, not to a new one.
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

      {!r.closed_at && (
        <>
          <div className="flex flex-wrap items-center gap-2">
            {r.status === "received" && (
              <button
                type="button"
                className={BUTTON}
                disabled={saving}
                onClick={() => void change({ status: "in_progress" })}
              >
                Start
              </button>
            )}
            {!r.identity_checked_at && (
              <button
                type="button"
                className={BUTTON}
                disabled={saving}
                onClick={() => void change({ identity_confirmed: true })}
              >
                I checked who is asking
              </button>
            )}
            <select
              aria-label={`Pass ${r.reference} to a colleague`}
              className={BUTTON}
              disabled={saving}
              value=""
              onChange={(event) =>
                void change({ assigned_to: event.target.value })
              }
            >
              <option value="">Pass to a colleague…</option>
              {team
                .filter((member) => member.value !== r.assigned_to)
                .map((member) => (
                  <option key={member.value} value={member.value}>
                    {member.label}
                  </option>
                ))}
            </select>
          </div>
          <form onSubmit={answer} className="space-y-2">
            <label
              htmlFor={`note-${r.reference}`}
              className="block text-sm font-semibold"
            >
              What you answered to the person, or a note
            </label>
            <textarea
              id={`note-${r.reference}`}
              name="note"
              required
              minLength={3}
              maxLength={2000}
              rows={2}
              className={FIELD}
            />
            <div className="flex flex-wrap gap-2">
              <button
                type="submit"
                value=""
                className={BUTTON}
                disabled={saving}
              >
                Save the note
              </button>
              <button
                type="submit"
                value="done"
                className={BUTTON}
                disabled={saving || !r.identity_checked_at}
              >
                Close as done
              </button>
              <button
                type="submit"
                value="refused"
                className={BUTTON}
                disabled={saving}
              >
                Refuse, with the reason above
              </button>
            </div>
          </form>
        </>
      )}
      {problem && <Notice role="alert">{problem}</Notice>}
    </li>
  );
}
