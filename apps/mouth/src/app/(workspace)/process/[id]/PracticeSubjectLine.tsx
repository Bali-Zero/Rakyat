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
 * started does not overwrite it; a write sets the state from its own answer, or from a new
 * read when the server accepted it and that answer cannot be read.
 */

import Link from "next/link";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";
import { practiceState } from "@/lib/types/practice-periods";
import {
  parsePracticeSubjectRead,
  subjectCaseOf,
  type PracticeSubjectRead,
  type SubjectCase,
} from "@/lib/types/practice-subject";
import styles from "./PracticeSubjectLine.module.css";

const NOT_SAVED = "The company was not saved. Try again.";
const UNREADABLE = "The answer could not be read. Reload the page.";
const HINT =
  "The company this practice is for. The invoice company is set separately.";
const SETUP_HINT =
  "Choose it only once the company being created has its record. The invoice company is set separately.";
/** The refusals that say the list of candidates the person chose from is out of date. */
const STALE_CODES = ["company_not_linked", "company_not_found"];

type FocusTarget = "select" | "change" | "save" | "remove" | "confirm";

/**
 * The category, type code, status and client of the practice decide what is drawn while no
 * subject is set. Without them the line is today's line.
 */
interface Props {
  practiceId: number;
  canEdit: boolean;
  cockpit: boolean;
  category?: string | null;
  typeCode?: string | null;
  status?: string | null;
  clientId?: number | null;
  /** Called once after each write the API accepted (set, change, remove): never on a read, a refusal or after unmount. */
  onSubjectChange?: () => void;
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

function stateOf(
  subject: PracticeSubjectRead["subject"],
  unsetCase: SubjectCase,
) {
  if (subject !== null) return subject.linked ? "set" : "unlinked";
  if (unsetCase === "proposed") return "proposed";
  if (unsetCase === "being-created") return "being-created";
  return "unset";
}

export function PracticeSubjectLine({
  practiceId,
  canEdit,
  cockpit,
  category,
  typeCode,
  status,
  clientId,
  onSubjectChange,
}: Props) {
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
  // Where the focus was when the target was asked for.
  const focusFrom = useRef<Element | null>(null);
  const editorRef = useRef<HTMLDivElement>(null);
  // `keep`: a closing gesture set it, so it waits while the focus rests in the editor that is about to leave.
  const keepFocus = useRef(false);
  const ask = (target: FocusTarget | null, keep = false) => {
    focusNext.current = target;
    keepFocus.current = keep;
    focusFrom.current = document.activeElement;
  };
  const targets = {
    select: useRef<HTMLSelectElement>(null),
    change: useRef<HTMLButtonElement>(null),
    save: useRef<HTMLButtonElement>(null),
    remove: useRef<HTMLButtonElement>(null),
    confirm: useRef<HTMLButtonElement>(null),
  };
  const open = practiceState(status) === "open";
  const caseOf = (candidates: number) =>
    subjectCaseOf({ category, typeCode, open, candidates });

  // A read that fails or has a wrong body draws nothing the first time; when the line is
  // read again after a refusal, it keeps what it shows. It answers `undefined`, not `null`,
  // when a newer request replaced it: that is not a failure to read.
  const load = useCallback(
    async (first: boolean) => {
      const mine = ++newest.current;
      let next: PracticeSubjectRead | null = null;
      try {
        next = parsePracticeSubjectRead(await api.get<unknown>(url));
      } catch {
        next = null;
      }
      if (!mounted.current) return null;
      if (mine !== newest.current) return undefined;
      if (first || next !== null) setRead(next);
      return next;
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
    const wanted = focusNext.current;
    const active = document.activeElement;
    // Still in the editor where the gesture left it: it is about to leave, so the target waits for the render that removes it.
    if (
      keepFocus.current &&
      active &&
      active !== document.body &&
      active === focusFrom.current &&
      editorRef.current?.contains(active)
    )
      return;
    // A refused Confirm whose new list proposes nothing: the control that took its place.
    const element =
      targets[wanted].current ??
      (wanted === "confirm"
        ? (targets.select.current ?? targets.change.current)
        : null);
    focusNext.current = null;
    if (!active || active === document.body) element?.focus();
  });

  if (read === null) return null;
  const { subject, candidates } = read;
  const unsetCase = subject === null ? caseOf(candidates.length) : "plain";
  if (
    subject === null &&
    (!canEdit || (candidates.length === 0 && unsetCase !== "being-created"))
  ) {
    return null;
  }

  const state = stateOf(subject, unsetCase);
  const proposed = unsetCase === "proposed";
  const beingCreated = unsetCase === "being-created";
  const editorOpen =
    canEdit &&
    (subject === null || editing) &&
    !proposed &&
    !(beingCreated && candidates.length === 0);
  // A choice that is no longer among the candidates (the list was read again) is the placeholder.
  const value = candidates.some((c) => String(c.company_id) === choice)
    ? choice
    : "";
  const unchanged = subject !== null && value === String(subject.company_id);

  const openEditor = () => {
    const current = subject
      ? candidates.find((c) => c.company_id === subject.company_id)
      : undefined;
    setChoice(current ? String(current.company_id) : "");
    ask("select");
    setEditing(true);
  };

  // `leaving`: the editor goes with this render, so the target waits for it.
  const close = (next: FocusTarget | null, leaving = true) => {
    ask(next, leaving);
    setEditing(false);
    setChoice("");
  };

  const changed = () => {
    try {
      onSubjectChange?.();
    } catch {
      // A throwing listener must not make an accepted write read as a refused one.
    }
  };

  async function run(kind: "save" | "remove" | "confirm") {
    if (busyRef.current) return;
    if (kind === "save" && value === "") return;
    if (kind === "confirm" && candidates.length !== 1) return;
    busyRef.current = true;
    setBusy(true);
    // The write takes a number, so a read that started before it loses when it answers later,
    // and an answer that finds a newer number belongs to another practice.
    const mine = ++newest.current;
    try {
      const asked =
        kind === "remove"
          ? null
          : kind === "confirm"
            ? candidates[0].company_id
            : Number(value);
      let raw: unknown = null;
      try {
        raw =
          asked === null
            ? await api.delete<unknown>(url)
            : await api.put<unknown>(url, { company_id: asked });
      } catch (err) {
        // The client throws this only for an accepted response whose body is not JSON.
        if (!(err instanceof SyntaxError)) throw err;
      }
      if (!mounted.current || newest.current !== mine) return;
      let next = parsePracticeSubjectRead(raw);
      let done = true;
      if (next !== null) {
        setRead(next);
      } else {
        const again = await load(false);
        if (!mounted.current || again === undefined) return;
        if (again === null) {
          ask(kind);
          toast(UNREADABLE);
          changed();
          return;
        }
        next = again;
        done = (next.subject?.company_id ?? null) === asked;
      }
      // With no subject left, the focus goes to the proposal's Confirm or to the select.
      const proposal = caseOf(next.candidates.length) === "proposed";
      // The editor stays open when neither a subject nor a proposal takes its place.
      close(
        next.subject ? "change" : proposal ? "confirm" : "select",
        next.subject !== null || proposal,
      );
      if (done && asked !== null) {
        toast.success(
          "Subject company set",
          next.subject ? { description: next.subject.company_name } : undefined,
        );
      } else if (done) {
        toast.success("Subject company removed");
      }
      changed();
    } catch (err) {
      if (!mounted.current) return;
      const refusal = refusalOf(err);
      toast.error(refusal.message);
      // The refusal is said; what follows belongs to the practice the write was for.
      if (newest.current !== mine) return;
      ask(kind);
      // A new list may take Confirm away: the focus is placed once that list is in.
      if (refusal.reread && kind === "confirm") await load(false);
      else if (refusal.reread) void load(false);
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
          {beingCreated && subject === null ? (
            <>
              <span>
                being created. It becomes the subject once its record exists.
              </span>
              {clientId ? (
                <Link
                  className={`${styles.note} ${styles.link}`}
                  href={`/clients/${clientId}`}
                >
                  Open the client page
                </Link>
              ) : null}
            </>
          ) : (
            <span>
              {subject
                ? subject.company_name
                : proposed
                  ? candidates[0].company_name
                  : unsetCase === "choose"
                    ? "choose the company"
                    : "not set"}
            </span>
          )}
          {proposed ? (
            <span className={styles.note}>from the client&apos;s links</span>
          ) : null}
          {subject && !subject.linked ? (
            <span className={styles.note}>No longer linked to this client</span>
          ) : null}
        </div>
        {canEdit && proposed ? (
          <Button
            ref={targets.confirm}
            size="sm"
            className="shrink-0"
            disabled={busy}
            onClick={() => void run("confirm")}
          >
            Confirm
          </Button>
        ) : null}
        {canEdit && subject && !editing ? (
          <Button
            ref={targets.change}
            size="sm"
            variant="outline"
            className="shrink-0"
            disabled={busy}
            onClick={openEditor}
          >
            Change
          </Button>
        ) : null}
      </div>
      {editorOpen ? (
        <div ref={editorRef} className={styles.editor}>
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
          <p className={styles.hint}>{beingCreated ? SETUP_HINT : HINT}</p>
        </div>
      ) : null}
    </div>
  );
}
