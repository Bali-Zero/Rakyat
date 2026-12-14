"use client";

/**
 * The period a practice is about, as lines under the subject line of the practice page: the live
 * claims the practice holds on a duty (monthly tax, the LKPM rounds, the annual tax), with the
 * writes the backend allows. The line never sends a company: the subject line chooses it.
 *
 * The line is an addition, not a gate: while the first read is in flight, when it fails, and when
 * its body is not the shape of the contract, nothing is drawn.
 *
 * Nothing outlives the line. `mounted` is true while it is mounted (again true after the
 * development double mount); after every await a line that is gone sets no state, says nothing
 * and sends nothing. `newest` numbers every request the line starts: a read that is not the
 * newest any more when it answers is dropped, so it never overwrites a later write, and a write
 * sets the state from its own answer.
 */

import Link from "next/link";
import {
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";
import { workDayOf } from "@/lib/format/work-day";
import {
  monthOfInstant,
  parsePracticePeriodsRead,
  periodLabel,
  periodOptions,
  practiceState,
  primaryDuty,
  type PeriodClaim,
  type PeriodDuty,
  type PracticePeriodsRead,
} from "@/lib/types/practice-periods";
import { showDay } from "./FilingCard";
import styles from "./PracticePeriodLine.module.css";

type Kind = "put" | "delete" | "patch";
const NOT_SAVED: Record<Kind, string> = {
  put: "The period was not saved. Try again.",
  delete: "The period was not released. Try again.",
  patch: "The filing was not saved. Try again.",
};
const COMPANY_HINT =
  "Choose the company this practice is about in the line above, then save again.";
const LIMIT = "Up to 20 receipts, 80 characters each.";
const NO_LONGER = "This service no longer covers this duty";
const CANCELLED = "Cancelled: another practice can take these periods";
/** The refusals that say what the line drew is out of date. */
const REREAD_CODES = [
  "practice_closed",
  "period_unit_mismatch",
  "duty_not_found",
  "type_not_claimer",
  "company_mismatch",
  "practice_cancelled",
  "claim_released",
];

interface Props {
  practiceId: number;
  status: string | null | undefined;
  createdAt: string | null | undefined;
  canEdit: boolean;
  cockpit: boolean;
}

interface Refusal {
  message: string;
  hint?: string;
  holder?: number;
  reread: boolean;
}

type Editor =
  | {
      mode: "claim";
      opener: string;
      offered: string[];
      dutyKey: string;
      period: string;
    }
  | {
      mode: "filing";
      opener: string;
      claimId: number;
      day: string;
      text: string;
    };

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isSentence(value: unknown): value is string {
  return typeof value === "string" && value.trim() !== "";
}

/** What the person is told: the sentence of the API when it sent one, else the generic one. */
function refusalOf(err: unknown, kind: Kind): Refusal {
  const generic = { message: NOT_SAVED[kind], reread: false };
  if (!(err instanceof ApiError)) return generic;
  const detail = (err.data as { detail?: unknown } | undefined)?.detail;
  if (
    err.status === 409 &&
    isPlainObject(detail) &&
    isSentence(detail.message)
  ) {
    const code = String(detail.code);
    const held = isPlainObject(detail.holder)
      ? detail.holder.practice_id
      : null;
    return {
      message: detail.message,
      // The holder is absent when the viewer may not see it: never a number made up.
      holder:
        code === "period_already_claimed" &&
        typeof held === "number" &&
        Number.isInteger(held) &&
        held > 0
          ? held
          : undefined,
      hint: code === "company_required" ? COMPANY_HINT : undefined,
      reread: REREAD_CODES.includes(code),
    };
  }
  if ((err.status === 403 || err.status === 404) && isSentence(detail)) {
    return { message: detail, reread: err.status === 404 };
  }
  return generic;
}

/** The receipts of a filing: one per non-blank line, trimmed. */
function receiptsOf(text: string): string[] {
  return text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line !== "");
}

const nameOf = (c: PeriodClaim) =>
  `${c.duty_label} · ${periodLabel(c.period_key)}`;

function claimText(c: PeriodClaim): string {
  let text = `${nameOf(c)} · ${c.company_name}`;
  if (c.discharged_on) {
    text += ` · filed ${showDay(c.discharged_on)}`;
    const n = c.discharge_references?.length ?? 0;
    if (n > 0) text += ` · ${n} receipt${n === 1 ? "" : "s"}`;
  }
  return text;
}

const byPeriod = (a: PeriodClaim, b: PeriodClaim) =>
  a.period_key.localeCompare(b.period_key);
const byDutyThenPeriod = (a: PeriodClaim, b: PeriodClaim) =>
  a.duty_key.localeCompare(b.duty_key) || byPeriod(a, b);

export function PracticePeriodLine({
  practiceId,
  status,
  createdAt,
  canEdit,
  cockpit,
}: Props) {
  const url = `/api/crm/practices/${practiceId}/periods`;
  const ids = useId();
  const [read, setRead] = useState<PracticePeriodsRead | null>(null);
  const [editor, setEditor] = useState<Editor | null>(null);
  const [refusal, setRefusal] = useState<Refusal | null>(null);
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const newest = useRef(0);
  const mounted = useRef(true);
  const lineRef = useRef<HTMLDivElement>(null);
  const controls = useRef(new Map<string, HTMLElement>());
  // Where the focus goes once the line is enabled and drawn again: the control the person
  // just used is gone or was disabled while the request ran. `force` is for an editor just opened.
  const focusNext = useRef<{
    key: string;
    force: boolean;
    keep: boolean;
    from: Element | null;
  } | null>(null);
  const editorRef = useRef<HTMLDivElement>(null);
  // `keep`: a closing gesture set it, so it waits while the focus rests in the editor that is about to leave.
  const target = (key: string, force: boolean, keep = false) => ({
    key,
    force,
    keep,
    from: document.activeElement,
  });
  const reg = (key: string) => (element: HTMLElement | null) => {
    if (element) controls.current.set(key, element);
    else controls.current.delete(key);
  };

  // A read that fails or has a wrong body draws nothing the first time; when the line is
  // read again after a refusal, it keeps what it shows.
  const load = useCallback(
    async (first: boolean) => {
      const mine = ++newest.current;
      let next: PracticePeriodsRead | null = null;
      try {
        next = parsePracticePeriodsRead(await api.get<unknown>(url));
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

  // Focus moves only when it is on nothing (or when an editor was just opened): never from where
  // the person has gone meanwhile. A target that is not drawn goes to the line's first button.
  useEffect(() => {
    const wanted = focusNext.current;
    if (busy || wanted === null) return;
    const active = document.activeElement;
    // Still in the editor where the gesture left it: it is about to leave, so the target waits for the render that removes it.
    if (
      !wanted.force &&
      wanted.keep &&
      active &&
      active !== document.body &&
      active === wanted.from &&
      editorRef.current?.contains(active)
    )
      return;
    focusNext.current = null;
    const element =
      controls.current.get(wanted.key) ??
      lineRef.current?.querySelector<HTMLElement>("button");
    if (wanted.force || !active || active === document.body) element?.focus();
  });

  if (read === null) return null;
  const { claims, duties } = read;
  const state = practiceState(status);
  const primary = primaryDuty(duties);
  const live = claims.filter((c) => c.live);
  const inDuties = (c: PeriodClaim) => duties.some((d) => d.key === c.duty_key);
  const mayWrite = canEdit && state === "open";
  if (live.length === 0 && (!primary || !mayWrite)) return null;

  const primaryClaims = live
    .filter((c) => c.duty_key === primary?.key || !inDuties(c))
    .sort(byPeriod);
  const alsoClaims = live
    .filter((c) => inDuties(c) && c.duty_key !== primary?.key)
    .sort(byDutyThenPeriod);
  const hasPrimary = live.some((c) => c.duty_key === primary?.key);
  const dataState = live.some((c) => c.discharged_on)
    ? "filed"
    : hasPrimary
      ? "set"
      : "unset";
  const today = workDayOf();
  const canSet = mayWrite && primary !== null && !hasPrimary;
  const canRound = mayWrite && primary?.unit === "quarter" && hasPrimary;
  const canAdd = mayWrite && duties.length > 1;
  const others = duties.filter((d) => d.key !== primary?.key);

  const ready =
    editor !== null &&
    canEdit &&
    (editor.mode === "filing" ? state !== "cancelled" : state === "open");
  const dutyOf = (e: Editor) =>
    e.mode === "claim"
      ? duties.find(
          (d) =>
            d.key ===
            (e.offered.includes(e.dutyKey) ? e.dutyKey : e.offered[0]),
        )
      : undefined;
  const optionsOf = (e: Editor, duty: PeriodDuty | undefined) =>
    duty
      ? periodOptions(
          duty.unit,
          today,
          e.opener === "set" ? monthOfInstant(createdAt) : null,
          live.filter((c) => c.duty_key === duty.key).map((c) => c.period_key),
        )
      : [];

  const openClaim = (opener: string, offered: PeriodDuty[]) => {
    const first = offered[0];
    const suggestion =
      opener === "set" && first?.unit === "month"
        ? (monthOfInstant(createdAt) ?? "")
        : "";
    setRefusal(null);
    focusNext.current = target("field", true);
    setEditor({
      mode: "claim",
      opener,
      offered: offered.map((d) => d.key),
      dutyKey: first?.key ?? "",
      period: suggestion,
    });
  };

  const openFiling = (c: PeriodClaim) => {
    setRefusal(null);
    focusNext.current = target("field", true);
    setEditor({
      mode: "filing",
      opener: `file-${c.id}`,
      claimId: c.id,
      day: c.discharged_on ?? today,
      text: (c.discharge_references ?? []).join("\n"),
    });
  };

  const cancel = () => {
    if (editor) focusNext.current = target(editor.opener, false, true);
    setRefusal(null);
    setEditor(null);
  };

  async function write(kind: Kind, claim?: PeriodClaim) {
    if (busyRef.current) return;
    let send: (() => Promise<unknown>) | null = null;
    let again = `save`;
    let from = "";
    if (kind === "delete" && claim) {
      send = () => api.delete<unknown>(`${url}/${claim.id}`);
      again = `release-${claim.id}`;
    } else if (editor?.mode === "claim") {
      const duty = dutyOf(editor);
      const key = optionsOf(editor, duty).includes(editor.period)
        ? editor.period
        : "";
      if (duty && key) {
        send = () =>
          api.put<unknown>(url, { duty_key: duty.key, period_key: key });
      }
      from = editor.opener;
    } else if (editor?.mode === "filing") {
      const lines = receiptsOf(editor.text);
      if (
        editor.day !== "" &&
        editor.day <= today &&
        lines.length <= 20 &&
        lines.every((l) => l.length <= 80)
      ) {
        const body = {
          discharged_on: editor.day,
          ...(lines.length > 0 ? { discharge_references: lines } : {}),
        };
        send = () => api.patch<unknown>(`${url}/${editor.claimId}`, body);
      }
      from = editor.opener;
    }
    if (!send) return;
    busyRef.current = true;
    setBusy(true);
    setRefusal(null);
    // The write increments the counter, so a read that started before it loses when it answers
    // later.
    newest.current += 1;
    const fail = (why: Refusal) => {
      focusNext.current = target(again, false);
      if (kind === "delete") toast.error(why.message);
      else setRefusal(why);
      if (why.reread) void load(false);
    };
    try {
      const raw = await send();
      if (!mounted.current) return;
      const next = parsePracticePeriodsRead(raw);
      if (next === null) {
        fail({ message: NOT_SAVED[kind], reread: true });
        return;
      }
      setRead(next);
      setEditor(null);
      focusNext.current = target(from, false, true);
      if (kind === "delete") {
        toast.success("Period released");
      } else if (kind === "patch") {
        toast.success("Filing recorded");
      } else {
        const wrote = editor?.mode === "claim" ? editor : null;
        const made = next.claims.find(
          (c) =>
            c.live &&
            c.duty_key ===
              (wrote?.offered.includes(wrote.dutyKey)
                ? wrote.dutyKey
                : wrote?.offered[0]) &&
            c.period_key === wrote?.period,
        );
        toast.success(
          "Period set",
          made ? { description: claimText(made) } : undefined,
        );
      }
    } catch (err) {
      if (!mounted.current) return;
      fail(refusalOf(err, kind));
    } finally {
      busyRef.current = false;
      if (mounted.current) setBusy(false);
    }
  }

  const button = (
    key: string,
    label: string,
    onClick: () => void,
    name?: string,
    primaryLook = false,
    disabled = false,
  ) => (
    <Button
      ref={reg(key)}
      size="sm"
      variant={primaryLook ? "default" : "outline"}
      className="shrink-0"
      disabled={busy || disabled}
      aria-label={name}
      onClick={onClick}
    >
      {label}
    </Button>
  );

  const claimView = (c: PeriodClaim) => {
    const orphan = !inDuties(c);
    return (
      <span className={styles.claim}>
        <span>{claimText(c)}</span>
        {orphan ? <span className={styles.note}>{NO_LONGER}</span> : null}
        {canEdit && c.unit === "quarter" && state !== "cancelled"
          ? button(
              `file-${c.id}`,
              c.discharged_on ? "Edit filing" : "Mark filed",
              () => openFiling(c),
              `${c.discharged_on ? "Edit filing" : "Mark filed"} ${nameOf(c)}`,
            )
          : null}
        {mayWrite
          ? button(
              `release-${c.id}`,
              "Release",
              () => void write("delete", c),
              `Release ${nameOf(c)}`,
            )
          : null}
      </span>
    );
  };

  const claimList = (list: PeriodClaim[]) =>
    list.length > 1 ? (
      <ul className={styles.claims}>
        {list.map((c) => (
          <li key={c.id}>{claimView(c)}</li>
        ))}
      </ul>
    ) : (
      list.map((c) => <span key={c.id}>{claimView(c)}</span>)
    );

  const editorView = () => {
    if (!editor || !ready) return null;
    const lines = editor.mode === "filing" ? receiptsOf(editor.text) : [];
    const tooMany = lines.length > 20 || lines.some((line) => line.length > 80);
    let valid = false;
    let fields: ReactNode;
    if (editor.mode === "claim") {
      const duty = dutyOf(editor);
      const options = optionsOf(editor, duty);
      const value = options.includes(editor.period) ? editor.period : "";
      valid = value !== "";
      const first = editor.offered.length > 1 ? "duty" : "period";
      fields = (
        <>
          {editor.offered.length > 1 ? (
            <>
              <label className={styles.field} htmlFor={`${ids}-duty`}>
                Duty
              </label>
              <select
                ref={first === "duty" ? reg("field") : undefined}
                id={`${ids}-duty`}
                className={styles.select}
                value={duty?.key ?? ""}
                disabled={busy}
                onChange={(e) =>
                  setEditor({ ...editor, dutyKey: e.target.value, period: "" })
                }
              >
                {editor.offered.map((key) => (
                  <option key={key} value={key}>
                    {duties.find((d) => d.key === key)?.label ?? key}
                  </option>
                ))}
              </select>
            </>
          ) : null}
          <label className={styles.field} htmlFor={`${ids}-period`}>
            Period
          </label>
          <select
            ref={first === "period" ? reg("field") : undefined}
            id={`${ids}-period`}
            className={styles.select}
            value={value}
            disabled={busy}
            onChange={(e) => setEditor({ ...editor, period: e.target.value })}
          >
            <option value="">Choose a period</option>
            {options.map((key) => (
              <option key={key} value={key}>
                {periodLabel(key)}
              </option>
            ))}
          </select>
        </>
      );
    } else {
      valid = editor.day !== "" && editor.day <= today && !tooMany;
      fields = (
        <>
          <label className={styles.field} htmlFor={`${ids}-day`}>
            Date filed
          </label>
          <input
            ref={reg("field")}
            id={`${ids}-day`}
            type="date"
            className={styles.select}
            required
            max={today}
            value={editor.day}
            disabled={busy}
            onChange={(e) => setEditor({ ...editor, day: e.target.value })}
          />
          <label className={styles.field} htmlFor={`${ids}-receipts`}>
            Receipts (optional)
          </label>
          <textarea
            id={`${ids}-receipts`}
            className={styles.textarea}
            rows={3}
            value={editor.text}
            disabled={busy}
            aria-describedby={`${ids}-hint`}
            onChange={(e) => setEditor({ ...editor, text: e.target.value })}
          />
          <p id={`${ids}-hint`} className={styles.hint}>
            One per line{tooMany ? `. ${LIMIT}` : ""}
          </p>
        </>
      );
    }
    return (
      <div
        ref={editorRef}
        className={styles.editor}
        onKeyDown={(e) => {
          if (e.key === "Escape" && !busy) cancel();
        }}
      >
        {fields}
        {button(
          "save",
          "Save",
          () => void write(editor.mode === "claim" ? "put" : "patch"),
          undefined,
          true,
          !valid,
        )}
        {button("cancel", "Cancel", cancel)}
        {refusal ? (
          <p role="alert" className={styles.alert}>
            {refusal.message}
            {refusal.hint ? <span> {refusal.hint}</span> : null}
            {refusal.holder ? (
              <>
                {" "}
                <Link href={`/process/${refusal.holder}`}>
                  Held by practice #{refusal.holder}
                </Link>
              </>
            ) : null}
          </p>
        ) : null}
      </div>
    );
  };

  return (
    <div
      ref={lineRef}
      className={cockpit ? `${styles.line} ${styles.cockpit}` : styles.line}
      data-testid="practice-period-line"
      data-state={dataState}
    >
      <div className={styles.row}>
        <div className={styles.text}>
          <span className={styles.label}>Period: </span>
          {primary && !hasPrimary ? <span>not set </span> : null}
          {claimList(primaryClaims)}
        </div>
        {canSet && primary
          ? button("set", "Set period", () => openClaim("set", [primary]))
          : null}
        {canRound && primary
          ? button("round", "Add a round", () => openClaim("round", [primary]))
          : null}
      </div>
      {duties.length > 1 && (alsoClaims.length > 0 || canAdd) ? (
        <div className={styles.row}>
          <div className={styles.text}>
            <span className={styles.label}>Also covers: </span>
            {alsoClaims.length === 0 ? (
              <span>none</span>
            ) : (
              claimList(alsoClaims)
            )}
          </div>
          {canAdd ? button("add", "Add", () => openClaim("add", others)) : null}
        </div>
      ) : null}
      {state === "cancelled" ? (
        <p className={styles.note}>{CANCELLED}</p>
      ) : null}
      {editorView()}
    </div>
  );
}
