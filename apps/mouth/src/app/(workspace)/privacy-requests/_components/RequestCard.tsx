import Link from "next/link";
import { useId, useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";
import { cn } from "@/lib/utils";
import { FIELD, FOCUS, Notice, StatePill } from "@/components/workspace/r19";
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
type Change = {
  status?: "in_progress" | "done" | "refused";
  identity_confirmed?: true;
  assigned_to?: string;
  note?: string;
};

export const BUTTON = cn(
  "min-h-11 rounded border border-[var(--line-control)] px-3 py-2 text-sm text-[var(--tx-pure)] disabled:opacity-50",
  FOCUS,
);

const LANGUAGES = new Intl.DisplayNames(["en"], { type: "language" });

const when = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Makassar",
  });

/** "12 hours left", "40 minutes left", "5 hours late": the 3 x 24 hours of the law. */
export function timeLeft(due: string, now: number): string {
  const left = new Date(due).getTime() - now;
  const side = left < 0 ? "late" : "left";
  const minutes = Math.floor(Math.abs(left) / 60_000);
  if (minutes < 1) return `less than a minute ${side}`;
  const [count, unit] =
    minutes < 60 ? [minutes, "minute"] : [Math.floor(minutes / 60), "hour"];
  return `${count} ${unit}${count === 1 ? "" : "s"} ${side}`;
}

/** What went wrong, in the server's words when it has some. */
const reason = (failure: unknown) =>
  (failure instanceof ApiError &&
    (failure.detail || (failure.status === 422 && failure.message))) ||
  "Not saved. Please try again.";

export function RequestCard({
  request: r,
  now,
  gone,
  onHold,
  onChanged,
}: {
  request: PrivacyRequest;
  now: number;
  /** It is not in the list any more: only what this person wrote or must read is left. */
  gone: boolean;
  /** Keep this card even if the request leaves the list. */
  onHold: (hold: boolean) => void;
  onChanged: () => Promise<unknown>;
}) {
  const id = useId();
  const { options: team } = useTeamMemberOptions();
  const [colleague, setColleague] = useState("");
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const late = new Date(r.due_at).getTime() < now;
  const nameOf = (email: string) =>
    team.find((member) => member.value === email)?.label ?? email;

  /** True when saved. The buttons come back only with the request as it is now. */
  async function change(step: Change): Promise<boolean> {
    setSaving(true);
    setSaved(false);
    setProblem(null);
    try {
      await api.patch(`/api/crm/privacy-requests/${r.reference}`, step);
      if (step.note) setNote("");
      onHold(!step.note && note !== "");
      await onChanged();
      setSaved(true);
      return true;
    } catch (failure) {
      setProblem(reason(failure));
      // Somebody else was faster: show what they did, and keep the reason on the page.
      if (failure instanceof ApiError && [404, 409].includes(failure.status)) {
        onHold(true);
        await onChanged();
      }
      return false;
    } finally {
      setSaving(false);
    }
  }

  async function answer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const words = note.trim();
    if (words.length < 3) {
      setSaved(false);
      setProblem("Write what you answered, or why, in a few words.");
      return;
    }
    const pressed = (event.nativeEvent as SubmitEvent)
      .submitter as HTMLButtonElement | null;
    const status = pressed?.value as "done" | "refused" | "";
    await change(status ? { status, note: words } : { note: words });
  }

  if (gone)
    return (
      <section
        aria-label={r.reference}
        className="space-y-3 rounded-lg border border-[var(--bz-border)] bg-[var(--bz-card)] p-4 text-sm text-[var(--tx-pure)]"
      >
        <h2 className="text-base font-semibold">
          {KINDS[r.kind]} · {r.reference}
        </h2>
        <Notice role="alert">
          {problem && `${problem} `}This request left your list: it was closed
          or passed on.
          {note && " What you wrote is below and was not saved: copy it."}
        </Notice>
        {note && <p className="whitespace-pre-wrap break-words">{note}</p>}
        <button type="button" className={BUTTON} onClick={() => onHold(false)}>
          Remove from this page
        </button>
      </section>
    );

  return (
    <section
      aria-label={r.reference}
      className="space-y-4 rounded-lg border border-[var(--bz-border)] bg-[var(--bz-card)] p-4 text-sm text-[var(--tx-pure)]"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-base font-semibold">{KINDS[r.kind]}</h2>
        <StatePill
          tone={r.closed_at ? "ok" : late ? "you" : "wait"}
          label={
            r.closed_at
              ? `${STATUS[r.status]} · ${when(r.closed_at)}`
              : `${timeLeft(r.due_at, now)} · by ${when(r.due_at)}`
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
        {r.language !== "en" && (
          <span>writes in {LANGUAGES.of(r.language)}</span>
        )}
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
        <div id={`${id}-identity`}>
          <Notice tone="wait">
            {r.client_id
              ? "Check who is asking before you send or change anything: write to the e-mail or the phone already in the client file, not to a new one."
              : "These contacts match no client file. Check who is asking before you send or change anything."}{" "}
            Until then the request cannot be closed as done.
          </Notice>
        </div>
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
              aria-label="Colleague to pass it to"
              className={BUTTON}
              disabled={saving}
              value={colleague}
              onChange={(event) => setColleague(event.target.value)}
            >
              <option value="">Choose a colleague…</option>
              {team
                .filter((member) => member.value !== r.assigned_to)
                .map((member) => (
                  <option key={member.value} value={member.value}>
                    {member.label}
                  </option>
                ))}
            </select>
            <button
              type="button"
              className={BUTTON}
              disabled={saving || !colleague}
              onClick={async () => {
                if (await change({ assigned_to: colleague })) setColleague("");
              }}
            >
              Pass it on
            </button>
          </div>
          <form onSubmit={answer} className="space-y-2">
            <label
              htmlFor={`${id}-note`}
              className="block text-sm font-semibold"
            >
              What you answered to the person, or a note
            </label>
            <textarea
              id={`${id}-note`}
              value={note}
              onChange={(event) => {
                setNote(event.target.value);
                onHold(event.target.value !== "");
              }}
              readOnly={saving}
              required
              minLength={3}
              maxLength={2000}
              rows={3}
              className={cn(FIELD, "h-auto py-2")}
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
                aria-describedby={
                  r.identity_checked_at ? undefined : `${id}-identity`
                }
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
      <p role="status" className="text-[var(--tx-secondary)]">
        {saved && "Saved."}
      </p>
      {problem && <Notice role="alert">{problem}</Notice>}
    </section>
  );
}
