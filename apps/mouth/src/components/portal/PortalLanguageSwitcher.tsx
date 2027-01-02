"use client";

import React, { useEffect, useRef, useState } from "react";
import { Globe } from "lucide-react";
import { useLanguage } from "@/hooks/useLanguage";
import { usePortalCopy } from "@/lib/portal/i18n";
import type { Language } from "@/lib/schemas/settings";
import { cn } from "@/lib/utils";

const LANGUAGE_OPTIONS: ReadonlyArray<{
  code: Language;
  short: string;
  label: string;
}> = [
  { code: "en", short: "EN", label: "English" },
  { code: "it", short: "IT", label: "Italiano" },
  { code: "id", short: "ID", label: "Bahasa Indonesia" },
  { code: "fr", short: "FR", label: "Français" },
  { code: "ru", short: "RU", label: "Русский" },
];

export function PortalLanguageSwitcher() {
  const { language, setLanguage } = useLanguage();
  const copy = usePortalCopy();
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const itemRefs = useRef<Array<HTMLButtonElement | null>>([]);

  const currentShort =
    LANGUAGE_OPTIONS.find((opt) => opt.code === language)?.short ?? "EN";

  useEffect(() => {
    if (!open) return;
    const activeIndex = Math.max(
      0,
      LANGUAGE_OPTIONS.findIndex((opt) => opt.code === language),
    );
    itemRefs.current[activeIndex]?.focus();

    const onPointerDown = (e: PointerEvent) => {
      if (!containerRef.current?.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        setOpen(false);
        triggerRef.current?.focus();
        return;
      }
      if (e.key === "Tab") {
        e.preventDefault();
        if (e.shiftKey) {
          setOpen(false);
          triggerRef.current?.focus();
          return;
        }
        const tabbables = Array.from(
          document.querySelectorAll<HTMLElement>(
            'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
          ),
        ).filter(
          (el) =>
            !el.closest('[role="menu"]') &&
            !el.closest("[hidden]") &&
            !el.hasAttribute("disabled") &&
            el.getAttribute("aria-hidden") !== "true" &&
            !el.classList.contains("sr-only"),
        );
        const triggerIndex = triggerRef.current
          ? tabbables.indexOf(triggerRef.current)
          : -1;
        const target =
          triggerIndex >= 0 && triggerIndex + 1 < tabbables.length
            ? tabbables[triggerIndex + 1]
            : triggerRef.current;
        setOpen(false);
        target?.focus();
        return;
      }
      if (
        e.key === "ArrowDown" ||
        e.key === "ArrowUp" ||
        e.key === "Home" ||
        e.key === "End"
      ) {
        const items = itemRefs.current.filter(
          (el): el is HTMLButtonElement => el !== null,
        );
        if (items.length === 0) return;
        e.preventDefault();
        const currentIndex = items.indexOf(
          document.activeElement as HTMLButtonElement,
        );
        let nextIndex = 0;
        if (e.key === "Home") {
          nextIndex = 0;
        } else if (e.key === "End") {
          nextIndex = items.length - 1;
        } else if (e.key === "ArrowDown") {
          nextIndex =
            currentIndex < 0 ? 0 : (currentIndex + 1) % items.length;
        } else {
          nextIndex =
            currentIndex <= 0 ? items.length - 1 : currentIndex - 1;
        }
        items[nextIndex]?.focus();
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open, language]);

  return (
    <div ref={containerRef} className="relative shrink-0">
      <button
        ref={triggerRef}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`${copy.header.switchLanguage}: ${currentShort}`}
        onClick={() => setOpen((prev) => !prev)}
        className="inline-flex min-h-11 items-center gap-1 rounded-[0.25rem] px-2 text-xs font-semibold tracking-wide text-[var(--tx-secondary)] transition-colors hover:bg-[var(--background-elevated)] hover:text-[var(--tx-pure)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--bz-copper)]"
      >
        <Globe className="h-4 w-4 shrink-0" aria-hidden="true" />
        <span>{currentShort}</span>
      </button>

      {open && (
        <div
          role="menu"
          aria-label={copy.header.switchLanguage}
          className="absolute right-0 top-full z-[75] mt-1 min-w-[180px] rounded-lg border border-[var(--bz-border)] bg-[var(--bz-card)] p-1 shadow-xl"
        >
          {LANGUAGE_OPTIONS.map((option, index) => {
            const active = option.code === language;
            return (
              <button
                key={option.code}
                ref={(el) => {
                  itemRefs.current[index] = el;
                }}
                type="button"
                role="menuitemradio"
                aria-checked={active}
                onClick={() => {
                  setLanguage(option.code);
                  setOpen(false);
                  triggerRef.current?.focus();
                }}
                className={cn(
                  "flex min-h-11 w-full items-center justify-between gap-3 rounded-md px-3 text-left text-sm transition-colors hover:bg-[var(--bz-base)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--bz-copper)]",
                  active
                    ? "font-semibold text-[var(--bz-copper-text)]"
                    : "text-[var(--tx-primary)]",
                )}
              >
                <span>{option.label}</span>
                <span className="text-[11px] font-semibold text-[var(--tx-secondary)]">
                  {option.short}
                </span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
