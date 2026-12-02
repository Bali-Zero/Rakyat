"use client";

import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/error-handler";
import type {
  SituationAnswerResult,
  SituationQuestion,
} from "@/lib/types/required-documents";
import styles from "./RequiredDocumentsCard.module.css";

function answerErrorCode(err: unknown): string | undefined {
  if (!(err instanceof ApiError)) return undefined;
  const code = (err.data as { detail?: { code?: unknown } } | undefined)?.detail
    ?.code;
  return typeof code === "string" ? code : undefined;
}

/**
 * A refusal that means the questions, the card or the practice moved: the block is read
 * again (a closed practice then answers "not available" and the block goes away).
 */
const STALE_CODES = [
  "practice_closed",
  "no_card",
  "not_a_question",
  "invalid_answer",
];

/** The message a failed answer shows, picked from `detail.code` or the status. */
function answerErrorMessage(err: unknown): string {
  const code = answerErrorCode(err);
  if (code === "practice_closed")
    return "This practice is closed: no answer can be recorded.";
  if (code && STALE_CODES.includes(code))
    return "The card of this service changed. The questions are being refreshed.";
  if (err instanceof ApiError && err.status === 403)
    return "You cannot answer for this practice.";
  if (err instanceof ApiError && err.status === 404)
    return "This practice is no longer available.";
  return "The answer was not saved. Try again.";
}

const documentsCount = (n: number) =>
  `${n} ${n === 1 ? "document" : "documents"}`;

/** What the selected answer of a question would add, in the lines the consultant reads. */
function addLines(
  question: SituationQuestion,
  value: string,
  byKey: Map<string, SituationQuestion>,
): { lines: string[]; direct: number } {
  const rows = question.adds[value] ?? [];
  const direct = rows.filter((row) => row.also_needs.length === 0);
  const lines: string[] = [];
  if (direct.length > 0)
    lines.push(
      `Adds ${documentsCount(direct.length)}: ${direct
        .map((row) => row.label)
        .join(", ")}`,
    );
  for (const row of rows) {
    if (row.also_needs.length === 0) continue;
    const others = row.also_needs.map((key) => byKey.get(key));
    // A row that waits for a question this read does not carry is left out, and so is
    // one that waits for a question already confirmed (with an answer under which the
    // row does not apply): "once it is answered" would be false.
    if (others.some((other) => other === undefined)) continue;
    if (others.some((other) => other?.source === "confirmed")) continue;
    const quoted = others.map((other) => `«${other?.question}»`).join(" and ");
    lines.push(
      `${row.label}: once ${quoted} ${others.length === 1 ? "is" : "are"} answered too`,
    );
  }
  return { lines, direct: direct.length };
}

/** The closed questions of the case: one answer confirmed at a time, nothing is ever removed. */
export function CaseQuestions({
  practiceId,
  questions,
  onAnswer,
  onStale,
  cockpit,
}: {
  practiceId: number;
  questions: SituationQuestion[];
  onAnswer: (key: string, value: string) => Promise<SituationAnswerResult>;
  onStale?: () => unknown;
  cockpit: boolean;
}) {
  // Open or closed is decided once, on the first render that has questions; after that
  // only the consultant changes it (the block survives a read that returns no question).
  const firstOpen = useRef<boolean | null>(null);
  if (firstOpen.current === null && questions.length > 0)
    firstOpen.current = questions.some((q) => q.source !== "confirmed");
  const [byHand, setByHand] = useState<boolean | null>(null);
  const open = byHand ?? firstOpen.current ?? false;
  // What the consultant picked; a question he has not touched shows its stored answer
  const [picked, setPicked] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState<string | null>(null);
  const [notices, setNotices] = useState<Record<string, string[]>>({});
  const busy = useRef(false);
  const buttons = useRef(new Map<string, HTMLButtonElement>());
  const refocus = useRef<string | null>(null);

  // True while the block is mounted (again true after the development double mount):
  // an answer that settles after it is gone sets nothing and says nothing.
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  // The button of the question just answered keeps the focus: a disabled control loses it
  // while the answer is saved, so it is given back once the block is enabled again.
  useEffect(() => {
    if (saving !== null || refocus.current === null) return;
    const key = refocus.current;
    refocus.current = null;
    const active = document.activeElement;
    if (!active || active === document.body) buttons.current.get(key)?.focus();
  }, [saving]);

  const byKey = new Map(questions.map((q) => [q.key, q]));
  const confirmed = questions.filter((q) => q.source === "confirmed").length;
  const cx = (quiet: string, utility: string) => (cockpit ? quiet : utility);

  // A value, picked or stored, that is not one of the answers counts as nothing selected
  const choiceOf = (question: SituationQuestion): string | null => {
    const value = picked[question.key] ?? question.value;
    return value !== null && question.answers.some((a) => a.value === value)
      ? value
      : null;
  };

  const answer = async (question: SituationQuestion) => {
    if (busy.current) return;
    const value = choiceOf(question);
    if (value === null) return;
    const { direct } = addLines(question, value, byKey);
    if (question.source === "confirmed" && question.value === value && !direct)
      return;
    busy.current = true;
    setSaving(question.key);
    refocus.current = question.key;
    try {
      const result = await onAnswer(question.key, value);
      // The block is gone (the practice changed, the page left): nothing is set or said
      if (!mounted.current) return;
      // From now on the block shows what the server holds for this question
      setPicked((current) => {
        const rest = { ...current };
        delete rest[question.key];
        return rest;
      });
      setNotices(
        result.no_longer_applies.length > 0
          ? {
              [question.key]: result.no_longer_applies.map(
                (slot) => slot.label,
              ),
            }
          : {},
      );
      toast.success(
        result.added.length > 0
          ? `${documentsCount(result.added.length)} added.`
          : "Answer saved. Nothing to add.",
      );
    } catch (err) {
      if (!mounted.current) return;
      toast.error(answerErrorMessage(err));
      const code = answerErrorCode(err);
      if (code && STALE_CODES.includes(code)) await onStale?.();
    } finally {
      busy.current = false;
      if (mounted.current) setSaving(null);
    }
  };

  if (questions.length === 0) return null;

  return (
    <details
      className={cx(styles.caseBlock, "border-b p-3")}
      data-testid="case-questions"
      open={open}
      onToggle={(event) => setByHand(event.currentTarget.open)}
    >
      <summary
        className={cx(
          styles.offersSummary,
          "cursor-pointer text-sm font-medium",
        )}
      >
        {`About this case · ${confirmed} of ${questions.length} answered`}
      </summary>
      <p
        className={cx(styles.offersNote, "text-xs text-muted-foreground mt-1")}
      >
        Answer what you know: each answer adds the documents it calls for.
        Nothing is removed.
      </p>
      {questions.map((question) => {
        const name = `case-${practiceId}-${question.key}`;
        const value = choiceOf(question);
        const chosen = question.answers.find((a) => a.value === value);
        const isConfirmed =
          value !== null &&
          question.source === "confirmed" &&
          question.value === value;
        const { lines, direct } =
          value === null
            ? { lines: [], direct: 0 }
            : addLines(question, value, byKey);
        const nothingToAdd = isConfirmed && direct === 0;
        const note = notices[question.key];
        const saved = saving === question.key;
        return (
          <fieldset
            key={question.key}
            className={cx(
              styles.caseQuestion,
              "min-w-0 border-0 border-t px-0 py-2 m-0",
            )}
            data-testid="case-question"
          >
            <legend
              className={cx(
                styles.caseLegend,
                "p-0 text-sm font-medium [overflow-wrap:anywhere]",
              )}
            >
              {question.question}
            </legend>
            {question.answers.map((option) => {
              const tagged =
                question.value === option.value && question.source !== null;
              return (
                <div
                  key={option.value}
                  className={cx(
                    styles.caseAnswer,
                    "flex flex-wrap items-baseline gap-2 py-1 text-sm",
                  )}
                >
                  <label
                    className={cx(
                      styles.caseChoice,
                      "flex items-baseline gap-2 [overflow-wrap:anywhere]",
                    )}
                  >
                    <input
                      type="radio"
                      name={name}
                      value={option.value}
                      checked={value === option.value}
                      aria-describedby={tagged ? `${name}-tag` : undefined}
                      disabled={saving !== null}
                      onChange={() =>
                        setPicked((current) => ({
                          ...current,
                          [question.key]: option.value,
                        }))
                      }
                    />
                    <span>{option.label}</span>
                  </label>
                  {tagged && (
                    <span
                      id={`${name}-tag`}
                      className={cx(
                        styles.caseTag,
                        "rounded-full border px-2 text-xs font-medium text-muted-foreground",
                      )}
                      data-testid="case-tag"
                    >
                      {question.source === "confirmed"
                        ? "Confirmed"
                        : "From the file: confirm it"}
                    </span>
                  )}
                </div>
              );
            })}
            <p
              className={cx(
                styles.caseAdds,
                "mt-1 text-xs text-muted-foreground [overflow-wrap:anywhere]",
              )}
              aria-live="polite"
              data-testid="case-adds"
            >
              {value === null
                ? ""
                : lines.length > 0
                  ? lines.map((line, index) => (
                      <span key={index} className="block">
                        {line}
                      </span>
                    ))
                  : isConfirmed
                    ? "Confirmed. Nothing more to add for this answer."
                    : "Adds nothing to this practice."}
            </p>
            {note && (
              <p
                className={cx(
                  styles.caseNotice,
                  "mt-1 border-l-2 pl-2 text-xs [overflow-wrap:anywhere]",
                )}
                role="status"
                data-testid="case-notice"
              >
                {`With this answer these are no longer needed: ${note.join(", ")}. They are still on the practice: remove them below if you agree.`}
              </p>
            )}
            <div className={cx(styles.caseActions, "mt-2")}>
              <Button
                size="sm"
                variant="outline"
                type="button"
                ref={(element) => {
                  if (element) buttons.current.set(question.key, element);
                  else buttons.current.delete(question.key);
                }}
                className={
                  nothingToAdd
                    ? cx(
                        styles.caseInert,
                        "opacity-50 cursor-default pointer-events-none",
                      )
                    : undefined
                }
                disabled={value === null || saving !== null}
                aria-disabled={nothingToAdd || undefined}
                aria-busy={saved || undefined}
                aria-label={
                  chosen
                    ? `Confirm «${chosen.label}» for: ${question.question}`
                    : `Confirm for: ${question.question}`
                }
                onClick={() => void answer(question)}
              >
                {saved ? "Saving…" : "Confirm"}
              </Button>
            </div>
          </fieldset>
        );
      })}
    </details>
  );
}
