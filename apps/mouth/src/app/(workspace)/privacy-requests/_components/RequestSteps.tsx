import {
  useId,
  useLayoutEffect,
  useRef,
  type FormEvent,
  type RefObject,
} from "react";
import { ApiError } from "@/lib/api/error-handler";
import { cn } from "@/lib/utils";
import { FIELD, Notice } from "@/components/workspace/r19";
import { BUTTON, type PrivacyRequest } from "./RequestCard";
import type { Draft } from "./useSteps";

export interface Step {
  status?: "in_progress";
  identity_confirmed?: true;
  note?: string;
}

export function said(step: Step): string {
  if (step.status) return "Started.";
  if (step.identity_confirmed) return "Saved: you checked who is asking.";
  return "Note saved.";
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
  sending,
  locked,
  onStep,
  keyboard,
}: {
  request: PrivacyRequest;
  draft: Draft;
  onDraft: (now: Partial<Draft>) => void;
  /** The two phases of a step, see useSteps: of this request, and of any. */
  sending: boolean;
  locked: boolean;
  onStep: (step: Step) => void;
  /** Gets the reference of this request when its card goes away with the keyboard in it. */
  keyboard: RefObject<string | null>;
}) {
  const id = useId();
  const line = useRef<HTMLParagraphElement>(null);
  const words = note.trim();

  useLayoutEffect(() => {
    const card = line.current?.closest("section");
    return () => {
      if (card?.contains(document.activeElement))
        keyboard.current = r.reference;
    };
  }, [keyboard, r.reference]);

  /** A button may go away with its step: the keyboard waits on the line that says how it went. */
  function take(step: Step) {
    if (locked) return;
    line.current?.focus({ preventScroll: true });
    onStep(step);
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (locked) return;
    const step = { note: words };
    // Pressed twice: the first time saved it and emptied the field.
    if (!words && saved === said(step)) return;
    if (words.length >= 3) take(step);
    else onDraft({ problem: "Write the note in a few words.", saved: "" });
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
      </div>
      <p
        ref={line}
        role="status"
        tabIndex={-1}
        className="min-h-5 text-[var(--tx-secondary)] outline-none"
      >
        {sending ? "Saving…" : saved}
        {saved && note && " The words below are not saved yet."}
      </p>
      {problem && (
        <div id={`${id}-problem`}>
          <Notice role="alert">{problem}</Notice>
        </div>
      )}
      <form onSubmit={save} className="space-y-2">
        <label htmlFor={`${id}-note`} className="block text-sm font-semibold">
          A note, for the history of this request
        </label>
        <textarea
          id={`${id}-note`}
          value={note}
          onChange={(event) =>
            onDraft({ note: event.target.value, problem: "", saved: "" })
          }
          readOnly={sending}
          aria-describedby={problem ? `${id}-problem` : undefined}
          maxLength={2000}
          rows={3}
          className={cn(FIELD, "h-auto py-2 read-only:opacity-50")}
        />
        <button type="submit" className={BUTTON} aria-disabled={locked}>
          Save the note
        </button>
      </form>
    </>
  );
}
