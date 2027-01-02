import {
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type FormEvent,
  type RefObject,
} from "react";
import { ApiError } from "@/lib/api/error-handler";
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

export type Step = {
  status?: "in_progress" | "done" | "refused";
  identity_confirmed?: true;
  assigned_to?: string;
  note?: string;
};

export function said(step: Step): string {
  if (step.status === "done") return "Closed as done.";
  if (step.status === "refused") return "Closed as refused.";
  if (step.status) return "Started.";
  if (step.identity_confirmed) return "Saved: you checked who is asking.";
  if (!step.assigned_to) return "Note saved.";
  return step.note ? "Passed on, with your note." : "Passed on.";
}

/** The server said no, and why; or nobody knows whether it was saved. */
export function reason(failure: unknown): string {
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
  request: r,
  draft: { note, problem, saved },
  onDraft,
  saving,
  locked,
  onStep,
  keyboard,
}: {
  request: PrivacyRequest;
  draft: Draft;
  onDraft: (now: Partial<Draft>) => void;
  /** A step of this request is on its way, or of any: then nothing can be pressed. */
  saving: boolean;
  locked: boolean;
  onStep: (step: Step) => void;
  /** Gets the reference of this request when its card goes away with the keyboard in it. */
  keyboard: RefObject<string | null>;
}) {
  const id = useId();
  const { options: team } = useTeamMemberOptions();
  const others = team.filter((member) => member.value !== r.assigned_to);
  const [picked, setPicked] = useState("");
  // Somebody else may have passed it to the same colleague meanwhile.
  const colleague = others.some(({ value }) => value === picked) ? picked : "";
  const line = useRef<HTMLParagraphElement>(null);
  const words = note.trim();
  const enough = words.length >= 3;

  useLayoutEffect(() => {
    const card = line.current?.closest("section");
    return () => {
      if (card?.contains(document.activeElement))
        keyboard.current = r.reference;
    };
  }, [keyboard, r.reference]);

  /** Until the answer comes: then the field is free again, before the buttons are. */
  const waiting = saving && !saved && !problem;

  /** A button may go away with its step: the keyboard waits on the line that says how it went. */
  function take(step: Step) {
    line.current?.focus({ preventScroll: true });
    onStep(step);
  }

  function answer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (locked) return;
    const pressed = (event.nativeEvent as SubmitEvent)
      .submitter as HTMLButtonElement | null;
    const status = pressed?.value as "done" | "refused" | "";
    const step: Step = status ? { status, note: words } : { note: words };
    // Pressed twice: the first time saved it and emptied the field.
    if (!words && saved === said(step)) return;
    if (enough) take(step);
    else
      onDraft({
        problem: "Write what you answered, or why, in a few words.",
        saved: "",
      });
  }

  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        {r.status === "received" && (
          <button
            type="button"
            className={BUTTON}
            aria-disabled={locked}
            onClick={() => take({ status: "in_progress" })}
          >
            Start
          </button>
        )}
        {!r.identity_checked_at && (
          <button
            type="button"
            className={BUTTON}
            aria-disabled={locked}
            onClick={() => take({ identity_confirmed: true })}
          >
            I checked who is asking
          </button>
        )}
        <select
          aria-label="Colleague to pass it to"
          className={cn(BUTTON, "max-w-full bg-[var(--bz-card)]")}
          disabled={locked}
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
          aria-disabled={locked}
          onClick={() =>
            take({ assigned_to: colleague, ...(enough && { note: words }) })
          }
        >
          Pass it on
        </button>
      </div>
      <p
        ref={line}
        role="status"
        tabIndex={-1}
        className="min-h-5 text-[var(--tx-secondary)] outline-none"
      >
        {waiting ? "Saving…" : saved}
        {saved && note && " The words below are not saved yet."}
      </p>
      {problem && (
        <div id={`${id}-problem`}>
          <Notice role="alert">{problem}</Notice>
        </div>
      )}
      <form onSubmit={answer} className="space-y-2">
        <label htmlFor={`${id}-note`} className="block text-sm font-semibold">
          What you answered to the person, or a note. It goes along when you
          pass the request on.
        </label>
        <textarea
          id={`${id}-note`}
          value={note}
          onChange={(event) =>
            onDraft({ note: event.target.value, problem: "", saved: "" })
          }
          readOnly={waiting}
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
            aria-disabled={locked}
          >
            Save the note
          </button>
          <button
            type="submit"
            value="done"
            className={BUTTON}
            disabled={!r.identity_checked_at}
            aria-disabled={locked}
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
            aria-disabled={locked}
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
