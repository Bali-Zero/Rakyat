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

export function SetAside({ onBack }: { onBack: () => void }) {
  const [page, setPage] = useState<ParkedPage | null>(null);
  const [open, setOpen] = useState(false);
  const [shown, setShown] = useState<number | null>(null);
  const [preview, setPreview] = useState<Preview>();
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<{ ok: boolean; text: string } | null>(null);
  const looking = useRef<number | null>(null);
  const url = useRef<string>(undefined);

  const read = useCallback(async (offset: number) => {
    try {
      const next = await api.get<ParkedPage>(
        `/api/intake/review/parked?limit=${PAGE}&offset=${offset}`,
      );
      setPage((now) => {
        if (!now || offset === 0) return next;
        // A paper that arrived meanwhile moves the others down: none is shown twice.
        const here = new Set(now.items.map((i) => i.proposal_id));
        const more = next.items.filter((i) => !here.has(i.proposal_id));
        return { ...next, items: [...now.items, ...more] };
      });
    } catch (e) {
      logger.warn("set-aside list not available", {
        component: "SetAside",
        metadata: { error: String(e) },
      });
      if (offset > 0) setSaid({ ok: false, text: "The list did not answer." });
    }
  }, []);

  useEffect(() => {
    void read(0);
  }, [read]);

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
    looking.current = id;
    drop();
    setShown(id);
    if (id === null) return;
    const loaded = await loadPreview(id);
    if (looking.current !== id) {
      if (loaded.url) URL.revokeObjectURL(loaded.url);
      return;
    }
    url.current = loaded.url;
    setPreview(loaded);
  };

  const putBack = async (item: Parked) => {
    setBusy(true);
    setSaid(null);
    const gone = () => {
      if (looking.current === item.proposal_id) void show(null);
      setPage(
        (now) =>
          now && {
            ...now,
            total: Math.max(now.total - 1, 0),
            items: now.items.filter((i) => i !== item),
          },
      );
    };
    try {
      await api.post(`/api/intake/review/${item.proposal_id}/recover`, {});
      gone();
      setSaid({ ok: true, text: `The ${name(item)} is back in the queue.` });
      onBack();
    } catch (e) {
      const moved = e instanceof ApiError && [404, 409].includes(e.status);
      if (moved) gone();
      setSaid({
        ok: false,
        text: moved
          ? `The ${name(item)} is no longer set aside: somebody else already moved it.`
          : `The ${name(item)} was not put back. Try again.`,
      });
    } finally {
      setBusy(false);
    }
  };

  if (!page || (page.total === 0 && !said)) return null;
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
      {said && (
        <Notice
          tone={said.ok ? "ok" : "wait"}
          role={said.ok ? "status" : "alert"}
          className="mt-3"
        >
          {said.text}
        </Notice>
      )}
      {open && (
        <>
          <ul className="mt-3 divide-y divide-[var(--bz-border)]">
            {page.items.map((item) => {
              const id = item.proposal_id;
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
                      aria-label={`${shown === id ? "Hide" : "See"} the ${name(item)}, ${item.why}`}
                      onClick={() => void show(shown === id ? null : id)}
                    >
                      {shown === id ? "Hide" : "See it"}
                    </button>
                    <button
                      type="button"
                      className={BUTTON}
                      disabled={busy}
                      aria-label={`Put the ${name(item)} back in the queue, ${item.why}`}
                      onClick={() => void putBack(item)}
                    >
                      Put it back
                    </button>
                  </div>
                  {shown === id && (
                    <div className="mt-3">
                      <DocumentPreview
                        name={name(item)}
                        preview={preview}
                        onBroken={() =>
                          void loadText(id).then((text) => {
                            if (looking.current === id) setPreview(text);
                          })
                        }
                      />
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
          {page.items.length < page.total && (
            <button
              type="button"
              className={cn(BUTTON, "mt-3")}
              onClick={() => void read(page.items.length)}
            >
              Show more
            </button>
          )}
        </>
      )}
    </section>
  );
}
