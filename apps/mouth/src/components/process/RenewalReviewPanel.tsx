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

  return (
    <div className="px-3 pb-3">
      <p className="mb-2 text-xs text-[var(--bz-text-2)]">
        {review.today} to {review.through} (Bali) · All activity months,
        independent of board filters. Check the latest permit and any open case
        before proceeding.
      </p>
      {review.rows.length === 0 ? (
        <p className="text-sm">No renewal dates in this window.</p>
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
                    Expires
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
