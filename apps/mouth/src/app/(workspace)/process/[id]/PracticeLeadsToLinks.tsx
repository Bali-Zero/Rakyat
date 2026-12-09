"use client";

/**
 * The rows of the block "What this leads to": Suggested, Depends on an answer and Set aside, with
 * the two actions of a link and the small form of "Not needed". Presentational: it receives the
 * links, the flags and the callbacks, and owns only which form is open and its text. Every write
 * is the block's (`PracticeLeadsTo.tsx`).
 */

import Link from "next/link";
import { useEffect, useId, useRef, useState } from "react";
import { formatDate } from "@/lib/format/date";
import type {
  LeadsToDecision,
  LeadsToLink,
  LeadsToQuestion,
} from "@/lib/types/practice-leads-to";
import {
  newOpenForm,
  OpenedGroup,
  OpenForm,
  openRequestOf,
  type LinkControls,
  type OpenedRow,
  type OpenFormState,
  type OpenRequest,
} from "./PracticeLeadsToOpen";
import styles from "./PracticeLeadsTo.module.css";

const EVERY = {
  year: "Every year",
  quarter: "Every quarter",
  month: "Every month",
};

const DATE_OPTIONS: Intl.DateTimeFormatOptions = {
  year: "numeric",
  month: "long",
  day: "numeric",
};

const REASON_MAX = 500;

type FormState =
  | { kind: "not_needed"; id: number; epoch: number; text: string }
  | { kind: "open"; id: number; epoch: number; state: OpenFormState };

export type SetAsideLink = LeadsToLink & { decision: LeadsToDecision };

/** A link with a decision that still applies or waits: it is drawn in "Set aside". */
export function isSetAside(link: LeadsToLink): link is SetAsideLink {
  return link.decision !== null && link.applies !== "no";
}

export type { LinkControls };

interface Props {
  suggested: LeadsToLink[];
  waiting: LeadsToLink[];
  setAside: SetAsideLink[];
  opened: OpenedRow[];
  /** Bumped by the block when an opening was saved: every form opened before is closed. */
  epoch: number;
  questions: LeadsToQuestion[];
  /** The caller may decide and the practice is open. */
  actions: boolean;
  busy: boolean;
  controls: LinkControls;
  onOpen: (link: LeadsToLink, request: OpenRequest) => void;
  onLater: (link: LeadsToLink) => void;
  onNotNeeded: (link: LeadsToLink, reason: string) => void;
  onBringBack: (link: SetAsideLink) => void;
}

function waitedFor(link: LeadsToLink, questions: LeadsToQuestion[]): string {
  const key = link.waits_for[0];
  if (key === undefined) return "";
  return questions.find((q) => q.key === key)?.question ?? key;
}

function LinkTags({ link }: { link: LeadsToLink }) {
  const covered =
    link.one_per === "period" ? (link.periods?.covered_periods ?? []) : [];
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
      {covered.length > 0 ? (
        <p className={styles.small}>
          {"Covered: "}
          {covered.map(({ period_key: key, held_by: by }, i) => (
            <span key={key}>
              {i > 0 ? ", " : null}
              {`${key} (`}
              {"practice_id" in by ? (
                <Link
                  href={`/process/${by.practice_id}`}
                  className={styles.practiceLink}
                >
                  {`practice #${by.practice_id}`}
                </Link>
              ) : (
                "another practice"
              )}
              {")"}
            </span>
          ))}
        </p>
      ) : null}
      <span className={styles.tag}>
        {link.source === "official" ? "Regulation" : "Our practice"}
      </span>
    </>
  );
}

interface FormProps {
  id: number;
  text: string;
  busy: boolean;
  controls: LinkControls;
  onText: (text: string) => void;
  onSave: () => void;
  onCancel: () => void;
  /** True once, for the form the person has just asked for: only then does it take the focus. */
  takeFocus: () => boolean;
}

function NotNeededForm({
  id,
  text,
  busy,
  controls,
  onText,
  onSave,
  onCancel,
  takeFocus,
}: FormProps) {
  const areaId = useId();
  const area = useRef<HTMLTextAreaElement>(null);
  // The question is put once, at the mount; a form drawn again finds the answer "no".
  const asked = useRef(takeFocus);
  useEffect(() => {
    if (asked.current()) area.current?.focus();
  }, []);
  return (
    <div className={styles.form} data-testid="leads-to-form">
      <label htmlFor={areaId} className={styles.formLabel}>
        Why is it not needed?
      </label>
      <textarea
        id={areaId}
        ref={area}
        className={styles.textarea}
        value={text}
        maxLength={REASON_MAX}
        rows={3}
        disabled={busy}
        onChange={(event) => onText(event.target.value)}
        onKeyDown={(event) => {
          if (event.key !== "Escape") return;
          event.preventDefault();
          event.stopPropagation();
          onCancel();
        }}
      />
      <div className={styles.actions}>
        <button
          type="button"
          ref={(element) => controls.register(`save:${id}`, element)}
          className={styles.action}
          disabled={busy || text.trim() === ""}
          onClick={onSave}
        >
          Save
        </button>
        <button
          type="button"
          className={styles.action}
          disabled={busy}
          onClick={onCancel}
        >
          Cancel
        </button>
      </div>
    </div>
  );
}

export function PracticeLeadsToLinks({
  suggested,
  waiting,
  setAside,
  opened,
  epoch,
  questions,
  actions,
  busy,
  controls,
  onOpen,
  onLater,
  onNotNeeded,
  onBringBack,
}: Props) {
  const idBase = useId();
  const [form, setForm] = useState<FormState | null>(null);
  // The form the person has just asked for: its first control takes the focus once, when it is
  // first drawn. Set by the press, read and cleared by the mount effect that follows it.
  const opening = useRef<number | null>(null);
  const openingOpen = useRef<number | null>(null);
  const rowIds = actions ? [...suggested, ...waiting].map((l) => l.id) : [];
  const suggestedIds = actions
    ? suggested.filter((l) => l.to.types.length > 0).map((l) => l.id)
    : [];
  // A form whose row is no longer drawn with its actions, or that was opened before the last
  // opening was saved, is gone, its state included. The "Open" form lives on a row of
  // "Suggested" that draws "Open"; a link whose group has no type draws none. The
  // "Not needed" form follows its row to "Depends on an answer".
  const open =
    form !== null &&
    form.epoch === epoch &&
    (form.kind === "open" ? suggestedIds : rowIds).includes(form.id)
      ? form
      : null;
  if (form !== null && open === null) setForm(null);

  const labelId = (link: LeadsToLink) => `${idBase}-link-${link.id}`;

  const closeForm = (link: LeadsToLink) => {
    setForm(null);
    controls.focusOn(`notneeded:${link.id}`);
  };

  const closeOpenForm = (link: LeadsToLink) => {
    setForm(null);
    controls.focusOn(`open:${link.id}`);
  };

  const actionsOf = (link: LeadsToLink, withOpen = false) => {
    if (!actions) return null;
    const isOpen = open?.kind === "not_needed" && open.id === link.id;
    const isOpening = open?.kind === "open" && open.id === link.id;
    return (
      <>
        <div className={styles.actions}>
          {withOpen && link.to.types.length > 0 ? (
            <button
              type="button"
              ref={(element) => controls.register(`open:${link.id}`, element)}
              className={styles.action}
              aria-describedby={labelId(link)}
              aria-expanded={isOpening}
              disabled={busy}
              onClick={() => {
                if (!isOpening) {
                  openingOpen.current = link.id;
                  setForm({
                    kind: "open",
                    id: link.id,
                    epoch,
                    state: newOpenForm(),
                  });
                }
              }}
            >
              Open
            </button>
          ) : null}
          <button
            type="button"
            ref={(element) => controls.register(`later:${link.id}`, element)}
            className={styles.action}
            aria-describedby={labelId(link)}
            disabled={busy}
            onClick={() => onLater(link)}
          >
            Later
          </button>
          <button
            type="button"
            ref={(element) =>
              controls.register(`notneeded:${link.id}`, element)
            }
            className={styles.action}
            aria-describedby={labelId(link)}
            aria-expanded={isOpen}
            disabled={busy}
            onClick={() => {
              if (isOpen) return;
              opening.current = link.id;
              setForm({ kind: "not_needed", id: link.id, epoch, text: "" });
            }}
          >
            Not needed
          </button>
        </div>
        {isOpen ? (
          <NotNeededForm
            id={link.id}
            text={open.text}
            busy={busy}
            controls={controls}
            onText={(text) =>
              setForm({ kind: "not_needed", id: link.id, epoch, text })
            }
            onSave={() => onNotNeeded(link, open.text.trim())}
            onCancel={() => closeForm(link)}
            takeFocus={() => {
              const mine = opening.current === link.id;
              if (mine) opening.current = null;
              return mine;
            }}
          />
        ) : null}
        {isOpening ? (
          <OpenForm
            link={link}
            state={open.state}
            busy={busy}
            controls={controls}
            onChange={(patch) =>
              setForm({
                kind: "open",
                id: link.id,
                epoch,
                state: { ...open.state, ...patch },
              })
            }
            onSubmit={() => {
              const request = openRequestOf(link, open.state);
              if (request !== null) onOpen(link, request);
            }}
            onCancel={() => closeOpenForm(link)}
            takeFocus={() => {
              const mine = openingOpen.current === link.id;
              if (mine) openingOpen.current = null;
              return mine;
            }}
          />
        ) : null}
      </>
    );
  };

  return (
    <>
      {suggested.length > 0 ? (
        <div className={styles.group} data-testid="leads-to-suggested">
          <h4 className={styles.heading}>Suggested</h4>
          <ul className={styles.list}>
            {suggested.map((link) => (
              <li key={link.id} className={styles.item}>
                <span
                  id={actions ? labelId(link) : undefined}
                  className={styles.label}
                >
                  {link.to.label}
                </span>
                <p className={styles.reason}>{link.reason}</p>
                <LinkTags link={link} />
                {actionsOf(link, true)}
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
                <span
                  id={actions ? labelId(link) : undefined}
                  className={styles.label}
                >
                  {link.to.label}
                </span>
                <p className={styles.small}>
                  {`Answer: ${waitedFor(link, questions)}`}
                </p>
                {actionsOf(link)}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <OpenedGroup rows={opened} controls={controls} />

      {setAside.length > 0 ? (
        <div className={styles.group} data-testid="leads-to-set-aside">
          <h4 className={styles.heading}>Set aside</h4>
          <ul className={styles.list}>
            {setAside.map((link) => {
              const { decision } = link;
              const who = [
                decision.decided_by,
                formatDate(decision.decided_at, "en", DATE_OPTIONS),
              ]
                .filter((part) => part !== "")
                .join(", ");
              return (
                <li key={link.id} className={styles.item}>
                  <span
                    id={actions ? labelId(link) : undefined}
                    className={styles.label}
                  >
                    {link.to.label}
                  </span>
                  <p className={styles.reason}>
                    {decision.state === "later"
                      ? "Later"
                      : decision.reason
                        ? `Not needed: ${decision.reason}`
                        : "Not needed"}
                  </p>
                  {who !== "" ? <p className={styles.small}>{who}</p> : null}
                  {actions ? (
                    <div className={styles.actions}>
                      <button
                        type="button"
                        ref={(element) =>
                          controls.register(`back:${link.id}`, element)
                        }
                        className={styles.action}
                        aria-describedby={labelId(link)}
                        disabled={busy}
                        onClick={() => onBringBack(link)}
                      >
                        Bring back
                      </button>
                    </div>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </div>
      ) : null}
    </>
  );
}
