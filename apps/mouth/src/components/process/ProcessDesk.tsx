"use client";

import { useState } from "react";
import Link from "next/link";
import { AlertTriangle, UserRound } from "lucide-react";
import { PRACTICE_STEPS } from "@/app/(workspace)/process/[id]/practice-steps";
import type {
  PracticeDesk,
  PracticeDeskColumnKey,
  PracticeDeskRow,
} from "@/lib/types/practice-summary";
import { initialsOf } from "@/lib/team-initials";

export const DESK_ROWS_SHOWN = 8;

export const DESK_COLUMNS: ReadonlyArray<{
  key: PracticeDeskColumnKey;
  label: string;
  tone: string;
}> = [
  { key: "ours", label: "Your move", tone: "var(--bz-accent)" },
  { key: "client", label: "Client's turn", tone: "var(--bz-text-2)" },
  { key: "accounting", label: "Accounting's turn", tone: "var(--bz-text-1)" },
  { key: "authority", label: "At the authority", tone: "var(--bz-text-1)" },
];

const STAGE_STEP = {
  inquiry: "inquiry",
  documents: "waiting_documents",
  invoice: "sending_invoice",
  processing: "on_process",
} as const;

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

// "2026-12-02" -> "2 Dec", read from the text so no time zone can move the day.
function shortDay(iso: string): string {
  const [, month, day] = iso.split("-");
  const name = MONTHS[Number(month) - 1];
  return name ? `${Number(day)} ${name}` : iso;
}

function stageWord(row: PracticeDeskRow): string | null {
  const key = row.stage.key as keyof typeof STAGE_STEP | null;
  const step = key ? STAGE_STEP[key] : undefined;
  return PRACTICE_STEPS.find((s) => s.key === step)?.label ?? null;
}

export function deskReason(
  row: PracticeDeskRow,
  column: PracticeDeskColumnKey,
): string | null {
  const filing = row.filing;
  if (filing && filing.late_days > 0) {
    const n = filing.late_days;
    return `Expected date passed ${n} ${n === 1 ? "day" : "days"} ago`;
  }
  if (column === "authority" && filing) {
    return filing.expected_by
      ? `Expected by ${shortDay(filing.expected_by)}`
      : `Filed ${shortDay(filing.filed_on)}`;
  }
  return row.turn?.detail || stageWord(row);
}

export function deskAge(
  row: PracticeDeskRow,
  column: PracticeDeskColumnKey,
): string | null {
  if (column === "authority") {
    return row.filing?.day != null ? `day ${row.filing.day}` : null;
  }
  const days = row.stage.days;
  if (days == null) return null;
  return days <= 0 ? "today" : `${days}d`;
}

export function deskAgeTone(
  row: PracticeDeskRow,
  column: PracticeDeskColumnKey,
): "danger" | "warning" | null {
  const days = row.stage.days;
  if (column === "authority" || days == null) return null;
  if (days > 14) return "danger";
  return days > 7 ? "warning" : null;
}

const AGE_CHIP = {
  danger:
    "rounded border border-[color:color-mix(in_srgb,var(--state-danger)_45%,transparent)] bg-[color-mix(in_srgb,var(--state-danger)_12%,transparent)] px-1.5 py-0.5 text-[11px] font-semibold text-[var(--bz-text-1)]",
  warning:
    "rounded border border-[color:color-mix(in_srgb,var(--state-warning)_45%,transparent)] bg-[color-mix(in_srgb,var(--state-warning)_12%,transparent)] px-1.5 py-0.5 text-[11px] font-semibold text-[var(--bz-text-1)]",
};

function DeskCard({
  row,
  column,
}: {
  row: PracticeDeskRow;
  column: PracticeDeskColumnKey;
}) {
  const reason = deskReason(row, column);
  const age = deskAge(row, column);
  const who = [row.client_name, row.family_member_name]
    .filter(Boolean)
    .join(" · ");
  const assignee = row.assigned_to?.trim().toLowerCase().split("@")[0];
  const tone = deskAgeTone(row, column);
  const days = column === "authority" ? null : row.stage.days;
  const late = (row.filing?.late_days ?? 0) > 0;
  return (
    <li>
      <Link
        href={`/process/${row.practice_id}`}
        className={`block rounded-lg border border-[var(--bz-border)] bg-[var(--bz-card)] p-3 shadow-[var(--bz-shadow-card)] motion-safe:transition-transform motion-safe:hover:-translate-y-0.5 hover:bg-[var(--bz-card-hover)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--bz-accent)] ${late ? "border-l-[3px] border-l-[var(--state-danger)]" : ""}`}
      >
        <span className="flex items-baseline gap-2 text-sm font-semibold text-[var(--bz-text-1)]">
          <span className="min-w-0 truncate">
            {row.service || row.practice_type_code || "Process"}
          </span>
          <span className="font-mono text-xs font-normal text-[var(--bz-text-2)]">
            #{row.practice_id}
          </span>
        </span>
        {who && (
          <span className="mt-1 block truncate text-sm text-[var(--bz-text-1)]">
            {who}
          </span>
        )}
        {reason &&
          (late ? (
            <span className="mt-0.5 flex items-center gap-1 text-xs font-semibold text-[var(--bz-text-1)]">
              <AlertTriangle
                size={12}
                aria-hidden="true"
                className="shrink-0 text-[var(--state-danger)]"
              />
              {reason}
            </span>
          ) : (
            <span className="mt-0.5 block text-xs text-[var(--bz-text-2)]">
              {reason}
            </span>
          ))}
        <span className="mt-2 flex items-center gap-2 text-xs text-[var(--bz-text-2)]">
          <span
            aria-hidden="true"
            className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-[var(--bz-border)] bg-[var(--bz-surface)] text-[11px] font-semibold text-[var(--bz-text-1)]"
          >
            {assignee ? (
              initialsOf(assignee.replace(/[._-]+/g, " ").trim())
            ) : (
              <UserRound size={12} />
            )}
          </span>
          <span className="min-w-0 truncate">{assignee || "Unassigned"}</span>
          {age && (
            <span
              title={
                days == null
                  ? undefined
                  : `In this stage for ${days} ${days === 1 ? "day" : "days"}`
              }
              className={`ml-auto shrink-0 tabular-nums ${tone ? AGE_CHIP[tone] : ""}`}
            >
              {age}
            </span>
          )}
        </span>
      </Link>
    </li>
  );
}

function DeskSkeleton() {
  return (
    <div className="space-y-2" aria-hidden="true">
      {[0, 1, 2].map((i) => (
        <div
          key={i}
          className="space-y-2 rounded-lg border border-[var(--bz-border)] bg-[var(--bz-card)] p-3"
        >
          <div className="h-4 w-3/4 animate-pulse rounded bg-[var(--bz-surface)]" />
          <div className="h-3 w-1/2 animate-pulse rounded bg-[var(--bz-surface)]" />
        </div>
      ))}
    </div>
  );
}

export function ProcessDesk({
  columns,
  isLoading,
}: {
  columns: PracticeDesk["columns"];
  isLoading: boolean;
}) {
  const [opened, setOpened] = useState<ReadonlySet<PracticeDeskColumnKey>>(
    () => new Set(),
  );
  const empty =
    !isLoading && DESK_COLUMNS.every(({ key }) => columns[key].length === 0);
  return (
    <div className="min-w-0 space-y-3">
      {empty && (
        <p className="text-sm text-[var(--bz-text-2)]">No open practice.</p>
      )}
      <div
        role="region"
        aria-label="Process desk"
        className="grid min-w-0 grid-flow-col auto-cols-[minmax(13rem,78%)] gap-4 overflow-x-auto overscroll-x-contain pb-4 sm:auto-cols-[minmax(13rem,1fr)]"
      >
        {DESK_COLUMNS.map(({ key, label, tone }) => {
          const rows = columns[key];
          const shown = opened.has(key) ? rows : rows.slice(0, DESK_ROWS_SHOWN);
          return (
            <section
              key={key}
              aria-label={label}
              className="min-w-0 border-t-4 pt-3"
              style={{ borderTopColor: tone }}
            >
              <h2 className="mb-3 flex items-baseline gap-2 text-base font-semibold text-[var(--bz-text-1)]">
                <span className="min-w-0 truncate" style={{ color: tone }}>
                  {label}
                </span>
                <span
                  className="ml-auto text-2xl tabular-nums"
                  style={{ color: tone }}
                >
                  {isLoading ? "" : rows.length}
                </span>
              </h2>
              {isLoading ? (
                <DeskSkeleton />
              ) : rows.length === 0 ? (
                <p className="text-sm text-[var(--bz-text-2)]">Nothing here.</p>
              ) : (
                <>
                  <ul className="space-y-2">
                    {shown.map((row) => (
                      <DeskCard key={row.practice_id} row={row} column={key} />
                    ))}
                  </ul>
                  {shown.length < rows.length && (
                    <button
                      type="button"
                      onClick={() =>
                        setOpened((prev) => new Set(prev).add(key))
                      }
                      className="block min-h-11 w-full pt-2 text-center text-xs text-[var(--bz-text-2)] hover:underline"
                    >
                      {rows.length - shown.length} more
                    </button>
                  )}
                </>
              )}
            </section>
          );
        })}
      </div>
    </div>
  );
}
