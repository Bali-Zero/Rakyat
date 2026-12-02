"use client";

/**
 * The rows of the block "What this leads to": Suggested, Depends on an answer and Set aside (what
 * was decided about a link: "Later" or "Not needed", and by whom). Read-only: presentational, it
 * receives the links and the questions and draws them; it has no button and writes nothing.
 */

import { formatDate } from "@/lib/format/date";
import type {
  LeadsToDecision,
  LeadsToLink,
  LeadsToQuestion,
} from "@/lib/types/practice-leads-to";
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

export type SetAsideLink = LeadsToLink & { decision: LeadsToDecision };

/** A link with a decision that still applies or waits: it is drawn in "Set aside". */
export function isSetAside(link: LeadsToLink): link is SetAsideLink {
  return link.decision !== null && link.applies !== "no";
}

interface Props {
  suggested: LeadsToLink[];
  waiting: LeadsToLink[];
  setAside: SetAsideLink[];
  questions: LeadsToQuestion[];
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

export function PracticeLeadsToLinks({
  suggested,
  waiting,
  setAside,
  questions,
}: Props) {
  return (
    <>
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
                  <span className={styles.label}>{link.to.label}</span>
                  <p className={styles.reason}>
                    {decision.state === "later"
                      ? "Later"
                      : decision.reason
                        ? `Not needed: ${decision.reason}`
                        : "Not needed"}
                  </p>
                  <p className={styles.small}>{who}</p>
                </li>
              );
            })}
          </ul>
        </div>
      ) : null}
    </>
  );
}
