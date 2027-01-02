"use client";

/**
 * Renewals: whose stay in Indonesia ends, when, who follows them and what to do
 * now. The server picks the one action of each person from stay_dates; nothing
 * is sent from here.
 */

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";

import {
  EmptyState,
  FIELD,
  FOCUS,
  Masthead,
  Notice,
  SECTION_H2,
  SERIF_SECTION,
} from "@/components/workspace/r19";
import { api } from "@/lib/api";
import type { Renewal } from "@/lib/api/crm/crm.types";
import { useSessionIdentity } from "@/lib/auth/session-identity";
import { cn } from "@/lib/utils";

import { ownerName, Row } from "./Row";
import { QUIET } from "./shared";

/** A day that passed longer ago than this is folded away. */
const OLDER_AFTER_DAYS = 90;
const EVERYONE = "everyone";
const DAY_MS = 86_400_000;

const left = (row: Renewal) => row.days_left ?? 0;

/** Pure UTC day delta: `day - today` in whole days without reading the browser clock. */
const daysFromToday = (day: string, today: string) =>
  Math.round(
    (Date.parse(`${day}T00:00:00Z`) - Date.parse(`${today}T00:00:00Z`)) /
      DAY_MS,
  );

function sortToFix(a: Renewal, b: Renewal, today: string): number {
  const rank = (r: Renewal) =>
    r.action === "file_stamp" ? 0 : r.action === "check_document" ? 1 : 2;
  const rDiff = rank(a) - rank(b);
  if (rDiff !== 0) return rDiff;
  if (a.action === "file_stamp" && b.action === "file_stamp") {
    const ad = a.old_date ? daysFromToday(a.old_date, today) : null;
    const bd = b.old_date ? daysFromToday(b.old_date, today) : null;
    const bucket = (d: number | null) => (d === null ? 2 : d >= 0 ? 0 : 1);
    const bDiff = bucket(ad) - bucket(bd);
    if (bDiff !== 0) return bDiff;
    if (ad !== null && bd !== null) {
      return ad >= 0 ? ad - bd : bd - ad;
    }
  }
  return a.client_id - b.client_id;
}

function groupsOf(rows: Renewal[], today: string) {
  const dated = (r: Renewal) =>
    r.action === "contact" || r.action === "follow_case";
  const passed = rows
    .filter((r) => r.action === "confirm" || (dated(r) && left(r) < 0))
    .sort((a, b) => left(b) - left(a));
  const fixAll = rows.filter((r) =>
    ["file_stamp", "check_document", "find_date"].includes(r.action),
  );
  const fixOlder = fixAll
    .filter(
      (r) =>
        r.action === "file_stamp" &&
        r.old_date !== null &&
        daysFromToday(r.old_date, today) < -OLDER_AFTER_DAYS,
    )
    .sort(
      (a, b) =>
        daysFromToday(b.old_date!, today) - daysFromToday(a.old_date!, today),
    );
  const fixCurrent = fixAll
    .filter(
      (r) =>
        !(
          r.action === "file_stamp" &&
          r.old_date !== null &&
          daysFromToday(r.old_date, today) < -OLDER_AFTER_DAYS
        ),
    )
    .sort((a, b) => sortToFix(a, b, today));

  return [
    {
      title: "Expiring",
      rows: rows
        .filter((r) => dated(r) && left(r) >= 0)
        .sort((a, b) => left(a) - left(b)),
      older: [] as Renewal[],
    },
    {
      title: "Date passed",
      rows: passed.filter((r) => left(r) >= -OLDER_AFTER_DAYS),
      older: passed.filter((r) => left(r) < -OLDER_AFTER_DAYS),
    },
    {
      title: "To fix",
      rows: fixCurrent,
      older: fixOlder,
    },
  ].filter((group) => group.rows.length + group.older.length > 0);
}

const list = (rows: Renewal[]) => (
  <ul className="border-t border-[var(--bz-border)]">
    {rows.map((row) => (
      <Row key={`${row.client_id}-${row.relative_id}`} row={row} />
    ))}
  </ul>
);

function List({ rows, today }: { rows: Renewal[]; today: string }) {
  const [owner, setOwner] = useState(EVERYONE);
  const [name, setName] = useState("");
  // Nobody is a choice too: the clients no one follows are the ones to find.
  const owners = [
    ...new Map(rows.map((r) => [r.owner ?? "", ownerName(r)])),
  ].sort((a, b) => a[1].localeCompare(b[1]));
  // An owner who left the list with a refresh no longer filters it.
  const chosen =
    owners.length > 1 && owners.some(([key]) => key === owner)
      ? owner
      : EVERYONE;
  const wanted = name.trim().toLowerCase();
  const groups = groupsOf(
    rows.filter(
      (r) =>
        (chosen === EVERYONE || (r.owner ?? "") === chosen) &&
        `${r.client_name}\n${r.relative_name ?? ""}`
          .toLowerCase()
          .includes(wanted),
    ),
    today,
  );

  if (rows.length === 0)
    return <EmptyState>Nothing to do for any client today.</EmptyState>;
  return (
    <>
      <div className="mb-6 flex flex-col gap-3 sm:flex-row">
        {owners.length > 1 && (
          <select
            aria-label="Owner"
            value={chosen}
            onChange={(e) => setOwner(e.target.value)}
            className={cn(FIELD, FOCUS, "sm:w-56")}
          >
            <option value={EVERYONE}>Everyone</option>
            {owners.map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        )}
        <input
          type="search"
          aria-label="Search by client name"
          placeholder="Search by client name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          className={FIELD}
        />
      </div>
      {groups.length === 0 && <EmptyState>No client matches.</EmptyState>}
      {groups.map((group) => (
        <section key={group.title} className="mb-10">
          <h2 className={cn(SECTION_H2, "mb-2")} style={SERIF_SECTION}>
            {group.title}{" "}
            <span className="tabular-nums text-[var(--tx-secondary)]">
              ({group.rows.length + group.older.length})
            </span>
          </h2>
          {group.rows.length > 0 && list(group.rows)}
          {group.older.length > 0 && (
            <details>
              <summary
                className={cn(
                  "min-h-11 cursor-pointer py-3 text-sm font-semibold text-[var(--tx-pure)]",
                  FOCUS,
                )}
              >
                Older ({group.older.length})
              </summary>
              {list(group.older)}
            </details>
          )}
        </section>
      ))}
    </>
  );
}

function Renewals({ sub }: { sub: string }) {
  const { data, isPending, isRefetchError, refetch } = useQuery({
    queryKey: ["crm", "renewals", sub],
    queryFn: () => api.crm.getRenewals(sub),
    gcTime: 0,
    staleTime: 60_000,
    refetchOnWindowFocus: true,
    retry: false,
    // Without a network the page says that it could not read, instead of waiting in silence.
    networkMode: "always",
  });
  const retry = (
    <button type="button" className={QUIET} onClick={() => void refetch()}>
      Try again
    </button>
  );
  return (
    <div className="mx-auto w-full max-w-[860px] px-4 py-6 md:px-6">
      <Masthead
        eyebrow="Client work"
        title="Renewals"
        sub="Whose stay in Indonesia ends, and what to do now."
      />
      {isPending ? (
        <p role="status" className="py-9 text-sm text-[var(--tx-secondary)]">
          Loading the renewals…
        </p>
      ) : !data ? (
        <Notice role="alert">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p>The renewals did not load.</p>
            {retry}
          </div>
        </Notice>
      ) : (
        <>
          {isRefetchError && (
            <Notice role="alert" className="mb-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <p>The list could not be refreshed: it may be out of date.</p>
                {retry}
              </div>
            </Notice>
          )}
          <List rows={data.rows} today={data.today} />
        </>
      )}
    </div>
  );
}

export default function RenewalsPage() {
  const sub = useSessionIdentity()?.sub;
  if (!sub)
    return (
      <p role="status" className="p-6 text-sm text-[var(--tx-secondary)]">
        Sign in to see the renewals.
      </p>
    );
  // Another person starts from an empty page.
  return <Renewals key={sub} sub={sub} />;
}
