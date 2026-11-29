import { useEffect, useRef, useState } from "react";
import type { PracticeTurn } from "@/lib/types/practice-summary";
import type { PracticeStepKey, PracticeStepState } from "./practice-steps";
import { PracticeTurnStrip } from "./PracticeTurnStrip";
import styles from "./PracticeCockpitHeader.module.css";

export interface PracticeHeaderStage {
  since: string | null;
  days: number | null;
}

export interface PracticeCockpitHeaderProps {
  title: string;
  practiceId: number;
  clientId: number;
  clientName?: string;
  ownerName?: string;
  stage: PracticeHeaderStage | null;
  offTrackLabel: string | null;
  steps: PracticeStepState[];
  turn: PracticeTurn | null;
  canEdit: boolean;
  onBack: () => void;
  onEdit: () => void;
  onJump: (key: PracticeStepKey) => void;
  onCopyLink: () => void;
  onDelete: () => void;
}

const MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

// Day and short month as the viewer's clock reads them; the year only when it
// is not the current one. Null for a date that does not parse.
function shortDate(value: string | null | undefined): string | null {
  if (!value) return null;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  const text = `${date.getDate()} ${MONTHS[date.getMonth()]}`;
  return date.getFullYear() === new Date().getFullYear()
    ? text
    : `${text} ${date.getFullYear()}`;
}

function ageLabel(days: number): string {
  const whole = Math.floor(days);
  if (whole >= 30) return `${Math.floor(whole / 30)}mo in status`;
  if (whole >= 7) return `${Math.floor(whole / 7)}w in status`;
  return `${whole}d in status`;
}

export function PracticeCockpitHeader({
  title,
  practiceId,
  clientId,
  clientName,
  ownerName,
  stage,
  offTrackLabel,
  steps,
  turn,
  canEdit,
  onBack,
  onEdit,
  onJump,
  onCopyLink,
  onDelete,
}: PracticeCockpitHeaderProps) {
  const [optionsOpen, setOptionsOpen] = useState(false);
  const optionsRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!optionsOpen) return;
    const onMouseDown = (event: MouseEvent) => {
      if (
        optionsRef.current &&
        !optionsRef.current.contains(event.target as Node)
      ) {
        setOptionsOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOptionsOpen(false);
        triggerRef.current?.focus();
      }
    };
    document.addEventListener("mousedown", onMouseDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onMouseDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [optionsOpen]);

  const choose = (action: () => void) => {
    setOptionsOpen(false);
    action();
  };

  const showAge =
    !!stage &&
    typeof stage.days === "number" &&
    Number.isFinite(stage.days) &&
    stage.days >= 1;
  const stageSince = shortDate(stage?.since);

  return (
    <header
      className={styles.root}
      data-testid="practice-cockpit-header"
      data-turn-attached={turn ? "true" : "false"}
    >
      <div className={styles.titleBand}>
        <div className={styles.titleColumn}>
          <div className={styles.titleRow}>
            <button
              type="button"
              className={styles.back}
              aria-label="Back"
              onClick={onBack}
            >
              <span aria-hidden="true">←</span>
            </button>
            <h1 className={styles.title}>
              {title} <span className={styles.tag}>#{practiceId}</span>
            </h1>
          </div>
          <p className={styles.sub}>
            Client{" "}
            {clientName ? (
              <>
                <b>{clientName}</b> (#{clientId})
              </>
            ) : (
              <b>#{clientId}</b>
            )}{" "}
            ·{" "}
            {ownerName ? (
              <>
                Owner <b>{ownerName}</b>
              </>
            ) : (
              "No owner"
            )}
            {offTrackLabel && (
              <span className={styles.pill} data-testid="status-pill">
                {offTrackLabel}
              </span>
            )}
            {showAge && (
              <span
                className={styles.pill}
                data-testid="stage-age-pill"
                title={
                  stage?.since && stageSince ? `Since ${stageSince}` : undefined
                }
              >
                {ageLabel(stage.days as number)}
              </span>
            )}
          </p>
        </div>
        <div className={styles.actions}>
          {canEdit && (
            <button type="button" className={styles.control} onClick={onEdit}>
              Edit
            </button>
          )}
          <div className={styles.options} ref={optionsRef}>
            <button
              type="button"
              ref={triggerRef}
              className={styles.control}
              aria-label="More options"
              aria-expanded={optionsOpen}
              onClick={() => setOptionsOpen((open) => !open)}
            >
              <span aria-hidden="true">⋯</span>
            </button>
            {optionsOpen && (
              <div className={styles.optionsGroup}>
                <button
                  type="button"
                  className={styles.option}
                  onClick={() => choose(onCopyLink)}
                >
                  Copy link
                </button>
                {canEdit && (
                  <button
                    type="button"
                    className={`${styles.option} ${styles.optionDanger}`}
                    onClick={() => choose(onDelete)}
                  >
                    Delete process
                  </button>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
      <ol className={styles.steps}>
        {steps.map((step) => (
          <li key={step.key} className={styles.stepItem}>
            <button
              type="button"
              className={styles.step}
              data-testid="practice-step"
              data-state={step.state}
              aria-current={step.state === "now" ? "step" : undefined}
              aria-busy={step.jumping ? "true" : undefined}
              disabled={step.disabled}
              title={step.title}
              onClick={() => onJump(step.key)}
            >
              {step.label}
              {step.state === "now" && stageSince && stage?.since && (
                <small className={styles.since}>since {stageSince}</small>
              )}
            </button>
          </li>
        ))}
      </ol>
      {turn && <PracticeTurnStrip turn={turn} attached />}
    </header>
  );
}
