"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { FileUp } from "lucide-react";
import { useClientUploadsToCheck } from "@/hooks/useClientUploadsToCheck";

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
  const { data, isError, isFetching, refetch } = useClientUploadsToCheck();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const count = data?.total_slots ?? 0;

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

  if (!count && !isError) return null;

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
        aria-label={
          count
            ? `${count} client paper${count === 1 ? "" : "s"} to check`
            : "Client uploads unavailable"
        }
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
          {count ? `${count} to check` : "Uploads unavailable"}
        </span>
        <span aria-hidden="true" className="hidden xl:inline">
          {count ? `${count} to check` : "Uploads unavailable"}
        </span>
        {count > 0 && <span className="hidden 2xl:inline">client papers</span>}
      </button>
      {open && (
        <div
          id="client-uploads-to-check"
          className="fixed inset-x-3 top-14 z-50 mt-2 sm:absolute sm:inset-x-auto sm:right-0 sm:top-full sm:w-80 max-h-[70vh] overflow-y-auto rounded-xl border border-[var(--bz-border)] bg-[var(--surface-overlay)] p-3 shadow-xl text-[var(--tx-primary)]"
        >
          <h2 className="font-semibold">Papers from clients</h2>
          <p className="mb-2 text-xs text-[var(--tx-secondary)]">
            A paper leaves this list once you verify or reject it.
          </p>
          {isError && (
            <p role="alert" className="my-2 text-sm">
              {count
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
        </div>
      )}
    </div>
  );
}
