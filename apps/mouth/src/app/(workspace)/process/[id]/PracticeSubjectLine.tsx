"use client";

/**
 * The company the practice is about, as one line under the group strip of the practice page.
 * It is not the company the invoice is addressed to: that one is set elsewhere.
 *
 * The line is an addition, not a gate: while the read is in flight, when it fails, and when its
 * body is not the shape of the contract, nothing is drawn.
 *
 * Nothing outlives the line. `mounted` is true while it is mounted (again true after the
 * development double mount); after every await a line that is gone sets no state, says nothing
 * and sends nothing. `newest` numbers every request the line starts. A read that is not the
 * newest request any more when it answers is dropped, so a read that answers after a later write
 * started does not overwrite it; a write sets the state from its own answer.
 */

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";
import {
  parsePracticeSubjectRead,
  type PracticeSubjectRead,
} from "@/lib/types/practice-subject";
import styles from "./PracticeSubjectLine.module.css";

const NOT_SAVED = "The company was not saved. Try again.";
const HINT =
  "The company this practice is for. The invoice company is set separately.";
/** The refusals that say the list of candidates the person chose from is out of date. */
const STALE_CODES = ["company_not_linked", "company_not_found"];

type FocusTarget = "select" | "change" | "save" | "remove";

interface Props {
  practiceId: number;
  canEdit: boolean;
  cockpit: boolean;
}

interface Refusal {
  message: string;
  reread: boolean;
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isSentence(value: unknown): value is string {
  return typeof value === "string" && value.trim() !== "";
}

/** What the person is told: the sentence of the API when it sent one, else the generic one. */
function refusalOf(err: unknown): Refusal {
  const generic = { message: NOT_SAVED, reread: false };
  if (!(err instanceof ApiError)) return generic;
  const detail = (err.data as { detail?: unknown } | undefined)?.detail;
  if (
    err.status === 409 &&
    isPlainObject(detail) &&
    isSentence(detail.message)
  ) {
    return {
      message: detail.message,
      reread: STALE_CODES.includes(String(detail.code)),
    };
  }
  if ((err.status === 403 || err.status === 404) && isSentence(detail)) {
    return { message: detail, reread: false };
  }
  return generic;
}

function stateOf(subject: PracticeSubjectRead["subject"]) {
  if (subject === null) return "unset";
  return subject.linked ? "set" : "unlinked";
}

export function PracticeSubjectLine({ practiceId, canEdit, cockpit }: Props) {
  const url = `/api/crm/practices/${practiceId}/subject-company`;
  const selectId = useId();
  const [read, setRead] = useState<PracticeSubjectRead | null>(null);
  const [editing, setEditing] = useState(false);
  const [choice, setChoice] = useState("");
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const newest = useRef(0);
  const mounted = useRef(true);
  // Where the focus goes once the line is enabled and drawn again: the control the person
  // just used is gone or was disabled while the request ran.
  const focusNext = useRef<FocusTarget | null>(null);
  const targets = {
    select: useRef<HTMLSelectElement>(null),
    change: useRef<HTMLButtonElement>(null),
    save: useRef<HTMLButtonElement>(null),
    remove: useRef<HTMLButtonElement>(null),
  };

  // A read that fails or has a wrong body draws nothing the first time; when the line is
  // read again after a refusal, it keeps what it shows.
  const load = useCallback(
    async (first: boolean) => {
      const mine = ++newest.current;
      let next: PracticeSubjectRead | null = null;
      try {
        next = parsePracticeSubjectRead(await api.get<unknown>(url));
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

  // Focus moves only when it is on nothing: never from where the person has gone meanwhile.
  // A target that is not drawn (the line is gone) gets nothing.
  useEffect(() => {
    if (busy || focusNext.current === null) return;
    const element = targets[focusNext.current].current;
    focusNext.current = null;
    const active = document.activeElement;
    if (!active || active === document.body) element?.focus();
  });

  if (read === null) return null;
  const { subject, candidates } = read;
  if (subject === null && (candidates.length === 0 || !canEdit)) return null;

  const state = stateOf(subject);
  const editorOpen = canEdit && (subject === null || editing);
  // A choice that is no longer among the candidates (the list was read again) is the placeholder.
  const value = candidates.some((c) => String(c.company_id) === choice)
    ? choice
    : "";
  const unchanged = subject !== null && value === String(subject.company_id);

  const open = () => {
    const current = subject
      ? candidates.find((c) => c.company_id === subject.company_id)
      : undefined;
    setChoice(current ? String(current.company_id) : "");
    focusNext.current = "select";
    setEditing(true);
  };

  const close = (next: FocusTarget | null) => {
    focusNext.current = next;
    setEditing(false);
    setChoice("");
  };

  async function run(kind: "save" | "remove") {
    if (busyRef.current) return;
    if (kind === "save" && value === "") return;
    busyRef.current = true;
    setBusy(true);
    // The write increments the counter, so a read that started before it loses when it answers
    // later.
    newest.current += 1;
    try {
      const raw =
        kind === "save"
          ? await api.put<unknown>(url, { company_id: Number(value) })
          : await api.delete<unknown>(url);
      if (!mounted.current) return;
      const next = parsePracticeSubjectRead(raw);
      if (next === null) {
        focusNext.current = kind;
        toast.error(NOT_SAVED);
        return;
      }
      setRead(next);
      close(kind === "save" ? "change" : "select");
      if (kind === "save") {
        toast.success(
          "Subject company set",
          next.subject ? { description: next.subject.company_name } : undefined,
        );
      } else {
        toast.success("Subject company removed");
      }
    } catch (err) {
      if (!mounted.current) return;
      const refusal = refusalOf(err);
      focusNext.current = kind;
      toast.error(refusal.message);
      if (refusal.reread) void load(false);
    } finally {
      busyRef.current = false;
      if (mounted.current) setBusy(false);
    }
  }

  return (
    <div
      className={cockpit ? `${styles.line} ${styles.cockpit}` : styles.line}
      data-testid="practice-subject-line"
      data-state={state}
    >
      <div className={styles.row}>
        <div className={styles.text}>
          <span className={styles.label}>About company: </span>
          <span>{subject ? subject.company_name : "not set"}</span>
          {subject && !subject.linked ? (
            <span className={styles.note}>No longer linked to this client</span>
          ) : null}
        </div>
        {canEdit && subject && !editing ? (
          <Button
            ref={targets.change}
            size="sm"
            variant="outline"
            className="shrink-0"
            disabled={busy}
            onClick={open}
          >
            Change
          </Button>
        ) : null}
      </div>
      {editorOpen ? (
        <div className={styles.editor}>
          <label className={styles.field} htmlFor={selectId}>
            Company this practice is about
          </label>
          <select
            ref={targets.select}
            id={selectId}
            className={styles.select}
            value={value}
            disabled={busy}
            onChange={(event) => setChoice(event.target.value)}
          >
            <option value="">Choose a company</option>
            {candidates.map((c) => (
              <option key={c.company_id} value={String(c.company_id)}>
                {c.company_name}
              </option>
            ))}
          </select>
          <Button
            ref={targets.save}
            size="sm"
            className="shrink-0"
            disabled={busy || value === "" || unchanged}
            onClick={() => void run("save")}
          >
            Save
          </Button>
          {subject ? (
            <>
              <Button
                size="sm"
                variant="outline"
                className="shrink-0"
                disabled={busy}
                onClick={() => close("change")}
              >
                Cancel
              </Button>
              <Button
                ref={targets.remove}
                size="sm"
                variant="outline"
                className="shrink-0"
                disabled={busy}
                onClick={() => void run("remove")}
              >
                Remove
              </Button>
            </>
          ) : null}
          <p className={styles.hint}>{HINT}</p>
        </div>
      ) : null}
    </div>
  );
}
