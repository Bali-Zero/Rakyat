"use client";

import {
  useState,
  type CSSProperties,
  type FocusEventHandler,
  type MouseEvent,
  type MouseEventHandler,
  type ReactNode,
} from "react";

import { trackLeadCreated, trackLeadWhatsAppCTA } from "@/lib/analytics";

/** Bare business wa.me link — no-JS href and fallback when capture fails.
 *  Same number used by the backend deeplink builder default. */
export const FALLBACK_WA_URL = "https://wa.me/628213454721";

/**
 * How long we let the capture run before handing off anyway.
 *
 * Measured gap (2026-09-16, GARUDA VOA lane): the fetch below carried no
 * timeout, so a request that never settles left `pending` true forever. The
 * click handler calls preventDefault() unconditionally and then returns early
 * while pending, so in that state the anchor's own href is dead too: the
 * visitor taps a WhatsApp button and nothing happens, with no error and no
 * way to retry short of reloading. The lead is not merely uncaptured — it is
 * lost, which is the one outcome this component exists to prevent. Six
 * seconds is longer than the capture has ever taken in production and far
 * shorter than a person's patience with a button that does nothing.
 */
export const CAPTURE_TIMEOUT_MS = 6000;

export interface WhatsAppLeadButtonProps {
  /** LeadSource wire value (backend enum): "article" | "kbli_navigator" | ... */
  source: string;
  /** Bullet rows rendered under "Context:" in the WhatsApp message. */
  whatsappContext: { label: string; value: string }[];
  /** Free-form payload for the lead_intents.context JSONB column. */
  context?: Record<string, unknown>;
  utm?: Record<string, unknown>;
  /** Shareable result reference (e.g. KBLI code → balizero.com/kbli/<code>). */
  resultHash?: string;
  fallbackHref?: string;
  className?: string;
  style?: CSSProperties;
  /** Hover/focus hooks for callers that style their own hover state
   *  (NavWhatsAppCTA). They never touch the capture or the handoff. */
  onMouseEnter?: MouseEventHandler<HTMLAnchorElement>;
  onMouseLeave?: MouseEventHandler<HTMLAnchorElement>;
  onFocus?: FocusEventHandler<HTMLAnchorElement>;
  onBlur?: FocusEventHandler<HTMLAnchorElement>;
  children: ReactNode;
}

/**
 * Tracked WhatsApp handoff: POST /api/lead/capture (writes a lead_intents
 * row, anonymous — no PII), then navigates to the returned pre-filled
 * wa.me deeplink. Any failure falls back to the bare wa.me link so the
 * user is never blocked by our own funnel.
 */
export function WhatsAppLeadButton({
  source,
  whatsappContext,
  context,
  utm,
  resultHash,
  fallbackHref = FALLBACK_WA_URL,
  className,
  style,
  onMouseEnter,
  onMouseLeave,
  onFocus,
  onBlur,
  children,
}: WhatsAppLeadButtonProps) {
  const [pending, setPending] = useState(false);

  const handoff = async (e: MouseEvent<HTMLAnchorElement>) => {
    e.preventDefault();
    if (pending) return;
    setPending(true);
    try {
      const res = await fetch("/api/lead/capture", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        keepalive: true,
        // An abort lands in the catch below, which is the fallback handoff —
        // so a stalled capture degrades to the bare wa.me link instead of
        // stranding the visitor. AbortSignal.timeout is absent in older
        // engines and in some test environments; there it simply stays
        // undefined and the behaviour is exactly what it was before.
        signal: AbortSignal.timeout?.(CAPTURE_TIMEOUT_MS),
        body: JSON.stringify({
          source,
          context: context ?? {},
          whatsapp_context: whatsappContext,
          result_hash: resultHash,
          utm,
        }),
      });
      if (!res.ok) throw new Error(`capture failed ${res.status}`);
      const json = (await res.json()) as {
        whatsapp_url: string;
        lead_intent_id?: string;
      };
      trackLeadWhatsAppCTA(source, {
        captured: true,
        lead_intent_id: json.lead_intent_id,
        result_ref: resultHash,
      });
      // Only after the 201 is parsed: a lead_intents row now exists, so the
      // intent is captured rather than merely attempted. In the catch below
      // no row was written, which is why this does not fire there.
      trackLeadCreated(source);
      window.location.href = json.whatsapp_url;
    } catch {
      // Fallback handoff still counts as a CTA click — captured=false
      // distinguishes it (no lead_intents row was written).
      trackLeadWhatsAppCTA(source, { captured: false, result_ref: resultHash });
      window.location.href = fallbackHref;
    } finally {
      setPending(false);
    }
  };

  return (
    <a
      href={fallbackHref}
      onClick={handoff}
      onMouseEnter={onMouseEnter}
      onMouseLeave={onMouseLeave}
      onFocus={onFocus}
      onBlur={onBlur}
      className={className}
      style={style}
      aria-busy={pending}
      data-lead-source={source}
    >
      {children}
    </a>
  );
}
