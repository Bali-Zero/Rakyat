import { OCTOBER, SINCE_NOVEMBER } from "./accountingPeriod";

export type PeriodChoice = "since-november" | "october" | "archive";

export const PERIOD_CHOICE_LABEL: Record<PeriodChoice, string> = {
  "since-november": "From November 2026",
  october: "October 2026",
  archive: "All dates (history)",
};

/** The narrowest period that holds a day (YYYY-MM-DD); every date is the fallback. */
export function periodChoiceFor(day: string): PeriodChoice {
  if (SINCE_NOVEMBER.since && day >= SINCE_NOVEMBER.since)
    return "since-november";
  if (day >= OCTOBER.start && day <= OCTOBER.end) return "october";
  return "archive";
}

/** The one line after a cash receipt is saved with a day outside the period the cash book shows. */
export const receiptOutsideLine = (day: string) =>
  `Saved. The receipt is recorded on ${day}, which is outside the period shown, so it is not in the list below.`;
