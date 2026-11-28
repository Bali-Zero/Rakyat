import type { PracticeFacts } from "@/lib/types/practice-summary";
import {
  visaFactCells,
  visaFactsEyebrow,
  visaFactsSource,
} from "@/lib/visa-facts";
import styles from "./PracticeFactsStrip.module.css";

export function PracticeFactsStrip({
  facts,
}: {
  facts: PracticeFacts | null | undefined;
}) {
  if (!facts) return null;

  const cells = visaFactCells(facts);
  if (cells.length === 0) return null;

  return (
    <section className={styles.card} data-testid="practice-facts-strip">
      <div className={styles.eyebrow}>{visaFactsEyebrow(facts)}</div>
      <div className={styles.strip}>
        {cells.map((cell) => (
          <div key={cell.name} data-fact={cell.name}>
            <span className={styles.eyebrow}>{cell.eyebrow}</span>
            <b>{cell.main}</b>
            {cell.detail && <p>{cell.detail}</p>}
          </div>
        ))}
      </div>
      <div className={styles.src}>{visaFactsSource(facts)}</div>
    </section>
  );
}
