"use client";

import React, { useState } from "react";
import { ChevronRight, MessageCircle, Upload } from "lucide-react";
import { DeadlineBadge } from "@balizero/core";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import type {
  DashboardOpenPractice,
  DashboardSummary,
  DashboardSummaryAction,
  LKPMDraftSummary,
  PortalPracticeHandler,
} from "@/lib/api/portal/portal.types";
import type { OverdueItem } from "@/app/portal/(authenticated)/_lib/overdue";
import {
  collectOverdue,
  stillUpcoming,
} from "@/app/portal/(authenticated)/_lib/overdue";
import { usePortalDateFormat } from "@/lib/format/usePortalDateFormat";
import { QuickUploadSheet } from "./QuickUploadSheet";
import {
  formatTemplate,
  translateNextStep,
  usePortalCopy,
  type PortalCopy,
} from "@/lib/portal/i18n";

const SERIF: React.CSSProperties = {
  fontFamily: "var(--font-serif)",
  fontWeight: 450,
};
const EYEBROW =
  "text-[11px] font-semibold uppercase tracking-[0.14em] text-[var(--tx-secondary)]";
const HAIRLINE = "border border-[var(--bz-border)]";
const CARD = `rounded-xl bg-[var(--bz-surface)] ${HAIRLINE}`;
const FOCUS =
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--bz-copper)]";
const CIVIL_DAY: Intl.DateTimeFormatOptions = {
  timeZone: "UTC",
  day: "numeric",
  month: "short",
  year: "numeric",
};

type PillTone = "ok" | "ours" | "you" | "wait";

const PILL_TONE: Record<PillTone, string> = {
  ok: "text-[var(--state-success)] border-[var(--state-success)]",
  ours: "text-[var(--state-info)] border-[var(--state-info)]",
  you: "text-[var(--bz-copper-text)] border-[var(--bz-copper)]",
  wait: "text-[var(--tx-secondary)] border-[var(--bz-border-hover)]",
};

const pad2 = (n: number) => String(n).padStart(2, "0");

const ALL_READINGS: string[] = [
  "upcoming_deadlines",
  "open_actions",
  "unread_messages",
];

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

function initialsOf(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "BZ";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

export function HandlerAvatar({
  handler,
  size = "md",
}: {
  handler: PortalPracticeHandler;
  size?: "sm" | "md";
}) {
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  const avatarUrl = handler.avatar_url ?? null;
  const dim = size === "sm" ? "h-8 w-8 text-[11px]" : "h-10 w-10 text-xs";
  if (avatarUrl && failedUrl !== avatarUrl) {
    return (
      <img
        src={avatarUrl}
        alt={handler.name}
        width={size === "sm" ? 32 : 40}
        height={size === "sm" ? 32 : 40}
        decoding="async"
        onError={() => setFailedUrl(avatarUrl)}
        className={cn(
          dim,
          "shrink-0 rounded-full border border-[var(--bz-border)] object-cover",
        )}
      />
    );
  }
  return (
    <span
      aria-hidden="true"
      className={cn(
        dim,
        "inline-flex shrink-0 items-center justify-center rounded-full border border-[var(--bz-border-hover)] bg-[var(--bz-base)] font-semibold text-[var(--tx-primary)]",
      )}
    >
      {initialsOf(handler.name)}
    </span>
  );
}

export function HandlerStrip({
  handler,
  practiceId,
  eyebrow,
}: {
  handler: PortalPracticeHandler;
  practiceId?: number | string;
  eyebrow?: string;
}) {
  const copy = usePortalCopy();
  const resolvedEyebrow = eyebrow ?? copy.hero.handledBy;
  const firstName = handler.name.trim().split(/\s+/)[0] || "team";
  const href = practiceId
    ? `/portal/messages?practice_id=${encodeURIComponent(String(practiceId))}`
    : "/portal/messages";
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--bz-border)] pt-4">
      <div className="flex min-w-0 items-center gap-3">
        <HandlerAvatar handler={handler} />
        <div className="min-w-0">
          <p className={EYEBROW}>{resolvedEyebrow}</p>
          <p className="truncate text-sm font-semibold text-[var(--tx-pure)]">
            {handler.name}
          </p>
          {handler.role && (
            <p className="truncate text-xs text-[var(--tx-secondary)]">
              {handler.role}
            </p>
          )}
        </div>
      </div>
      <a
        href={href}
        className={cn(
          "inline-flex min-h-11 shrink-0 items-center gap-2 rounded-lg border border-[var(--bz-border-hover)] px-4 text-[13px] font-semibold text-[var(--tx-primary)] transition-colors hover:bg-[var(--bz-base)]",
          FOCUS,
        )}
      >
        <MessageCircle
          className="h-4 w-4 text-[var(--bz-copper)]"
          aria-hidden="true"
        />
        {formatTemplate(copy.hero.messageFirstName, { name: firstName })}
      </a>
    </div>
  );
}

function stillNeededText(items: string[]): string {
  return items
    .map((name) => name.replace(/_+/g, " ").trim())
    .filter(Boolean)
    .join(", ");
}

function matterState(
  status: string | null,
  needed: string,
  copy: PortalCopy,
  baton?: "your_turn" | "our_turn",
) {
  const st = (status ?? "").trim().toLowerCase();
  if (needed || st === "waiting_documents") {
    return {
      tone: "you" as PillTone,
      label: copy.hero.pills.needsYou,
      sentence: copy.hero.sentences.waitingDocuments,
    };
  }
  if (st === "voa_blocked") {
    return {
      tone: "you" as PillTone,
      label: copy.hero.pills.needsYou,
      sentence: copy.hero.sentences.actionNeeded,
    };
  }
  if (
    baton === "your_turn" ||
    st === "sending_invoice" ||
    st === "payment_pending" ||
    st === "waiting_payment" ||
    st === "quotation_sent"
  ) {
    return {
      tone: "you" as PillTone,
      label: copy.hero.pills.needsYou,
      sentence:
        st === "quotation_sent"
          ? copy.hero.sentences.reviewQuotation
          : copy.hero.sentences.reviewInvoice,
    };
  }
  if (
    st === "in_progress" ||
    st === "on_process" ||
    st === "submitted_to_gov" ||
    st === "under_review"
  ) {
    return {
      tone: "ours" as PillTone,
      label: copy.hero.pills.inProgress,
      sentence: copy.hero.sentences.teamWorking,
    };
  }
  return {
    tone: "wait" as PillTone,
    label: copy.hero.pills.pending,
    sentence: copy.hero.sentences.openWithTeam,
  };
}

function actionToPractice(a: DashboardSummaryAction): DashboardOpenPractice {
  const needed = a.pending_from_client.some((n) => n.trim().length > 0);
  return {
    id: a.id,
    title: a.title,
    type: a.type,
    category: "other",
    status: a.status,
    baton: needed || a.status === "waiting_documents" ? "your_turn" : "our_turn",
    progress: a.status === "in_progress" ? 60 : 30,
    pending_from_client: a.pending_from_client,
    missing_docs: [],
    handler: null,
    next_step_code: null,
    next_step: null,
    filing: null,
    updated_at: null,
  };
}

export interface LkpmReadState {
  status: "checking" | "ready" | "error";
  history: LKPMDraftSummary[] | undefined;
  retry: () => void;
}

export function PracticeHeroCard({
  summary,
  lkpm,
  retry,
  retrying,
  onOpenMatter,
}: {
  summary: DashboardSummary | undefined;
  lkpm: LkpmReadState;
  retry: () => void;
  retrying: boolean;
  onOpenMatter: (id: number | string) => void;
}) {
  const { formatDate } = usePortalDateFormat();
  const copy = usePortalCopy();
  const [activeUpload, setActiveUpload] = useState<{
    practiceId: number | string;
    documentType: string;
    documentLabel: string;
  } | null>(null);
  if (!summary) return null;

  const notRead = summary.not_read ?? ALL_READINGS;
  const openPracticesReadFailed = notRead.includes("open_practices");
  const practices: DashboardOpenPractice[] =
    summary.open_practices !== undefined && !openPracticesReadFailed
      ? summary.open_practices
      : summary.open_actions.map(actionToPractice);

  const now = new Date();
  const overdue = collectOverdue({
    summaryDeadlines: summary.upcoming_deadlines,
    lkpmHistory: lkpm.history ?? [],
    now,
  });
  const upcoming = stillUpcoming(summary.upcoming_deadlines, now);
  const deadlinesRead = !notRead.includes("upcoming_deadlines");

  const empty =
    lkpm.status === "ready" &&
    notRead.length === 0 &&
    overdue.length === 0 &&
    practices.length === 0 &&
    summary.open_actions.length === 0 &&
    upcoming.length === 0 &&
    (summary.unread_messages ?? 0) === 0;

  const nothingElse =
    overdue.length === 0 &&
    practices.length === 0 &&
    summary.open_actions.length === 0 &&
    upcoming.length === 0 &&
    (summary.unread_messages ?? 0) === 0;

  const notReadNotice = notRead.length > 0 && (
    <div role="alert" className="text-sm text-[var(--tx-primary)]">
      {notRead.map((name) => (
        <p key={name}>
          {Object.prototype.hasOwnProperty.call(copy.hero.notRead, name)
            ? copy.hero.notRead[name as keyof typeof copy.hero.notRead]
            : copy.hero.notRead.fallback}
        </p>
      ))}
      <button
        type="button"
        onClick={retry}
        disabled={retrying}
        className={cn(
          "mt-2 min-h-11 font-semibold text-[var(--bz-copper-text)] underline disabled:opacity-60",
          FOCUS,
        )}
      >
        {copy.hero.tryAgain}
      </button>
    </div>
  );

  if (nothingElse && !empty) {
    return (
      <section
        className={cn(CARD, "space-y-4 px-5 py-6 text-center md:px-6 md:py-8")}
        aria-label={copy.hero.sectionAria}
      >
        {notReadNotice}
        {lkpm.status !== "ready" && (
          <LkpmUnknownNotice status={lkpm.status} retry={lkpm.retry} copy={copy} />
        )}
      </section>
    );
  }

  if (empty) {
    return (
      <section
        className={cn(CARD, "space-y-5 px-5 py-6 md:px-6 md:py-8")}
        aria-label={copy.hero.sectionAria}
      >
        <div className="text-center">
          <h2
            className="text-[24px] leading-[1.14] tracking-[-0.02em] text-[var(--state-success)]"
            style={SERIF}
          >
            {copy.hero.allCaughtUp}
          </h2>
          <p className="mt-1.5 text-sm text-[var(--tx-secondary)]">
            {copy.hero.allCaughtUpDesc}
          </p>
        </div>
        {summary.case_officer && (
          <HandlerStrip
            handler={summary.case_officer}
            eyebrow={copy.hero.yourContact}
          />
        )}
      </section>
    );
  }

  const total = practices.length;
  const [lead, ...rest] = practices;
  const requiredMissing = lead
    ? lead.missing_docs.filter((doc) => doc.is_required)
    : [];
  const optionalMissing = lead
    ? lead.missing_docs.filter((doc) => !doc.is_required)
    : [];
  const leadNeeded = lead
    ? lead.missing_docs.length > 0
      ? stillNeededText(requiredMissing.map((doc) => doc.document_label))
      : stillNeededText(lead.pending_from_client)
    : "";
  const leadStatusNorm = (lead?.status ?? "").trim().toLowerCase();
  const statusRequiresClient =
    leadStatusNorm === "waiting_documents" ||
    leadStatusNorm === "sending_invoice" ||
    leadStatusNorm === "payment_pending" ||
    leadStatusNorm === "waiting_payment" ||
    leadStatusNorm === "quotation_sent" ||
    leadStatusNorm === "voa_blocked";
  const effectiveLeadBaton =
    lead &&
    lead.missing_docs.length > 0 &&
    requiredMissing.length === 0 &&
    !statusRequiresClient
      ? "our_turn"
      : lead?.baton;
  const leadState = lead
    ? matterState(lead.status, leadNeeded, copy, effectiveLeadBaton)
    : null;
  const leadHandler = lead?.handler ?? summary.case_officer ?? null;
  const translatedLeadNextStep = lead
    ? translateNextStep(copy, lead.next_step_code, lead.next_step)
    : null;
  const leadSentence = lead
    ? lead.filing
      ? lead.filing.expected_by
        ? formatTemplate(copy.hero.submittedWithEta, {
            filedOn: formatDate(lead.filing.filed_on, CIVIL_DAY),
            expectedBy: formatDate(lead.filing.expected_by, CIVIL_DAY),
          })
        : formatTemplate(copy.hero.submittedOn, {
            filedOn: formatDate(lead.filing.filed_on, CIVIL_DAY),
          })
      : lead.missing_docs.length > 0 &&
          requiredMissing.length === 0 &&
          !statusRequiresClient
        ? leadState?.sentence || ""
        : translatedLeadNextStep || leadState?.sentence || ""
    : "";

  return (
    <section className="space-y-5" aria-label={copy.hero.sectionAria}>
      {notReadNotice}
      {lkpm.status === "checking" && (
        <LkpmUnknownNotice status="checking" retry={lkpm.retry} copy={copy} />
      )}
      {lkpm.status === "error" && (
        <LkpmUnknownNotice status="error" retry={lkpm.retry} copy={copy} />
      )}
      {overdue.length > 0 && <OverdueBand items={overdue} copy={copy} />}

      {lead && leadState && (
        <article
          className={cn(
            CARD,
            "space-y-4 p-5 shadow-[0_10px_30px_rgba(29,44,59,0.045)] md:p-7",
          )}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className={EYEBROW}>
              {copy.hero.yourNextMove}{" "}
              <span className="tabular-nums">{pad2(1)}</span>{" "}
              {copy.hero.matterOf}{" "}
              <span className="tabular-nums">{pad2(total)}</span>
            </p>
            <StatePill tone={leadState.tone} label={leadState.label} />
          </div>

          <div className="grid gap-4 md:grid-cols-[1fr_auto] md:items-end">
            <div className="min-w-0">
              <h2
                className="max-w-[26ch] text-[24px] leading-[1.12] tracking-[-0.02em] text-[var(--tx-pure)] md:text-[30px]"
                style={SERIF}
              >
                {lead.title}
              </h2>
              <p className="mt-2 max-w-[56ch] text-[14px] leading-snug text-[var(--tx-secondary)]">
                {leadNeeded && !lead.filing && !translatedLeadNextStep
                  ? leadState.sentence
                  : leadSentence}
                {leadNeeded && lead.missing_docs.length === 0 ? (
                  <>
                    {" "}
                    {copy.hero.stillNeededInline}{" "}
                    <b className="font-semibold text-[var(--bz-copper-text)]">
                      {leadNeeded}
                    </b>
                    .
                  </>
                ) : null}
              </p>
            </div>
            <Button
              onClick={() => onOpenMatter(lead.id)}
              className="min-h-12 w-full rounded bg-[var(--state-success)] px-[22px] text-[13px] font-semibold tracking-[0.02em] text-white hover:bg-[var(--state-success)]/90 md:w-auto md:min-w-[180px]"
            >
              {copy.hero.openMatter}
            </Button>
          </div>

          {requiredMissing.length > 0 && (
            <div className="border-t border-[var(--bz-border)] pt-3">
              <p className={cn(EYEBROW, "mb-2")}>
                {formatTemplate(copy.hero.stillNeeded, {
                  n: requiredMissing.length,
                })}
              </p>
              <ul className="divide-y divide-[var(--bz-border)]">
                {requiredMissing.slice(0, 4).map((doc) => (
                  <li
                    key={doc.slot_id}
                    className="flex items-center justify-between gap-3 py-2"
                  >
                    <span className="min-w-0 text-sm font-medium text-[var(--bz-copper-text)]">
                      {doc.document_label}
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        setActiveUpload({
                          practiceId: lead.id,
                          documentType: doc.document_type,
                          documentLabel: doc.document_label,
                        })
                      }
                      className={cn(
                        "inline-flex min-h-11 shrink-0 items-center gap-1.5 rounded-lg border border-[var(--bz-copper)] px-3.5 text-xs font-semibold text-[var(--bz-copper-text)] transition-colors hover:bg-[var(--bz-base)]",
                        FOCUS,
                      )}
                    >
                      <Upload className="h-3.5 w-3.5" aria-hidden="true" />
                      {copy.hero.upload}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {optionalMissing.length > 0 && (
            <div className="border-t border-[var(--bz-border)] pt-3">
              <p className={cn(EYEBROW, "mb-2")}>
                {formatTemplate(copy.hero.optionalDocs, {
                  n: optionalMissing.length,
                })}
              </p>
              <ul className="divide-y divide-[var(--bz-border)]">
                {optionalMissing.slice(0, 4).map((doc) => (
                  <li
                    key={doc.slot_id}
                    className="flex items-center justify-between gap-3 py-2"
                  >
                    <span className="min-w-0 text-sm text-[var(--tx-secondary)]">
                      {doc.document_label}
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        setActiveUpload({
                          practiceId: lead.id,
                          documentType: doc.document_type,
                          documentLabel: doc.document_label,
                        })
                      }
                      className={cn(
                        "inline-flex min-h-11 shrink-0 items-center gap-1.5 rounded-lg border border-[var(--bz-border-hover)] px-3.5 text-xs font-semibold text-[var(--tx-primary)] transition-colors hover:bg-[var(--bz-base)]",
                        FOCUS,
                      )}
                    >
                      <Upload className="h-3.5 w-3.5" aria-hidden="true" />
                      {copy.hero.upload}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {leadHandler && (
            <HandlerStrip handler={leadHandler} practiceId={lead.id} />
          )}
        </article>
      )}

      {rest.length > 0 && (
        <ol className="border-t border-[var(--bz-border)]">
          {rest.map((p, i) => {
            const rowRequired =
              p.missing_docs.length > 0
                ? p.missing_docs
                    .filter((doc) => doc.is_required)
                    .map((doc) => doc.document_label)
                : p.pending_from_client;
            const needed = stillNeededText(rowRequired);
            const rowSt = (p.status ?? "").trim().toLowerCase();
            const rowStatusNeedsClient =
              rowSt === "waiting_documents" ||
              rowSt === "sending_invoice" ||
              rowSt === "payment_pending" ||
              rowSt === "waiting_payment" ||
              rowSt === "quotation_sent" ||
              rowSt === "voa_blocked";
            const rowBaton =
              p.missing_docs.length > 0 &&
              rowRequired.length === 0 &&
              !rowStatusNeedsClient
                ? "our_turn"
                : p.baton;
            const state = matterState(p.status, needed, copy, rowBaton);
            const rowNextStep = translateNextStep(
              copy,
              p.next_step_code,
              p.next_step,
            );
            const handlerFirst = p.handler?.name.trim().split(/\s+/)[0];
            return (
              <li key={p.id}>
                <button
                  type="button"
                  onClick={() => onOpenMatter(p.id)}
                  className={cn(
                    "grid w-full grid-cols-[36px_1fr] items-center gap-3 border-b border-[var(--bz-border)] py-3.5 text-left md:grid-cols-[44px_1fr_auto] md:gap-4",
                    FOCUS,
                  )}
                >
                  <span
                    className="text-[26px] leading-none tabular-nums text-[var(--bz-copper-text)]"
                    style={SERIF}
                  >
                    {pad2(i + 2)}
                  </span>
                  <span className="min-w-0">
                    <span className="block truncate font-semibold text-[var(--tx-pure)]">
                      {p.title}
                    </span>
                    <span className="block truncate text-[13px] text-[var(--tx-secondary)]">
                      {needed || rowNextStep || state.sentence}
                      {handlerFirst ? ` · ${handlerFirst}` : ""}
                    </span>
                  </span>
                  <span className="col-start-2 flex items-center justify-between gap-3.5 md:col-start-3 md:justify-end">
                    <StatePill tone={state.tone} label={state.label} />
                    <ChevronRight className="h-4 w-4 text-[var(--tx-secondary)]" />
                  </span>
                </button>
              </li>
            );
          })}
        </ol>
      )}

      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <span className={EYEBROW}>{copy.hero.deadlines30}</span>
        {deadlinesRead && (
          <a
            href="/api/portal/deadlines/ical"
            download
            className={cn(
              "inline-flex min-h-11 items-center rounded px-2 text-xs font-semibold text-[var(--bz-copper-text)] transition-colors hover:text-[var(--tx-pure)]",
              FOCUS,
            )}
          >
            {copy.hero.exportIcal}
          </a>
        )}
      </div>
      {upcoming.length === 0 ? (
        <p className="text-[13px] text-[var(--tx-secondary)]">
          {deadlinesRead
            ? copy.hero.noUpcomingDeadlines
            : copy.hero.notRead.upcoming_deadlines}
        </p>
      ) : (
        <ul className="flex flex-col gap-2">
          {upcoming.slice(0, 5).map((d) => (
            <li key={d.id} className="flex items-center gap-2.5 text-[13px]">
              {d.due_date && (
                <DeadlineBadge
                  date={new Date(d.due_date)}
                  labels={{
                    overdue: copy.hero.deadlineBadge.overdue,
                    today: copy.hero.deadlineBadge.today,
                    inDays: (n) =>
                      formatTemplate(copy.hero.deadlineBadge.inDays, { n }),
                  }}
                />
              )}
              <span className="truncate text-[var(--tx-primary)]">
                {d.label}
              </span>
            </li>
          ))}
          <li className="text-xs text-[var(--tx-secondary)]">
            {copy.hero.datesFromRecords}{" "}
            <a
              href="/portal/messages"
              className={cn(
                "rounded-sm font-semibold text-[var(--bz-copper-text)] transition-colors hover:text-[var(--tx-pure)]",
                FOCUS,
              )}
            >
              {copy.hero.writeToTeam}
            </a>
            .
          </li>
        </ul>
      )}

      {(summary.unread_messages ?? 0) > 0 && (
        <button
          type="button"
          onClick={() => {
            window.location.href = "/portal/messages";
          }}
          className={cn(
            "flex w-full min-h-11 items-center justify-between gap-4 border-t border-[var(--bz-border)] pt-3 text-left text-[13px] text-[var(--tx-secondary)]",
            FOCUS,
          )}
        >
          <span>
            <b className="font-semibold tabular-nums text-[var(--tx-pure)]">
              {summary.unread_messages}
            </b>{" "}
            {copy.hero.unreadFromTeam}
          </span>
          <ChevronRight className="h-4 w-4" />
        </button>
      )}
      {activeUpload && (
        <QuickUploadSheet
          open={true}
          practiceId={activeUpload.practiceId}
          documentType={activeUpload.documentType}
          documentLabel={activeUpload.documentLabel}
          onClose={() => setActiveUpload(null)}
        />
      )}
    </section>
  );
}

function LkpmUnknownNotice({
  status,
  retry,
  copy,
}: {
  status: "checking" | "error";
  retry: () => void;
  copy: PortalCopy;
}) {
  if (status === "checking") {
    return (
      <p className="text-sm text-[var(--tx-secondary)]" role="status">
        {copy.hero.checkingFilings}
      </p>
    );
  }
  return (
    <div role="alert" className="text-sm text-[var(--tx-secondary)]">
      <p className="text-[var(--tx-primary)]">{copy.hero.lkpmUnknown}</p>
      <button
        type="button"
        onClick={retry}
        className={cn(
          "mt-2 min-h-11 font-semibold text-[var(--bz-copper-text)] underline",
          FOCUS,
        )}
      >
        {copy.hero.retry}
      </button>
    </div>
  );
}

function OverdueBand({
  items,
  copy,
}: {
  items: OverdueItem[];
  copy: PortalCopy;
}) {
  const [first] = items;
  const n = items.length;
  const actionHeading = formatTemplate(
    n === 1 ? copy.hero.overdue.actionSingular : copy.hero.overdue.actionPlural,
    { n },
  );
  return (
    <article
      className={cn(CARD, "border-[var(--bz-copper)] p-5 md:p-7")}
      aria-label={copy.hero.overdue.aria}
    >
      <p className={EYEBROW}>{actionHeading}</p>
      <h2
        className="mt-2.5 text-[24px] leading-[1.12] tracking-[-0.02em] text-[var(--tx-pure)] md:text-[30px]"
        style={SERIF}
      >
        {actionHeading} — {first.label} {copy.hero.overdue.overdueSuffix}
      </h2>
      <ul className="mt-4 flex flex-col gap-2">
        {items.map((item) => (
          <li key={item.id}>
            <a
              href={item.href}
              className={cn(
                "flex min-h-11 items-center justify-between gap-4 text-[13px] text-[var(--tx-primary)] hover:text-[var(--tx-pure)]",
                FOCUS,
              )}
            >
              <span className="min-w-0 truncate">
                <b className="font-semibold">{item.label}</b>{" "}
                {copy.hero.overdue.overdueSuffix} ·{" "}
                <span className="tabular-nums text-[var(--bz-copper-text)]">
                  {formatTemplate(
                    item.daysLate === 1
                      ? copy.hero.overdue.dayLate
                      : copy.hero.overdue.daysLate,
                    { n: item.daysLate },
                  )}
                </span>
              </span>
              <span className="flex shrink-0 items-center gap-1 font-semibold text-[var(--bz-copper-text)]">
                {item.href === "/portal/lkpm"
                  ? copy.hero.overdue.openLkpm
                  : copy.hero.overdue.open}
                <ChevronRight className="h-4 w-4" />
              </span>
            </a>
          </li>
        ))}
      </ul>
    </article>
  );
}
