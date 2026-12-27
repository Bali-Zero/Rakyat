"use client";

/**
 * Notifications desk — concept-K v2 "TEPAT FORTE"
 * (R19-KITA-20260914/fusion/concept.md), SAETTA-R19K window K2c.
 *
 * A hairline ledger of automated email alerts: a Masthead, a DeskStrip
 * carrying the count/filters/search, and rows with a delivery STATUS (word +
 * outlined square pill) and a derived SEVERITY (word + pip). Neither is
 * ownership — copper never appears here, because no row's next actor is
 * derivable from an automated alert. That is also why `--state-danger` is
 * GONE from this file: on kita it resolves to copper, so using it for a
 * failed delivery made the page claim a viewer was the next actor on a
 * record nobody owns. Urgency now reads `--state-warning`, and every
 * coloured state still carries its WORD.
 *
 * `token-drain.residuals.guard.test.ts` was re-pinned in the same change:
 * it still pins this file to `--state-success` / `--state-warning` as proof
 * of the WS2 token drain, and its hex / rgba / palette assertions — the
 * drain's real teeth — are untouched. Only the colour changed.
 *
 * STATUS uses a page-local square pill (not the shared `StatePill`, which is
 * `rounded-full` and only carries the four ownership tones — it has no
 * `--state-warning`/`--state-danger` tone to give). SEVERITY is a second,
 * independent word-plus-pip mark derived client-side from `alert_type`: the
 * only shape the backend sends is the type string, so the four severities
 * (critical/high/medium/low) are read out of it here rather than adding a
 * field the backend does not have.
 */

import React, { useState, useEffect, useRef } from "react";
import { Loader2, Pause, RefreshCw, Search } from "lucide-react";
import { api } from "@/lib/api";
import { logger } from "@/lib/logger";
import { useToast } from "@/components/ui/toast";
import { toast } from "sonner";
import { cn } from "@/lib/utils";
import {
  CellStack,
  DeskStrip,
  EmptyState,
  EYEBROW,
  FOCUS,
  HairlineBody,
  HairlineGrid,
  HairlineHead,
  HairlineRow,
  Masthead,
  Notice,
  NumberedList,
  SERIF,
  SERIF_SECTION,
  StatePill,
  TABULAR,
  type NumberedItem,
} from "@/components/workspace/r19";

interface NotificationStats {
  total_alerts_24h: number;
  total_alerts_7d: number;
  total_alerts_30d: number;
  pending_count: number;
  sent_count_24h: number;
  failed_count_24h: number;
  alerts_by_type: Record<string, number>;
  alerts_by_status: Record<string, number>;
  top_clients: Array<{
    id: number;
    name: string;
    email: string | null;
    alert_count: number;
  }>;
}

interface Alert {
  id: number;
  client_id: number;
  client_name: string;
  client_email: string | null;
  alert_type: string;
  status: string;
  email_subject: string | null;
  created_at: string;
  sent_at: string | null;
  error_message: string | null;
}

// ── severity: word + pip, derived from `alert_type` ────────────────────────
// critical = FILLED copper pip, high = HOLLOW copper pip, medium = warning,
// low = muted. The word is always present; the pip alone never carries it.
// Copper is never a fill except this sanctioned critical pip.
type Severity = "critical" | "high" | "medium" | "low";

function severityOf(alertType: string): Severity {
  if (
    alertType.includes("critical") ||
    alertType === "visa_emergency" ||
    alertType === "visa_expired" ||
    alertType === "passport_expired"
  )
    return "critical";
  if (alertType.includes("warning")) return "high";
  if (alertType === "birthday") return "low";
  return "medium";
}

const SEVERITY_LABEL: Record<Severity, string> = {
  critical: "Critical",
  high: "High",
  medium: "Medium",
  low: "Low",
};

const SEVERITY_TONE: Record<Severity, string> = {
  critical: "text-[var(--bz-copper-text)]",
  high: "text-[var(--bz-copper-text)]",
  medium: "text-[var(--state-warning)]",
  low: "text-[var(--tx-secondary)]",
};

function SeverityMark({ severity }: { severity: Severity }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 text-[10px] font-[650] uppercase tracking-[0.1em]",
        SEVERITY_TONE[severity],
      )}
    >
      <span
        aria-hidden="true"
        className={cn(
          "h-1.5 w-1.5 shrink-0 rounded-full border border-current",
          severity === "critical" && "bg-current",
        )}
      />
      {SEVERITY_LABEL[severity]}
    </span>
  );
}

// ── delivery status: outlined SQUARE pill ───────────────────────────────────
// The concept's `.state{border-radius:2px}` square, not the shared
// `StatePill`'s `rounded-full`, which carries only the four ownership tones.
// None of the three tones below is the danger token: it is gone from this
// file, for the reason in the header.
const STATUS_LABEL: Record<string, string> = {
  sent: "Sent",
  pending: "Pending",
  failed: "Failed",
  suppressed: "Cancelled",
};

// The reason the backend writes on an alert it holds back while the automatic
// expiry e-mails to clients are switched off. It is copied from
// backend/app/modules/notifications/service.py (EMAILS_OFF_REASON): keep the
// two strings identical, the page compares them exactly.
const EMAILS_OFF_REASON = "Client expiry emails are switched off";
const HELD_LABEL = "Not sent: e-mails are off";

function isHeldByEmailSwitch(alert: {
  status: string;
  error_message: string | null;
}): boolean {
  return (
    alert.status === "suppressed" && alert.error_message === EMAILS_OFF_REASON
  );
}

const STATUS_TONE: Record<string, string> = {
  sent: "text-[var(--state-success)] border-[var(--state-success)]",
  pending: "text-[var(--state-warning)] border-[var(--state-warning)]",
  // `failed` is a TERMINAL failure, not an active alarm: law #3 binds it —
  // muted, never danger, plus the word "Failed" the pill already carries.
  failed: "text-[var(--tx-secondary)] border-[var(--line-control)]",
};

function StatusPill({ status, held }: { status: string; held?: boolean }) {
  const label = held ? HELD_LABEL : (STATUS_LABEL[status] ?? status);
  const tone =
    STATUS_TONE[status] ??
    "text-[var(--tx-secondary)] border-[var(--line-control)]";
  return (
    <span
      className={cn(
        // The held label is long: let it wrap inside its column (and on a
        // phone) instead of pushing the row wider.
        "inline-flex min-h-6 max-w-full items-center gap-1.5 rounded-[2px] border bg-transparent px-2.5 py-0.5 text-left leading-tight",
        "text-[10px] font-[650] uppercase tracking-[0.12em]",
        tone,
      )}
    >
      <span
        aria-hidden="true"
        className="h-1.5 w-1.5 shrink-0 rounded-full bg-current"
      />
      {label}
    </span>
  );
}

function humanizeType(type: string): string {
  return type.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

const STATUS_FILTERS: Array<{ value: string; label: string }> = [
  { value: "", label: "All" },
  { value: "pending", label: "Pending" },
  { value: "sent", label: "Sent" },
  { value: "failed", label: "Failed" },
  // Every `suppressed` alert, the held ones and the cancelled ones: each row
  // keeps its own label.
  { value: "suppressed", label: "Not sent" },
];

// The list is read from /alerts, a page at a time, with the filters sent to the
// server: the dashboard route only carries the latest 50, so a client outside
// them used to read as "no notifications match".
const ALERTS_PATH = "/api/admin/notifications/alerts";
const PAGE_SIZE = 100;
const LOOK_BACK_DAYS = 30;
const SEARCH_DELAY_MS = 300;

interface AlertsPage {
  alerts: Alert[];
  total: number;
  has_more: boolean;
}

// FastAPI emits zoned timestamps with up to six fractional digits.
const ALERT_TIMESTAMP =
  /^(?!0000)\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$/;

function isAlertTimestamp(value: unknown): value is string {
  if (
    typeof value !== "string" ||
    !ALERT_TIMESTAMP.test(value) ||
    !Number.isFinite(Date.parse(value))
  ) {
    return false;
  }
  // Date.parse can roll February 30 into March. Check the calendar date
  // separately so an offset crossing midnight cannot change the comparison.
  const date = value.slice(0, 10);
  return new Date(date).toISOString().slice(0, 10) === date;
}

async function readAlertsPage(
  before: Pick<Alert, "created_at" | "id"> | null,
  filters: { status: string; type: string; search: string },
): Promise<AlertsPage> {
  const query = new URLSearchParams({
    limit: String(PAGE_SIZE),
    days: String(LOOK_BACK_DAYS),
  });
  if (before) {
    // Keep the database's microseconds. A Date conversion would round to
    // milliseconds and could skip alerts in the same burst.
    query.set("before_created_at", before.created_at);
    query.set("before_id", String(before.id));
  } else {
    query.set("offset", "0");
  }
  if (filters.status) query.set("status", filters.status);
  if (filters.type) query.set("alert_type", filters.type);
  if (filters.search) query.set("search", filters.search);
  // ApiClient resolves a 204 or a non-JSON success to {}. Validate the rows
  // and the server's paging rule before replacing data or advancing the boundary.
  const page = await api.crm.request<AlertsPage>(
    `${ALERTS_PATH}?${query.toString()}`,
  );
  if (
    !page ||
    !Array.isArray(page.alerts) ||
    !Number.isSafeInteger(page.total) ||
    page.total < page.alerts.length ||
    page.alerts.length > PAGE_SIZE ||
    typeof page.has_more !== "boolean" ||
    (page.has_more &&
      (!page.alerts.length || page.alerts.length === page.total)) ||
    (!before && !page.has_more && page.alerts.length !== page.total) ||
    page.alerts.some(
      (row) =>
        !row ||
        !Number.isSafeInteger(row.id) ||
        row.id < 1 ||
        !Number.isSafeInteger(row.client_id) ||
        typeof row.client_name !== "string" ||
        typeof row.alert_type !== "string" ||
        typeof row.status !== "string" ||
        !isAlertTimestamp(row.created_at) ||
        (row.sent_at !== null && !isAlertTimestamp(row.sent_at)) ||
        [row.client_email, row.email_subject, row.error_message].some(
          (field) => field !== null && typeof field !== "string",
        ),
    ) ||
    new Set(page.alerts.map((row) => row.id)).size !== page.alerts.length
  ) {
    throw new Error("Invalid notification list");
  }
  return page;
}

const TYPE_FILTERS: Array<{ value: string; label: string }> = [
  { value: "", label: "All types" },
  { value: "passport_warning", label: "Passport warning" },
  { value: "passport_critical", label: "Passport critical" },
  { value: "passport_expired", label: "Passport expired" },
  { value: "visa_warning", label: "Visa warning" },
  { value: "visa_critical", label: "Visa critical" },
  { value: "visa_emergency", label: "Visa emergency" },
  { value: "visa_expired", label: "Visa expired" },
  { value: "birthday", label: "Birthday" },
];

// ── system status notice ────────────────────────────────────────────────────
const SYSTEM_STATUS_COPY: Record<
  string,
  { tone: "ok" | "you" | "wait" | "warn"; sentence: string }
> = {
  healthy: { tone: "ok", sentence: "All systems operational." },
  // A fleet-wide health status is not derived from viewer + record, so it is
  // never copper — "you" would claim the signed-in viewer is the next actor,
  // which a system-wide condition can't demonstrate. Warning: urgency, not
  // ownership.
  degraded: {
    tone: "warn",
    sentence: "Multiple failures detected — attention required.",
  },
  pending: { tone: "wait", sentence: "Pending alerts backlog — processing." },
  backlogged: {
    tone: "wait",
    sentence: "Pending alerts backlog — processing.",
  },
};

/**
 * The shared `Notice` has three tones — you / ok / wait — and no warning.
 * `components/workspace/r19/**` is another window's perimeter while it is being
 * upgraded to v2, so this page does NOT add a tone there. It wraps the
 * primitive and overrides its boundary and text through `className`, which
 * tailwind-merge resolves in favour of the later class. No class string is
 * copied out of the module; when v2 ships a warning tone this wrapper becomes a
 * one-line adapter and is deleted, not kept beside it.
 */
function DeskNotice({
  tone,
  role,
  className,
  children,
}: {
  tone: "you" | "ok" | "wait" | "warn";
  role?: "alert" | "status";
  className?: string;
  children: React.ReactNode;
}) {
  if (tone === "warn") {
    return (
      <Notice
        tone="wait"
        role={role}
        className={cn(
          "border-[var(--state-warning)] text-[var(--state-warning)]",
          className,
        )}
      >
        {children}
      </Notice>
    );
  }
  return (
    <Notice tone={tone} role={role} className={className}>
      {children}
    </Notice>
  );
}

function systemStatusCopy(status: string) {
  return (
    SYSTEM_STATUS_COPY[status] ?? {
      tone: "wait" as const,
      sentence: "Status unknown.",
    }
  );
}

// ── stat band ────────────────────────────────────────────────────────────
function StatCell({
  label,
  value,
  tone = "ink",
}: {
  label: string;
  value: number;
  tone?: "ink" | "warn" | "you" | "ok" | "muted";
}) {
  const toneClass =
    tone === "warn"
      ? "text-[var(--state-warning)]"
      : tone === "you"
        ? "text-[var(--bz-copper-text)]"
        : tone === "ok"
          ? "text-[var(--state-success)]"
          : tone === "muted"
            ? "text-[var(--tx-secondary)]"
            : "text-[var(--tx-pure)]";
  return (
    <div className="min-h-[72px] min-w-0 border-[var(--bz-border)] px-4 py-3 [&:not(:last-child)]:border-r">
      <span className={EYEBROW}>{label}</span>
      <span
        className={cn(
          "my-1 block text-[22px] leading-none tracking-[-0.02em]",
          toneClass,
        )}
        style={{ ...SERIF, ...TABULAR }}
      >
        {value}
      </span>
    </div>
  );
}

// The backend only suppresses this client's e-mail reminders (the sendable
// alert types) that are already pending and were created in the last 24 hours.
// Bell/CRM rows and older reminders are untouched; it stores no pause, so
// alerts created later are sent as usual. The copy must say exactly that.
const PAUSE_CONFIRM_COPY =
  "Cancel this client's e-mail reminders still waiting from the last 24 hours? Older reminders, bell alerts and new alerts are not affected. New alerts are not paused.";
const PAUSE_DONE_COPY =
  "Waiting e-mail reminders from the last 24 hours were cancelled, if there were any. New alerts are not paused.";

export default function NotificationsDashboardPage() {
  const { success, error } = useToast();
  const [isLoading, setIsLoading] = useState(true);
  const [stats, setStats] = useState<NotificationStats | null>(null);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [total, setTotal] = useState<number | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [listChanged, setListChanged] = useState(false);
  // The list has its own loading and failure, apart from the tiles: a list
  // that failed is never shown as "no notifications".
  const [settledListSeq, setSettledListSeq] = useState<number | null>(null);
  const listLoading = settledListSeq === null;
  const [listFailed, setListFailed] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [moreFailed, setMoreFailed] = useState(false);
  const [systemStatus, setSystemStatus] = useState<string>("unknown");
  const [filterStatus, setFilterStatus] = useState<string>("");
  const [filterType, setFilterType] = useState<string>("");
  // `searchQuery` is what the box shows; `search` is what the server is asked
  // for, about 300 ms after the last key.
  const [searchQuery, setSearchQuery] = useState("");
  const [search, setSearch] = useState("");
  const [expandedAlert, setExpandedAlert] = useState<number | null>(null);
  const [isRetrying, setIsRetrying] = useState(false);
  // Read and set in the same tick as the click: two clicks in one frame both
  // pass a check on state, and each request re-sends every failed alert to
  // its client. The state only drives what the button shows.
  const retryInFlight = useRef(false);
  // A poll can finish after a manual refresh. Order dashboard reads separately
  // so polling never invalidates an in-flight list request.
  const dashboardSeq = useRef(0);
  // Each list request takes a number; an answer whose number is no longer the
  // latest arrived late and is dropped.
  const listSeq = useRef(0);
  const filtersRef = useRef({ status: "", type: "", search: "" });
  filtersRef.current = { status: filterStatus, type: filterType, search };

  /** The first page for the filters in force; `clear` empties the rows first. */
  const loadFirstPage = async (clear: boolean) => {
    const seq = ++listSeq.current;
    setLoadingMore(false);
    setMoreFailed(false);
    setListFailed(false);
    setSettledListSeq(null);
    if (clear) {
      setAlerts([]);
      setTotal(null);
      setHasMore(false);
      setListChanged(false);
    }
    try {
      const page = await readAlertsPage(null, filtersRef.current);
      if (seq !== listSeq.current) return;
      setAlerts(page.alerts);
      setListChanged(false);
      setTotal(page.total);
      setHasMore(page.has_more);
    } catch {
      if (seq !== listSeq.current) return;
      setListFailed(true);
      // Transport errors can contain the search text, including client data.
      logger.error("Failed to load notification alerts");
    } finally {
      if (seq === listSeq.current) setSettledListSeq(seq);
    }
  };

  const loadMore = async () => {
    const last = alerts[alerts.length - 1];
    // A refresh advances listSeq before React can disable the old button.
    // Only the render that settled the latest request may use its cursor.
    if (settledListSeq !== listSeq.current || !last || !hasMore) return;
    const seq = ++listSeq.current;
    setLoadingMore(true);
    setMoreFailed(false);
    try {
      const page = await readAlertsPage(last, filtersRef.current);
      if (seq !== listSeq.current) return;
      const shown = new Set(alerts.map((row) => row.id));
      const fresh = page.alerts.filter((row) => !shown.has(row.id));
      if (page.alerts.length > 0 && !fresh.length) {
        throw new Error("The notification list did not advance");
      }
      const expectedMore = alerts.length + fresh.length < page.total;
      if (page.total !== total || page.has_more !== expectedMore) {
        setListChanged(true);
      }
      setAlerts((rows) => [...rows, ...fresh]);
      setTotal(page.total);
      setHasMore(page.has_more);
    } catch {
      if (seq !== listSeq.current) return;
      // The rows already on screen stay.
      setMoreFailed(true);
      logger.error("Failed to load more notification alerts");
    } finally {
      if (seq === listSeq.current) {
        setSettledListSeq(seq);
        setLoadingMore(false);
      }
    }
  };

  const loadDashboard = async () => {
    const seq = ++dashboardSeq.current;
    try {
      const data = await api.crm.request<{
        stats: typeof stats;
        system_status: typeof systemStatus;
      }>("/api/admin/notifications/dashboard");
      if (seq !== dashboardSeq.current) return;
      setStats(data.stats);
      // dashboard_summary.py returns a STRING here ("healthy" / "degraded"),
      // and every read below calls string methods on it. Anything else took
      // the whole page down to its error boundary — `systemStatus.charAt is
      // not a function` — which is how a shape change in one field would
      // cost the reader the entire notifications desk. Coerced, never
      // guessed: an unusable value reads "unknown", which the copy below
      // already has a sentence for.
      setSystemStatus(
        typeof data.system_status === "string" ? data.system_status : "unknown",
      );
    } catch {
      if (seq !== dashboardSeq.current) return;
      error("Failed to load dashboard", "Please try again");
      logger.error("Failed to load notifications dashboard");
    } finally {
      if (seq === dashboardSeq.current) setIsLoading(false);
    }
  };

  // The tiles are read again every 30 s; the list is not, so a poll never
  // takes away rows the reader has paged in. Refresh, Retry and Pause read
  // both.
  useEffect(() => {
    loadDashboard();
    const interval = setInterval(loadDashboard, 30000);
    return () => {
      clearInterval(interval);
      dashboardSeq.current += 1;
    };
  }, []);

  useEffect(() => {
    const wanted = searchQuery.trim();
    if (wanted === search) return;
    const timer = setTimeout(() => setSearch(wanted), SEARCH_DELAY_MS);
    return () => clearTimeout(timer);
  }, [searchQuery, search]);

  // A change of filter starts again from the first page.
  useEffect(() => {
    loadFirstPage(true);
  }, [filterStatus, filterType, search]);

  const refreshAll = () => {
    loadDashboard();
    loadFirstPage(false);
  };

  const handleRetryFailed = async () => {
    if (retryInFlight.current) return;
    retryInFlight.current = true;
    setIsRetrying(true);
    try {
      const result = await api.crm.request("/api/admin/notifications/retry", {
        method: "POST",
        body: JSON.stringify({}),
      });
      success("Retry completed", (result as { message: string }).message);
      refreshAll();
    } catch (err) {
      // No answer is not "nothing was sent": the server may still be working
      // through the list, and a second request would send those mails again.
      error(
        "Retry failed",
        "The server may still be sending. Refresh and check the failed count before retrying.",
      );
    } finally {
      retryInFlight.current = false;
      setIsRetrying(false);
    }
  };

  const handlePauseClient = (clientId: number) => {
    toast(PAUSE_CONFIRM_COPY, {
      action: {
        label: "Cancel reminders",
        onClick: async () => {
          try {
            await api.crm.request(
              `/api/admin/notifications/pause-client?client_id=${clientId}`,
              {
                method: "POST",
              },
            );
            success("Cancel request done", PAUSE_DONE_COPY);
            refreshAll();
          } catch (err) {
            error("Could not cancel the waiting reminders", "Please try again");
          }
        },
      },
      cancel: { label: "Keep them", onClick: () => toast.dismiss() },
    });
  };

  // The server already applied the filters: these are the rows on screen.
  const filteredAlerts = alerts;
  const heldCount = filteredAlerts.filter(isHeldByEmailSwitch).length;

  if (isLoading) {
    return (
      <div className="flex h-[50vh] items-center justify-center">
        <Loader2
          className="h-8 w-8 animate-spin text-[var(--tx-secondary)]"
          aria-hidden="true"
        />
      </div>
    );
  }

  const filtersActive = Boolean(search || filterStatus || filterType);
  const countText = total === 1 ? "1 alert" : `${total} alerts`;
  const matchText = filtersActive ? (total === 1 ? " matches" : " match") : "";
  const summary = `${countText}${matchText} in the last ${LOOK_BACK_DAYS} days`;
  const clearFilters = () => {
    setSearchQuery("");
    setSearch("");
    setFilterStatus("");
    setFilterType("");
  };

  const statusCopy = systemStatusCopy(systemStatus);

  const topClientItems: NumberedItem[] = (stats?.top_clients ?? [])
    .slice(0, 5)
    .map((client) => ({
      id: String(client.id),
      title: client.name,
      detail: client.email,
      tone: "wait",
      right: (
        <div className="flex items-center gap-3">
          <span
            className="text-[11px] text-[var(--tx-secondary)]"
            style={TABULAR}
          >
            {client.alert_count} alerts
          </span>
          <button
            type="button"
            aria-label={`Cancel waiting e-mail reminders for ${client.name}`}
            onClick={() => handlePauseClient(client.id)}
            className={cn(
              "grid h-8 w-8 place-items-center border border-[var(--line-control)] text-[var(--tx-secondary)] hover:text-[var(--tx-pure)]",
              FOCUS,
            )}
          >
            <Pause className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>
      ),
    }));

  return (
    <div className="@container p-4 md:p-6">
      <Masthead
        eyebrow="Ops"
        title="Notifications"
        subtitle="Monitor automated email alerts and delivery health."
        className="mb-5"
        right={
          <>
            <button
              type="button"
              onClick={refreshAll}
              className={cn(
                "inline-flex min-h-11 items-center gap-2 border border-[var(--line-control)] bg-transparent px-3.5 text-[12px] font-[650] text-[var(--tx-pure)] hover:bg-[var(--bz-card-hover)]",
                FOCUS,
              )}
            >
              <RefreshCw className="h-4 w-4" aria-hidden="true" />
              Refresh
            </button>
            {stats?.failed_count_24h ? (
              <button
                type="button"
                onClick={handleRetryFailed}
                disabled={isRetrying}
                aria-busy={isRetrying}
                title="Re-sends every failed alert of the last 7 days"
                className={cn(
                  "inline-flex min-h-11 items-center gap-2 border border-[var(--bz-copper)] bg-transparent px-3.5 text-[12px] font-[650] text-[var(--bz-copper-text)] hover:bg-[var(--bz-card-hover)]",
                  isRetrying && "cursor-not-allowed opacity-60",
                  FOCUS,
                )}
              >
                <RefreshCw
                  className={cn("h-4 w-4", isRetrying && "animate-spin")}
                  aria-hidden="true"
                />
                {/* The server retries every failed alert of the last 7 days,
                    not the 24-hour count of the tile below: the label names
                    the scope instead of a number it would not honour. */}
                {isRetrying ? "Retrying…" : "Retry failed · 7 days"}
              </button>
            ) : null}
          </>
        }
      />

      <DeskNotice
        tone={statusCopy.tone}
        role={
          statusCopy.tone === "you" || statusCopy.tone === "warn"
            ? "alert"
            : "status"
        }
        className="mb-4"
      >
        <strong className="font-[650]">
          System status:{" "}
          {systemStatus.charAt(0).toUpperCase() + systemStatus.slice(1)}.
        </strong>{" "}
        {statusCopy.sentence}
      </DeskNotice>

      {heldCount > 0 && (
        <DeskNotice tone="wait" role="status" className="mb-4">
          Automatic expiry e-mails to clients are switched off. These alerts
          were not sent.
        </DeskNotice>
      )}

      {stats && (
        <div className="mb-4 grid grid-cols-2 border-y border-[var(--bz-border)] md:grid-cols-4">
          <StatCell label="24h alerts" value={stats.total_alerts_24h} />
          <StatCell label="Pending" value={stats.pending_count} tone="warn" />
          <StatCell label="Sent · 24h" value={stats.sent_count_24h} tone="ok" />
          <StatCell
            label="Failed · 24h"
            value={stats.failed_count_24h}
            // A raw fleet-wide failure count is not viewer+record derived,
            // so it is never copper — warning: urgency, not ownership.
            tone={stats.failed_count_24h > 0 ? "warn" : "muted"}
          />
        </div>
      )}

      {/* The available desk width also depends on the workspace sidebar.
          Put search and type on their own row before they crowd out status. */}
      <DeskStrip
        className="@max-5xl:static @max-5xl:grid @max-5xl:h-auto @max-5xl:grid-cols-[auto_auto_minmax(0,1fr)] @max-5xl:py-2 @max-5xl:[&>div:last-child]:col-span-full @max-5xl:[&>div:last-child]:w-full"
        count={total ?? "–"}
        countLabel={
          total === null
            ? listFailed
              ? "Alerts: count unavailable"
              : "Alerts: counting"
            : summary
        }
        filters={
          <>
            <select
              aria-label="Filter by status"
              value={filterStatus}
              onChange={(e) => setFilterStatus(e.target.value)}
              className={cn(
                "h-11 w-full min-w-0 border border-[var(--line-control)] bg-transparent px-2 text-sm text-[var(--tx-pure)] @5xl:hidden",
                // DeskStrip clips outer outlines. Override the light theme's global offset.
                "focus-visible:outline-2 focus-visible:outline-offset-[-3px]! focus-visible:outline-[var(--bz-focus-ring)]",
              )}
            >
              {STATUS_FILTERS.map((f) => (
                <option key={f.value || "all"} value={f.value}>
                  {f.label}
                </option>
              ))}
            </select>
            <div className="hidden min-w-0 items-center gap-1.5 overflow-x-auto @5xl:flex">
              {STATUS_FILTERS.map((f) => (
                <StatePill
                  key={f.value || "all"}
                  tone="wait"
                  label={f.label}
                  pressed={filterStatus === f.value}
                  onClick={() => setFilterStatus(f.value)}
                />
              ))}
            </div>
          </>
        }
        right={
          <>
            <div className="relative min-w-0 flex-1">
              <Search
                className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--tx-secondary)]"
                aria-hidden="true"
              />
              <input
                type="search"
                aria-label="Search notifications"
                placeholder="Search clients…"
                value={searchQuery}
                maxLength={100}
                onChange={(e) => setSearchQuery(e.target.value)}
                className={cn(
                  "h-11 w-full min-w-0 border border-[var(--line-control)] bg-transparent pl-8 pr-2 text-base text-[var(--tx-pure)] placeholder:text-[var(--tx-secondary)] @5xl:h-9 @5xl:w-48 @5xl:text-[12px]",
                  "focus:border-[var(--bz-copper)] focus:outline-none",
                )}
              />
            </div>
            <select
              aria-label="Filter by type"
              value={filterType}
              onChange={(e) => setFilterType(e.target.value)}
              className={cn(
                "h-11 min-w-0 max-w-[42%] border border-[var(--line-control)] bg-transparent px-2 text-sm text-[var(--tx-pure)] @5xl:h-9 @5xl:max-w-none @5xl:text-[12px]",
                "focus:border-[var(--bz-copper)] focus:outline-none",
              )}
            >
              {TYPE_FILTERS.map((t) => (
                <option key={t.value || "all"} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
          </>
        }
      />

      <p className="mb-2 mt-2 text-[11px] text-[var(--tx-secondary)]">
        {total === null
          ? listFailed
            ? null
            : `Counting the alerts of the last ${LOOK_BACK_DAYS} days…`
          : listChanged
            ? `Alerts changed. Showing ${filteredAlerts.length}. Refresh to update the list.`
            : `${summary}. Showing ${filteredAlerts.length}.`}
      </p>

      {/* HairlineGrid sets --cols inline. Supply a responsive value so the
          visible columns and the grid always change together. */}
      <HairlineGrid
        cols="var(--alert-columns, minmax(0,1fr) 44px)"
        className="@3xl:[--alert-columns:minmax(170px,1.8fr)_minmax(130px,1fr)_150px_minmax(130px,1.3fr)_88px_44px]"
      >
        <HairlineHead>
          <span>Client</span>
          <span className="@max-3xl:hidden">Type</span>
          <span className="@max-3xl:hidden">Status</span>
          <span className="@max-3xl:hidden">Subject</span>
          <span className="@max-3xl:hidden">Time</span>
          <span className="sr-only">Actions</span>
        </HairlineHead>
        <HairlineBody>
          {filteredAlerts.length === 0 && listLoading ? (
            <div className="flex h-24 items-center justify-center">
              <Loader2
                className="h-6 w-6 animate-spin text-[var(--tx-secondary)]"
                aria-hidden="true"
              />
            </div>
          ) : filteredAlerts.length === 0 && listFailed ? (
            <EmptyState
              action={
                <button
                  type="button"
                  onClick={() => loadFirstPage(false)}
                  className="text-[12px] font-[650] text-[var(--bz-copper-text)] underline underline-offset-2"
                >
                  Try again
                </button>
              }
            >
              The notifications could not be loaded.
            </EmptyState>
          ) : filteredAlerts.length === 0 ? (
            <EmptyState
              action={
                filtersActive ? (
                  <button
                    type="button"
                    onClick={clearFilters}
                    className="text-[12px] font-[650] text-[var(--bz-copper-text)] underline underline-offset-2"
                  >
                    Clear filters
                  </button>
                ) : undefined
              }
            >
              {filtersActive
                ? "No notifications match your filters."
                : "No notifications yet."}
            </EmptyState>
          ) : (
            filteredAlerts.map((alert) => {
              const isOpen = expandedAlert === alert.id;
              const ageDays = Math.floor(
                (Date.now() - new Date(alert.created_at).getTime()) / 86400000,
              );
              const ageTag =
                ageDays < 1
                  ? ""
                  : ageDays >= 365
                    ? ` · ${Math.floor(ageDays / 365)}y ago`
                    : ageDays >= 30
                      ? ` · ${Math.floor(ageDays / 30)}mo ago`
                      : ageDays >= 7
                        ? ` · ${Math.floor(ageDays / 7)}w ago`
                        : ` · ${ageDays}d ago`;
              const dateLabel = new Date(alert.created_at).toLocaleDateString(
                "en-US",
                { month: "short", day: "numeric", year: "numeric" },
              );

              return (
                <React.Fragment key={alert.id}>
                  <HairlineRow
                    role="button"
                    tabIndex={0}
                    aria-expanded={isOpen}
                    aria-label={`Notification for ${alert.client_name}`}
                    onClick={() => setExpandedAlert(isOpen ? null : alert.id)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        setExpandedAlert(isOpen ? null : alert.id);
                      }
                    }}
                    className={cn(
                      "cursor-pointer [@media(hover:none)]:pr-0",
                      FOCUS,
                    )}
                    touchAction={
                      <button
                        type="button"
                        aria-label={`Cancel waiting e-mail reminders for ${alert.client_name}`}
                        onClick={(e) => {
                          e.stopPropagation();
                          handlePauseClient(alert.client_id);
                        }}
                        // The row is keyboard-activatable and its own
                        // onKeyDown calls preventDefault() on Enter/Space —
                        // without stopping propagation here that bubbles up
                        // and toggles the row instead of activating Pause.
                        onKeyDown={(e) => e.stopPropagation()}
                        className={cn(
                          "grid h-11 w-11 place-items-center",
                          FOCUS,
                        )}
                      >
                        <Pause className="h-4 w-4" aria-hidden="true" />
                      </button>
                    }
                    actions={
                      <button
                        type="button"
                        aria-label={`Cancel waiting e-mail reminders for ${alert.client_name}`}
                        onClick={(e) => {
                          e.stopPropagation();
                          handlePauseClient(alert.client_id);
                        }}
                        // Same cure as the touchAction Pause button above.
                        onKeyDown={(e) => e.stopPropagation()}
                        className={cn(
                          "grid h-8 w-8 place-items-center border border-[var(--line-control)] text-[var(--tx-secondary)] hover:text-[var(--tx-pure)]",
                          FOCUS,
                        )}
                      >
                        <Pause className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                    }
                  >
                    <div className="min-w-0">
                      <CellStack
                        primary={alert.client_name}
                        secondary={alert.client_email ?? undefined}
                      />
                      {/* The dropped columns, relocated for a phone. Exactly
                          one copy of each value is in the accessibility tree
                          at any width. */}
                      <span className="mt-1 flex flex-wrap items-center gap-2 @3xl:hidden">
                        <StatusPill
                          status={alert.status}
                          held={isHeldByEmailSwitch(alert)}
                        />
                        <span className="text-[11px] text-[var(--tx-secondary)]">
                          {humanizeType(alert.alert_type)}
                        </span>
                        <SeverityMark severity={severityOf(alert.alert_type)} />
                        <span
                          className="text-[11px] text-[var(--tx-secondary)]"
                          style={TABULAR}
                        >
                          {dateLabel}
                          {ageTag}
                        </span>
                        <span className="w-full truncate text-[11px] text-[var(--tx-pure)]">
                          {alert.email_subject}
                        </span>
                      </span>
                    </div>
                    <span className="@max-3xl:hidden">
                      <CellStack
                        primary={humanizeType(alert.alert_type)}
                        secondary={
                          <SeverityMark
                            severity={severityOf(alert.alert_type)}
                          />
                        }
                      />
                    </span>
                    <span className="@max-3xl:hidden">
                      <StatusPill
                        status={alert.status}
                        held={isHeldByEmailSwitch(alert)}
                      />
                    </span>
                    <span
                      className="truncate text-[12px] text-[var(--tx-pure)] @max-3xl:hidden"
                      title={alert.email_subject ?? undefined}
                    >
                      {alert.email_subject}
                    </span>
                    <span
                      className="truncate text-[11px] text-[var(--tx-secondary)] @max-3xl:hidden"
                      style={TABULAR}
                    >
                      {dateLabel}
                      {ageTag}
                    </span>
                  </HairlineRow>
                  {isOpen && (
                    <div className="border-b border-[var(--bz-border)] bg-[var(--bz-card)] px-2.5 py-3">
                      <p className="text-[11px] font-[650] uppercase tracking-[0.1em] text-[var(--tx-secondary)]">
                        Email subject
                      </p>
                      <p className="mt-1 text-[13px] text-[var(--tx-pure)]">
                        {alert.email_subject}
                      </p>
                      {alert.error_message && (
                        <>
                          {/* Warning, not --state-danger. A delivery failure
                              on a fleet-wide alert is URGENCY, and on kita
                              --state-danger resolves to copper, which would
                              claim the viewer is the next actor on a record
                              that is not theirs. The WORD "Error" carries the
                              meaning; the colour only raises the voice. */}
                          <p className="mt-2 text-[11px] font-[650] uppercase tracking-[0.1em] text-[var(--state-warning)]">
                            {/* A held alert did not fail: its text is the
                                reason it was not sent. */}
                            {alert.status === "suppressed" ? "Reason" : "Error"}
                          </p>
                          <p className="mt-1 text-[13px] text-[var(--state-warning)]">
                            {alert.error_message}
                          </p>
                        </>
                      )}
                      {alert.sent_at && (
                        <p
                          className="mt-2 text-[11px] text-[var(--tx-secondary)]"
                          style={TABULAR}
                        >
                          Sent{" "}
                          {new Date(alert.sent_at).toLocaleDateString("en-US", {
                            month: "short",
                            day: "numeric",
                            year: "numeric",
                          })}{" "}
                          {new Date(alert.sent_at).toLocaleTimeString("en-US", {
                            hour: "2-digit",
                            minute: "2-digit",
                          })}
                        </p>
                      )}
                    </div>
                  )}
                </React.Fragment>
              );
            })
          )}
        </HairlineBody>
      </HairlineGrid>

      {listFailed && filteredAlerts.length > 0 && (
        <DeskNotice tone="warn" role="alert" className="mt-3">
          The notifications could not be refreshed. The rows above may be out of
          date.{" "}
          <button
            type="button"
            onClick={() => loadFirstPage(false)}
            className="font-[650] underline underline-offset-2"
          >
            Try again
          </button>
        </DeskNotice>
      )}

      {(hasMore || moreFailed) && (
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={loadMore}
            disabled={loadingMore || listLoading}
            aria-busy={loadingMore}
            className={cn(
              "inline-flex min-h-11 items-center gap-2 border border-[var(--line-control)] bg-transparent px-3.5 text-[12px] font-[650] text-[var(--tx-pure)] hover:bg-[var(--bz-card-hover)]",
              loadingMore && "cursor-not-allowed opacity-60",
              FOCUS,
            )}
          >
            {loadingMore ? "Loading…" : "Load more"}
          </button>
          {moreFailed && (
            <span
              role="alert"
              className="text-[12px] text-[var(--state-warning)]"
            >
              The next alerts could not be loaded. The rows above are still
              here.
            </span>
          )}
        </div>
      )}

      {topClientItems.length > 0 && (
        <section className="mt-6">
          <h2
            className="mb-2 text-[19px] leading-[1.2] tracking-[-0.02em] text-[var(--tx-pure)]"
            style={SERIF_SECTION}
          >
            Top clients
          </h2>
          <p className="mb-2 text-[11px] text-[var(--tx-secondary)]">
            By alert volume, last 30 days.
          </p>
          <NumberedList items={topClientItems} />
        </section>
      )}
    </div>
  );
}
