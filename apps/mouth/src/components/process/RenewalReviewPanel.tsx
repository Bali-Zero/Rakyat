"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ChevronDown } from "lucide-react";
import { api } from "@/lib/api";
import type { RenewalReview } from "@/lib/api/crm/crm.types";
import {
  isSameIdentity,
  readSessionIdentity,
  type SessionIdentity,
} from "@/lib/auth/session-identity";

function ReviewList({
  review,
  failed,
  retry,
}: {
  review: RenewalReview | null;
  failed: boolean;
  retry: () => void;
}) {
  const search = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [showFiles, setShowFiles] = useState(false);
  const [addedOn, setAddedOn] = useState("");

  function searchAllDates(value: string) {
    setQuery(value);
    setAddedOn("");
    setShowFiles(Boolean(value.trim()));
  }

  if (failed) {
    return (
      <div role="alert" className="flex gap-3 p-3 text-sm">
        <span>Could not load renewal dates.</span>
        <button
          type="button"
          className="text-[var(--bz-accent)] underline"
          onClick={retry}
        >
          Retry renewal review
        </button>
      </div>
    );
  }

  if (!review)
    return (
      <p role="status" className="p-3 text-sm">
        Loading renewal dates…
      </p>
    );

  const needle = query.trim().toLowerCase();
  const id = /^#?(\d+)$/.exec(needle)?.[1];
  function matches(name: string | null, ...ids: number[]) {
    if (id) return ids.some((value) => String(value) === id);
    return !needle || name?.toLowerCase().includes(needle);
  }

  const conflicts = (review.document_conflicts ?? []).filter((pair) =>
    matches(pair.holder, pair.permit_id, pair.visa_id, pair.client_id),
  );
  const files = (review.undated_permits ?? []).filter((file) =>
    matches(file.client_name, file.document_id, file.client_id),
  );
  const practices = review.rows.filter((row) =>
    matches(row.holder, row.practice_id),
  );
  const dates = [...new Set(files.map((file) => file.added_on))];
  const undated = files.filter((file) => !addedOn || file.added_on === addedOn);
  const hasResults = conflicts.length + files.length + practices.length > 0;

  return (
    <div className="px-3 pb-3">
      <p className="mb-2 text-xs text-[var(--bz-text-2)]">
        Permit dates and practice reviews · {review.today} to {review.through}{" "}
        (Bali) · All activity months, independent of board filters. Check the
        latest permit and any open case before proceeding.
      </p>
      {(hasResults || query) && (
        <div className="mb-3">
          <div className="flex items-center gap-2">
            <input
              ref={search}
              type="search"
              autoComplete="off"
              spellCheck={false}
              aria-label="Search renewals"
              placeholder="Name or exact ID"
              className="min-w-0 flex-1 rounded-lg border border-[var(--bz-border)] bg-[var(--bz-surface)] px-3 py-2 text-base sm:max-w-md sm:text-sm"
              value={query}
              onChange={(event) => searchAllDates(event.target.value)}
            />
            {query && (
              <button
                type="button"
                className="py-2 text-sm text-[var(--bz-accent)] underline"
                onClick={() => {
                  searchAllDates("");
                  search.current?.focus();
                }}
              >
                Clear search
              </button>
            )}
          </div>
          <p className="mt-1 text-xs text-[var(--bz-text-2)]">
            Holder or folder name · Document, client or case ID
          </p>
          <p role="status" className="mt-2 text-pretty text-xs font-medium">
            {hasResults
              ? [
                  review.document_conflicts &&
                    `Date checks (${conflicts.length})`,
                  review.undated_permits && `Undated ITKs (${undated.length})`,
                  `Cases (${practices.length})`,
                ]
                  .filter(Boolean)
                  .join(" · ")
              : "No matching renewals."}
          </p>
        </div>
      )}
      {conflicts.length > 0 && (
        <section
          aria-label="Stay permit date checks"
          className="mb-3 rounded-lg border border-[var(--bz-border)] p-3"
        >
          <h3 className="text-sm font-semibold">
            Check the earlier stay permit date ({conflicts.length})
          </h3>
          <p className="mt-1 text-xs text-[var(--bz-text-2)]">
            The profile date matches a visa record. Compare “Must be used
            before” on the visa with “Stay permit expiry” on the permit. Verify
            the passport and any later grant in the Immigration tab.
          </p>
          <ul className="max-h-72 divide-y divide-[var(--bz-border)] overflow-auto">
            {conflicts.map((pair) => (
              <li key={pair.permit_id}>
                <Link
                  href={`/clients/${pair.client_id}?tab=visas`}
                  prefetch={false}
                  className="grid grid-cols-2 items-center gap-2 rounded py-3 text-sm hover:bg-[var(--bz-surface)] focus-visible:outline-offset-[-2px] md:grid-cols-[2fr_1fr_1fr]"
                >
                  <span className="col-span-2 break-words font-medium md:col-span-1">
                    {pair.holder}
                    <span className="block text-xs text-[var(--bz-text-2)]">
                      Client #{pair.client_id}
                    </span>
                    <span className="block text-xs text-[var(--bz-accent)]">
                      Open Immigration
                    </span>
                  </span>
                  <span className="tabular-nums">
                    <span className="block text-xs text-[var(--bz-text-2)]">
                      Stay permit #{pair.permit_id}
                    </span>
                    {pair.permit_date}
                  </span>
                  <span className="tabular-nums">
                    <span className="block text-xs text-[var(--bz-text-2)]">
                      Profile · Visa #{pair.visa_id}
                    </span>
                    {pair.profile_date}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
      {files.length > 0 && (
        <details
          open={showFiles}
          onToggle={(event) => setShowFiles(event.currentTarget.open)}
          className="mb-3 rounded-lg border border-[var(--bz-border)] p-3"
        >
          <summary className="cursor-pointer text-sm font-semibold">
            Recent ITK files without dates ({undated.length})
            {addedOn && ` · Added ${addedOn}`}
          </summary>
          <p className="mt-1 text-xs text-[var(--bz-text-2)]">
            Added to the CRM in the past 30 days, oldest uploads first. Open
            Immigration to verify the holder and expiry in each file. The name
            identifies the client folder only.
          </p>
          {dates.length > 1 && (
            <label className="mt-2 flex flex-wrap items-center gap-2 text-sm">
              Added to CRM
              <select
                value={addedOn}
                onChange={(event) => setAddedOn(event.target.value)}
                className="rounded-lg border border-[var(--bz-border)] bg-[var(--bz-surface)] p-2 text-base sm:text-sm"
              >
                <option value="">All dates ({files.length})</option>
                {dates.map((date) => (
                  <option key={date} value={date}>
                    {date}
                  </option>
                ))}
              </select>
            </label>
          )}
          <ul className="max-h-72 divide-y divide-[var(--bz-border)] overflow-auto">
            {undated.map((file) => (
              <li key={file.document_id}>
                <Link
                  href={`/clients/${file.client_id}?tab=visas`}
                  prefetch={false}
                  className="flex flex-wrap items-center justify-between gap-1 rounded py-3 text-sm hover:bg-[var(--bz-surface)] focus-visible:outline-offset-[-2px]"
                >
                  <span className="min-w-0 break-words font-medium">
                    {file.client_name} · ITK #{file.document_id}
                    <span className="block text-xs text-[var(--bz-text-2)]">
                      Client #{file.client_id}
                    </span>
                  </span>
                  <span className="text-xs tabular-nums text-[var(--bz-text-2)]">
                    Added {file.added_on}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </details>
      )}
      {practices.length > 0 && (
        <h3 className="px-2 text-sm font-semibold">
          Scheduled practice reviews
        </h3>
      )}
      {!hasResults && !needle && (
        <p className="text-sm">No renewal dates in this window.</p>
      )}
      {practices.length > 0 && (
        <ul className="max-h-80 overflow-auto divide-y divide-[var(--bz-border)]">
          {practices.map((row) => (
            <li key={row.practice_id}>
              <Link
                href={`/process/${row.practice_id}`}
                prefetch={false}
                className="grid grid-cols-2 items-center gap-2 rounded px-2 py-3 text-sm hover:bg-[var(--bz-surface)] focus-visible:outline-offset-[-2px] md:grid-cols-[2fr_1fr_1fr_1fr]"
              >
                <span className="break-words font-medium">
                  {row.holder || "Check holder"}
                  <span className="block text-xs text-[var(--bz-text-2)]">
                    #{row.practice_id} · {row.service}
                  </span>
                </span>
                <span className="break-words">
                  {row.assignee || "Unassigned"}
                </span>
                <span className="tabular-nums">
                  <span className="block text-xs text-[var(--bz-text-2)]">
                    Review on
                  </span>
                  {row.next_renewal_date}
                </span>
                <span className="tabular-nums">
                  <span className="block text-xs text-[var(--bz-text-2)]">
                    Practice expiry
                  </span>
                  {row.expiry_date || "Not recorded"}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function HeaderSummary({ review }: { review: RenewalReview }) {
  const groups = [
    [review.document_conflicts?.length ?? 0, "date check", "date checks"],
    [review.undated_permits?.length ?? 0, "undated ITK", "undated ITKs"],
    [review.rows.length, "case", "cases"],
  ] as const;
  const total = groups.reduce((sum, [count]) => sum + count, 0);
  if (!total)
    return (
      <span className="text-xs font-normal text-[var(--bz-text-2)]">
        Nothing due in the next 30 days
      </span>
    );
  return (
    <>
      <span className="rounded-full border border-[color:color-mix(in_srgb,var(--bz-accent)_45%,transparent)] bg-[color-mix(in_srgb,var(--bz-accent)_15%,transparent)] px-2 py-0.5 text-xs font-semibold tabular-nums text-[var(--bz-text-1)]">
        {total}
      </span>
      <span className="text-xs font-normal text-[var(--bz-text-2)]">
        {groups
          .filter(([count]) => count > 0)
          .map(([count, one, many]) => `${count} ${count === 1 ? one : many}`)
          .join(" · ")}
      </span>
    </>
  );
}

export function RenewalReviewPanel({
  identity,
}: {
  identity: SessionIdentity;
}) {
  const [open, setOpen] = useState(false);
  const [review, setReview] = useState<RenewalReview | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    const current = () =>
      active && isSameIdentity(readSessionIdentity(), identity);
    api.crm.getRenewalReview(identity).then(
      (result) => {
        if (!current()) return;
        if (Array.isArray(result?.rows)) setReview(result);
        else setFailed(true);
      },
      () => {
        if (current()) setFailed(true);
      },
    );
    return () => {
      active = false;
    };
  }, [identity, attempt]);

  return (
    <section className="rounded-lg border border-[var(--bz-border)] bg-[var(--bz-card)] text-[var(--bz-text-1)]">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
        className="flex w-full flex-wrap items-center gap-2 p-3 text-sm font-medium"
      >
        <ChevronDown
          aria-hidden="true"
          className={`h-4 w-4 ${open ? "" : "-rotate-90"}`}
        />
        Renewal review
        {review ? (
          <HeaderSummary review={review} />
        ) : (
          <span className="text-xs font-normal text-[var(--bz-text-2)]">
            Next 30 days · Recent ITK uploads
          </span>
        )}
      </button>
      {open && (
        <ReviewList
          review={review}
          failed={failed}
          retry={() => {
            setFailed(false);
            setAttempt((n) => n + 1);
          }}
        />
      )}
    </section>
  );
}
