"use client";

/**
 * Portal Matter Detail — single matter with approved intelligence panel.
 *
 * SAETTA-R19P W4 (2026-09-13): concept-F "RAPI" presentation pass. Same data,
 * same hooks, same branches — new clothes. Four colour meanings: slate
 * (--state-info) = ours/moving, copper (--bz-copper*) = needs you, forest
 * (--state-success) = done/healthy and the only button fill, muted
 * (--tx-secondary) = waiting. Hairlines instead of tinted boxes, Fraunces
 * (--font-serif) headlines, and the "Where it stands" column first on mobile.
 * No route, field, hook or fetch changed.
 */

import { useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { AlertTriangle, Archive, MessageSquare, Upload } from "lucide-react";
import { usePortalMatter } from "@/hooks";
import {
  HandlerStrip,
  PortalBackButton,
  QuickUploadSheet,
} from "@/components/portal";
import {
  PortalLoadTimeout,
  usePortalLoadTimeout,
} from "@/components/portal/PortalLoadTimeout";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import type { PortalApprovedIntelligence } from "@/lib/api/portal/portal.types";
import { usePortalDateFormat } from "@/lib/format/usePortalDateFormat";
import { deadlineDays } from "@/lib/portal/deadline-days";
import {
  formatTemplate,
  usePortalCopy,
  type PortalCopy,
} from "@/lib/portal/i18n";

/** 650 / 10px / 0.14em uppercase — the one label style of the concept. */
const EYEBROW =
  "text-[10px] font-semibold uppercase tracking-[0.14em] text-[var(--tx-secondary)]";
/** Fraunces 450, the only headline face. */
const SERIF = {
  fontFamily: "var(--font-serif)",
  fontWeight: 450,
} as const;
/** Copper never fills a control: the alert keeps its shape, loses the red. */
const ALERT_TONE =
  "border-[var(--bz-border-hover)] text-[var(--state-danger)] [&>svg]:text-[var(--state-danger)]";

function parseMatterId(value: string | string[] | undefined): number | null {
  const raw = Array.isArray(value) ? value[0] : value;
  const parsed = Number(raw);
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null;
}

function formatReviewedAt(
  value: string | null,
  formatDate: (
    value: string | null | undefined,
    options?: Intl.DateTimeFormatOptions,
  ) => string,
): string | null {
  if (!value) return null;
  return (
    formatDate(value, {
      month: "short",
      day: "numeric",
      year: "numeric",
    }) || null
  );
}

/** Days of Bali to the deadline already returned — a word, never a red. */
function formatDayCount(value: string | null, copy: PortalCopy): string | null {
  const days = deadlineDays(value);
  if (days === null) return null;
  if (days > 1) return formatTemplate(copy.matters.daysCount, { n: days });
  if (days === 1) return copy.matters.tomorrow;
  if (days === 0) return copy.matters.today;
  return copy.matters.overdue;
}

type StatusTone = "ours" | "ok" | "you" | "wait";

const TONE_CLASS: Record<StatusTone, string> = {
  ours: "text-[var(--state-info)] border-[var(--state-info)]/35",
  ok: "text-[var(--state-success)] border-[var(--state-success)]/35",
  you: "text-[var(--bz-copper-text)] border-[var(--bz-copper-text)]/40",
  wait: "text-[var(--tx-secondary)] border-[var(--bz-border-hover)]",
};

function statusTone(...values: (string | null | undefined)[]): StatusTone {
  const text = values.filter(Boolean).join(" ").toLowerCase();
  if (/complete|approved|done|issued|active/.test(text)) return "ok";
  if (/wait|need|action|client/.test(text)) return "you";
  if (/progress|review|submit|process/.test(text)) return "ours";
  return "wait";
}

function StatusPill({
  label,
  tone,
  className,
}: {
  label: string;
  tone: StatusTone;
  className?: string;
}) {
  return (
    <Badge
      variant="outline"
      className={`h-6 gap-[7px] px-[10px] text-[10px] font-semibold uppercase tracking-[0.12em] ${TONE_CLASS[tone]} ${className ?? ""}`}
    >
      <span
        aria-hidden="true"
        className="h-1.5 w-1.5 shrink-0 rounded-full bg-current"
      />
      {label}
    </Badge>
  );
}

function LoadingState() {
  return (
    <div className="space-y-6 p-6">
      <div
        className="h-5 w-28 animate-pulse rounded"
        style={{ background: "var(--glass-rim)" }}
      />
      <div
        className="h-10 w-64 animate-pulse rounded"
        style={{ background: "var(--glass-rim)" }}
      />
      <div className="grid gap-6 md:grid-cols-[1fr_300px]">
        <div
          className="h-56 animate-pulse rounded-lg border"
          style={{
            background: "var(--bz-card)",
            borderColor: "var(--bz-border)",
          }}
        />
        <div
          className="h-56 animate-pulse rounded-lg border"
          style={{
            background: "var(--bz-card)",
            borderColor: "var(--bz-border)",
          }}
        />
      </div>
    </div>
  );
}

function ApprovedIntelligencePanel({
  intelligence,
  copy,
}: {
  intelligence: PortalApprovedIntelligence;
  copy: PortalCopy;
}) {
  const { formatDate } = usePortalDateFormat();
  const reviewedAt = formatReviewedAt(
    intelligence.last_reviewed_at,
    formatDate,
  );

  if (!intelligence.available) {
    return (
      <section
        className="rounded-lg border p-6"
        style={{
          background: "var(--bz-card)",
          borderColor: "var(--bz-border)",
        }}
      >
        <p className={EYEBROW}>{copy.matters.fileHeading}</p>
        <h2
          className="mt-4 text-[22px] leading-[1.35] tracking-[-0.015em] text-[var(--tx-pure)]"
          style={SERIF}
        >
          {copy.matters.noApprovedSummary}
        </h2>
        <p className="mt-3 max-w-[62ch] text-sm leading-7 text-[var(--tx-secondary)]">
          {copy.matters.noApprovedSummaryDesc}
        </p>
        <div
          className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t pt-4 text-xs text-[var(--tx-secondary)]"
          style={{ borderColor: "var(--bz-border)" }}
        >
          <span>{copy.matters.factsChecked}</span>
          <Link
            href="/portal/vault"
            prefetch={false}
            className="font-semibold text-[var(--bz-copper-text)]"
          >
            {copy.matters.openVault}
          </Link>
        </div>
      </section>
    );
  }

  return (
    <section
      className="rounded-lg border p-6"
      style={{
        background: "var(--bz-card)",
        borderColor: "var(--bz-border)",
      }}
    >
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h2 className={EYEBROW}>{copy.matters.fileHeading}</h2>
          {intelligence.company_name && (
            <p className="mt-2 text-sm text-[var(--tx-secondary)]">
              {intelligence.company_name}
            </p>
          )}
        </div>
        {reviewedAt && (
          <span
            className="inline-flex shrink-0 -rotate-2 items-center gap-2 self-start rounded-[2px] border border-[var(--state-success)] px-2.5 py-1.5 text-[9px] font-semibold uppercase tracking-[0.16em] text-[var(--state-success)]"
            style={{ background: "var(--bz-card)" }}
          >
            <span
              aria-hidden="true"
              className="h-1.5 w-1.5 rounded-full bg-[var(--state-success)]"
            />
            {formatTemplate(copy.matters.reviewedBadge, { date: reviewedAt })}
          </span>
        )}
      </div>

      {intelligence.summary && (
        <p
          className="mt-5 border-b pb-5 text-[19px] leading-[1.35] tracking-[-0.015em] text-[var(--tx-pure)] sm:text-[22px]"
          style={{ ...SERIF, borderColor: "var(--bz-border)" }}
        >
          {intelligence.summary}
        </p>
      )}

      {intelligence.facts.length > 0 && (
        <dl className="mt-1.5 grid grid-cols-1 gap-x-6 sm:grid-cols-2">
          {intelligence.facts.map((fact) => (
            <div
              key={`${fact.category}-${fact.label}`}
              className="border-b py-3.5"
              style={{ borderColor: "var(--bz-border)" }}
            >
              <dt className={EYEBROW}>{fact.label}</dt>
              <dd className="mt-0.5 text-sm font-semibold leading-6 text-[var(--bz-text-1)]">
                {fact.detail}
              </dd>
            </div>
          ))}
        </dl>
      )}

      <div className="mt-5 flex flex-wrap items-center justify-between gap-3 text-xs text-[var(--tx-secondary)]">
        <span>{copy.matters.factsChecked}</span>
        <Link
          href="/portal/vault"
          prefetch={false}
          className="font-semibold text-[var(--bz-copper-text)]"
        >
          {copy.matters.openVault}
        </Link>
      </div>
    </section>
  );
}

export default function PortalMatterDetailPage() {
  const params = useParams<{ id?: string | string[] }>();
  const matterId = parseMatterId(params?.id);
  const { data, isLoading, isError, refetch } = usePortalMatter(matterId);
  const loadTimeout = usePortalLoadTimeout(isLoading);
  const { formatDay } = usePortalDateFormat();
  const copy = usePortalCopy();
  const [activeUpload, setActiveUpload] = useState<{
    documentType: string;
    documentLabel: string;
  } | null>(null);

  if (!matterId) {
    return (
      <div className="space-y-6 p-6">
        <PortalBackButton
          href="/portal/matters"
          label={copy.matters.backLabel}
        />
        <Alert variant="destructive" className={ALERT_TONE}>
          <AlertTriangle className="h-4 w-4" />
          <AlertTitle>{copy.matters.unableOneTitle}</AlertTitle>
          <AlertDescription>{copy.matters.invalidMatterId}</AlertDescription>
        </Alert>
      </div>
    );
  }

  if (loadTimeout.timedOut) {
    return <PortalLoadTimeout onRetry={loadTimeout.retry} />;
  }

  if (isLoading) return <LoadingState />;

  if (isError || !data) {
    return (
      <div className="space-y-6 p-6">
        <PortalBackButton
          href="/portal/matters"
          label={copy.matters.backLabel}
        />
        <Alert variant="destructive" className={ALERT_TONE}>
          <AlertTriangle className="h-4 w-4" />
          <AlertTitle>{copy.matters.unableOneTitle}</AlertTitle>
          <AlertDescription>{copy.matters.unableOneDesc}</AlertDescription>
        </Alert>
        <Button onClick={() => void refetch()} variant="outline">
          {copy.matters.retry}
        </Button>
      </div>
    );
  }

  const missingDocs = data.missing_docs ?? [];
  const requiredMissing = missingDocs.filter((doc) => doc.is_required);
  const optionalMissing = missingDocs.filter((doc) => !doc.is_required);
  const structuredKeys = new Set(
    missingDocs.flatMap((doc) => [
      doc.document_label.trim().toLowerCase(),
      doc.document_type.trim().toLowerCase(),
    ]),
  );
  const legacyOnlyPending = data.pending_docs.filter(
    (item) => !structuredKeys.has(item.trim().toLowerCase()),
  );
  const extraMissing = data.approved_intelligence.missing_items;
  const needs = [...legacyOnlyPending, ...extraMissing];
  const steps = [
    ...(data.next_step ? [data.next_step] : []),
    ...data.approved_intelligence.next_steps,
  ];
  const deadlineText = data.next_deadline
    ? (formatReviewedAt(data.next_deadline, formatDay) ?? data.next_deadline)
    : null;
  const dayCount = formatDayCount(data.next_deadline, copy);

  return (
    <div className="space-y-8 p-6">
      <PortalBackButton
        href="/portal/matters"
        label={copy.matters.backLabel}
        className="uppercase tracking-[0.06em] font-semibold"
      />

      <section>
        <div className="flex flex-wrap items-center gap-2">
          <StatusPill
            label={data.type}
            tone="wait"
            className="capitalize tracking-[0.12em]"
          />
          <StatusPill
            label={data.status_label}
            tone={
              data.voa_stage === "delivered"
                ? "ok"
                : data.voa_stage === "refunded" || data.voa_stage === "rejected"
                  ? "wait"
                  : data.voa_stage === "blocked"
                    ? "you"
                    : statusTone(data.status, data.status_label)
            }
          />
        </div>
        <p className={`${EYEBROW} mt-4 tabular-nums`}>
          {formatTemplate(copy.matters.matterNumber, { id: data.id })}
        </p>
        <h1
          className="mt-2.5 max-w-[22ch] text-[clamp(34px,3.6vw,46px)] leading-[1.06] tracking-[-0.03em] text-[var(--tx-pure)]"
          style={SERIF}
        >
          {data.title}
        </h1>
        <p className="mt-3 max-w-[62ch] text-sm leading-7 text-[var(--tx-secondary)]">
          {data.description}
        </p>
      </section>

      <section className="grid items-start gap-6 md:grid-cols-[1fr_300px]">
        <ApprovedIntelligencePanel
          intelligence={data.approved_intelligence}
          copy={copy}
        />

        <aside
          aria-label={copy.matters.whereItStands}
          className="order-first flex flex-col gap-6 md:order-none md:sticky md:top-[calc(64px+24px)]"
        >
          <div>
            <h2 className={EYEBROW}>{copy.matters.progress}</h2>
            <p
              className="mt-2 text-[28px] leading-none tracking-[-0.02em] tabular-nums text-[var(--tx-pure)]"
              style={SERIF}
            >
              {data.progress}%
            </p>
            <Progress
              value={data.progress}
              className="mt-2.5 h-1 rounded-sm bg-[var(--glass-rim)]"
              indicatorClassName="bg-[var(--state-info)]"
            />
          </div>

          {deadlineText && (
            <div>
              <h2 className={EYEBROW}>{copy.matters.nextDeadline}</h2>
              <div
                className="mt-2 flex items-center justify-between gap-3 rounded border px-3.5 py-3"
                style={{ borderColor: "var(--bz-border-hover)" }}
              >
                <span className="text-sm font-semibold tabular-nums text-[var(--bz-text-1)]">
                  {deadlineText}
                </span>
                {dayCount && (
                  <span
                    className="shrink-0 rounded-full border px-2.5 py-1 text-[10px] font-semibold uppercase tracking-[0.12em] tabular-nums text-[var(--tx-secondary)]"
                    style={{ borderColor: "var(--bz-border)" }}
                  >
                    {dayCount}
                  </span>
                )}
              </div>
            </div>
          )}

          {data.handler && (
            <div className="rounded-lg border p-4" style={{ borderColor: "var(--bz-border)", background: "var(--bz-card)" }}>
              <HandlerStrip
                handler={data.handler}
                practiceId={data.id}
                eyebrow={copy.hero.yourContact}
              />
            </div>
          )}

          {(requiredMissing.length > 0 ||
            needs.length > 0 ||
            optionalMissing.length > 0) && (
            <div>
              {(requiredMissing.length > 0 || needs.length > 0) && (
                <>
                  <h2 className={EYEBROW}>{copy.matters.weNeedFromYou}</h2>
                  <ul className="mt-1.5">
                    {requiredMissing.map((doc) => (
                      <li
                        key={`slot-${doc.slot_id}`}
                        className="flex items-center justify-between gap-2.5 border-t py-2.5 text-sm font-semibold leading-6 text-[var(--bz-copper-text)]"
                        style={{ borderColor: "var(--bz-border)" }}
                      >
                        <span className="flex min-w-0 items-start gap-2.5">
                          <span
                            aria-hidden="true"
                            className="mt-2 h-2 w-2 shrink-0 rounded-full bg-[var(--bz-copper)]"
                          />
                          <span className="min-w-0">{doc.document_label}</span>
                        </span>
                        <button
                          type="button"
                          onClick={() =>
                            setActiveUpload({
                              documentType: doc.document_type,
                              documentLabel: doc.document_label,
                            })
                          }
                          className="inline-flex min-h-11 shrink-0 items-center gap-1.5 rounded border border-[var(--bz-copper)] px-3 text-xs font-semibold text-[var(--bz-copper-text)]"
                        >
                          <Upload className="h-3.5 w-3.5" aria-hidden="true" />
                          {copy.hero.upload}
                        </button>
                      </li>
                    ))}
                    {needs.map((item, index) => (
                      <li
                        key={`need-${index}-${item}`}
                        className="flex items-start gap-2.5 border-t py-2.5 text-sm font-semibold leading-6 text-[var(--bz-copper-text)]"
                        style={{ borderColor: "var(--bz-border)" }}
                      >
                        <span
                          aria-hidden="true"
                          className="mt-2 h-2 w-2 shrink-0 rounded-full bg-[var(--bz-copper)]"
                        />
                        <span>{item}</span>
                      </li>
                    ))}
                  </ul>
                </>
              )}
              {optionalMissing.length > 0 && (
                <div className={requiredMissing.length > 0 || needs.length > 0 ? "mt-5" : undefined}>
                  <h2 className={EYEBROW}>{copy.matters.optionalDocuments}</h2>
                  <ul className="mt-1.5">
                    {optionalMissing.map((doc) => (
                      <li
                        key={`opt-${doc.slot_id}`}
                        className="flex items-center justify-between gap-2.5 border-t py-2.5 text-sm leading-6 text-[var(--tx-secondary)]"
                        style={{ borderColor: "var(--bz-border)" }}
                      >
                        <span className="min-w-0">{doc.document_label}</span>
                        <button
                          type="button"
                          onClick={() =>
                            setActiveUpload({
                              documentType: doc.document_type,
                              documentLabel: doc.document_label,
                            })
                          }
                          className="inline-flex min-h-11 shrink-0 items-center gap-1.5 rounded border border-[var(--bz-border-hover)] px-3 text-xs font-semibold text-[var(--tx-primary)]"
                        >
                          <Upload className="h-3.5 w-3.5" aria-hidden="true" />
                          {copy.hero.upload}
                        </button>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <Link
                href={`/portal/vault?practice=${encodeURIComponent(String(data.id))}`}
                prefetch={false}
                className="mt-3.5 flex h-12 w-full items-center justify-center gap-2 rounded bg-[var(--state-success)] text-[13px] font-semibold tracking-[0.02em] text-white"
              >
                <Archive className="h-4 w-4" />
                {copy.matters.openVault}
              </Link>
            </div>
          )}

          {steps.length > 0 && (
            <div>
              <h2 className={EYEBROW}>{copy.matters.whatHappensNext}</h2>
              <ol className="mt-1.5">
                {steps.map((item, index) => (
                  <li
                    key={`next-${index}-${item}`}
                    className={`grid grid-cols-[28px_1fr] gap-2.5 border-t py-2.5 text-sm leading-6 ${
                      index === 0
                        ? "text-[var(--bz-text-1)]"
                        : "text-[var(--tx-secondary)]"
                    }`}
                    style={{ borderColor: "var(--bz-border)" }}
                  >
                    <span
                      aria-hidden="true"
                      className={`text-[20px] leading-[1.2] tabular-nums ${
                        index === 0
                          ? "text-[var(--bz-copper-text)]"
                          : "text-[var(--tx-tertiary)]"
                      }`}
                      style={SERIF}
                    >
                      {String(index + 1).padStart(2, "0")}
                    </span>
                    <span>{item}</span>
                  </li>
                ))}
              </ol>
            </div>
          )}
        </aside>
      </section>

      <section
        className="flex flex-col items-start justify-between gap-5 rounded-lg border p-6 sm:flex-row sm:items-center"
        style={{
          background: "var(--bz-card)",
          borderColor: "var(--bz-border)",
        }}
      >
        <div>
          <p
            className="text-[20px] leading-[1.2] tracking-[-0.015em] text-[var(--tx-pure)]"
            style={SERIF}
          >
            {copy.matters.questionHeading}
          </p>
          <p className="mt-1.5 max-w-[56ch] text-sm leading-7 text-[var(--tx-secondary)]">
            {copy.matters.questionDesc}
          </p>
        </div>
        <Link
          href="/portal/messages"
          prefetch={false}
          className="inline-flex h-12 w-full shrink-0 items-center justify-center gap-2 rounded border px-5 text-[13px] font-semibold text-[var(--bz-text-1)] sm:w-auto"
          style={{ borderColor: "var(--bz-border-hover)" }}
        >
          <MessageSquare className="h-4 w-4" />
          {copy.matters.messageTeam}
        </Link>
      </section>
      {activeUpload && (
        <QuickUploadSheet
          open={true}
          practiceId={data.id}
          documentType={activeUpload.documentType}
          documentLabel={activeUpload.documentLabel}
          onClose={() => setActiveUpload(null)}
        />
      )}
    </div>
  );
}
