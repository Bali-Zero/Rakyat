"use client";

/**
 * ChatSearch — WhatsApp-style in-thread search for the portal chat.
 *
 * Searches the messages already loaded in the thread (case- and
 * accent-insensitive). Older pages are not searched until the client taps
 * "Load earlier messages"; the hint under the field says so.
 * Enter / ↓ = next (older), Shift+Enter / ↑ = previous (newer), Esc = close.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, ChevronUp, X } from "lucide-react";

export interface SearchableMessage {
  id: string;
  content: string;
}

export function normalizeForSearch(s: string): string {
  return s
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase();
}

/** Ids of messages whose content contains the query, newest first. */
export function findMatches(messages: SearchableMessage[], query: string): string[] {
  const q = normalizeForSearch(query.trim());
  if (!q) return [];
  return messages
    .filter((m) => normalizeForSearch(m.content).includes(q))
    .map((m) => m.id)
    .reverse();
}

interface Props {
  messages: SearchableMessage[];
  /** Called with the id to scroll to and the full set of matches. */
  onChange: (activeId: string | null, matchIds: ReadonlySet<string>) => void;
  onClose: () => void;
  canLoadMore?: boolean;
}

export default function ChatSearch({ messages, onChange, onClose, canLoadMore }: Props) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [index, setIndex] = useState(0);

  const matches = useMemo(() => findMatches(messages, query), [messages, query]);

  useEffect(() => inputRef.current?.focus(), []);
  useEffect(() => setIndex(0), [query]);

  const activeId = matches.length ? matches[Math.min(index, matches.length - 1)] : null;

  useEffect(() => {
    onChange(activeId, new Set(matches));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeId, matches]);

  const step = (dir: 1 | -1) => {
    if (!matches.length) return;
    setIndex((i) => (i + dir + matches.length) % matches.length);
  };

  const close = () => {
    onChange(null, new Set());
    onClose();
  };

  return (
    <div className="mt-3" data-testid="chat-search">
      <div
        className="flex items-center gap-2 rounded-full border px-3 py-1.5"
        style={{ borderColor: "var(--bz-border)", background: "var(--bz-card)" }}
      >
        <input
          ref={inputRef}
          type="search"
          aria-label="Search messages"
          data-testid="chat-search-input"
          placeholder="Search messages…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Escape") close();
            if (e.key === "Enter" || e.key === "ArrowDown") {
              e.preventDefault();
              step(e.shiftKey ? -1 : 1);
            }
            if (e.key === "ArrowUp") {
              e.preventDefault();
              step(-1);
            }
          }}
          className="flex-1 bg-transparent text-sm outline-none"
        />
        <span
          className="text-xs tabular-nums"
          style={{ color: "var(--tx-secondary)" }}
          data-testid="chat-search-count"
          aria-live="polite"
        >
          {query.trim() ? `${matches.length ? Math.min(index, matches.length - 1) + 1 : 0}/${matches.length}` : ""}
        </span>
        <button type="button" aria-label="Previous result" onClick={() => step(-1)} disabled={!matches.length} className="disabled:opacity-30">
          <ChevronDown className="w-4 h-4" />
        </button>
        <button type="button" aria-label="Next result" onClick={() => step(1)} disabled={!matches.length} className="disabled:opacity-30">
          <ChevronUp className="w-4 h-4" />
        </button>
        <button type="button" aria-label="Close search" onClick={close} data-testid="chat-search-close">
          <X className="w-4 h-4" />
        </button>
      </div>
      {canLoadMore && query.trim() && (
        <p className="mt-1 px-3 text-xs" style={{ color: "var(--tx-secondary)" }}>
          Searching loaded messages. Load earlier messages to search further back.
        </p>
      )}
    </div>
  );
}
