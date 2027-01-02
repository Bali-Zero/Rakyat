"use client";

/**
 * Portal Dashboard Page
 *
 * Usa React Query per caching e ottimizzazione
 *
 * SAETTA-R19P W3 (2026-09-13): concept-F "RAPI" presentation pass. Same data
 * flow, same seven sections in the same order — paper/hairline dressing:
 * copper rule + serif masthead, one "next move" band + numbered matter index,
 * three status columns in one frame, quiet chips, numbered actions whose
 * priority is a WORD, and a hairline activity spine. Four colour meanings
 * only: forest = done (--state-success), slate = ours (--state-info), copper =
 * needs you (--bz-copper*), muted = waiting (--tx-secondary). No filled
 * danger/warning rows anywhere on this page.
 */

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import dynamic from "next/dynamic";
import {
  AlertTriangle,
  ChevronRight,
  FileText,
  MessageCircle,
  RefreshCw,
  UserRoundX,
} from "lucide-react";

const TimelineItem = dynamic(
  () => import("./_components/TimelineItem").then((m) => m.TimelineItem),
  { ssr: false },
);
import { cn } from "@/lib/utils";
import {
  usePortalDashboard,
  usePortalDashboardSummary,
  usePortalTimeline,
} from "@/hooks";
import {
  PortalCardSkeleton,
  PortalEmptyState,
  PortalListSkeleton,
  PracticeHeroCard,
  PracticeRecapCard,
  Term,
} from "@/components/portal";
import { deadlineState } from "@/lib/portal/deadline-days";
import { PORTAL_GLOSSARY_TERMS } from "@/lib/portal/glossary";
import {
  formatTemplate,
  usePortalCopy,
  type PortalCopy,
} from "@/lib/portal/i18n";
import { trackPortalHelp } from "@/lib/portal-analytics";
import { readPortalUsageContext } from "@/lib/portal-usage-context";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  PortalLoadTimeout,
  usePortalLoadTimeout,
} from "@/components/portal/PortalLoadTimeout";
import type { TimelineEntry } from "@/lib/api/types/timeline.types";
import { usePortalDateFormat } from "@/lib/format/usePortalDateFormat";
import { DailyEditorialBox } from "@/components/editorial/DailyEditorialBox";
import { lkpmReadState, usePortalLkpmHistory } from "./_lib/overdue";

// ── R19 presentation primitives (page-local, nothing shared is restyled) ──
const SERIF: React.CSSProperties = {
  fontFamily: "var(--font-serif)",
  fontWeight: 450,
};
const EYEBROW =
  "text-[11px] font-semibold uppercase tracking-[0.14em] text-[var(--tx-secondary)]";
const SECTION_H2 = "text-[24px] leading-[1.14] tracking-[-0.02em]";
const HAIRLINE = "border border-[var(--bz-border)]";
const CARD = `rounded-lg bg-[var(--bz-surface)] ${HAIRLINE}`;
const FOCUS =
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--bz-copper)]";

type PillTone = "ok" | "ours" | "you" | "wait";

const PILL_TONE: Record<PillTone, string> = {
  ok: "text-[var(--state-success)] border-[var(--state-success)]",
  ours: "text-[var(--state-info)] border-[var(--state-info)]",
  you: "text-[var(--bz-copper-text)] border-[var(--bz-copper)]",
  wait: "text-[var(--tx-secondary)] border-[var(--bz-border-hover)]",
};

/** Outlined status pill — one vocabulary, four words, never a filled state. */
function StatePill({ tone, label }: { tone: PillTone; label: string }) {
  return (
    <span
      className={cn(
        "inline-flex h-6 items-center gap-[7px] whitespace-nowrap rounded-full border px-[10px] text-[11px] font-semibold uppercase tracking-[0.12em]",
        PILL_TONE[tone],
      )}
    >
      <span
        aria-hidden="true"
        className="h-1.5 w-1.5 rounded-full bg-current"
      />
      {label}
    </span>
  );
}

function Masthead({ copy }: { copy: PortalCopy }) {
  return (
    <section>
      <div
        aria-hidden="true"
        className="w-14 h-[3px] rounded-sm mb-3 bg-[var(--bz-copper)]"
      />
      <h1
        className="text-[clamp(28px,3.2vw,42px)] leading-[1.06] tracking-[-0.03em] text-[var(--tx-pure)]"
        style={SERIF}
      >
        {copy.home.welcomeTitle}
      </h1>
      <p className="mt-1.5 text-sm text-[var(--tx-secondary)]">
        {copy.home.welcomeSubtitle}
      </p>
    </section>
  );
}

function SectionHead({
  title,
  linkLabel,
  href,
}: {
  title: string;
  linkLabel: string;
  href: string;
}) {
  return (
    <div className="mb-3.5 flex items-baseline justify-between gap-4">
      <h2 className={cn(SECTION_H2, "text-[var(--tx-pure)]")} style={SERIF}>
        {title}
      </h2>
      <a
        href={href}
        className="text-xs font-semibold text-[var(--bz-copper-text)] hover:text-[var(--tx-pure)] transition-colors"
      >
        {linkLabel}
      </a>
    </div>
  );
}

const pad2 = (n: number) => String(n).padStart(2, "0");

/** Dashboard Tax card sub-label: WITA-day words, 0 is "Due today", never negative. */
function taxSubLabel(
  nextDeadline: string | null,
  daysToDeadline: number | null,
  copy: PortalCopy,
): string {
  const fmtDays = (n: number) =>
    formatTemplate(n === 1 ? copy.home.daySingular : copy.home.daysPlural, {
      n,
    });
  const fmtOverdue = (n: number) =>
    formatTemplate(n === 1 ? copy.home.dayOverdue : copy.home.daysOverdue, {
      n,
    });
  const dl = deadlineState(nextDeadline);
  if (dl?.kind === "overdue") return fmtOverdue(dl.days);
  if (dl?.kind === "today") return copy.home.dueToday;
  if (dl) return fmtDays(dl.days);
  if (typeof daysToDeadline !== "number") return copy.home.noneTracked;
  if (daysToDeadline < 0) return fmtOverdue(-daysToDeadline);
  return daysToDeadline === 0 ? copy.home.dueToday : fmtDays(daysToDeadline);
}

function getStatusCode(error: unknown): number | undefined {
  if (!error || typeof error !== "object") return undefined;

  const candidate = error as { statusCode?: unknown; status?: unknown };
  if (typeof candidate.statusCode === "number") return candidate.statusCode;
  if (typeof candidate.status === "number") return candidate.status;
  return undefined;
}

function isClientConnectionError(error: unknown): boolean {
  return getStatusCode(error) === 404;
}

export default function PortalHomePage() {
  const router = useRouter();
  const { formatDay } = usePortalDateFormat();
  const copy = usePortalCopy();
  const dashboardQuery = usePortalDashboard();
  const summaryQuery = usePortalDashboardSummary();
  const timelineQuery = usePortalTimeline(20);
  // Not part of portalQueries: an LKPM read failure must not blank the page,
  // but it must never read as "nothing overdue" either (HeroCards).
  const lkpmQuery = usePortalLkpmHistory();

  const { data: dashboard, isLoading: isLoadingDashboard } = dashboardQuery;
  const { data: summary } = summaryQuery;
  const { data: timelineData, isLoading: isLoadingTimeline } = timelineQuery;

  const timeline = timelineData?.entries || [];
  const [showAllTimeline, setShowAllTimeline] = useState(false);
  const TIMELINE_PREVIEW_COUNT = 5;
  const visibleTimeline = showAllTimeline
    ? timeline
    : timeline.slice(0, TIMELINE_PREVIEW_COUNT);

  const portalQueries = [dashboardQuery, summaryQuery, timelineQuery];
  const clientConnectionMissing = portalQueries.some(
    (query) => query.isError && isClientConnectionError(query.error),
  );
  const unexpectedError = portalQueries.find(
    (query) => query.isError && !isClientConnectionError(query.error),
  )?.error;
  const retryPortalData = () => {
    void Promise.all(portalQueries.map((query) => query.refetch()));
  };
  const loadTimeout = usePortalLoadTimeout(
    isLoadingDashboard || isLoadingTimeline,
  );

  if (clientConnectionMissing) {
    return (
      <div className="space-y-6 animate-in fade-in duration-500">
        <Masthead copy={copy} />

        <PortalEmptyState
          icon={UserRoundX}
          title={copy.home.connectionNeededTitle}
          description={copy.home.connectionNeededDesc}
        />

        <Button onClick={retryPortalData}>
          <RefreshCw className="mr-2 h-4 w-4" />
          {copy.home.tryAgain}
        </Button>
      </div>
    );
  }

  if (loadTimeout.timedOut) {
    return (
      <div className="space-y-6">
        <Masthead copy={copy} />
        <PortalLoadTimeout onRetry={loadTimeout.retry} />
      </div>
    );
  }

  if (isLoadingDashboard || isLoadingTimeline) {
    return (
      <div className="space-y-8">
        <section>
          <div
            className="h-8 rounded w-48 mb-2 animate-pulse"
            style={{ background: "var(--glass-rim)" }}
          />
          <div
            className="h-4 rounded w-64 animate-pulse"
            style={{ background: "var(--glass-rim)" }}
          />
        </section>

        <section className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {[1, 2, 3].map((i) => (
            <PortalCardSkeleton key={i} className="h-32" />
          ))}
        </section>

        <section className="space-y-4">
          <div
            className="h-6 rounded w-32 animate-pulse"
            style={{ background: "var(--glass-rim)" }}
          />
          <PortalListSkeleton count={5} />
        </section>
      </div>
    );
  }

  // Show error state
  if (unexpectedError) {
    return (
      <div className="space-y-6">
        <Masthead copy={copy} />

        <Alert variant="destructive">
          <AlertTriangle className="h-4 w-4" />
          <AlertTitle>{copy.home.unableTitle}</AlertTitle>
          <AlertDescription>{copy.home.unableDesc}</AlertDescription>
        </Alert>

        <Button onClick={retryPortalData}>
          <RefreshCw className="mr-2 h-4 w-4" />
          {copy.home.retry}
        </Button>
      </div>
    );
  }

  // An answer that does not say what it read proves nothing.
  const boxNotRead = (box: "visa" | "company" | "taxes") =>
    dashboard?.not_read?.includes(box) ?? true;

  // Default empty state
  const defaultDashboard = dashboard || {
    visa: {
      status: "none" as const,
      type: null,
      expiryDate: null,
      daysRemaining: null,
    },
    company: {
      status: "none" as const,
      primaryCompanyName: null,
      totalCompanies: 0,
    },
    taxes: {
      status: "none" as const,
      nextDeadline: null,
      daysToDeadline: null,
    },
    documents: { total: 0, pending: 0 },
    messages: { unread: 0 },
    actions: [],
  };

  return (
    <div className="space-y-8 animate-in fade-in duration-500">
      {/* 1 · masthead — compact so the active practice sits above the fold on mobile */}
      <Masthead copy={copy} />

      {/* 2 · active practices: status, next step, handler & missing docs first */}
      <PracticeHeroCard
        summary={summary}
        lkpm={{
          status: lkpmReadState(lkpmQuery),
          history: lkpmQuery.data,
          retry: () => {
            void lkpmQuery.refetch();
          },
        }}
        retry={() => void summaryQuery.refetch()}
        retrying={summaryQuery.isFetching}
        onOpenMatter={(id) => router.push(`/portal/matters/${id}`)}
      />

      {/* 3 · recap sentence when no open practice hero card already shows it */}
      {!(summary?.open_practices && summary.open_practices.length > 0) && (
        <PracticeRecapCard recap={summary?.recap} />
      )}

      {/* 4 · three status columns inside one hairline frame */}
      <section
        className={cn(
          CARD,
          "grid grid-cols-1 divide-y divide-[var(--bz-border)] overflow-hidden md:grid-cols-3 md:divide-x md:divide-y-0",
        )}
      >
        <StatusCard
          title={copy.home.immigration}
          aria-label={copy.home.immigrationAria}
          status={defaultDashboard.visa.status}
          label={defaultDashboard.visa.type || copy.home.noVisa}
          expiry={defaultDashboard.visa.expiryDate}
          daysRemaining={defaultDashboard.visa.daysRemaining}
          notRead={boxNotRead("visa")}
          emptyHint={copy.home.emptyVisaHint}
          emptyAction={{
            label: copy.home.emptyVisaAction,
            href: "/portal/vault",
            action: "upload_passport",
          }}
          onClick={() => router.push("/portal/visa")}
        />
        <StatusCard
          title={copy.home.company}
          aria-label={copy.home.companyAria}
          status={defaultDashboard.company.status}
          label={
            defaultDashboard.company.primaryCompanyName || copy.home.noCompany
          }
          subLabel={formatTemplate(
            defaultDashboard.company.totalCompanies === 1
              ? copy.home.companiesSingular
              : copy.home.companiesPlural,
            { n: defaultDashboard.company.totalCompanies },
          )}
          notRead={boxNotRead("company")}
          emptyHint={copy.home.emptyCompanyHint}
          emptyAction={{
            label: copy.home.emptyCompanyAction,
            href: "/portal/vault",
            action: "upload_company_documents",
          }}
          onClick={() => router.push("/portal/companies")}
        />
        <StatusCard
          title={copy.home.tax}
          aria-label={copy.home.taxAria}
          status={defaultDashboard.taxes.status}
          label={
            defaultDashboard.taxes.nextDeadline
              ? formatDay(defaultDashboard.taxes.nextDeadline, {
                  month: "short",
                  day: "numeric",
                })
              : copy.home.noDeadline
          }
          subLabel={taxSubLabel(
            defaultDashboard.taxes.nextDeadline,
            defaultDashboard.taxes.daysToDeadline,
            copy,
          )}
          notRead={boxNotRead("taxes")}
          emptyHint={copy.home.emptyTaxHint}
          emptyAction={{
            label: copy.home.emptyTaxAction,
            href: "/portal/vault",
            action: "upload_npwp",
          }}
          onClick={() => router.push("/portal/taxes")}
        />
      </section>

      {/* 5 · quick stats — two quiet chips, same conditions and handlers */}
      {(defaultDashboard.documents.pending > 0 ||
        defaultDashboard.messages.unread > 0) && (
        <section className="flex flex-wrap gap-2.5">
          {defaultDashboard.documents.pending > 0 && (
            <button
              type="button"
              onClick={() => {
                window.location.href = "/portal/process";
              }}
              className={cn(
                "flex h-10 items-center gap-2 rounded-full border border-[var(--tx-tertiary)] px-4 text-[13px] font-semibold text-[var(--tx-primary)] transition-colors hover:bg-[var(--bz-surface)]",
                FOCUS,
              )}
            >
              <FileText className="h-4 w-4 text-[var(--bz-copper)]" />
              {formatTemplate(
                defaultDashboard.documents.pending === 1
                  ? copy.home.docsPendingSingular
                  : copy.home.docsPendingPlural,
                { n: defaultDashboard.documents.pending },
              )}
            </button>
          )}
          {defaultDashboard.messages.unread > 0 && (
            <button
              type="button"
              onClick={() => {
                window.location.href = "/portal/messages";
              }}
              className={cn(
                "flex h-10 items-center gap-2 rounded-full border border-[var(--tx-tertiary)] px-4 text-[13px] font-semibold text-[var(--tx-primary)] transition-colors hover:bg-[var(--bz-surface)]",
                FOCUS,
              )}
            >
              <MessageCircle className="h-4 w-4 text-[var(--bz-copper)]" />
              {formatTemplate(
                defaultDashboard.messages.unread === 1
                  ? copy.home.unreadMsgSingular
                  : copy.home.unreadMsgPlural,
                { n: defaultDashboard.messages.unread },
              )}
            </button>
          )}
        </section>
      )}

      {/* 6 · action required — numbered, priority is a word, never a fill */}
      {defaultDashboard.actions.length > 0 && (
        <section>
          <SectionHead
            title={copy.home.actionRequired}
            linkLabel={copy.home.allProcesses}
            href="/portal/process"
          />
          <ol className="flex flex-col gap-2">
            {defaultDashboard.actions.map((action, i) => {
              const priority =
                action.priority === "high"
                  ? {
                      tone: "you" as PillTone,
                      label: copy.hero.pills.needsYou,
                    }
                  : action.priority === "medium"
                    ? {
                        tone: "ours" as PillTone,
                        label: copy.hero.pills.soon,
                      }
                    : {
                        tone: "wait" as PillTone,
                        label: copy.hero.pills.pending,
                      };
              return (
                <li key={action.id}>
                  <button
                    type="button"
                    onClick={() => {
                      window.location.href = action.href;
                    }}
                    className={cn(
                      CARD,
                      "grid w-full grid-cols-[30px_1fr] items-center gap-3 px-4 py-3.5 text-left transition-colors hover:border-[var(--bz-border-hover)] md:grid-cols-[36px_1fr_auto] md:gap-4 md:px-5 md:py-4",
                      FOCUS,
                    )}
                  >
                    <span
                      className="text-[22px] leading-none tabular-nums text-[var(--bz-copper-text)]"
                      style={SERIF}
                    >
                      {pad2(i + 1)}
                    </span>
                    <span className="min-w-0">
                      <span className="block font-semibold text-[var(--tx-pure)]">
                        {action.title}
                      </span>
                      <span className="block text-[13px] text-[var(--tx-secondary)]">
                        {action.description}
                      </span>
                    </span>
                    <span className="col-start-2 flex items-center justify-between gap-3.5 md:col-start-3 md:justify-end">
                      <StatePill tone={priority.tone} label={priority.label} />
                      <ChevronRight className="h-4 w-4 text-[var(--tx-secondary)]" />
                    </span>
                  </button>
                </li>
              );
            })}
          </ol>
        </section>
      )}

      {/* 7 · recent activity — hairline spine, one dot per event */}
      <section>
        <SectionHead
          title={copy.home.recentActivity}
          linkLabel={copy.home.vault}
          href="/portal/vault"
        />

        <div className="relative pl-[22px]">
          <div
            aria-hidden="true"
            className="absolute left-[5px] top-[6px] bottom-[6px] w-px bg-[var(--bz-border-hover)]"
          />
          {visibleTimeline.map((entry: TimelineEntry, index: number) => (
            <TimelineItem
              key={entry.id}
              entry={entry}
              isLast={index === visibleTimeline.length - 1}
            />
          ))}

          {timeline.length === 0 && (
            <div className="py-2 text-[var(--tx-secondary)]">
              {copy.home.noActivity}
            </div>
          )}
        </div>

        {!showAllTimeline && timeline.length > TIMELINE_PREVIEW_COUNT && (
          <button
            type="button"
            onClick={() => setShowAllTimeline(true)}
            className={cn(
              "mt-2 text-xs font-semibold text-[var(--bz-copper-text)] transition-colors hover:text-[var(--tx-pure)]",
              FOCUS,
            )}
          >
            {formatTemplate(copy.home.showMore, {
              n: timeline.length - TIMELINE_PREVIEW_COUNT,
            })}
          </button>
        )}
      </section>

      {/* 8 · daily editorial moved below client work so it never blocks the fold */}
      <DailyEditorialBox surface="portal" />

      {/* 9 · the words this portal uses, each with its definition */}
      <section aria-label={copy.home.wordsYouSee}>
        <p className="flex flex-wrap items-baseline gap-x-3 gap-y-2 text-[13px] text-[var(--tx-secondary)]">
          <span className={EYEBROW}>{copy.home.wordsYouSee}</span>
          {PORTAL_GLOSSARY_TERMS.map((term) => (
            <Term key={term} term={term} className="text-[var(--tx-primary)]" />
          ))}
        </p>
      </section>
    </div>
  );
}

// ============================================================================
// Sub-components
// ============================================================================

function StatusCard({
  title,
  status,
  label,
  subLabel,
  expiry,
  daysRemaining,
  notRead,
  emptyHint,
  emptyAction,
  onClick,
  "aria-label": ariaLabel,
}: {
  title: string;
  status:
    | "active"
    | "warning"
    | "expired"
    | "pending"
    | "none"
    | "upcoming"
    | "attention"
    | "overdue";
  label: string;
  subLabel?: string;
  expiry?: string | null;
  daysRemaining?: number | null;
  /** The reading behind this card may have failed: an empty card says so. */
  notRead?: boolean;
  /** What fills this card, said while nothing is tracked yet. */
  emptyHint?: string;
  /**
   * The one primary next step on an empty card — something the client can
   * do now (put the paper the team needs in the Vault). "Ask the team"
   * stays beside it as the secondary step.
   */
  emptyAction?: {
    label: string;
    href: string;
    /** Fixed key for the GA4 `empty_state_cta_click` event. */
    action: string;
  };
  onClick?: () => void;
  // Callers already passed aria-label but it was silently dropped (WS3 a11y
  // fix): forward it to the button so the card has an accessible name.
  "aria-label"?: string;
}) {
  const { formatDay } = usePortalDateFormat();
  const copy = usePortalCopy();

  // One vocabulary for the whole portal: four words, four meanings, no fill.
  const getState = (
    s: string,
  ): { tone: PillTone; label: string; isEmpty?: boolean } => {
    switch (s) {
      case "active":
        return { tone: "ok", label: copy.hero.pills.active };
      case "warning":
      case "attention":
        return { tone: "you", label: copy.hero.pills.needsYou };
      case "expired":
        return { tone: "you", label: copy.hero.pills.expired };
      case "overdue":
        return { tone: "you", label: copy.hero.pills.overdue };
      case "pending":
      case "upcoming":
        return { tone: "ours", label: copy.hero.pills.inProgress };
      default:
        return {
          tone: "wait",
          label: copy.hero.pills.nothingTracked,
          isEmpty: true,
        };
    }
  };
  const state = getState(status);
  const isEmpty = Boolean(state.isEmpty);

  // Expiry tiers consolidated 4→3 for AA on the day theme (WS3); the copper
  // step carries every "needs you" case — no red on this surface.
  const getExpiryInfo = () => {
    if (!expiry) return { text: subLabel || "", color: "" };
    const formatted = formatDay(expiry, {
      month: "short",
      day: "numeric",
      year: "numeric",
    });
    if (daysRemaining !== null && daysRemaining !== undefined) {
      if (daysRemaining < 0) {
        const overdueDays = Math.abs(daysRemaining);
        return {
          text: formatTemplate(
            overdueDays === 1
              ? copy.home.expiredAgoOne
              : copy.home.expiredAgo,
            { n: overdueDays },
          ),
          color: "text-[var(--bz-copper-text)]",
        };
      }
      if (daysRemaining === 0)
        return {
          text: copy.home.expiresToday,
          color: "text-[var(--bz-copper-text)]",
        };
      if (daysRemaining <= 90)
        return {
          text: formatTemplate(
            daysRemaining === 1 ? copy.home.daysLeftOne : copy.home.daysLeft,
            { n: daysRemaining },
          ),
          color: "text-[var(--bz-copper-text)]",
        };
    }
    return {
      text: formatTemplate(copy.home.expiresOn, { date: formatted }),
      color: "",
    };
  };
  const expiryInfo = getExpiryInfo();

  // An empty card was a dead end: a "Nothing tracked" pill and a click into a
  // page that is empty too. It now says what will show up here and offers one
  // next step — a question to the team in Messages. Not a <button> then: a
  // link may not sit inside one.
  if (isEmpty && notRead) {
    return (
      <button
        type="button"
        onClick={onClick}
        aria-label={ariaLabel}
        className={cn(
          "flex min-h-[150px] flex-col items-start gap-1.5 px-5 py-5 text-left md:px-6",
          FOCUS,
        )}
      >
        <span className={EYEBROW}>{title}</span>
        <span className="mt-1 text-[13px] text-[var(--tx-primary)]">
          {copy.home.cannotCheckCard}
        </span>
      </button>
    );
  }

  if (isEmpty && emptyHint) {
    return (
      <div
        role="group"
        aria-label={ariaLabel}
        className="flex min-h-[150px] flex-col items-start gap-1.5 px-5 py-5 text-left md:px-6"
      >
        <span className={EYEBROW}>{title}</span>
        <span
          className="mt-1 max-w-full truncate text-[24px] leading-[1.14] tracking-[-0.02em] text-[var(--tx-pure)]"
          style={SERIF}
        >
          {label}
        </span>
        <p className="text-[13px] text-[var(--tx-secondary)]">{emptyHint}</p>
        <span className="mt-auto flex flex-wrap items-center gap-3 pt-3">
          <StatePill tone={state.tone} label={state.label} />
          {emptyAction ? (
            <a
              href={emptyAction.href}
              onClick={() =>
                trackPortalHelp(
                  {
                    event: "empty_state_cta_click",
                    action: emptyAction.action,
                  },
                  readPortalUsageContext,
                )
              }
              className={cn(
                "inline-flex h-10 items-center rounded-full border border-[var(--bz-copper)] px-4 text-xs font-semibold text-[var(--bz-copper-text)] transition-colors hover:bg-[var(--bz-base)]",
                FOCUS,
              )}
            >
              {emptyAction.label}
            </a>
          ) : null}
          <a
            href="/portal/messages"
            onClick={() =>
              trackPortalHelp(
                { event: "help_ask_team_click" },
                readPortalUsageContext,
              )
            }
            className={cn(
              "rounded-sm text-xs font-semibold text-[var(--bz-copper-text)] transition-colors hover:text-[var(--tx-pure)]",
              FOCUS,
            )}
          >
            {copy.home.askTeam}
          </a>
        </span>
      </div>
    );
  }

  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={ariaLabel}
      className={cn(
        "flex min-h-[150px] cursor-pointer flex-col items-start gap-1.5 px-5 py-5 text-left transition-colors hover:bg-[var(--bz-base)] md:px-6",
        FOCUS,
      )}
    >
      <span className={EYEBROW}>{title}</span>
      <span
        className="mt-1 max-w-full truncate text-[24px] leading-[1.14] tracking-[-0.02em] text-[var(--tx-pure)]"
        style={SERIF}
      >
        {label}
      </span>
      <span
        className={cn(
          "text-[13px] tabular-nums text-[var(--tx-secondary)]",
          expiryInfo.color,
        )}
        title={
          expiry
            ? formatDay(expiry, {
                month: "long",
                day: "numeric",
                year: "numeric",
              })
            : undefined
        }
      >
        {expiryInfo.text}
      </span>
      <span className="mt-auto pt-3">
        <StatePill tone={state.tone} label={state.label} />
      </span>
    </button>
  );
}
