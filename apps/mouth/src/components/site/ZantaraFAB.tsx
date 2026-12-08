"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { BZLogo } from "@balizero/core/components/BZLogo";
import { useR19 } from "@/components/r19/R19Presentation";
import { trackZantaraFAB } from "@/lib/analytics";
import { buildWhatsAppLink } from "@/lib/whatsapp-utm";

// Zantara FAB — premium pill with lotus glyph.
// Fixed bottom-right. Opens a triage panel: each topic routes to the live
// Zantara tool for that domain, and a consultant handoff on WhatsApp sits
// underneath. Until 2026-12-07 the button had no click handler at all.

export interface ZantaraTopic {
  id: "visa" | "company" | "tax" | "property" | "compliance";
  label: string;
  tool: string;
  href: string;
}

// Same five categories as the homepage hero (Entry.tsx), so the FAB and the
// hero speak one language. Compliance has no self-serve tool yet, so it goes
// straight to a consultant.
export const ZANTARA_TOPICS: ZantaraTopic[] = [
  {
    id: "visa",
    label: "Visas & residence",
    tool: "Visa Oracle",
    href: "/visa-oracle",
  },
  {
    id: "company",
    label: "Business & company",
    tool: "KBLI Navigator",
    href: "/kbli",
  },
  { id: "tax", label: "Tax", tool: "Tax calendar", href: "/tax-calendar" },
  {
    id: "property",
    label: "Property",
    tool: "Eligibility check",
    href: "/property/eligibility",
  },
  {
    id: "compliance",
    label: "Compliance",
    tool: "Talk to a consultant",
    href: buildWhatsAppLink(
      "home",
      "Hi Bali Zero, I came from Ask Zantara and have a compliance question.",
    ),
  },
];

export const ZANTARA_HANDOFF_HREF = buildWhatsAppLink(
  "home",
  "Hi Bali Zero, I came from Ask Zantara and would like to talk to a consultant.",
);

export function ZantaraFAB() {
  const isR19 = useR19();
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const titleId = useId();
  const buttonRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  const close = useCallback((returnFocus: boolean) => {
    setOpen(false);
    if (returnFocus) buttonRef.current?.focus();
  }, []);

  const toggle = () => {
    setOpen((wasOpen) => {
      if (!wasOpen) trackZantaraFAB("open");
      return !wasOpen;
    });
  };

  // Escape closes; a click outside the panel and the button closes.
  useEffect(() => {
    if (!open) return;
    panelRef.current?.querySelector<HTMLElement>("a")?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close(true);
    };
    const onPointer = (e: PointerEvent) => {
      const t = e.target as Node;
      if (panelRef.current?.contains(t) || buttonRef.current?.contains(t)) {
        return;
      }
      close(false);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onPointer);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onPointer);
    };
  }, [open, close]);

  return (
    <>
      {open && (
        <div
          ref={panelRef}
          id={panelId}
          role="dialog"
          aria-modal="false"
          aria-labelledby={titleId}
          data-testid="zantara-panel"
          className="zantara-panel fixed z-[51] rounded-2xl p-5"
          style={{
            // Button sits at inline bottom/right 24 with a 56–60px height, so
            // the panel opens just above it.
            right: 24,
            bottom: 100,
            maxHeight: "calc(100vh - 124px)",
            overflowY: "auto",
            width: "min(340px, calc(100vw - 32px))",
            background: "var(--r19-paper, #ffffff)",
            color: "var(--r19-ink, #1f2937)",
            border: "1px solid rgba(0,0,0,0.08)",
            boxShadow: "0 16px 48px rgba(0,0,0,0.18)",
          }}
        >
          <p
            id={titleId}
            className="font-bold"
            style={{ fontSize: 16, marginBottom: 4 }}
          >
            Where should we start?
          </p>
          <p style={{ fontSize: 13, opacity: 0.75, marginBottom: 14 }}>
            Zantara&apos;s tools answer the common questions. For your specific
            case, a Bali Zero consultant takes over on WhatsApp.
          </p>
          <ul className="flex flex-col gap-2" style={{ listStyle: "none" }}>
            {ZANTARA_TOPICS.map((topic) => (
              <li key={topic.id}>
                <a
                  href={topic.href}
                  data-topic={topic.id}
                  onClick={() => trackZantaraFAB("topic_click", topic.id)}
                  {...(topic.href.startsWith("https://wa.me/")
                    ? { target: "_blank", rel: "noopener noreferrer" }
                    : {})}
                  className="flex items-center justify-between rounded-xl px-3 py-2 transition-colors hover:bg-black/5"
                  style={{ border: "1px solid rgba(0,0,0,0.08)", fontSize: 14 }}
                >
                  <span className="font-semibold">{topic.label}</span>
                  <span style={{ fontSize: 12, opacity: 0.7 }}>
                    {topic.tool} →
                  </span>
                </a>
              </li>
            ))}
          </ul>
          <a
            href={ZANTARA_HANDOFF_HREF}
            target="_blank"
            rel="noopener noreferrer"
            data-testid="zantara-handoff"
            onClick={() => trackZantaraFAB("whatsapp_click")}
            className="mt-4 flex items-center justify-center rounded-xl px-3 py-3 font-semibold"
            style={{
              background: "var(--r19-copper, #a44b36)",
              color: "#ffffff",
              fontSize: 14,
            }}
          >
            Talk to a consultant on WhatsApp
          </a>
        </div>
      )}
      <button
        ref={buttonRef}
        type="button"
        id="zantara-fab"
        aria-label="Ask Zantara, your AI assistant"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={toggle}
        className="fab-zantara fixed z-[50] flex items-center gap-3 rounded-full transition-all hover:-translate-y-1 hover:scale-[1.03] group p-[10px] sm:pr-[20px]"
        style={{
          background:
            "var(--r19-slate, linear-gradient(135deg, #a78bfa 0%, #6d28d9 100%))",
          boxShadow:
            "var(--r19-fab-shadow, 0 8px 32px rgba(139, 92, 246, 0.5)), inset 0 1px 0 rgba(255,255,255,0.2)",
          border: "1px solid rgba(255,255,255,0.18)",
          bottom: 24,
          right: 24,
        }}
      >
        {/* Lotus disc */}
        <span
          aria-hidden="true"
          className="flex items-center justify-center rounded-full shrink-0 relative"
          style={{
            width: 40,
            height: 40,
            background: "rgba(255,255,255,0.22)",
          }}
        >
          {isR19 ? (
            <BZLogo
              variant="zantara"
              size={24}
              className="object-contain brightness-0 invert"
            />
          ) : (
            <img
              src="/static/zantara-lotus.png"
              alt=""
              style={{
                width: 24,
                height: 24,
                objectFit: "contain",
                filter: "brightness(0) invert(1)",
              }}
            />
          )}
          {/* Online pulse */}
          <span
            className="absolute rounded-full"
            style={{
              top: -2,
              right: -2,
              width: 14,
              height: 14,
              background: "#22c55e",
              border: "2px solid var(--r19-slate, #6d28d9)",
              boxShadow: "0 0 10px rgba(34,197,94,0.8)",
            }}
          />
        </span>

        <span className="fab-label hidden sm:flex flex-col items-start leading-none">
          <span
            className="font-bold"
            style={{
              color: "#ffffff",
              fontSize: 13,
              letterSpacing: "0.02em",
            }}
          >
            Ask Zantara
          </span>
          <span
            className="mt-1"
            style={{
              color: "rgba(255,255,255,0.85)",
              fontSize: 10,
              fontWeight: 500,
              letterSpacing: "0.05em",
              textTransform: "uppercase",
            }}
          >
            AI · Consultant backup
          </span>
        </span>
      </button>
    </>
  );
}
