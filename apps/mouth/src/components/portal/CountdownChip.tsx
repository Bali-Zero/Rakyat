"use client";

import React from "react";
import { usePortalDateFormat } from "@/lib/format/usePortalDateFormat";
import { useLanguage } from "@/hooks/useLanguage";
import {
  formatLocalizedLongSpan,
  formatTemplate,
  isSingularLongSpan,
  usePortalCopy,
} from "@/lib/portal/i18n";
import { deadlineDays } from "@/lib/portal/deadline-days";

/**
 * CountdownChip — shared portal deadline / age pill.
 *
 * WS3 (GARUDA Day Edition, 2026-07-24): dark-only Tailwind utilities
 * (text-red-400, bg-amber-500/10, …) replaced by the semantic --state-*
 * tokens with color-mix tints, so the chip holds AA on the operative-light
 * paper (WS2 overrides) and reproduces the same hues on dark (state
 * primitives are the same hexes). Age chip reads --glass-rim (armed in both
 * themes) instead of rgba(255,255,255,0.04), which was invisible on paper.
 */

interface CountdownChipProps {
  /** ISO date string to count down to (future) or since (past) */
  date: string;
  /** 'countdown' = future deadline, 'age' = time since event */
  mode?: "countdown" | "age";
  className?: string;
}

function toneStyle(token: string): React.CSSProperties {
  return {
    background: `color-mix(in srgb, var(${token}) 12%, transparent)`,
    color: `var(${token})`,
  };
}

export function CountdownChip({
  date,
  mode = "countdown",
  className,
}: CountdownChipProps) {
  const { formatDay } = usePortalDateFormat();
  const { language } = useLanguage();
  const copy = usePortalCopy();
  const diffDays = deadlineDays(date, new Date(Date.now())) ?? NaN;

  if (mode === "age") {
    const ageDays = Math.abs(diffDays);
    if (ageDays < 7) return null;
    const yearsAgo = Math.floor(ageDays / 365);
    const monthsAgo = Math.floor(ageDays / 30);
    const yearsAgoTemplate =
      language === "ru"
        ? (() => {
            const cat = new Intl.PluralRules("ru").select(yearsAgo);
            if (cat === "one") return copy.countdown.yearsAgoOne;
            if (cat === "few") return copy.countdown.yearsAgo;
            return copy.countdown.yearsAgoMany;
          })()
        : yearsAgo === 1
          ? copy.countdown.yearsAgoOne
          : yearsAgo >= 5
            ? copy.countdown.yearsAgoMany
            : copy.countdown.yearsAgo;
    const label =
      ageDays >= 365
        ? formatTemplate(yearsAgoTemplate, { n: yearsAgo })
        : ageDays >= 30
          ? formatTemplate(
              monthsAgo === 1
                ? copy.countdown.monthsAgoOne
                : copy.countdown.monthsAgo,
              { n: monthsAgo },
            )
          : formatTemplate(
              ageDays === 1 ? copy.countdown.daysAgoOne : copy.countdown.daysAgo,
              { n: ageDays },
            );
    return (
      <span
        suppressHydrationWarning
        className={`text-[11px] px-1.5 py-0.5 rounded-full font-semibold ${className ?? ""}`}
        style={{
          background: "var(--glass-rim)",
          /* --bz-text-2: --bz-text-3 computes 3.06:1 on this tint over white
             cards — below the 4.5:1 small-text floor (WS3 AA pass). */
          color: "var(--bz-text-2)",
        }}
      >
        {label}
      </span>
    );
  }

  // Countdown mode
  const isOverdue = diffDays < 0;
  const absDays = Math.abs(diffDays);

  const chipStyle = isOverdue
    ? toneStyle("--state-danger")
    : diffDays <= 7
      ? toneStyle("--state-danger")
      : diffDays <= 90
        ? toneStyle("--state-warning")
        : toneStyle("--state-success");

  const label = isOverdue
    ? formatTemplate(
        absDays === 1 ? copy.countdown.overdueOne : copy.countdown.overdue,
        { n: absDays },
      )
    : diffDays === 0
      ? copy.countdown.today
      : diffDays === 1
        ? copy.countdown.tomorrow
        : diffDays <= 365
          ? formatTemplate(
              diffDays === 1
                ? copy.countdown.daysLeftOne
                : copy.countdown.daysLeft,
              { n: diffDays },
            )
          : formatTemplate(
              isSingularLongSpan(diffDays)
                ? copy.countdown.spanLeftOne
                : copy.countdown.spanLeft,
              { span: formatLocalizedLongSpan(diffDays, copy, language) },
            );

  return (
    <span
      suppressHydrationWarning
      className={`text-[11px] px-1.5 py-0.5 rounded-full font-semibold ${className ?? ""}`}
      style={chipStyle}
      title={formatDay(date, {
        month: "long",
        day: "numeric",
        year: "numeric",
      })}
    >
      {label}
    </span>
  );
}
