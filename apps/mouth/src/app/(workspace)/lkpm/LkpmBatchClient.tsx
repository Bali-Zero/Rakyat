"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Loader2,
  ClipboardCheck,
  AlertTriangle,
  CheckCircle,
  Clock,
  Eye,
  Calendar,
  Filter,
  Plus,
  Key,
  KeyRound,
  Copy,
} from "lucide-react";
import Link from "next/link";
import { useToast } from "@/components/ui/toast";
import { logger } from "@/lib/logger";
import { ApiError } from "@/lib/api/error-handler";
import { lkpmApi } from "@/lib/api/workspace/lkpm.api";
import type {
  LKPMBatchItem,
  LKPMDeadline,
  LKPMOSSCredentials,
} from "@/lib/api/portal/portal.types";
import { Money } from "@balizero/core";
import type { TaxConsultantOption } from "@/lib/workspace/roster-directory";

// The tax-consultant table is NOT here any more. It is resolved on the server in
// `@/lib/workspace/roster-directory` and arrives as a prop: this file is
// "use client", so a constant naming staff was shipped to the browser and sat in
// this route's public chunk. See that module for the measurement.
const consultantLabel = (
  consultants: readonly TaxConsultantOption[],
  email: string | null | undefined,
) =>
  email
    ? (consultants.find((c) => c.value === email)?.label ?? "Former staff")
    : null;

const QUARTERS = ["Q1", "Q2", "Q3", "Q4"] as const;
type StatusFilter = "all" | "draft" | "validated" | "approved" | "submitted";

export default function LkpmBatchClient({
  taxConsultants,
}: {
  /** Resolved on the server; required so a caller cannot render an empty picker. */
  taxConsultants: TaxConsultantOption[];
}) {
  const { error, success } = useToast();
  const currentYear = new Date().getFullYear();
  const currentQuarter = `Q${Math.ceil((new Date().getMonth() + 1) / 3)}`;

  const [quarter, setQuarter] = useState<string>(currentQuarter);
  const [year, setYear] = useState<number>(currentYear);
  const [items, setItems] = useState<LKPMBatchItem[]>([]);
  const [deadlines, setDeadlines] = useState<LKPMDeadline[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [validatingId, setValidatingId] = useState<number | null>(null);
  const [markingId, setMarkingId] = useState<number | null>(null);
  const [confirmingMarkId, setConfirmingMarkId] = useState<number | null>(null);
  const [assigningId, setAssigningId] = useState<number | null>(null);
  const [credsLoadingId, setCredsLoadingId] = useState<number | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [deadlinesError, setDeadlinesError] = useState<string | null>(null);
  // draft_id -> credentials object (shown inline below the row)
  const [openCreds, setOpenCreds] = useState<
    Record<number, LKPMOSSCredentials>
  >({});

  // Latest selected period + request sequence: reloads triggered after a row
  // action must target the period on screen, and only the latest request's
  // answer may be applied.
  const periodRef = useRef({ quarter, year });
  const loadSeq = useRef(0);

  useEffect(() => {
    periodRef.current = { quarter, year };
    loadData();
  }, [quarter, year]);

  const loadData = async () => {
    const { quarter: q, year: y } = periodRef.current;
    const seq = ++loadSeq.current;
    setIsLoading(true);
    try {
      const batchData = await lkpmApi.getBatch(q, y);
      if (seq !== loadSeq.current) return;
      setItems(batchData.items);
      setLoadError(null);
    } catch (err) {
      if (seq !== loadSeq.current) return;
      setItems([]);
      setDeadlines([]);
      setDeadlinesError(null);
      setLoadError(`Failed to load reports for ${q} ${y}.`);
      error("Failed to load LKPM batch", "Please try again");
      logger.error(`Failed to load LKPM batch ${q} ${y}`, {}, err as Error);
      return;
    } finally {
      if (seq === loadSeq.current) setIsLoading(false);
    }
    // Deadlines are auxiliary: their failure never touches a loaded batch.
    try {
      const deadlineData = await lkpmApi.getDeadlines();
      if (seq !== loadSeq.current) return;
      setDeadlines(deadlineData);
      setDeadlinesError(null);
    } catch (err) {
      if (seq !== loadSeq.current) return;
      setDeadlines([]);
      setDeadlinesError("Deadlines could not be loaded.");
      logger.error("Failed to load LKPM deadlines", {}, err as Error);
    }
  };

  const handleValidate = async (draftId: number) => {
    setValidatingId(draftId);
    try {
      const result = await lkpmApi.validateDraft(draftId);
      success(
        "Validation complete",
        result.is_valid
          ? "All checks passed"
          : `${result.red_count} issues found`,
      );
      loadData();
    } catch (err) {
      error("Validation failed", "Please try again");
      logger.error(`LKPM validation failed ${draftId}`, {}, err as Error);
    } finally {
      setValidatingId(null);
    }
  };

  const handleMarkSubmitted = async (draftId: number) => {
    if (markingId !== null) return;
    setMarkingId(draftId);
    try {
      await lkpmApi.markSubmitted(draftId);
      success(
        "Marked as submitted",
        "LKPM report has been marked as submitted to OSS",
      );
      setConfirmingMarkId(null);
      loadData();
    } catch (err) {
      const conflict =
        err instanceof ApiError && err.statusCode === 409
          ? err.detail
          : undefined;
      error("Failed to mark submitted", conflict ?? "Please try again");
      logger.error(`LKPM mark submitted failed ${draftId}`, {}, err as Error);
      if (conflict) {
        // The server already has a status for this row; reload so the table
        // shows it instead of the stale local row.
        setConfirmingMarkId(null);
        loadData();
      }
    } finally {
      setMarkingId(null);
    }
  };

  const handleAssign = async (draftId: number, newAssignee: string) => {
    const value = newAssignee === "" ? null : newAssignee;
    setAssigningId(draftId);
    // Optimistic update
    setItems((prev) =>
      prev.map((it) =>
        it.id === draftId ? { ...it, lkpm_assigned_to: value } : it,
      ),
    );
    try {
      await lkpmApi.assignReport(draftId, value);
      success(
        "Assignment updated",
        value
          ? `Assigned to ${consultantLabel(taxConsultants, value)}`
          : "Assignment cleared",
      );
    } catch (err) {
      error("Failed to update assignment", "Please try again");
      logger.error(`LKPM assign failed ${draftId}`, {}, err as Error);
      loadData(); // refresh to revert optimistic change
    } finally {
      setAssigningId(null);
    }
  };

  const handleToggleCreds = async (item: LKPMBatchItem) => {
    // Toggle closed if already open
    if (openCreds[item.id]) {
      setOpenCreds((prev) => {
        const next = { ...prev };
        delete next[item.id];
        return next;
      });
      return;
    }
    setCredsLoadingId(item.id);
    try {
      // The batch API sends the company of every row; the shared item type does
      // not declare it.
      const companyId =
        (item as LKPMBatchItem & { company_id?: number | null }).company_id ??
        null;
      const creds = await lkpmApi.getCredentials(item.client_id, companyId);
      setOpenCreds((prev) => ({ ...prev, [item.id]: creds }));
    } catch (err) {
      error(
        "Failed to load credentials",
        (err as Error).message || "Check access rights",
      );
      logger.error(
        `LKPM creds fetch failed client=${item.client_id}`,
        {},
        err as Error,
      );
    } finally {
      setCredsLoadingId(null);
    }
  };

  const handleCopy = useCallback(
    async (text: string, label: string) => {
      try {
        await navigator.clipboard.writeText(text);
        success("Copied", `${label} copied to clipboard`);
      } catch {
        error("Copy failed", "Your browser blocked clipboard access");
      }
    },
    [success, error],
  );

  const filteredItems =
    statusFilter === "all"
      ? items
      : items.filter((item) => item.status === statusFilter);

  const counts = {
    total: items.length,
    submitted: items.filter((i) => i.status === "submitted").length,
    pending: items.filter((i) => i.status !== "submitted").length,
    redAlerts: items.reduce((sum, i) => sum + i.red_alerts, 0),
  };

  const nextDeadline = deadlines.find(
    (d) => d.quarter === quarter && d.year === year,
  );

  if (isLoading) {
    return (
      <div className="flex h-[50vh] items-center justify-center">
        <Loader2
          className="w-8 h-8 animate-spin"
          style={{ color: "var(--bz-accent-warm)" }}
        />
      </div>
    );
  }

  return (
    <div className="space-y-6 animate-in fade-in duration-500">
      {/* Header */}
      <section className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">LKPM Reports</h1>
          <p style={{ color: "var(--bz-text-2)" }}>
            Quarterly investment activity report batch management
          </p>
        </div>
        <div className="flex items-center gap-3">
          <Link
            href="/lkpm/submit"
            className="px-4 py-2 rounded-lg text-sm font-medium text-white flex items-center gap-2"
            style={{ background: "var(--bz-accent-warm)" }}
          >
            <Plus className="w-4 h-4" />
            Submit Data
          </Link>
          <select
            value={quarter}
            onChange={(e) => setQuarter(e.target.value)}
            className="rounded-lg border px-3 py-2 text-sm backdrop-blur-md"
            style={{
              background: "var(--bz-card)",
              borderColor: "var(--bz-border)",
            }}
          >
            {QUARTERS.map((q) => (
              <option key={q} value={q}>
                {q}
              </option>
            ))}
          </select>
          <select
            value={year}
            onChange={(e) => setYear(Number(e.target.value))}
            className="rounded-lg border px-3 py-2 text-sm backdrop-blur-md"
            style={{
              background: "var(--bz-card)",
              borderColor: "var(--bz-border)",
            }}
          >
            {[currentYear, currentYear - 1, currentYear - 2].map((y) => (
              <option key={y} value={y}>
                {y}
              </option>
            ))}
          </select>
        </div>
      </section>

      {/* Red Alert Bar */}
      {counts.redAlerts > 0 && (
        <section
          className="rounded-lg border p-4 flex items-center gap-2"
          style={{
            background:
              "color-mix(in srgb, var(--state-danger) 8%, transparent)",
            borderColor:
              "color-mix(in srgb, var(--state-danger) 30%, transparent)",
          }}
        >
          <AlertTriangle
            className="w-5 h-5"
            style={{ color: "var(--state-danger)" }}
          />
          <span className="text-sm font-medium">
            {counts.redAlerts} critical alert{counts.redAlerts !== 1 ? "s" : ""}{" "}
            across all clients
          </span>
        </section>
      )}

      {/* Deadline Banner */}
      {deadlinesError && !nextDeadline && (
        <p className="text-xs" style={{ color: "var(--bz-text-2)" }}>
          {deadlinesError}
        </p>
      )}
      {nextDeadline && (
        <section
          className="rounded-lg border p-4 flex items-center gap-2"
          style={
            nextDeadline.is_overdue
              ? {
                  background:
                    "color-mix(in srgb, var(--state-danger) 8%, transparent)",
                  borderColor:
                    "color-mix(in srgb, var(--state-danger) 30%, transparent)",
                }
              : nextDeadline.days_remaining <= 14
                ? {
                    background:
                      "color-mix(in srgb, var(--state-warning) 8%, transparent)",
                    borderColor:
                      "color-mix(in srgb, var(--state-warning) 30%, transparent)",
                  }
                : {
                    background:
                      "color-mix(in srgb, var(--state-success) 6%, transparent)",
                    borderColor:
                      "color-mix(in srgb, var(--state-success) 25%, transparent)",
                  }
          }
        >
          <Calendar
            className="w-5 h-5"
            style={{
              color: nextDeadline.is_overdue
                ? "var(--state-danger)"
                : nextDeadline.days_remaining <= 14
                  ? "var(--state-warning)"
                  : "var(--state-success)",
            }}
          />
          <div className="flex items-center gap-2 flex-wrap">
            <span className="text-sm">
              {nextDeadline.is_overdue ? "OVERDUE — Deadline was" : "Deadline:"}{" "}
              {new Date(nextDeadline.deadline).toLocaleDateString("en-US", {
                month: "short",
                day: "numeric",
                year: "numeric",
              })}
            </span>
            <span
              className={`text-[10px] px-1.5 py-0.5 rounded-full font-semibold ${
                nextDeadline.is_overdue
                  ? "bg-[color-mix(in_srgb,var(--state-danger)_15%,transparent)] text-[var(--state-danger)]"
                  : nextDeadline.days_remaining <= 14
                    ? "bg-[color-mix(in_srgb,var(--state-warning)_15%,transparent)] text-[var(--state-warning)]"
                    : "bg-[color-mix(in_srgb,var(--state-success)_10%,transparent)] text-[var(--state-success)]"
              }`}
            >
              {nextDeadline.is_overdue
                ? `${Math.abs(nextDeadline.days_remaining)}d overdue`
                : nextDeadline.days_remaining === 0
                  ? "today"
                  : `⏰ ${nextDeadline.days_remaining}d left`}
            </span>
          </div>
        </section>
      )}

      {/* KPI Cards */}
      <section className="grid grid-cols-4 gap-4">
        <KPICard
          label="Total Clients"
          value={counts.total}
          icon={ClipboardCheck}
        />
        <KPICard
          label="Submitted"
          value={counts.submitted}
          icon={CheckCircle}
          color="var(--state-success)"
        />
        <KPICard
          label="Pending"
          value={counts.pending}
          icon={Clock}
          color="var(--state-warning)"
        />
        <KPICard
          label="Red Alerts"
          value={counts.redAlerts}
          icon={AlertTriangle}
          color="var(--state-danger)"
        />
      </section>

      {/* Filter Bar */}
      <section className="flex items-center gap-2">
        <Filter className="w-4 h-4" style={{ color: "var(--bz-text-2)" }} />
        {(["all", "draft", "validated", "approved", "submitted"] as const).map(
          (filter) => (
            <button
              key={filter}
              onClick={() => setStatusFilter(filter)}
              className="px-3 py-1.5 rounded-full text-xs font-medium capitalize transition-colors"
              style={
                statusFilter === filter
                  ? {
                      background:
                        "linear-gradient(135deg, var(--bz-accent-warm) 0%, color-mix(in srgb, var(--bz-accent) 80%, transparent) 100%)",
                      color: "white",
                      boxShadow: "0 4px 15px var(--bz-accent-glow)",
                    }
                  : {
                      background: "var(--bz-card)",
                      backdropFilter: "blur(12px)",
                      color: "var(--bz-text-2)",
                      border: "1px solid var(--bz-border)",
                    }
              }
            >
              {filter}
            </button>
          ),
        )}
      </section>

      {/* Batch Table */}
      <section
        className="rounded-xl border shadow-2xl backdrop-blur-xl overflow-hidden"
        style={{
          background: "var(--bz-card)",
          borderColor: "var(--bz-border)",
        }}
      >
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr
                className="border-b text-xs"
                style={{
                  borderColor: "var(--bz-border)",
                  color: "var(--bz-text-2)",
                }}
              >
                <th className="text-left px-4 py-3">Company</th>
                <th className="text-left px-4 py-3">Status</th>
                <th className="text-left px-4 py-3">Assigned to</th>
                <th className="text-center px-4 py-3">OSS</th>
                <th className="text-right px-4 py-3">Realized Total</th>
                <th className="text-center px-4 py-3">Alerts</th>
                <th className="text-right px-4 py-3">Actions</th>
              </tr>
            </thead>
            <tbody
              className="divide-y"
              style={{ borderColor: "var(--bz-border)" }}
            >
              {filteredItems.length === 0 ? (
                <tr>
                  <td
                    colSpan={7}
                    className="px-4 py-8 text-center text-sm"
                    style={{ color: "var(--bz-text-2)" }}
                  >
                    {loadError ? (
                      <span className="inline-flex items-center gap-3">
                        <AlertTriangle
                          className="w-4 h-4"
                          style={{ color: "var(--state-danger)" }}
                        />
                        <span style={{ color: "var(--state-danger)" }}>
                          {loadError}
                        </span>
                        <button
                          onClick={() => loadData()}
                          className="px-3 py-1 rounded text-xs font-medium"
                          style={{
                            background: "var(--surface-raised)",
                            color: "var(--bz-text-1)",
                            border: "1px solid var(--bz-border)",
                          }}
                        >
                          Retry
                        </button>
                      </span>
                    ) : (
                      <>
                        No reports found for {quarter} {year}
                      </>
                    )}
                  </td>
                </tr>
              ) : (
                filteredItems.map((item) => (
                  <React.Fragment key={item.id}>
                    <tr className="hover:bg-[var(--surface-raised)] transition-colors">
                      <td className="px-4 py-3 font-medium">
                        {item.company_name}
                      </td>
                      <td className="px-4 py-3">
                        <BatchStatusBadge status={item.status} />
                      </td>
                      <td className="px-4 py-3">
                        <select
                          value={item.lkpm_assigned_to ?? ""}
                          onChange={(e) =>
                            handleAssign(item.id, e.target.value)
                          }
                          disabled={assigningId === item.id}
                          className="rounded border px-2 py-1 text-xs backdrop-blur-md"
                          style={{
                            background: "var(--bz-card)",
                            borderColor: "var(--bz-border)",
                            color: item.lkpm_assigned_to
                              ? "var(--bz-text-1)"
                              : "var(--bz-text-2)",
                          }}
                          aria-label={`Assign ${item.company_name} tax consultant`}
                        >
                          <option value="">— none —</option>
                          {item.lkpm_assigned_to &&
                            !taxConsultants.some(
                              (c) => c.value === item.lkpm_assigned_to,
                            ) && (
                              <option value={item.lkpm_assigned_to} disabled>
                                Former staff
                              </option>
                            )}
                          {taxConsultants.map((c) => (
                            <option key={c.value} value={c.value}>
                              {c.label}
                            </option>
                          ))}
                        </select>
                      </td>
                      <td className="px-4 py-3 text-center">
                        <button
                          onClick={() => handleToggleCreds(item)}
                          disabled={credsLoadingId === item.id}
                          className="px-2 py-1 rounded text-xs font-medium inline-flex items-center gap-1"
                          style={{
                            background: openCreds[item.id]
                              ? "color-mix(in srgb, var(--bz-accent) 20%, transparent)"
                              : "var(--surface-raised)",
                            color: openCreds[item.id]
                              ? "var(--bz-accent)"
                              : "var(--bz-text-2)",
                          }}
                          aria-label="Show OSS credentials"
                          aria-expanded={!!openCreds[item.id]}
                        >
                          {credsLoadingId === item.id ? (
                            <Loader2 className="w-3 h-3 animate-spin" />
                          ) : openCreds[item.id] ? (
                            <>
                              <KeyRound className="w-3 h-3" />
                              Hide
                            </>
                          ) : (
                            <>
                              <Key className="w-3 h-3" />
                              Show
                            </>
                          )}
                        </button>
                      </td>
                      <td className="px-4 py-3 text-right font-mono text-xs">
                        <Money value={item.realized_total} />
                      </td>
                      <td className="px-4 py-3 text-center">
                        <div className="flex items-center justify-center gap-1">
                          {item.red_alerts > 0 && (
                            <span
                              className="px-1.5 py-0.5 rounded text-xs font-medium"
                              style={{
                                background:
                                  "color-mix(in srgb, var(--state-danger) 12%, transparent)",
                                color: "var(--state-danger)",
                              }}
                            >
                              {item.red_alerts}
                            </span>
                          )}
                          {item.yellow_alerts > 0 && (
                            <span
                              className="px-1.5 py-0.5 rounded text-xs font-medium"
                              style={{
                                background:
                                  "color-mix(in srgb, var(--state-warning) 12%, transparent)",
                                color: "var(--state-warning)",
                              }}
                            >
                              {item.yellow_alerts}
                            </span>
                          )}
                          {item.red_alerts === 0 &&
                            item.yellow_alerts === 0 && (
                              <CheckCircle
                                className="w-4 h-4"
                                style={{ color: "var(--state-success)" }}
                              />
                            )}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex items-center justify-end gap-1">
                          {item.status === "draft" && (
                            <button
                              onClick={() => handleValidate(item.id)}
                              disabled={validatingId === item.id}
                              className="px-2 py-1 rounded text-xs font-medium"
                              style={{
                                background:
                                  "color-mix(in srgb, var(--state-info) 12%, transparent)",
                                color: "var(--state-info)",
                              }}
                            >
                              {validatingId === item.id ? (
                                <Loader2 className="w-3 h-3 animate-spin" />
                              ) : (
                                "Validate"
                              )}
                            </button>
                          )}
                          {item.status === "approved" &&
                            (confirmingMarkId === item.id ? (
                              <span className="inline-flex items-center gap-1">
                                <span
                                  className="text-xs"
                                  style={{ color: "var(--bz-text-2)" }}
                                >
                                  Mark {item.company_name} {quarter} {year} as
                                  submitted to OSS? Do this only after you have
                                  filed it in OSS.
                                </span>
                                <button
                                  onClick={() => handleMarkSubmitted(item.id)}
                                  disabled={markingId !== null}
                                  className="px-2 py-1 rounded text-xs font-medium text-white disabled:opacity-50"
                                  style={{
                                    background: "var(--bz-accent-warm)",
                                  }}
                                >
                                  {markingId === item.id ? (
                                    <Loader2 className="w-3 h-3 animate-spin" />
                                  ) : (
                                    "Confirm"
                                  )}
                                </button>
                                <button
                                  onClick={() => setConfirmingMarkId(null)}
                                  disabled={markingId !== null}
                                  className="px-2 py-1 rounded text-xs font-medium disabled:opacity-50"
                                  style={{
                                    background: "var(--surface-raised)",
                                    color: "var(--bz-text-2)",
                                  }}
                                >
                                  Cancel
                                </button>
                              </span>
                            ) : (
                              <button
                                onClick={() => setConfirmingMarkId(item.id)}
                                disabled={markingId !== null}
                                className="px-2 py-1 rounded text-xs font-medium disabled:opacity-50"
                                style={{
                                  background:
                                    "color-mix(in srgb, var(--state-success) 12%, transparent)",
                                  color: "var(--state-success)",
                                }}
                              >
                                Mark Submitted
                              </button>
                            ))}
                          <Link
                            href={`/lkpm/${item.id}`}
                            className="px-2 py-1 rounded text-xs font-medium flex items-center gap-1"
                            style={{
                              background: "var(--surface-raised)",
                              color: "var(--bz-text-2)",
                            }}
                          >
                            <Eye className="w-3 h-3" />
                            View
                          </Link>
                        </div>
                      </td>
                    </tr>
                    {openCreds[item.id] && (
                      <tr>
                        <td
                          colSpan={7}
                          className="px-4 py-3"
                          style={{
                            background:
                              "color-mix(in srgb, var(--bz-accent) 6%, transparent)",
                            borderLeft: "3px solid var(--bz-accent-warm)",
                          }}
                        >
                          <div className="flex items-center gap-4 flex-wrap text-xs">
                            <span
                              className="font-semibold uppercase tracking-wide"
                              style={{ color: "var(--bz-accent)" }}
                            >
                              OSS Credentials
                            </span>
                            <div className="flex items-center gap-2">
                              <span style={{ color: "var(--bz-text-2)" }}>
                                Username:
                              </span>
                              <code
                                className="font-mono px-2 py-0.5 rounded"
                                style={{
                                  background: "var(--surface-sunken)",
                                  color: "var(--bz-text-1)",
                                }}
                              >
                                {openCreds[item.id].oss_username ?? "—"}
                              </code>
                              {openCreds[item.id].oss_username && (
                                <button
                                  onClick={() =>
                                    handleCopy(
                                      openCreds[item.id].oss_username!,
                                      "Username",
                                    )
                                  }
                                  className="p-1 rounded hover:bg-[var(--surface-raised)]"
                                  aria-label="Copy username"
                                >
                                  <Copy className="w-3 h-3" />
                                </button>
                              )}
                            </div>
                            <div className="flex items-center gap-2">
                              <span style={{ color: "var(--bz-text-2)" }}>
                                Password:
                              </span>
                              <code
                                className="font-mono px-2 py-0.5 rounded"
                                style={{
                                  background: "var(--surface-sunken)",
                                  color: "var(--bz-text-1)",
                                }}
                              >
                                {openCreds[item.id].oss_password ?? "—"}
                              </code>
                              {openCreds[item.id].oss_password && (
                                <button
                                  onClick={() =>
                                    handleCopy(
                                      openCreds[item.id].oss_password!,
                                      "Password",
                                    )
                                  }
                                  className="p-1 rounded hover:bg-[var(--surface-raised)]"
                                  aria-label="Copy password"
                                >
                                  <Copy className="w-3 h-3" />
                                </button>
                              )}
                            </div>
                            {openCreds[item.id].oss_creds_updated_at && (
                              <span style={{ color: "var(--bz-text-2)" }}>
                                Updated:{" "}
                                {new Date(
                                  openCreds[item.id].oss_creds_updated_at!,
                                ).toLocaleDateString("en-GB")}
                              </span>
                            )}
                          </div>
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

function KPICard({
  label,
  value,
  icon: Icon,
  color,
}: {
  label: string;
  value: number;
  icon: React.ElementType;
  color?: string;
}) {
  return (
    <div
      className="rounded-xl border p-4 shadow-xl backdrop-blur-md transition-all duration-300 hover:shadow-2xl hover:-translate-y-1"
      style={{
        background: "var(--bz-card)",
        borderColor: "var(--bz-border)",
      }}
    >
      <div className="flex items-center gap-2 mb-2">
        <Icon
          className="w-4 h-4"
          style={{ color: color || "var(--bz-accent-warm)" }}
        />
        <span className="text-xs" style={{ color: "var(--bz-text-2)" }}>
          {label}
        </span>
      </div>
      <p className="text-2xl font-bold">{value}</p>
    </div>
  );
}

function BatchStatusBadge({ status }: { status: string }) {
  const config: Record<string, { label: string; style: React.CSSProperties }> =
    {
      draft: {
        label: "Draft",
        style: {
          background:
            "color-mix(in srgb, var(--state-warning) 12%, transparent)",
          color: "var(--state-warning)",
        },
      },
      validated: {
        label: "Validated",
        style: {
          background: "color-mix(in srgb, var(--state-info) 12%, transparent)",
          color: "var(--state-info)",
        },
      },
      client_review: {
        label: "Client Review",
        style: {
          background:
            "color-mix(in srgb, var(--bz-neon-purple) 12%, transparent)",
          color: "var(--bz-neon-purple)",
        },
      },
      approved: {
        label: "Approved",
        style: {
          background:
            "color-mix(in srgb, var(--state-success) 12%, transparent)",
          color: "var(--state-success)",
        },
      },
      submitted: {
        label: "Submitted",
        style: {
          background:
            "color-mix(in srgb, var(--state-success) 12%, transparent)",
          color: "var(--state-success)",
        },
      },
      archived: {
        label: "Archived",
        style: {
          background: "var(--surface-raised)",
          color: "var(--bz-text-2)",
        },
      },
    };

  const { label, style } = config[status] ?? config.draft;
  return (
    <span className="px-2 py-1 rounded-full text-xs font-medium" style={style}>
      {label}
    </span>
  );
}
