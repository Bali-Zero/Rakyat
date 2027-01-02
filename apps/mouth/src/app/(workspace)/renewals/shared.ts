import { FOCUS } from "@/components/workspace/r19";
import { cn } from "@/lib/utils";

/** "2027-02-14" as "14 February 2027", the same day wherever it is read. */
export const inWords = (day: string) =>
  new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(`${day}T00:00:00Z`));

const BUTTON = cn(
  "inline-flex min-h-11 items-center rounded-md border px-4 py-2 text-sm font-semibold disabled:opacity-50",
  FOCUS,
);

/** The one thing to do on a row: forest, so that it is seen first. Never copper. */
export const ACTION = cn(
  BUTTON,
  "border-[var(--state-success)] bg-[var(--state-success)] text-[var(--bz-on-warm)] hover:brightness-110",
);

/** What helps to do it. */
export const QUIET = cn(
  BUTTON,
  "border-[var(--line-control)] text-[var(--tx-pure)] hover:bg-[var(--bz-card-hover)]",
);
