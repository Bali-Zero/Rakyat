import { CheckCircle2, FileText, User, XCircle } from "lucide-react";
import type { PracticeTurn } from "@/lib/types/practice-summary";
import styles from "./PracticeTurnStrip.module.css";

export function PracticeTurnStrip({
  turn,
  attached = false,
}: {
  turn: PracticeTurn | null;
  attached?: boolean;
}) {
  if (!turn) return null;

  const Icon =
    turn.who === "done"
      ? turn.label === "Cancelled"
        ? XCircle
        : CheckCircle2
      : turn.who === "client"
        ? User
        : FileText;

  return (
    <div
      className={`${styles.strip} ${styles[turn.who]}${attached ? ` ${styles.attached}` : ""}`}
      data-testid="practice-turn-strip"
      data-turn={turn.who}
    >
      <Icon aria-hidden="true" className={styles.icon} size={20} />
      <div className={styles.content}>
        <div className={styles.who}>{turn.label}</div>
        {turn.detail && <div className={styles.what}>{turn.detail}</div>}
      </div>
    </div>
  );
}
