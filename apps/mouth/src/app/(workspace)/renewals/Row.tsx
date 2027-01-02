"use client";

import { useState } from "react";
import Link from "next/link";

import { CARD, FOCUS, TABULAR } from "@/components/workspace/r19";
import type { Renewal } from "@/lib/api/crm/crm.types";
import { STATUS_LABELS } from "@/lib/api/crm/state-machine";
import { cn } from "@/lib/utils";

import { FindDate } from "./FindDate";
import { ACTION, inWords, QUIET } from "./shared";

export const ownerName = (row: Renewal) =>
  row.owner_name || row.owner || "Nobody";

const days = (n: number) => `${n} ${n === 1 ? "day" : "days"}`;

const countdown = (left: number) =>
  left === 0
    ? "ends today"
    : left > 0
      ? `${days(left)} left`
      : `${days(-left)} ago`;

const statusWords = (status: string) =>
  (STATUS_LABELS as Record<string, string>)[status] ??
  status.replace(/_/g, " ");

const isVisitMissingStamp = (row: Renewal) =>
  row.action === "file_stamp" && row.permit === "Visit visa";

/** What the row says about its date; nothing when no date is known. */
function When({ row }: { row: Renewal }) {
  if (isVisitMissingStamp(row)) {
    return (
      <span className="block">
        {row.old_date
          ? `Date on visa ${inWords(row.old_date)} — confirm arrival stamp (not a confirmed expiry)`
          : "Confirm arrival stamp (not a confirmed expiry)"}
      </span>
    );
  }
  if (row.action === "file_stamp") {
    return row.old_date ? <>Last day to enter {inWords(row.old_date)}</> : null;
  }
  if (!row.date) return null;
  const urgent =
    row.days_left !== null && row.days_left >= 0 && row.days_left <= 14;
  return (
    <>
      <span className="font-semibold text-[var(--tx-pure)]">
        {inWords(row.date)}
      </span>
      {row.days_left !== null && (
        <span
          className={cn(
            "ml-2",
            urgent && "font-bold text-[var(--bz-copper-text)]",
          )}
        >
          {countdown(row.days_left)}
        </span>
      )}
      <span className="block text-xs">
        {row.document_id !== null
          ? "from the permit on file"
          : row.relative_id === null
            ? "from the client card"
            : "from the family record"}
      </span>
    </>
  );
}

/** The ready message: read here and copied, never sent from this page. */
function Draft({ message }: { message: NonNullable<Renewal["message"]> }) {
  const [copied, setCopied] = useState<boolean | null>(null);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(
        `${message.subject}\n\n${message.body}`,
      );
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };
  return (
    <div className={cn("mt-3 w-full p-4", CARD)}>
      <p className="break-words font-semibold text-[var(--tx-pure)]">
        {message.subject}
      </p>
      <p className="mt-2 whitespace-pre-wrap break-words text-sm text-[var(--tx-pure)]">
        {message.body}
      </p>
      <button
        type="button"
        onClick={() => void copy()}
        className={cn(QUIET, "mt-3")}
      >
        Copy
      </button>
      <p
        role="status"
        className="mt-1 text-sm text-[var(--tx-secondary)] empty:hidden"
      >
        {copied === true && "Copied. Nothing was sent."}
        {copied === false && "Copy did not work. Select the text and copy it."}
      </p>
    </div>
  );
}

function Action({ row }: { row: Renewal }) {
  const [open, setOpen] = useState(false);
  const client = `/clients/${row.client_id}`;
  if (row.action === "contact")
    return row.message ? (
      <>
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
          className={ACTION}
        >
          Write to the client
        </button>
        {open && <Draft message={row.message} />}
      </>
    ) : null;
  if (row.action === "follow_case")
    return row.case ? (
      <Link href={`/process/${row.case.id}`} className={ACTION}>
        <span className="break-words">
          {row.case.name}: {statusWords(row.case.status)}
        </span>
      </Link>
    ) : null;
  if (row.action === "confirm")
    return (
      <Link href={client} className={ACTION}>
        Ask: renewed, or left Indonesia?
      </Link>
    );
  if (row.action === "find_date")
    return <FindDate key={row.document_id} row={row} />;
  const label = isVisitMissingStamp(row)
    ? "Confirm arrival stamp"
    : row.action === "file_stamp"
      ? "Add the arrival stamp"
      : "Check the document: it names someone else";
  return (
    <Link href={`${client}?tab=visas`} className={ACTION}>
      {label}
    </Link>
  );
}

export function Row({ row }: { row: Renewal }) {
  return (
    <li className="border-b border-[var(--bz-border)] py-3">
      <h3>
        <Link
          href={`/clients/${row.client_id}?tab=visas`}
          className={cn(
            "inline-flex min-h-11 max-w-full items-center break-words text-base font-semibold text-[var(--tx-pure)] underline-offset-4 hover:underline",
            FOCUS,
          )}
        >
          {(row.relative_id === null ? row.client_name : row.relative_name) ||
            "No name"}
        </Link>
      </h3>
      <p className="break-words text-sm text-[var(--tx-secondary)]">
        {row.relative_id !== null &&
          `Family of ${row.client_name || "a client with no name"} · `}
        {row.permit ? `${row.permit} · ` : ""}
        {ownerName(row)}
      </p>
      <div className="mb-2 text-sm text-[var(--tx-secondary)]" style={TABULAR}>
        <When row={row} />
      </div>
      <Action row={row} />
    </li>
  );
}
