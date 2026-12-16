/**
 * Analytics utility for tracking CRM events
 * Sends events to the analytics service for monitoring usage patterns
 */

import type { AnalyticsProperties } from "./types/common";
import { logger } from "./logger";
import { toError } from "./types/common";
import { trackFunnelEvent } from "@balizero/core/analytics";
import { getOrCreateSessionId } from "@balizero/core/auth";

export interface AnalyticsEvent {
  event_name: string;
  timestamp: string;
  user_id?: string;
  session_id?: string;
  properties: AnalyticsProperties;
}

let sessionId: string | null = null;

/**
 * Initialize analytics session
 */
export function initializeAnalytics(): void {
  if (typeof window !== "undefined" && !sessionId) {
    sessionId = `session-${Date.now()}-${Math.random().toString(36).substr(2, 9)}`;
  }
}

/**
 * Track a user action/event
 */
export function trackEvent(
  eventName: string,
  properties?: AnalyticsProperties,
  userId?: string,
): void {
  if (typeof window === "undefined") return;

  initializeAnalytics();

  const event: AnalyticsEvent = {
    event_name: eventName,
    timestamp: new Date().toISOString(),
    user_id: userId,
    session_id: sessionId || undefined,
    properties: properties || {},
  };

  // Log to logger in development
  if (process.env.NODE_ENV === "development") {
    logger.debug("Analytics event", {
      component: "Analytics",
      action: "trackEvent",
      metadata: { eventName, userId },
    });
  }

  // Send to analytics endpoint if configured
  if (process.env.NEXT_PUBLIC_ANALYTICS_ENDPOINT) {
    sendAnalyticsEvent(event);
  }
}

/**
 * Send an event without the generic browser session or user identifiers.
 *
 * Callers remain responsible for a closed property allowlist. Visa Oracle
 * uses this path so its policy-safe events cannot inherit the broader CRM
 * analytics correlation boundary.
 */
export function trackPiiFreeEvent(
  eventName: string,
  properties: AnalyticsProperties,
): void {
  if (typeof window === "undefined") return;

  const event: AnalyticsEvent = {
    event_name: eventName,
    timestamp: new Date().toISOString(),
    properties,
  };
  if (process.env.NEXT_PUBLIC_ANALYTICS_ENDPOINT) {
    sendAnalyticsEvent(event);
  }
}

/**
 * Track view mode changes
 */
export function trackViewModeChange(newMode: "desk" | "kanban" | "list"): void {
  trackEvent("view_mode_changed", {
    view_mode: newMode,
    timestamp: Date.now(),
  });
}

/**
 * Track filter application
 */
export function trackFilterApplied(
  filterType: "status" | "type" | "assigned_to",
  filterValue: string,
): void {
  trackEvent("filter_applied", {
    filter_type: filterType,
    filter_value: filterValue,
    timestamp: Date.now(),
  });
}

/**
 * Track filter removal
 */
export function trackFilterRemoved(filterType: string): void {
  trackEvent("filter_removed", {
    filter_type: filterType,
    timestamp: Date.now(),
  });
}

/**
 * Track sort operation
 */
export function trackSortApplied(
  sortField: string,
  sortOrder: "asc" | "desc",
): void {
  trackEvent("sort_applied", {
    sort_field: sortField,
    sort_order: sortOrder,
    timestamp: Date.now(),
  });
}

/**
 * Track search operation
 */
export function trackSearch(query: string, resultsCount: number): void {
  trackEvent("search_performed", {
    query_length: query.length,
    results_count: resultsCount,
    timestamp: Date.now(),
  });
}

/**
 * Track case status change
 */
export function trackCaseStatusChanged(
  caseId: number,
  oldStatus: string,
  newStatus: string,
): void {
  trackEvent("case_status_changed", {
    case_id: caseId,
    old_status: oldStatus,
    new_status: newStatus,
    timestamp: Date.now(),
  });
}

/**
 * Track pagination
 */
export function trackPaginationChange(
  pageNumber: number,
  itemsPerPage: number,
): void {
  trackEvent("pagination_changed", {
    page_number: pageNumber,
    items_per_page: itemsPerPage,
    timestamp: Date.now(),
  });
}

/**
 * Send analytics event to backend (if endpoint is configured)
 */
async function sendAnalyticsEvent(event: AnalyticsEvent): Promise<void> {
  try {
    const endpoint = process.env.NEXT_PUBLIC_ANALYTICS_ENDPOINT;
    if (!endpoint) return;

    await fetch(endpoint, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(event),
      keepalive: true, // Ensures request completes even if page unloads
    });
  } catch (error) {
    // Silently fail - don't interrupt user experience for analytics
    logger.warn(
      "Failed to send analytics event",
      { component: "Analytics", action: "sendAnalyticsEvent" },
      toError(error),
    );
  }
}

/**
 * Get current session ID
 */
export function getSessionId(): string | null {
  initializeAnalytics();
  return sessionId;
}

// ============================================================
// GA4 Custom Events — Conversion Funnel
// ============================================================

type GtagWindow = typeof window & { gtag?: (...args: unknown[]) => void };

/**
 * Send a custom event to GA4 via gtag.
 * No-op if gtag is not loaded (GA4 not configured).
 */
function sendGA4Event(
  eventName: string,
  params: Record<string, string | number | boolean>,
): void {
  if (typeof window === "undefined") return;
  const win = window as GtagWindow;
  if (typeof win.gtag !== "function") return;
  win.gtag("event", eventName, params);
}

/**
 * Track the public "Ask Zantara" FAB: panel open, topic routing, and the
 * consultant handoff to WhatsApp. GA4 events: `zantara_open`,
 * `zantara_topic_click` (with `topic`), `zantara_whatsapp_click`.
 */
export function trackZantaraFAB(
  action: "open" | "topic_click" | "whatsapp_click",
  topic?: string,
): void {
  const eventName = `zantara_${action}`;
  const params: Record<string, string | boolean> = {
    event_category: "ZantaraFAB",
    transport_type: "beacon",
    ...(topic ? { topic } : {}),
  };
  sendGA4Event(eventName, params);
  trackEvent(eventName, topic ? { topic } : {});
}

/**
 * Track a captured lead intent at the WhatsApp handoff — fired by
 * WhatsAppLeadButton once POST /api/lead/capture has returned 201 and a
 * `lead_intents` row exists. `source` is a LeadSource wire value.
 *
 * Despite the `lead_created` event name, this is NOT the CRM client row.
 * That row is written later by `scripts/lead_intent_matcher.py`, a
 * server-side cron that sets `lead_intents.matched_client_id` and
 * `clients.lead_source`; with no browser there, the CRM event cannot be
 * emitted through `window.gtag` at all. So this counts intents, not
 * clients, and the two numbers are expected to differ.
 *
 * The event name is load-bearing for the KPI dashboards that read
 * `lead_created` — rename only as a deliberate, coordinated change.
 */
export function trackLeadCreated(source: string): void {
  sendGA4Event("lead_created", { event_category: "Conversion", source });
  trackEvent("lead_created", { source });
}

/**
 * Track the lead-capture WhatsApp handoff (WhatsAppLeadButton — articles +
 * KBLI Navigator). Fired BEFORE navigating to wa.me; `transport_type:
 * "beacon"` makes the hit survive the redirect. When capture succeeded,
 * `lead_intent_id` joins this GA4 session to the lead_intents/CRM
 * attribution row written by POST /api/lead/capture.
 */
export function trackLeadWhatsAppCTA(
  source: string,
  params: {
    captured: boolean;
    lead_intent_id?: string;
    result_ref?: string;
  },
): void {
  sendGA4Event("lead_whatsapp_cta", {
    event_category: "Conversion",
    source,
    captured: params.captured,
    transport_type: "beacon",
    ...(params.lead_intent_id ? { lead_intent_id: params.lead_intent_id } : {}),
    ...(params.result_ref ? { result_ref: params.result_ref } : {}),
  });
  trackEvent("lead_whatsapp_cta", { source, ...params });
  // Backend funnel store only. `trackFunnelEvent` would ALSO call gtag, so one
  // click reached GA4 twice — the second hit without a top-level `source`
  // (its payload is a JSON string), inflating lead_whatsapp_cta and leaving
  // half the events unattributed. The GA4 hit above is the only one.
  void postFunnelEventToBackend("lead_whatsapp_cta", { source, ...params });
}

/**
 * POST a funnel event to the backend store WITHOUT a gtag hit — for events
 * whose GA4 hit is already sent by `sendGA4Event` with flat, reportable
 * params. Same body as `trackFunnelEvent` (session_id, event, payload,
 * hostname) so the backend funnel rows are unchanged.
 */
async function postFunnelEventToBackend(
  event: Parameters<typeof trackFunnelEvent>[0],
  payload: Record<string, unknown>,
): Promise<void> {
  if (typeof window === "undefined") return;
  try {
    await fetch("/api/analytics/funnel-event", {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: getOrCreateSessionId(),
        event,
        payload,
        hostname: window.location.hostname,
      }),
      keepalive: true,
    });
  } catch {
    /* silent — analytics never blocks UX */
  }
}

// ============================================================
// Client Tool Tracking — Visa Oracle, KBLI, Tax, Property
// ============================================================

// --- Visa Oracle ---

/** Track chat question sent in Visa Oracle */
export function trackVisaChatQuestion(remaining: number): void {
  sendGA4Event("visa_chat_question", {
    event_category: "VisaOracle",
    questions_remaining: remaining,
  });
  trackEvent("visa_chat_question", { questions_remaining: remaining });
  void trackFunnelEvent("visa_chat_question", {
    sessionId: getOrCreateSessionId(),
    payload: { questions_remaining: remaining },
  });
}

/** Track WhatsApp CTA shown or clicked */
export function trackVisaWhatsAppCTA(
  action: "shown" | "clicked",
  trigger: string,
): void {
  sendGA4Event("visa_whatsapp_cta", {
    event_category: "VisaOracle",
    action,
    trigger,
  });
  trackEvent("visa_whatsapp_cta", { action, trigger });
  void trackFunnelEvent("visa_whatsapp_cta", {
    sessionId: getOrCreateSessionId(),
    payload: { action, trigger },
  });
}

// --- KBLI Navigator ---

/** Track KBLI code page viewed */
export function trackKBLICodeViewed(code: string, tier: string): void {
  sendGA4Event("kbli_code_viewed", {
    event_category: "KBLI",
    kbli_code: code,
    tier,
  });
  trackEvent("kbli_code_viewed", { kbli_code: code, tier });
  void trackFunnelEvent("kbli_code_viewed", {
    sessionId: getOrCreateSessionId(),
    payload: { kbli_code: code, tier },
  });
}

/** Track KBLI search performed */
export function trackKBLISearch(query: string, resultCount: number): void {
  sendGA4Event("kbli_search", {
    event_category: "KBLI",
    query_length: query.length,
    result_count: resultCount,
  });
  trackEvent("kbli_search", {
    query_length: query.length,
    result_count: resultCount,
  });
  void trackFunnelEvent("kbli_search", {
    sessionId: getOrCreateSessionId(),
    payload: { query_length: query.length, result_count: resultCount },
  });
}

/** Track ZantaraChat question on KBLI page */
export function trackKBLIChatQuestion(code: string): void {
  sendGA4Event("kbli_chat_question", {
    event_category: "KBLI",
    kbli_code: code,
  });
  trackEvent("kbli_chat_question", { kbli_code: code });
  void trackFunnelEvent("kbli_chat_question", {
    sessionId: getOrCreateSessionId(),
    payload: { kbli_code: code },
  });
}

// --- Tax ---

/** Track tax dashboard viewed */
export function trackTaxDashboardViewed(
  status: string,
  obligationCount: number,
): void {
  sendGA4Event("tax_dashboard_viewed", {
    event_category: "Tax",
    tax_status: status,
    obligation_count: obligationCount,
  });
  trackEvent("tax_dashboard_viewed", {
    tax_status: status,
    obligation_count: obligationCount,
  });
  void trackFunnelEvent("tax_dashboard_viewed", {
    sessionId: getOrCreateSessionId(),
    payload: { tax_status: status, obligation_count: obligationCount },
  });
}

// --- Property ---

/** Single dispatch path for property CTA clicks (MYTHOS D5 consolidation).
 * "property_cta_clicked" is the canonical event name; the typed `cta_type`
 * payload param disambiguates the surface (article CTA, map analyze, …). */
function dispatchPropertyCTAClicked(
  payload: Record<string, string | number> & { cta_type: string },
): void {
  sendGA4Event("property_cta_clicked", {
    event_category: "Property",
    ...payload,
  });
  trackEvent("property_cta_clicked", payload);
  void trackFunnelEvent("property_cta_clicked", {
    sessionId: getOrCreateSessionId(),
    payload,
  });
}

/** Track property analyze button clicked */
export function trackPropertyAnalyzeCTA(lat: number, lng: number): void {
  dispatchPropertyCTAClicked({ cta_type: "analyze", lat, lng });
}

/** Track property WhatsApp CTA click */
export function trackPropertyWACTA(): void {
  sendGA4Event("property_whatsapp_cta", {
    event_category: "Property",
    cta_type: "whatsapp",
  });
  trackEvent("property_whatsapp_cta", { cta_type: "whatsapp" });
  void trackFunnelEvent("property_whatsapp_cta", {
    sessionId: getOrCreateSessionId(),
    payload: { cta_type: "whatsapp" },
  });
}

/** Track buyer profile selection (WNI / WNA individual / WNA PT PMA).
 * Sent through sendGA4Event + trackEvent, never trackFunnelEvent: the backend funnel
 * allowlist (ALLOWED_EVENTS) does not carry these two selector events, and
 * adding them there is out of scope here — see
 * test_analytics_funnel_parity.py. */
export function trackPropertyBuyerSelected(buyerType: string): void {
  sendGA4Event("property_buyer_selected", {
    event_category: "Property",
    buyer_type: buyerType,
  });
  trackEvent("property_buyer_selected", { buyer_type: buyerType });
}

/** Track intended-use selection (own-use / villa rental / restaurant / …).
 * Sent through sendGA4Event + trackEvent, never trackFunnelEvent — see
 * trackPropertyBuyerSelected above. */
export function trackPropertyUseSelected(useType: string): void {
  sendGA4Event("property_use_selected", {
    event_category: "Property",
    use_type: useType,
  });
  trackEvent("property_use_selected", { use_type: useType });
}

// ============================================================
// Funnel Home-Block CTA Helpers
// Dispatches to GA4 + internal CRM bus + funnel store.
// Used by FunnelFeature component for main CTA, consult/pricing
// CTA, search submit, and suggestion chip interactions.
// ============================================================

type FunnelCTAAction =
  "cta_click" | "consult_click" | "search_submit" | "suggestion_click";

/** Generic funnel home-block CTA dispatcher.
 * Fires triple-dispatch: GA4 + internal CRM bus + funnel store.
 * Used directly by FunnelFeature for cross-funnel callsites (pricing CTA,
 * search submit). Per-funnel wrappers below for typed callsites.
 */
export function trackFunnelCTA(
  funnel: "visa" | "kbli" | "tax" | "property",
  action: FunnelCTAAction,
  extra?: Record<string, string | number | boolean>,
): void {
  // Event name: e.g. "visa_cta_click", "kbli_search_submit".
  // MYTHOS D5: property's canonical CTA-click event is "property_cta_clicked"
  // (pre-existing GA4 history). The grid-derived "property_cta_click" was
  // never in FUNNEL_EVENTS/ALLOWED_EVENTS, so the backend silently dropped
  // every property home-block CTA click — canonicalize here instead.
  const eventName =
    funnel === "property" && action === "cta_click"
      ? "property_cta_clicked"
      : `${funnel}_${action}`;
  const params = { event_category: "FunnelCTA", funnel, ...extra };
  sendGA4Event(eventName, params);
  trackEvent(eventName, { funnel, ...extra });
  void trackFunnelEvent(
    // Cast is safe: every name constructed above is in FUNNEL_EVENTS
    // (guarded by test_analytics_funnel_parity.py + funnel-view.test.ts).
    eventName as Parameters<typeof trackFunnelEvent>[0],
    { sessionId: getOrCreateSessionId(), payload: { funnel, ...extra } },
  );
}

/** Track Visa Oracle funnel block CTA interactions */
export function trackVisaCTA(
  action: FunnelCTAAction,
  extra?: Record<string, string | number | boolean>,
): void {
  trackFunnelCTA("visa", action, extra);
}

/** Track KBLI Navigator funnel block CTA interactions */
export function trackKBLICTA(
  action: FunnelCTAAction,
  extra?: Record<string, string | number | boolean>,
): void {
  trackFunnelCTA("kbli", action, extra);
}

/** Track Tax Intelligence funnel block CTA interactions */
export function trackTaxCTA(
  action: FunnelCTAAction,
  extra?: Record<string, string | number | boolean>,
): void {
  trackFunnelCTA("tax", action, extra);
}

/** Track Property Map funnel home-block CTA interactions */
export function trackPropertyCTA(
  action: FunnelCTAAction,
  extra?: Record<string, string | number | boolean>,
): void {
  trackFunnelCTA("property", action, extra);
}

// ============================================================
// Hero Section CTA Tracking
// Thin wrappers for the two hero CTAs — triple-dispatch
// (GA4 + internal CRM bus + funnel store) via trackFunnelEvent.
// ============================================================

type HeroCTAEvent = "hero_cta_book_call" | "hero_cta_read_dispatch";

/**
 * Track a hero section CTA click.
 * Triple-dispatch: GA4 + internal CRM bus + funnel store.
 *
 * @param event - Canonical event name from FUNNEL_EVENTS
 */
export function trackHeroCTA(event: HeroCTAEvent): void {
  sendGA4Event(event, { event_category: "Hero" });
  trackEvent(event, { section: "hero" });
  void trackFunnelEvent(event, {
    sessionId: getOrCreateSessionId(),
    payload: { section: "hero" },
  });
}
