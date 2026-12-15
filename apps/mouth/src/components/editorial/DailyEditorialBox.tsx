"use client";

import React, { useId, useState } from "react";
import Link from "next/link";
import { ArrowUpRight, BookOpen, ChevronDown, ChevronUp } from "lucide-react";
import {
  formatEditorialAlt,
  formatEditorialDate,
  getLatestDailyEditorial,
  getMoodTheme,
  type DailyEditorial,
} from "@/lib/editorial/daily";
import styles from "./DailyEditorialBox.module.css";

export type EditorialSurface = "home" | "kita" | "portal";

interface DailyEditorialBoxProps {
  surface: EditorialSurface;
  editorial?: DailyEditorial;
}

const PUBLIC_ORIGIN = "https://balizero.com";

export function DailyEditorialBox({
  surface,
  editorial,
}: DailyEditorialBoxProps) {
  const item = editorial ?? getLatestDailyEditorial();
  const mood = getMoodTheme(item.mood);
  const [expanded, setExpanded] = useState(false);
  const headingId = useId();
  const briefId = useId();

  const styleVars = {
    "--ed-accent-light": mood.accentLight,
    "--ed-accent-dark": mood.accentDark,
    "--ed-surface-tint-light": mood.surfaceTintLight,
    "--ed-surface-tint-dark": mood.surfaceTintDark,
    "--ed-badge-bg-light": mood.badgeBgLight,
    "--ed-badge-ink-light": mood.badgeInkLight,
    "--ed-badge-bg-dark": mood.badgeBgDark,
    "--ed-badge-ink-dark": mood.badgeInkDark,
    "--ed-border-light": mood.borderLight,
    "--ed-border-dark": mood.borderDark,
    "--ed-primary-ink-light": mood.primaryInkLight,
    "--ed-primary-ink-dark": mood.primaryInkDark,
  } as React.CSSProperties;

  const isHome = surface === "home";
  const isKita = surface === "kita";
  const formattedDate = formatEditorialDate(item.date);
  const editorialHref = isHome ? "/editorial" : `${PUBLIC_ORIGIN}/editorial`;
  const previewParagraphs = item.paragraphs.slice(0, 2);
  const previewTakeaways = isHome ? item.takeaways : item.takeaways.slice(0, 2);

  const cardClass = isHome
    ? styles.homeCard
    : isKita
      ? styles.kitaCard
      : styles.portalCard;

  const imageClass = isHome
    ? styles.homeImage
    : isKita
      ? styles.kitaImage
      : styles.portalImage;

  const content = (
    <section
      aria-labelledby={headingId}
      className={styles.root}
      data-mood={item.mood}
      data-surface={surface}
      data-testid={`daily-editorial-box-${surface}`}
      style={styleVars}
    >
      <article className={cardClass}>
        <div className={isHome ? styles.homeMedia : styles.kitaMedia}>
          <img
            src={item.cover.src}
            alt={formatEditorialAlt(item.cover.alt)}
            width={1200}
            height={630}
            loading="lazy"
            decoding="async"
            className={imageClass}
          />
          {isHome ? (
            <p className={styles.homeCaption}>
              {item.cover.caption} · <span>{item.cover.credit}</span>
            </p>
          ) : (
            <span className={styles.creditLine}>{item.mood_note}</span>
          )}
        </div>

        <div className={isHome ? styles.homeBody : "flex flex-col gap-3"}>
          <div className="flex flex-col gap-2.5">
            <div className={styles.metaRow}>
              <span className={styles.eyebrow}>{item.eyebrow}</span>
              <span className={styles.moodPill}>
                <span aria-hidden="true" className={styles.moodDot} />
                {item.mood_label || mood.label}
              </span>
              <span className={styles.dateMeta}>
                {formattedDate} · {item.reading_time_min} min read
              </span>
            </div>

            <h2
              id={headingId}
              className={`${styles.headline} ${
                isHome ? styles.homeHeadline : styles.compactHeadline
              }`}
            >
              {item.title}
            </h2>

            <p className={styles.deck}>{item.deck}</p>
          </div>

          <ul aria-label="Key daily takeaways" className={styles.takeaways}>
            {previewTakeaways.map((takeaway) => (
              <li key={takeaway.label} className={styles.takeawayItem}>
                <span className={styles.takeawayLabel}>{takeaway.label}:</span>
                <span>{takeaway.detail}</span>
              </li>
            ))}
          </ul>

          {expanded && (
            <div id={briefId} className={styles.briefPanel}>
              {previewParagraphs.map((para, idx) => (
                <p key={idx} className={styles.briefParagraph}>
                  {para}
                </p>
              ))}
            </div>
          )}

          <div className={styles.actions}>
            <button
              type="button"
              aria-expanded={expanded}
              aria-controls={briefId}
              onClick={() => setExpanded((prev) => !prev)}
              className={styles.toggleBtn}
            >
              <BookOpen className="h-4 w-4" aria-hidden="true" />
              {expanded ? "Hide quick read" : "Quick read"}
              {expanded ? (
                <ChevronUp className="h-4 w-4" aria-hidden="true" />
              ) : (
                <ChevronDown className="h-4 w-4" aria-hidden="true" />
              )}
            </button>

            {isHome ? (
              <Link href={editorialHref} className={styles.primaryLink}>
                Read today&apos;s editorial
                <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
              </Link>
            ) : (
              <a
                href={editorialHref}
                target="_blank"
                rel="noopener noreferrer"
                className={styles.primaryLink}
              >
                Full edition &amp; sources
                <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
              </a>
            )}
          </div>
        </div>
      </article>
    </section>
  );

  if (isHome) {
    return <div className={styles.homeBand}>{content}</div>;
  }
  return content;
}
