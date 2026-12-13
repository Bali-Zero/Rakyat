"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ChevronDown } from "lucide-react";
import { api } from "@/lib/api";
import type { RenewalReview } from "@/lib/api/crm/crm.types";
import {
  isSameIdentity,
  readSessionIdentity,
  type SessionIdentity,
} from "@/lib/auth/session-identity";

function ReviewList({ identity }: { identity: SessionIdentity }) {
  const [review, setReview] = useState<RenewalReview | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    const current = () =>
      active && isSameIdentity(readSessionIdentity(), identity);
    api.crm.getRenewalReview(identity).then(
      (result) => {
        if (current()) setReview(result);
      },
      () => {
        if (current()) setFailed(true);
      },
    );
    return () => {
      active = false;
    };
  }, [identity, attempt]);

  if (failed) {
    return (
      <div role="alert" className="flex gap-3 p-3 text-sm">
        <span>Could not load renewal dates.</span>
        <button
          type="button"
          className="text-[var(--bz-accent)] underline"
          onClick={() => {
            setFailed(false);
            setAttempt((n) => n + 1);
          }}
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

  const conflicts = review.document_conflicts ?? [];
  const undated = review.undated_permits ?? [];

  return (
    <div className="px-3 pb-3">
      <p className="mb-2 text-xs text-[var(--bz-text-2)]">
        {review.today} to {review.through} (Bali) · All activity months,
        independent of board filters. Check the latest permit and any open case
        before proceeding.
      </p>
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
      {undated.length > 0 && (
        <details className="mb-3 rounded-lg border border-[var(--bz-border)] p-3">
          <summary className="cursor-pointer text-sm font-semibold">
            Recent ITK files without dates ({undated.length})
          </summary>
          <p className="mt-1 text-xs text-[var(--bz-text-2)]">
            Added to the CRM in the past 30 days. Check the holder and expiry in
            each file. The name identifies the client folder only.
          </p>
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
      {review.rows.length > 0 && (
        <h3 className="px-2 text-sm font-semibold">
          Scheduled practice reviews
        </h3>
      )}
      {review.rows.length === 0 ? (
        conflicts.length === 0 &&
        undated.length === 0 && (
          <p className="text-sm">No renewal dates in this window.</p>
        )
      ) : (
        <ul className="max-h-80 overflow-auto divide-y divide-[var(--bz-border)]">
          {review.rows.map((row) => (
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

export function RenewalReviewPanel({
  identity,
}: {
  identity: SessionIdentity;
}) {
  const [open, setOpen] = useState(false);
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
        <span className="text-xs font-normal text-[var(--bz-text-2)]">
          Visas and stay permits · Next 30 days
        </span>
      </button>
      {open && <ReviewList identity={identity} />}
    </section>
  );
}
