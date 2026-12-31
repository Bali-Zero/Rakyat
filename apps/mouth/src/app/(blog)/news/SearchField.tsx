"use client";

import { useEffect, useRef } from "react";

/**
 * The news search box. It works without script; with it, the field follows the
 * address (Clear, All, Back) while a reader who just searched keeps the focus.
 */
export default function SearchField({
  query,
}: {
  query: string;
}): React.JSX.Element {
  const input = useRef<HTMLInputElement>(null);
  const shown = useRef(query);
  useEffect(() => {
    // Not on mount: it would erase what was typed before the script arrived.
    if (shown.current === query) return;
    shown.current = query;
    if (input.current) input.current.value = query;
  }, [query]);

  return (
    <input
      ref={input}
      id="news-q"
      type="search"
      name="q"
      defaultValue={query}
      maxLength={100}
    />
  );
}
