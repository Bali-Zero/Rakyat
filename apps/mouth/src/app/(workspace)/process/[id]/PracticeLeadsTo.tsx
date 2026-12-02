"use client";

/**
 * "What this leads to": the services this practice may lead to, and the closed questions that
 * decide which of them apply. One block in the side column, in both looks of the practice page.
 *
 * The block is an addition, not a gate: while the first read is in flight, when it fails, when
 * its body is not the shape of the contract and when it has no link, nothing is drawn.
 *
 * Nothing outlives the block. `mounted` is true while it is mounted (again true after the
 * development double mount); after every await a block that is gone sets no state and says
 * nothing. `newest` numbers every request the block starts: a read that is not the newest when it
 * answers is dropped. One answer at a time (`busy`), for the whole block.
 */

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";
import {
  parsePracticeLeadsTo,
  type LeadsToFactOf,
  type LeadsToLink,
  type LeadsToQuestion,
  type PracticeLeadsTo as PracticeLeadsToRead,
} from "@/lib/types/practice-leads-to";
import styles from "./PracticeLeadsTo.module.css";

const NOT_SAVED = "The answer was not saved. Try again.";

const HEADINGS: ReadonlyArray<[LeadsToFactOf, string]> = [
  ["company", "About this company"],
  ["person", "About the permit holder"],
  ["practice", "About this practice"],
];

const EVERY = {
  year: "Every year",
  quarter: "Every quarter",
  month: "Every month",
};

interface Props {
  practiceId: number;
  canEdit: boolean;
  cockpit: boolean;
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** What the person is told: the sentence of the API on a 409 or a 422 when it sent one, else the generic one. */
function refusalOf(err: unknown): string {
  if (!(err instanceof ApiError)) return NOT_SAVED;
  if (err.status !== 409 && err.status !== 422) return NOT_SAVED;
  const detail = (err.data as { detail?: unknown } | undefined)?.detail;
  if (
    isPlainObject(detail) &&
    typeof detail.message === "string" &&
    detail.message.trim() !== ""
  ) {
    return detail.message;
  }
  return NOT_SAVED;
}

function waitedFor(link: LeadsToLink, questions: LeadsToQuestion[]): string {
  const key = link.waits_for[0];
  if (key === undefined) return "";
  return questions.find((q) => q.key === key)?.question ?? key;
}

function LinkTags({ link }: { link: LeadsToLink }) {
  return (
    <>
      {link.earliest ? (
        <p className={styles.small}>{`Earliest: ${link.earliest}`}</p>
      ) : null}
      {link.period ? (
        <p className={styles.small}>{EVERY[link.period]}</p>
      ) : null}
      {link.one_per === "person" ? (
        <p className={styles.small}>One for each person</p>
      ) : null}
      <span className={styles.tag}>
        {link.source === "official" ? "Regulation" : "Our practice"}
      </span>
    </>
  );
}

export function PracticeLeadsTo({ practiceId, canEdit, cockpit }: Props) {
  const url = `/api/crm/practices/${practiceId}/leads-to`;
  const idBase = useId();
  const titleId = `${idBase}-title`;
  const [read, setRead] = useState<PracticeLeadsToRead | null>(null);
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const newest = useRef(0);
  const mounted = useRef(true);
  const buttons = useRef(new Map<string, HTMLButtonElement>());
  // The answer just pressed: it gets the focus back once the block is enabled again, if the
  // focus is on nothing.
  const refocus = useRef<string | null>(null);

  // A read that fails or has a wrong body draws nothing the first time; read again after an
  // answer, it keeps what the block shows.
  const load = useCallback(
    async (first: boolean) => {
      const mine = ++newest.current;
      let next: PracticeLeadsToRead | null = null;
      try {
        next = parsePracticeLeadsTo(await api.get<unknown>(url));
      } catch {
        next = null;
      }
      if (!mounted.current || mine !== newest.current) return;
      if (first || next !== null) setRead(next);
    },
    [url],
  );

  useEffect(() => {
    mounted.current = true;
    void load(true);
    return () => {
      mounted.current = false;
    };
  }, [load]);

  useEffect(() => {
    if (busy || refocus.current === null) return;
    const element = buttons.current.get(refocus.current);
    refocus.current = null;
    const active = document.activeElement;
    if (!active || active === document.body) element?.focus();
  });

  if (read === null || read.links.length === 0) return null;
  const { questions, links } = read;

  async function answer(question: LeadsToQuestion, value: string) {
    if (!canEdit || busyRef.current) return;
    if (question.source === "confirmed" && question.value === value) return;
    busyRef.current = true;
    setBusy(true);
    refocus.current = `${question.key}\u0000${value}`;
    // The write numbers the counter, so a read that started before it loses when it answers.
    newest.current += 1;
    try {
      await api.put<unknown>(
        `/api/crm/practices/${practiceId}/situation/${encodeURIComponent(question.key)}`,
        { value },
      );
      if (!mounted.current) return;
      await load(false);
    } catch (err) {
      if (!mounted.current) return;
      toast.error(refusalOf(err));
    } finally {
      busyRef.current = false;
      if (mounted.current) setBusy(false);
    }
  }

  const suggested = links.filter((link) => link.applies === "yes");
  const waiting = links.filter((link) => link.applies === "unknown");
  const notRelevant = links.filter((link) => link.applies === "no").length;

  return (
    <section
      className={cockpit ? `${styles.block} ${styles.cockpit}` : styles.block}
      data-testid="practice-leads-to"
      aria-labelledby={titleId}
    >
      <h3 id={titleId} className={styles.title}>
        What this leads to
      </h3>

      {HEADINGS.map(([fact, heading]) => {
        const asked = questions.filter((q) => q.fact_of === fact);
        if (asked.length === 0) return null;
        return (
          <div key={fact} data-testid={`leads-to-questions-${fact}`}>
            <h4 className={styles.heading}>{heading}</h4>
            {asked.map((question) => {
              const labelId = `${idBase}-${question.key}`;
              const stored = question.answers.find(
                (a) => a.value === question.value,
              );
              const confirmed = question.source === "confirmed";
              return (
                <div
                  key={question.key}
                  className={styles.question}
                  role="group"
                  aria-labelledby={labelId}
                  data-testid="leads-to-question"
                >
                  <p id={labelId} className={styles.questionText}>
                    {question.question}
                  </p>
                  <div className={styles.answers}>
                    {question.answers.map((option) => (
                      <button
                        key={option.value}
                        type="button"
                        ref={(element) => {
                          const id = `${question.key}\u0000${option.value}`;
                          if (element) buttons.current.set(id, element);
                          else buttons.current.delete(id);
                        }}
                        className={styles.answer}
                        aria-pressed={
                          confirmed && question.value === option.value
                        }
                        disabled={!canEdit || busy}
                        onClick={() => void answer(question, option.value)}
                      >
                        {option.label}
                      </button>
                    ))}
                  </div>
                  {stored && !confirmed ? (
                    <p className={styles.suggested}>
                      {`Suggested: ${stored.label}`}
                    </p>
                  ) : null}
                </div>
              );
            })}
          </div>
        );
      })}

      {suggested.length > 0 ? (
        <div className={styles.group} data-testid="leads-to-suggested">
          <h4 className={styles.heading}>Suggested</h4>
          <ul className={styles.list}>
            {suggested.map((link) => (
              <li key={link.id} className={styles.item}>
                <span className={styles.label}>{link.to.label}</span>
                <p className={styles.reason}>{link.reason}</p>
                <LinkTags link={link} />
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {waiting.length > 0 ? (
        <div className={styles.group} data-testid="leads-to-waiting">
          <h4 className={styles.heading}>Depends on an answer</h4>
          <ul className={styles.list}>
            {waiting.map((link) => (
              <li key={link.id} className={styles.item}>
                <span className={styles.label}>{link.to.label}</span>
                <p className={styles.small}>
                  {`Answer: ${waitedFor(link, questions)}`}
                </p>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {notRelevant > 0 ? (
        <p className={styles.quiet} data-testid="leads-to-not-relevant">
          {`${notRelevant} not relevant with these answers`}
        </p>
      ) : null}
    </section>
  );
}
