"use client";

import React, { useEffect, useId, useRef, useState } from "react";
import { cn } from "@/lib/utils";
import { type PortalGlossaryTerm } from "@/lib/portal/glossary";
import { usePortalCopy } from "@/lib/portal/i18n";
import { trackPortalHelp } from "@/lib/portal-analytics";
import { readPortalUsageContext } from "@/lib/portal-usage-context";

/**
 * Term — a glossary word with its definition in a small popover.
 *
 * Opens on tap/click, keyboard focus, and mouse hover; Esc closes it and
 * keeps focus on the word. Open state lives in React, not in a CSS :hover
 * rule, so touch and keyboard users get the same definition as a mouse.
 * The definition is always in the DOM (hidden while closed) and is the
 * trigger's `aria-describedby`, so a screen reader reads it on focus.
 */
export function Term({
  term,
  children,
  className,
}: {
  term: PortalGlossaryTerm;
  /** Visible text; defaults to the term itself. */
  children?: React.ReactNode;
  className?: string;
}) {
  const copy = usePortalCopy();
  const [open, setOpen] = useState(false);
  const id = useId();
  const definitionId = `term-${id}`;
  const rootRef = useRef<HTMLSpanElement>(null);

  // One GA4 event per opening, whether by tap, focus or hover.
  useEffect(() => {
    if (open) {
      trackPortalHelp(
        { event: "help_tooltip_open", term },
        readPortalUsageContext,
      );
    }
  }, [open, term]);

  // A tap opens it; a tap anywhere else closes it again.
  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [open]);

  return (
    <span
      ref={rootRef}
      className={cn("relative inline-block", className)}
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
    >
      <button
        type="button"
        aria-describedby={definitionId}
        aria-expanded={open}
        onClick={() => setOpen(true)}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={(event) => {
          if (event.key === "Escape" && open) {
            event.stopPropagation();
            setOpen(false);
          }
        }}
        className="cursor-help rounded-sm border-b border-dotted border-current [font:inherit] text-inherit focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--bz-copper)]"
      >
        {children ?? term}
      </button>
      <span
        id={definitionId}
        role="tooltip"
        hidden={!open}
        className="absolute left-0 top-full z-20 mt-1.5 w-64 max-w-[80vw] rounded-md border border-[var(--bz-border)] bg-[var(--bz-surface)] px-3 py-2 text-left text-xs font-normal normal-case leading-snug tracking-normal text-[var(--tx-primary)] shadow-md"
      >
        <span className="sr-only">{term}: </span>
        {copy.glossary[term]}
      </span>
    </span>
  );
}
