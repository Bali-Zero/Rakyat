"use client";

/**
 * What the system set aside without a person, with the reason in words
 * (GET /api/intake/review/parked). Nobody has to work on it, so it is closed until somebody looks
 * for a document that is missing; then the document can be seen and put back in the queue. When
 * the list does not answer, or is empty, this renders nothing.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { FOCUS, Notice } from "@/components/workspace/r19";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";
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
  "text-[var(--tx-pure)] hover:bg-[var(--bz-card-hover)] disabled:opacity-50",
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

/** What happened to one document: said on its own row, also when the row has nothing else left. */
interface Said {
  tone: "ok" | "wait";
  text: string;
  left: boolean;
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

export function SetAside({
  onBack,
  onOpen,
}: {
  onBack: () => void;
  onOpen: (proposalId: number) => void;
}) {
  const [page, setPage] = useState<ParkedPage | null>(null);
  const [open, setOpen] = useState(false);
  const [shown, setShown] = useState<number | null>(null);
  const [preview, setPreview] = useState<Preview>();
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<Record<number, Said>>({});
  const [noMore, setNoMore] = useState(false);
  const looking = useRef<{ id: number } | null>(null);
  const url = useRef<string>(undefined);
  const justLeft = useRef<number | null>(null);
  const justEnded = useRef(false);
  const read = useCallback(async (limit: number, offset: number) => {
    try {
      const page = await api.get<Omit<ParkedPage, "more">>(
        `/api/intake/review/parked?limit=${limit}&offset=${offset}`,
      );
      return { ...page, more: offset + page.items.length < page.total };
    } catch (e) {
      logger.warn("set-aside list not available", {
        component: "SetAside",
        metadata: { error: String(e) },
      });
      return null;
    }
  }, []);

  useEffect(() => {
    void read(PAGE, 0).then((first) => first && setPage(first));
  }, [read]);

  // Documents come in and go out while the list is open, so each time it is read again from the
  // top, as far as it was and one page more: none is skipped.
  const showMore = async (now: ParkedPage) => {
    setBusy(true);
    setNoMore(false);
    const want = now.items.length + PAGE;
    const items = new Map<number, Parked>();
    let next: ParkedPage | null = null;
    for (let at = 0; at < want; at += AT_ONCE) {
      next = await read(Math.min(AT_ONCE, want - at), at);
      next?.items.forEach((item) => items.set(item.proposal_id, item));
      if (!next?.more) break;
    }
    if (next) {
      justEnded.current = !next.more;
      setPage({ ...next, items: [...items.values()] });
      setSaid({});
      if (looking.current && !items.has(looking.current.id)) void show(null);
    } else setNoMore(true);
    setBusy(false);
  };

  const drop = () => {
    if (url.current) URL.revokeObjectURL(url.current);
    url.current = undefined;
    setPreview(undefined);
  };
  useEffect(
    () => () => {
      looking.current = null;
      if (url.current) URL.revokeObjectURL(url.current);
    },
    [],
  );

  const show = async (id: number | null) => {
    const here = id === null ? null : { id };
    looking.current = here;
    drop();
    setShown(id);
    if (id === null) return;
    const loaded = await loadPreview(id);
    if (looking.current !== here) {
      if (loaded.url) URL.revokeObjectURL(loaded.url);
      return;
    }
    url.current = loaded.url;
    setPreview(loaded);
  };

  const putBack = async (item: Parked) => {
    const id = item.proposal_id;
    const say = (tone: Said["tone"], text: string, left: boolean) =>
      setSaid((now) => ({ ...now, [id]: { tone, text, left } }));
    const gone = (tone: Said["tone"], text: string) => {
      if (looking.current?.id === id) void show(null);
      justLeft.current = id;
      say(tone, text, true);
      setPage((now) => now && { ...now, total: Math.max(now.total - 1, 0) });
      onBack();
    };
    setBusy(true);
    try {
      await api.post(`/api/intake/review/${id}/recover`, {});
      gone("ok", `The ${name(item)} is back in the queue.`);
    } catch (e) {
      const status = e instanceof ApiError ? e.status : 0;
      if (status === 404 || status === 409)
        gone(
          "wait",
          `The ${name(item)} is no longer set aside: you or somebody else already moved it.`,
        );
      else if (status >= 400 && status < 500)
        say(
          "wait",
          `The ${name(item)} was not put back, the server refused it. You can try again.`,
          false,
        );
      else
        say(
          "wait",
          "No clear answer from the server. Try again: if it was already done, this page will say so.",
          false,
        );
    } finally {
      setBusy(false);
    }
  };

  if (!page || (page.total === 0 && !page.items.length)) return null;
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
          {open ? "." : " if a document is missing."}
        </span>
      </button>
      {open && (
        <>
          <ul className="mt-3 divide-y divide-[var(--bz-border)]">
            {page.items.map((item) => {
              const id = item.proposal_id;
              const note = said[id];
              const which = `the ${name(item)}, ${item.why} ${arrived(item)}`;
              if (note?.left)
                return (
                  <li
                    key={id}
                    className="flex flex-wrap items-center gap-3 py-3"
                  >
                    <Notice
                      tone={note.tone}
                      role="status"
                      className="min-w-0 flex-1 basis-60"
                    >
                      {note.text}
                    </Notice>
                    <button
                      type="button"
                      // The button that was pressed is gone: the keyboard goes on from here.
                      ref={(button) => {
                        if (!button || justLeft.current !== id) return;
                        justLeft.current = null;
                        button.focus();
                      }}
                      className={BUTTON}
                      aria-label={`Open it: ${which}`}
                      onClick={() => onOpen(id)}
                    >
                      Open it
                    </button>
                  </li>
                );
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
                      aria-label={`${shown === id ? "Hide" : "See it"}: ${which}`}
                      onClick={() => void show(shown === id ? null : id)}
                    >
                      {shown === id ? "Hide" : "See it"}
                    </button>
                    <button
                      type="button"
                      className={BUTTON}
                      disabled={busy}
                      aria-label={`Put it back: ${which}`}
                      onClick={() => void putBack(item)}
                    >
                      Put it back
                    </button>
                  </div>
                  {note && (
                    <Notice tone={note.tone} role="alert" className="mt-3">
                      {note.text}
                    </Notice>
                  )}
                  {shown === id && (
                    <div className="mt-3">
                      <DocumentPreview
                        name={name(item)}
                        preview={preview}
                        onBroken={() => {
                          const here = looking.current;
                          void loadText(id).then((text) => {
                            if (looking.current === here) setPreview(text);
                          });
                        }}
                      />
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
          {page.more ? (
            <button
              type="button"
              className={cn(BUTTON, "mt-3")}
              disabled={busy}
              onClick={() => void showMore(page)}
            >
              Show more
            </button>
          ) : (
            <p
              // The button that was pressed is gone: the keyboard goes on from here.
              ref={(end) => {
                if (!end || !justEnded.current) return;
                justEnded.current = false;
                end.focus();
              }}
              tabIndex={-1}
              className="mt-3 text-[13px] text-[var(--tx-secondary)]"
            >
              These are all of them.
            </p>
          )}
          {noMore && (
            <Notice tone="wait" role="alert" className="mt-3">
              The list did not answer. Try again.
            </Notice>
          )}
        </>
      )}
    </section>
  );
}
