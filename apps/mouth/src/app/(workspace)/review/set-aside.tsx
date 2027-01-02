"use client";

/**
 * What the system set aside without a person, with the reason in words
 * (GET /api/intake/review/parked). Nobody has to work on it, so it is closed until somebody looks
 * for a document that is missing. It only shows: nothing here changes a document or the queue.
 * When the list does not answer, or is empty, this renders nothing.
 */

import { useCallback, useEffect, useState } from "react";

import { FOCUS, Notice } from "@/components/workspace/r19";
import { api } from "@/lib/api";
import { logger } from "@/lib/logger";
import { cn } from "@/lib/utils";

import {
  DocumentPreview,
  type Preview,
  loadPreview,
  loadText,
} from "./quick-review";

const PAGE = 20;
const AT_ONCE = 50; // the most that the server gives in one answer
const BUTTON = cn(
  "min-h-11 rounded-md border border-[var(--bz-border)] px-4 py-2 text-[14px]",
  "text-[var(--tx-pure)] hover:bg-[var(--bz-card-hover)] aria-disabled:opacity-60",
  FOCUS,
);

interface Parked {
  proposal_id: number;
  doc_type: string | null;
  why: string;
  created_at: string | null;
}

interface ParkedPage {
  total: number;
  days: number;
  items: Parked[];
  /** Whether the server has others after the last one it gave. */
  more: boolean;
}

function name({ doc_type }: Parked): string {
  return !doc_type || doc_type === "unknown"
    ? "document"
    : doc_type.replace(/_/g, " ");
}

function arrived({ created_at }: Parked): string {
  const day = created_at ? new Date(created_at) : null;
  return day && !Number.isNaN(day.getTime())
    ? `Arrived ${day.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" })}`
    : "";
}

/** The document itself. It lives as long as it is open, and so does its picture. */
function Shown({ item }: { item: Parked }) {
  const id = item.proposal_id;
  const [preview, setPreview] = useState<Preview>();
  useEffect(() => {
    let open = true;
    let url: string | undefined;
    void loadPreview(id).then((loaded) => {
      if (open) {
        url = loaded.url;
        setPreview(loaded);
      } else if (loaded.url) URL.revokeObjectURL(loaded.url);
    });
    return () => {
      open = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [id]);
  return (
    <div className="mt-3">
      <DocumentPreview
        name={name(item)}
        preview={preview}
        onBroken={() => void loadText(id).then(setPreview)}
      />
    </div>
  );
}

export function SetAside() {
  const [page, setPage] = useState<ParkedPage | null>(null);
  const [open, setOpen] = useState(false);
  const [shown, setShown] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [asked, setAsked] = useState(false);
  const [noAnswer, setNoAnswer] = useState(false);

  // Documents come in and go out while the list is open, so each time it is read again from the
  // top, and once more from the top when it changed between two answers.
  const read = useCallback(async (want: number) => {
    const items = new Map<number, Parked>();
    let last: ParkedPage | null = null;
    let again = 3;
    try {
      for (let at = 0; at < want && last?.more !== false; at += AT_ONCE) {
        const limit = Math.min(AT_ONCE, want - at);
        const next = await api.get<Omit<ParkedPage, "more">>(
          `/api/intake/review/parked?limit=${limit}&offset=${at}`,
        );
        const changed =
          (last && last.total !== next.total) ||
          next.items.some((item) => items.has(item.proposal_id));
        if (changed && (again -= 1) >= 0) {
          items.clear();
          last = null;
          at = -AT_ONCE;
          continue;
        }
        next.items.forEach((item) => items.set(item.proposal_id, item));
        last = { ...next, more: at + next.items.length < next.total };
      }
    } catch (e) {
      logger.warn("set-aside list not available", {
        component: "SetAside",
        metadata: { error: String(e) },
      });
      return false;
    }
    if (last) setPage({ ...last, items: [...items.values()] });
    return true;
  }, []);

  useEffect(() => {
    void read(PAGE);
  }, [read]);

  const showMore = async (loaded: number) => {
    setBusy(true);
    setAsked(true);
    setNoAnswer(false);
    setNoAnswer(!(await read(loaded + PAGE)));
    setBusy(false);
  };

  if (!page?.total) return null;
  return (
    <section
      aria-label="Set aside"
      className="mt-8 rounded-lg border border-[var(--bz-border)] p-4"
    >
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className={cn(
          "min-h-11 w-full text-left text-[14px] text-[var(--tx-pure)]",
          FOCUS,
        )}
      >
        <span className="block font-semibold">
          Set aside by the system: {page.total.toLocaleString("en-GB")}{" "}
          {page.total === 1 ? "document" : "documents"} in the last {page.days}{" "}
          days
        </span>
        <span className="block text-[13px] text-[var(--tx-secondary)]">
          Nothing to do here. {open ? "Close" : "Open"} the list
          {open
            ? ". Only documents you may see are in it."
            : " if a document is missing."}
        </span>
      </button>
      {open && (
        <>
          <ul className="mt-3 divide-y divide-[var(--bz-border)]">
            {page.items.map((item) => {
              const id = item.proposal_id;
              const see = shown === id ? "Hide" : "See it";
              return (
                <li key={id} className="py-3">
                  <div className="flex flex-wrap items-center gap-3">
                    <div className="min-w-0 flex-1 basis-60">
                      <p className="text-[14px] font-semibold text-[var(--tx-pure)] first-letter:uppercase">
                        {name(item)}
                      </p>
                      <p className="text-[13px] break-words text-[var(--tx-secondary)]">
                        {item.why} {arrived(item)}
                      </p>
                    </div>
                    <button
                      type="button"
                      className={BUTTON}
                      aria-expanded={shown === id}
                      aria-label={`${see}: the ${name(item)}, ${item.why} ${arrived(item)}`}
                      onClick={() => setShown(shown === id ? null : id)}
                    >
                      {see}
                    </button>
                  </div>
                  {shown === id && <Shown item={item} />}
                </li>
              );
            })}
          </ul>
          {(page.more || asked) && (
            <button
              type="button"
              className={cn(BUTTON, "mt-3")}
              // It stays when the list ends, and is never disabled: the keyboard keeps its place.
              aria-disabled={busy || !page.more}
              onClick={() => {
                if (!busy && page.more) void showMore(page.items.length);
              }}
            >
              {page.more ? "Show more" : "End of the list"}
            </button>
          )}
          {noAnswer && (
            <Notice tone="wait" role="alert" className="mt-3">
              The list did not answer. Try again.
            </Notice>
          )}
        </>
      )}
    </section>
  );
}
