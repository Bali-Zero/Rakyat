import { useId, useRef, useState, type FormEvent } from "react";
import { ApiError } from "@/lib/api/error-handler";
import { askPrivacyRequests } from "@/lib/crm/privacy-requests";
import { cn } from "@/lib/utils";
import { FIELD, Notice } from "@/components/workspace/r19";
import { useTeamMemberOptions } from "@/hooks/useTeamMembers";
import { BUTTON, type PrivacyRequest } from "./RequestCard";

/** What only this page has of a request: words not saved yet, and how the last step went. */
export interface Draft {
  note: string;
  problem: string;
  saved: string;
}

type Step = {
  status?: "in_progress" | "done" | "refused";
  identity_confirmed?: true;
  assigned_to?: string;
  note?: string;
};

function said(step: Step): string {
  if (step.status === "done") return "Closed as done.";
  if (step.status === "refused") return "Closed as refused.";
  if (step.status) return "Started.";
  if (step.identity_confirmed) return "Saved: you checked who is asking.";
  return step.assigned_to ? "Passed on." : "Note saved.";
}

/** The server said no, and why; or nobody knows whether it was saved. */
function reason(failure: unknown): string {
  if (
    failure instanceof ApiError &&
    failure.status >= 400 &&
    failure.status < 500 &&
    failure.status !== 408
  )
    return failure.status === 404
      ? "Not saved: this request is not yours to follow any more."
      : `Not saved. ${failure.message}`;
  return "We could not confirm that it was saved: check before you try again.";
}

/** What a colleague does with an open request. The page keeps the words, so they outlive the card. */
export function RequestSteps({
  sub,
  request: r,
  draft: { note, problem, saved },
  onDraft,
  onChanged,
}: {
  /** Who is doing it. */
  sub: string;
  request: PrivacyRequest;
  draft: Draft;
  onDraft: (now: Partial<Draft>) => void;
  /** Load the requests again. */
  onChanged: () => Promise<unknown>;
}) {
  const id = useId();
  const { options: team } = useTeamMemberOptions();
  const others = team.filter((member) => member.value !== r.assigned_to);
  const [picked, setPicked] = useState("");
  // Somebody else may have passed it to the same colleague meanwhile.
  const colleague = others.some(({ value }) => value === picked) ? picked : "";
  const [saving, setSaving] = useState(false);
  const busy = useRef(false);
  const line = useRef<HTMLParagraphElement>(null);

  /** One step at a time: the buttons come back with the request as it is now, whatever happened. */
  async function take(step: Step) {
    if (busy.current) return;
    busy.current = true;
    setSaving(true);
    onDraft({ problem: "", saved: "" });
    try {
      await askPrivacyRequests(sub, `/${r.reference}`, {
        method: "PATCH",
        body: JSON.stringify(step),
      });
      onDraft({ saved: said(step), ...(step.note && { note: "" }) });
      if (step.assigned_to) setPicked("");
    } catch (failure) {
      onDraft({ problem: reason(failure) });
    }
    await onChanged();
    busy.current = false;
    setSaving(false);
  }

  /** The button goes away with its step: the keyboard waits on the line that says how it went. */
  function takeOnce(step: Step) {
    line.current?.focus();
    void take(step);
  }

  function answer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const words = note.trim();
    if (words.length < 3) {
      onDraft({
        problem: "Write what you answered, or why, in a few words.",
        saved: "",
      });
      return;
    }
    const pressed = (event.nativeEvent as SubmitEvent)
      .submitter as HTMLButtonElement | null;
    const status = pressed?.value as "done" | "refused" | "";
    void take(status ? { status, note: words } : { note: words });
  }

  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        {r.status === "received" && (
          <button
            type="button"
            className={BUTTON}
            aria-disabled={saving}
            onClick={() => takeOnce({ status: "in_progress" })}
          >
            Start
          </button>
        )}
        {!r.identity_checked_at && (
          <button
            type="button"
            className={BUTTON}
            aria-disabled={saving}
            onClick={() => takeOnce({ identity_confirmed: true })}
          >
            I checked who is asking
          </button>
        )}
        <select
          aria-label="Colleague to pass it to"
          className={cn(BUTTON, "max-w-full bg-[var(--bz-card)]")}
          disabled={saving}
          value={colleague}
          onChange={(event) => {
            setPicked(event.target.value);
            onDraft({ saved: "" });
          }}
        >
          <option value="">Choose a colleague…</option>
          {others.map((member) => (
            <option key={member.value} value={member.value}>
              {member.label}
            </option>
          ))}
        </select>
        <button
          type="button"
          className={BUTTON}
          disabled={!colleague}
          aria-disabled={saving}
          onClick={() => void take({ assigned_to: colleague })}
        >
          Pass it on
        </button>
      </div>
      <p
        ref={line}
        role="status"
        tabIndex={-1}
        className="text-[var(--tx-secondary)] outline-none"
      >
        {saving ? "Saving…" : saved}
        {!saving && saved && note && " The words below are not saved yet."}
      </p>
      {problem && (
        <div id={`${id}-problem`}>
          <Notice role="alert">{problem}</Notice>
        </div>
      )}
      <form onSubmit={answer} className="space-y-2">
        <label htmlFor={`${id}-note`} className="block text-sm font-semibold">
          What you answered to the person, or a note
        </label>
        <textarea
          id={`${id}-note`}
          value={note}
          onChange={(event) =>
            onDraft({ note: event.target.value, problem: "", saved: "" })
          }
          readOnly={saving}
          aria-describedby={problem ? `${id}-problem` : undefined}
          maxLength={2000}
          rows={3}
          className={cn(FIELD, "h-auto py-2 read-only:opacity-50")}
        />
        <div className="flex flex-wrap gap-2">
          <button
            type="submit"
            value=""
            className={BUTTON}
            aria-disabled={saving}
          >
            Save the note
          </button>
          <button
            type="submit"
            value="done"
            className={BUTTON}
            disabled={!r.identity_checked_at}
            aria-disabled={saving}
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
            aria-disabled={saving}
          >
            Refuse, with the reason above
          </button>
        </div>
        {!r.identity_checked_at && (
          <p id={`${id}-identity`} className="text-[var(--tx-secondary)]">
            You can close it as done once you have checked who is asking.
          </p>
        )}
      </form>
    </>
  );
}
