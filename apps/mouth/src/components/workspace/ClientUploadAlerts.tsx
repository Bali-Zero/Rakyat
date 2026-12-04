"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { FileUp } from "lucide-react";
import { useClientUploadsToCheck } from "@/hooks/useClientUploadsToCheck";
import { useReuseProposalsToConfirm } from "@/hooks/useReuseProposalsToConfirm";

function relativeTime(date: string): string | null {
  const time = Date.parse(date);
  if (Number.isNaN(time)) return null;
  const minutes = Math.max(0, Math.floor((Date.now() - time) / 60_000));
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  return `${Math.floor(hours / 24)} d ago`;
}

export function ClientUploadAlerts() {
  const {
    data,
    isError: uploadsFailed,
    isFetching,
    refetch,
  } = useClientUploadsToCheck();
  const {
    data: proposalsData,
    isError: proposalsFailed,
    isFetching: proposalsFetching,
    refetch: refetchProposals,
  } = useReuseProposalsToConfirm();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const uploads = data?.total_slots ?? 0;
  const proposed = proposalsData?.total_proposals ?? 0;
  const count = uploads + proposed;
  const unavailable =
    uploadsFailed && proposalsFailed
      ? "Papers unavailable"
      : proposalsFailed
        ? "Proposals unavailable"
        : "Uploads unavailable";
  const unavailableLabel =
    uploadsFailed && proposalsFailed
      ? "Papers to check unavailable"
      : proposalsFailed
        ? "Kita proposals unavailable"
        : "Client uploads unavailable";
  const countLabel = [
    uploads ? `${uploads} client paper${uploads === 1 ? "" : "s"}` : null,
    proposed
      ? `${proposed} paper${proposed === 1 ? "" : "s"} proposed by Kita`
      : null,
  ]
    .filter(Boolean)
    .join(" and ");

  useEffect(() => {
    if (!open) return;
    const outside = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        trigger.current?.focus();
      }
    };
    document.addEventListener("mousedown", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("mousedown", outside);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  if (!count && !uploadsFailed && !proposalsFailed) return null;

  return (
    <div
      ref={root}
      className={
        count ? "relative shrink-0" : "relative hidden shrink-0 xl:block"
      }
    >
      <button
        ref={trigger}
        type="button"
        aria-label={count ? `${countLabel} to check` : unavailableLabel}
        aria-expanded={open}
        aria-controls={open ? "client-uploads-to-check" : undefined}
        onClick={() => setOpen(!open)}
        className={
          count
            ? "relative flex min-h-10 items-center gap-2 rounded-lg border border-[var(--bz-copper-text)] bg-[var(--bz-accent-warm)] px-1.5 text-sm font-semibold text-[var(--bz-on-warm)] focus-ring xl:px-3"
            : "relative flex min-h-10 items-center gap-2 rounded-lg border border-[var(--bz-border)] px-1.5 text-sm text-[var(--tx-secondary)] focus-ring xl:px-3"
        }
      >
        <FileUp
          size={18}
          aria-hidden="true"
          className={
            count
              ? "motion-safe:animate-pulse motion-reduce:animate-none"
              : undefined
          }
        />
        {/* Below xl, inside the workspace shell, the header row has no room
            for a second full pill: the count rides on the icon, as on the
            bell, and a failed read shows nothing there. From xl the words
            show. The live region stays sr-only at every width: globals.css
            gives .sr-only !important on every property, so no responsive
            utility can undo it. */}
        {count > 0 && (
          <span
            aria-hidden="true"
            className="absolute -top-1 -right-1 flex h-[16px] min-w-[16px] items-center justify-center rounded-full border border-[var(--bz-copper-text)] bg-[var(--bz-base)] px-1 text-[9px] font-[650] tabular-nums text-[var(--bz-copper-text)] xl:hidden"
          >
            {count > 99 ? "99+" : count}
          </span>
        )}
        <span role="status" aria-live="polite" className="sr-only">
          {count ? `${count} to check` : unavailable}
        </span>
        <span aria-hidden="true" className="hidden xl:inline">
          {count ? `${count} to check` : unavailable}
        </span>
        {count > 0 && (
          <span className="hidden 2xl:inline">
            {proposed ? "papers" : "client papers"}
          </span>
        )}
      </button>
      {open && (
        <div
          id="client-uploads-to-check"
          className="fixed inset-x-3 top-14 z-50 mt-2 sm:absolute sm:inset-x-auto sm:right-0 sm:top-full sm:w-80 max-h-[70vh] overflow-y-auto rounded-xl border border-[var(--bz-border)] bg-[var(--surface-overlay)] p-3 shadow-xl text-[var(--tx-primary)]"
        >
          {(uploads > 0 || uploadsFailed) && (
            <section aria-labelledby="client-uploads-heading">
              <h2 id="client-uploads-heading" className="font-semibold">
                Papers from clients
              </h2>
              <p className="mb-2 text-xs text-[var(--tx-secondary)]">
                A paper leaves this list once you verify or reject it.
              </p>
              {uploadsFailed && (
                <p role="alert" className="my-2 text-sm">
                  {uploads
                    ? "Uploads may be out of date. "
                    : "Cannot check client uploads. "}
                  <button
                    type="button"
                    className="underline focus-ring"
                    disabled={isFetching}
                    onClick={() => void refetch()}
                  >
                    Retry
                  </button>
                </p>
              )}
              {data?.practices.map((practice) => {
                const labels = practice.slots
                  .slice(0, 2)
                  .map((slot) => slot.label)
                  .join(", ");
                const more = practice.slots.length - 2;
                const when = practice.latest_uploaded_at
                  ? relativeTime(practice.latest_uploaded_at)
                  : null;
                return (
                  <Link
                    key={practice.practice_id}
                    href={`/process/${practice.practice_id}`}
                    prefetch={false}
                    onClick={() => setOpen(false)}
                    className="flex min-h-12 items-center justify-between gap-3 border-t border-[var(--bz-border)] py-3 text-sm focus-ring"
                  >
                    <span className="min-w-0 break-words">
                      {practice.client_name}
                      <span className="block text-xs text-[var(--tx-secondary)]">
                        {practice.service ? `${practice.service} · ` : ""}
                        {labels}
                        {more > 0 ? ` +${more} more` : ""}
                      </span>
                    </span>
                    <span className="shrink-0 font-semibold">
                      {when ? `${when} ` : ""}→
                    </span>
                  </Link>
                );
              })}
              {data &&
                data.total_slots >
                  data.practices.reduce(
                    (sum, practice) => sum + practice.slots.length,
                    0,
                  ) && (
                  <p className="text-xs text-[var(--tx-secondary)]">
                    Showing the 10 practices with the newest papers.
                  </p>
                )}
            </section>
          )}
          {(proposed > 0 || proposalsFailed) && (
            <section aria-labelledby="reuse-proposals-heading">
              <h2 id="reuse-proposals-heading" className="font-semibold">
                Proposed by Kita
              </h2>
              <p className="mb-2 text-xs text-[var(--tx-secondary)]">
                Papers the team already verified on another practice of the same
                case. Use or decline each one on its practice.
              </p>
              {proposalsFailed && (
                <p role="alert" className="my-2 text-sm">
                  {proposed
                    ? "Proposals may be out of date. "
                    : "Cannot check Kita's proposals. "}
                  <button
                    type="button"
                    className="underline focus-ring"
                    disabled={proposalsFetching}
                    onClick={() => void refetchProposals()}
                  >
                    Retry
                  </button>
                </p>
              )}
              {proposalsData?.practices.map((practice) => {
                const labels = practice.proposals
                  .slice(0, 2)
                  .map((proposal) => proposal.label)
                  .join(", ");
                const more = practice.proposals.length - 2;
                return (
                  <Link
                    key={practice.practice_id}
                    href={`/process/${practice.practice_id}`}
                    prefetch={false}
                    onClick={() => setOpen(false)}
                    className="flex min-h-12 items-center justify-between gap-3 border-t border-[var(--bz-border)] py-3 text-sm focus-ring"
                  >
                    <span className="min-w-0 break-words">
                      {practice.client_name}
                      <span className="block text-xs text-[var(--tx-secondary)]">
                        {practice.service !== null
                          ? `${practice.service} · `
                          : ""}
                        {labels}
                        {more > 0 ? ` +${more} more` : ""}
                      </span>
                    </span>
                    <span className="shrink-0 font-semibold">→</span>
                  </Link>
                );
              })}
              {proposalsData &&
                proposalsData.total_proposals >
                  proposalsData.practices.reduce(
                    (sum, practice) => sum + practice.proposals.length,
                    0,
                  ) && (
                  <p className="text-xs text-[var(--tx-secondary)]">
                    Showing the 10 newest practices with proposals.
                  </p>
                )}
            </section>
          )}
        </div>
      )}
    </div>
  );
}
