"use client";

/**
 * Portal LKPM (list) — quarterly investment activity reports.
 *
 * WS3 slice 5 (GARUDA Day Edition, 2026-07-24): day-theme token alignment,
 * mirroring slice 3 (billing, PR #3055) and slice 4 (process, PR #3056).
 * Masthead = copper rule + Cormorant serif (--font-serif) in --tx-pure;
 * surfaces read --bz-elevated / --bz-card / --bz-border; deadline/OSS status
 * colors read the semantic --state-* tokens (WS2 operative-light AA
 * overrides: success 4.80 / warning 4.78 / danger 5.74 :1 on paper) via
 * color-mix tints; copper small text reads --bz-copper-text
 * (--tx-secondary fallback). No hardcoded hexes. Scope: list page only
 * (lkpm/submit and lkpm/[quarter] are out of this slice).
 */

import React, { useCallback, useEffect, useState } from "react";
import {
  Loader2,
  FileText,
  Calendar,
  CheckCircle,
  AlertTriangle,
  Clock,
  ArrowRight,
} from "lucide-react";
import Link from "next/link";
import { api } from "@/lib/api";
import { useToast } from "@/components/ui/toast";
import { lkpmDeadlineIso } from "@/lib/lkpm-deadline";
import { logger } from "@/lib/logger";
import type {
  LKPMDraftSummary,
  LKPMDeadline,
  LKPMReceipt,
} from "@/lib/api/portal/portal.types";
import { formatIDR } from "@balizero/core/utils";
import { Button } from "@/components/ui/button";
import { usePortalDateFormat } from "@/lib/format/usePortalDateFormat";
import { formatTemplate, usePortalCopy } from "@/lib/portal/i18n";

// Day card surface (GARUDA Day concept .panel): white card on warm paper,
// hairline warm border, soft navy shadow (near-invisible on dark).
const PORTAL_CARD_STYLE = {
  background: "var(--bz-elevated)",
  borderColor: "var(--bz-border)",
  boxShadow: "0 14px 34px rgba(22, 33, 58, 0.07)",
} as const;

/** Deadline panel: 8% tint bg + 30% tint border of the state token. */
function tonePanelStyle(token: string): React.CSSProperties {
  return {
    background: `color-mix(in srgb, var(${token}) 8%, transparent)`,
    borderColor: `color-mix(in srgb, var(${token}) 30%, transparent)`,
  };
}

/** Urgency → semantic state token (honest day mapping, slice-5 brief). */
function deadlineToken(days: number): string {
  return days <= 7
    ? "--state-danger"
    : days <= 30
      ? "--state-warning"
      : "--state-success";
}

// Day masthead (GARUDA Day Edition): copper rule + Cormorant serif headline
// per concept (--font-serif, wired on <html>); Inter everywhere else.
function LkpmMasthead() {
  return (
    <div>
      <div
        aria-hidden="true"
        className="w-14 h-[3px] rounded-sm mb-4 bg-[var(--bz-copper)]"
      />
      <h1
        className="text-2xl font-semibold tracking-tight text-[var(--tx-pure)]"
        style={{ fontFamily: "var(--font-serif)" }}
      >
        LKPM Reports
      </h1>
      <p className="text-sm text-[var(--tx-secondary)] mt-1">
        Quarterly investment activity reports
      </p>
    </div>
  );
}

export default function LKPMPage() {
  const { error } = useToast();
  const { formatDay } = usePortalDateFormat();
  const copy = usePortalCopy();
  const [history, setHistory] = useState<LKPMDraftSummary[]>([]);
  const [deadlines, setDeadlines] = useState<LKPMDeadline[]>([]);
  const [receipts, setReceipts] = useState<LKPMReceipt[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [initialLoadFailed, setInitialLoadFailed] = useState(false);
  const [receiptsLoadFailed, setReceiptsLoadFailed] = useState(false);

  const loadData = useCallback(async () => {
    try {
      setIsLoading(true);
      setInitialLoadFailed(false);
      setReceiptsLoadFailed(false);
      // Portal context — clientId comes from the authenticated session.
      // All three endpoints cascade via client_company_links server-side.
      const [historyResult, deadlineResult, receiptResult] =
        await Promise.allSettled([
          api.get<{ success: boolean; items: LKPMDraftSummary[] }>(
            "/api/v1/lkpm/history/me",
          ),
          api.get<{ success: boolean; deadlines: LKPMDeadline[] }>(
            "/api/v1/lkpm/deadlines",
          ),
          api.get<{
            success: boolean;
            items: LKPMReceipt[];
          }>("/api/v1/lkpm/receipts/me"),
        ]);

      if (
        historyResult.status === "rejected" ||
        deadlineResult.status === "rejected"
      ) {
        throw (
          (historyResult.status === "rejected" && historyResult.reason) ||
          (deadlineResult.status === "rejected" && deadlineResult.reason) ||
          new Error("LKPM report data unavailable")
        );
      }

      setHistory(historyResult.value.items ?? []);
      setDeadlines(deadlineResult.value.deadlines ?? []);

      if (receiptResult.status === "fulfilled") {
        setReceipts(receiptResult.value.items ?? []);
      } else {
        setReceipts([]);
        setReceiptsLoadFailed(true);
        error("Failed to load OSS receipts", "Please try again later");
        logger.error(
          "Failed to load portal LKPM receipts",
          {},
          receiptResult.reason as Error,
        );
      }
    } catch (err) {
      setInitialLoadFailed(true);
      error("Failed to load LKPM data", "Please try again later");
      logger.error("Failed to load portal LKPM data", {}, err as Error);
    } finally {
      setIsLoading(false);
    }
  }, [error]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  if (isLoading) {
    return (
      <div className="space-y-6 animate-in fade-in duration-500">
        {/* Header */}
        <section className="flex items-center justify-between">
          <div className="space-y-1.5">
            <div
              className="h-7 w-36 rounded animate-pulse"
              style={{ background: "var(--bz-border)" }}
            />
            <div
              className="h-4 w-52 rounded animate-pulse"
              style={{ background: "var(--bz-border)", opacity: 0.5 }}
            />
          </div>
          <div
            className="h-9 w-28 rounded-lg animate-pulse"
            style={{ background: "var(--bz-border)" }}
          />
        </section>
        {/* Deadline card skeleton */}
        <div
          className="rounded-xl border p-6 space-y-3 animate-pulse"
          style={{
            background: "var(--bz-card)",
            borderColor: "var(--bz-border)",
          }}
        >
          <div
            className="h-5 w-32 rounded"
            style={{ background: "var(--bz-border)" }}
          />
          <div
            className="h-14 rounded-lg"
            style={{ background: "var(--bz-border)", opacity: 0.4 }}
          />
        </div>
        {/* History section skeleton */}
        <div
          className="rounded-xl border p-6 space-y-4 animate-pulse"
          style={{
            background: "var(--bz-card)",
            borderColor: "var(--bz-border)",
          }}
        >
          <div
            className="h-5 w-36 rounded"
            style={{ background: "var(--bz-border)" }}
          />
          {[1, 2, 3].map((i) => (
            <div
              key={i}
              className="rounded-lg border p-4 flex items-center justify-between"
              style={{ borderColor: "var(--bz-border)" }}
            >
              <div className="space-y-1.5">
                <div
                  className="h-4 w-24 rounded"
                  style={{ background: "var(--bz-border)" }}
                />
                <div
                  className="h-3 w-40 rounded"
                  style={{ background: "var(--bz-border)", opacity: 0.4 }}
                />
              </div>
              <div
                className="h-6 w-20 rounded-full"
                style={{ background: "var(--bz-border)", opacity: 0.4 }}
              />
            </div>
          ))}
        </div>
      </div>
    );
  }

  if (initialLoadFailed) {
    return (
      <div className="space-y-6 animate-in fade-in duration-500">
        <LkpmMasthead />
        <section
          role="alert"
          aria-labelledby="lkpm-load-error-title"
          className="flex min-h-[40vh] flex-col items-center justify-center rounded-xl border p-8 text-center"
          style={{
            background: "var(--bz-card)",
            borderColor: "var(--bz-border)",
          }}
        >
          <AlertTriangle
            aria-hidden="true"
            className="mb-4 h-12 w-12"
            style={{ color: "var(--bz-copper-text)" }}
          />
          <h2
            id="lkpm-load-error-title"
            className="text-xl font-semibold"
            style={{ color: "var(--tx-pure)" }}
          >
            Unable to load LKPM reports
          </h2>
          <p
            className="mt-2 max-w-sm text-sm"
            style={{ color: "var(--tx-secondary)" }}
          >
            We couldn&apos;t verify your LKPM records. Check your connection and
            try again.
          </p>
          <Button className="mt-5" onClick={() => void loadData()}>
            Retry
          </Button>
        </section>
      </div>
    );
  }

  // The card used to render only `deadlines.find((d) => !d.is_overdue)`, so
  // when EVERY deadline was overdue `find` returned undefined and the whole
  // "Next Deadline" section was omitted — the most urgent state a client can
  // be in rendered as if nothing were due (portal audit ux F3). An overdue
  // filing is exactly what this page exists to surface, so show the
  // most-overdue one instead of hiding it.
  const upcomingDeadline = deadlines.find((d) => !d.is_overdue);
  const mostOverdueDeadline = deadlines.reduce<LKPMDeadline | undefined>(
    (worst, d) =>
      d.is_overdue && (!worst || d.days_remaining < worst.days_remaining)
        ? d
        : worst,
    undefined,
  );
  const nextDeadline = upcomingDeadline ?? mostOverdueDeadline;
  const nextDeadlineIsOverdue = !upcomingDeadline && Boolean(nextDeadline);

  return (
    <div className="space-y-6 animate-in fade-in duration-500">
      {/* Header */}
      <section className="flex items-center justify-between">
        <LkpmMasthead />
        <Link
          href="/portal/lkpm/submit"
          prefetch={false}
          className="px-4 py-2 rounded-lg text-sm font-medium text-white flex items-center gap-2 shrink-0"
          style={{ background: "var(--bz-accent-warm)" }}
        >
          <FileText className="w-4 h-4" />
          Submit Data
        </Link>
      </section>

      {/* Deadline Card */}
      {nextDeadline && (
        <section className="rounded-xl border p-6" style={PORTAL_CARD_STYLE}>
          <div className="flex items-center gap-2 mb-4">
            <Calendar
              className="w-5 h-5"
              style={{ color: "var(--bz-copper)" }}
            />
            <h2 className="text-lg font-semibold">
              {nextDeadlineIsOverdue ? "Overdue Filing" : "Next Deadline"}
            </h2>
          </div>

          <div
            className="p-4 rounded-lg flex items-center gap-3 border"
            style={tonePanelStyle(
              nextDeadlineIsOverdue
                ? "--state-danger"
                : deadlineToken(nextDeadline.days_remaining),
            )}
          >
            <Calendar
              className="w-5 h-5"
              style={{
                color: `var(${
                  nextDeadlineIsOverdue
                    ? "--state-danger"
                    : deadlineToken(nextDeadline.days_remaining)
                })`,
              }}
            />
            <div className="flex-1">
              <p className="text-sm font-semibold">
                {nextDeadline.quarter} {nextDeadline.year} —{" "}
                {nextDeadlineIsOverdue
                  ? (() => {
                      const absDays = Math.abs(nextDeadline.days_remaining);
                      return formatTemplate(
                        absDays === 1
                          ? copy.lkpm.overdueByOne
                          : copy.lkpm.overdueByMany,
                        { n: absDays },
                      );
                    })()
                  : nextDeadline.days_remaining === 0
                    ? copy.lkpm.dueToday
                    : formatTemplate(
                        nextDeadline.days_remaining === 1
                          ? copy.lkpm.daysRemainingOne
                          : copy.lkpm.daysRemainingMany,
                        { n: nextDeadline.days_remaining },
                      )}
              </p>
              <p className="text-xs" style={{ color: "var(--bz-text-2)" }}>
                {copy.lkpm.deadlineLabel}{" "}
                {formatDay(nextDeadline.deadline, {
                  month: "long",
                  day: "numeric",
                  year: "numeric",
                })}
              </p>
            </div>
          </div>
        </section>
      )}

      {/* Report History */}
      <section
        className="rounded-xl border p-6 space-y-4"
        style={PORTAL_CARD_STYLE}
      >
        <div className="flex items-center gap-2">
          <Clock className="w-5 h-5" style={{ color: "var(--bz-copper)" }} />
          <h2 className="text-lg font-semibold">Report History</h2>
        </div>

        {history.length === 0 ? (
          <p className="text-sm py-4" style={{ color: "var(--bz-text-2)" }}>
            No LKPM reports yet. Submit your first quarterly data to get
            started.
          </p>
        ) : (
          <div className="space-y-3">
            {history.map((report) => (
              <ReportCard
                key={report.id}
                report={report}
                formatIDR={formatIDR}
              />
            ))}
          </div>
        )}
      </section>

      {/* OSS Tanda Terima (receipts per kegiatan usaha) — shareholder cascade */}
      {receiptsLoadFailed && (
        <section
          role="alert"
          aria-labelledby="lkpm-receipts-load-error-title"
          className="rounded-xl border p-6"
          style={PORTAL_CARD_STYLE}
        >
          <div className="flex items-start gap-3">
            <AlertTriangle
              aria-hidden="true"
              className="mt-0.5 h-5 w-5 shrink-0"
              style={{ color: "var(--state-warning)" }}
            />
            <div>
              <h2
                id="lkpm-receipts-load-error-title"
                className="text-lg font-semibold"
              >
                Unable to load OSS receipts
              </h2>
              <p className="mt-1 text-sm" style={{ color: "var(--bz-text-2)" }}>
                We couldn&apos;t verify your OSS submission receipts. Check your
                connection and try again.
              </p>
              <Button
                className="mt-4"
                variant="outline"
                onClick={() => void loadData()}
              >
                Retry receipts
              </Button>
            </div>
          </div>
        </section>
      )}
      {receipts.length > 0 && <ReceiptsSection receipts={receipts} />}

      {/* Help Notice */}
      <section
        className="rounded-lg border p-4"
        style={{
          background: "color-mix(in srgb, var(--bz-copper) 8%, transparent)",
          borderColor: "color-mix(in srgb, var(--bz-copper) 30%, transparent)",
        }}
      >
        <p
          className="text-sm"
          style={{ color: "var(--bz-copper-text, var(--tx-secondary))" }}
        >
          LKPM reports must be submitted quarterly to OSS. Contact your account
          manager for assistance.
        </p>
      </section>
    </div>
  );
}

function ReceiptsSection({ receipts }: { receipts: LKPMReceipt[] }) {
  // Group by "Q{year}" so a shareholder sees the most recent quarter first,
  // then break out each PT inside.
  const byPeriod = receipts.reduce<Record<string, LKPMReceipt[]>>((acc, r) => {
    const key = r.quarter && r.year ? `${r.quarter} ${r.year}` : "Other";
    if (!acc[key]) acc[key] = [];
    acc[key].push(r);
    return acc;
  }, {});

  // Sort keys newest first — `Q2 2026` > `Q1 2026` > `Q4 2025`
  const orderedPeriods = Object.keys(byPeriod).sort((a, b) => {
    const parse = (s: string): [number, number] => {
      const m = s.match(/^Q(\d)\s+(\d{4})$/);
      return m ? [Number(m[2]), Number(m[1])] : [0, 0];
    };
    const [yA, qA] = parse(a);
    const [yB, qB] = parse(b);
    return yB - yA || qB - qA;
  });

  const totalApproved = receipts.filter(
    (r) => r.oss_status === "Disetujui",
  ).length;

  return (
    <section
      className="rounded-xl border p-6 space-y-4"
      style={PORTAL_CARD_STYLE}
    >
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <FileText className="w-5 h-5" style={{ color: "var(--bz-copper)" }} />
          <h2 className="text-lg font-semibold">OSS Tanda Terima</h2>
        </div>
        <p className="text-xs" style={{ color: "var(--bz-text-2)" }}>
          {receipts.length} receipt{receipts.length === 1 ? "" : "s"}
          {totalApproved > 0 && (
            <>
              {" · "}
              <span style={{ color: "var(--state-success)" }}>
                {totalApproved} approved
              </span>
            </>
          )}
        </p>
      </div>

      <div className="space-y-5">
        {orderedPeriods.map((period) => {
          const list = byPeriod[period];
          // Sub-group by company
          const byCompany = list.reduce<Record<string, LKPMReceipt[]>>(
            (acc, r) => {
              const key =
                r.company_name ?? r.nama_perusahaan_oss ?? "Unknown PT";
              if (!acc[key]) acc[key] = [];
              acc[key].push(r);
              return acc;
            },
            {},
          );
          return (
            <div key={period} className="space-y-3">
              <p
                className="text-xs font-semibold uppercase tracking-wide"
                style={{ color: "var(--bz-copper-text, var(--tx-secondary))" }}
              >
                {period}
              </p>
              {Object.entries(byCompany).map(([company, items]) => (
                <div key={company} className="space-y-1.5">
                  <p
                    className="text-xs font-medium"
                    style={{ color: "var(--bz-text-1)" }}
                  >
                    {company}
                  </p>
                  <div
                    className="rounded-lg border overflow-hidden"
                    style={{ borderColor: "var(--bz-border)" }}
                  >
                    <table className="w-full text-xs">
                      <thead
                        style={{
                          background: "var(--glass-rim)",
                          color: "var(--bz-text-2)",
                        }}
                      >
                        <tr>
                          <th className="text-left px-3 py-2 font-normal">
                            KBLI
                          </th>
                          <th className="text-left px-3 py-2 font-normal">
                            Nomor Laporan
                          </th>
                          <th className="text-left px-3 py-2 font-normal">
                            Stage
                          </th>
                          <th className="text-left px-3 py-2 font-normal">
                            Status
                          </th>
                          <th className="text-left px-3 py-2 font-normal">
                            Date
                          </th>
                          <th className="text-left px-3 py-2 font-normal">
                            PDF
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        {items.map((r) => {
                          const approved = r.oss_status === "Disetujui";
                          return (
                            <tr
                              key={r.id}
                              className="border-t"
                              style={{
                                borderColor: "var(--bz-border)",
                              }}
                            >
                              <td
                                className="px-3 py-2 font-mono"
                                style={{ color: "var(--bz-text-1)" }}
                              >
                                {r.kbli_code ?? "—"}
                              </td>
                              <td
                                className="px-3 py-2 font-mono"
                                style={{ color: "var(--bz-text-2)" }}
                                title={r.nomor_kegiatan_usaha}
                              >
                                {r.nomor_laporan}
                              </td>
                              <td
                                className="px-3 py-2"
                                style={{ color: "var(--bz-text-2)" }}
                              >
                                {r.stage ?? "—"}
                              </td>
                              <td className="px-3 py-2">
                                <span
                                  style={{
                                    color: approved
                                      ? "var(--state-success)"
                                      : "var(--state-warning)",
                                  }}
                                >
                                  {r.oss_status ?? "—"}
                                  {approved ? " \u2705" : ""}
                                </span>
                              </td>
                              <td
                                className="px-3 py-2"
                                style={{ color: "var(--bz-text-2)" }}
                              >
                                {r.tanggal_diterima ?? "—"}
                              </td>
                              <td className="px-3 py-2">
                                {r.download_url ? (
                                  <a
                                    href={r.download_url}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    style={{
                                      color:
                                        "var(--bz-copper-text, var(--tx-secondary))",
                                    }}
                                    className="hover:underline"
                                  >
                                    Open
                                  </a>
                                ) : (
                                  <span style={{ color: "var(--bz-text-2)" }}>
                                    —
                                  </span>
                                )}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              ))}
            </div>
          );
        })}
      </div>
    </section>
  );
}

function ReportCard({
  report,
  formatIDR,
}: {
  report: LKPMDraftSummary;
  formatIDR: (amount: number) => string;
}) {
  // 3-state indicator — state colors read the semantic --state-* tokens
  // (WS2 operative-light AA overrides) instead of neon hexes.
  const isGreen = report.oss_submitted === true;
  const isOrange = report.status === "validated" && !report.client_approved;
  // Gray = everything else (draft, approved without OSS, etc.)

  const accentBorder = isGreen
    ? "color-mix(in srgb, var(--state-success) 40%, transparent)"
    : isOrange
      ? "color-mix(in srgb, var(--state-warning) 40%, transparent)"
      : "var(--bz-border)";

  const statusLabel = isGreen
    ? "Sudah dilapor ke OSS"
    : isOrange
      ? "Perlu persetujuan Anda"
      : "Sedang diproses oleh tim Bali Zero";

  const StatusIcon = isGreen ? CheckCircle : isOrange ? AlertTriangle : Clock;

  const statusColor = isGreen
    ? "var(--state-success)"
    : isOrange
      ? "var(--state-warning)"
      : "var(--bz-text-2)";

  // Deadline formatting helper
  const deadlineStr = /^Q[1-4]$/.test(report.quarter)
    ? lkpmDeadlineIso(Number(report.quarter.slice(1)), report.year)
        .split("-")
        .reverse()
        .join("/")
    : "";

  const daysColor =
    report.days_to_deadline != null && report.days_to_deadline <= 3
      ? "var(--state-danger)"
      : report.days_to_deadline != null && report.days_to_deadline <= 7
        ? "var(--state-warning)"
        : "var(--state-success)";

  const cardContent = (
    <div
      className="rounded-lg border p-4 transition-colors hover:border-[var(--bz-copper)]"
      style={{
        background: "var(--bz-card)",
        borderColor: accentBorder,
        boxShadow: "0 14px 34px rgba(22, 33, 58, 0.07)",
      }}
    >
      <div className="flex items-center justify-between mb-2">
        <div className="flex-1 min-w-0">
          <p className="text-sm font-semibold">
            {report.quarter} {report.year}
          </p>
          {/* Status line */}
          <div className="flex items-center gap-1.5 mt-1">
            <StatusIcon
              className="w-3.5 h-3.5"
              style={{ color: statusColor }}
            />
            <span
              className="text-xs font-medium"
              style={{ color: statusColor }}
            >
              {statusLabel}
            </span>
          </div>
          {/* Receipt number for green */}
          {isGreen && report.oss_receipt_number && (
            <p
              className="text-[10px] mt-0.5"
              style={{ color: "var(--bz-text-2)" }}
            >
              No. {report.oss_receipt_number}
            </p>
          )}
        </div>
        <ArrowRight
          className="w-4 h-4 flex-shrink-0"
          style={{ color: "var(--bz-text-2)" }}
        />
      </div>

      {/* Deadline — only when NOT green */}
      {!isGreen && deadlineStr && report.days_to_deadline != null && (
        <p className="text-xs mt-1" style={{ color: daysColor }}>
          Deadline: {deadlineStr} ({report.days_to_deadline} hari)
        </p>
      )}

      {/* Realized total — secondary */}
      <p className="text-[10px] mt-1.5" style={{ color: "var(--bz-text-2)" }}>
        Total Realized: {formatIDR(report.realized_total)}
      </p>
    </div>
  );

  if (isOrange) {
    return (
      <Link
        href={`/portal/lkpm/${report.quarter}?year=${report.year}`}
        prefetch={false}
      >
        {cardContent}
      </Link>
    );
  }

  return (
    <Link
      href={`/portal/lkpm/${report.quarter}?year=${report.year}`}
      prefetch={false}
    >
      {cardContent}
    </Link>
  );
}
