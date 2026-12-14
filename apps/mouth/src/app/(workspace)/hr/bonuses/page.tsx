"use client";

import React, { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  Download,
  Gift,
  Plus,
} from "lucide-react";
import { toast } from "sonner";
import * as hrApi from "@/lib/api/hr/hr";
import { ApiError } from "@/lib/api/error-handler";
import type {
  Bonus,
  BonusHistoricalRecord,
  BonusRun,
  BonusPracticeType,
  HREmployee,
} from "@/types/hr";
import { bonusDayLabel, bonusPaydayText } from "@/lib/hr/bonus-run-format";
import {
  aggregateByMember,
  bonusesToCsv,
  buildMemberTable,
  buildMonthlyReconciliation,
  formatBonusDate,
  groupBonusesByMonth,
  UNDATED_KEY,
  witaMonthKey,
  type MonthAggregate,
} from "@/lib/hr/bonus-aggregation";
import { Money } from "@balizero/core";
import { useHrCapabilities } from "@/lib/hr/use-hr-capabilities";
import { DeliveryReviews } from "./_components/delivery-reviews";
import { AddBonusDialog } from "./_components/add-bonus-dialog";
import { BonusRow } from "./_components/bonus-row";
import { MemberTable } from "./_components/member-table";
import {
  EditorialTabs,
  EditorialTabPanel,
  useEditorialTabs,
} from "./_components/editorial-tabs";

/** Dashboard panel recipe — mirrors the day/dark-aware Kita surfaces. */
const PANEL: React.CSSProperties = {
  background: "var(--bz-card)",
  borderColor: "var(--bz-border)",
};

const ALL = "all";

const DEPARTMENT_CHIPS: { id: string; label: string }[] = [
  { id: ALL, label: "All" },
  { id: "setup", label: "Setup" },
  { id: "tax", label: "Tax" },
  { id: "office", label: "Office" },
];

function memberKeyOf(b: Bonus): string {
  return b.employee_id != null
    ? `id:${b.employee_id}`
    : `email:${b.employee_email || b.employee_name || "unknown"}`;
}

function downloadCsv(filename: string, csv: string): void {
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

// The PDF recap and the employee list are HR-admin reads: a 403 is the answer a
// team member gets, any other failure leaves the page not knowing.
const isForbidden = (err: unknown) =>
  err instanceof ApiError && err.statusCode === 403;

/** One chip per month that has a bonus run state (Nov 2026 on); none before, and none while the month is still open. */
function BonusRunChip({ run }: { run: BonusRun | undefined }) {
  if (!run || (run.status === "open" && !run.due)) return null;
  const text =
    run.status === "paid"
      ? `Paid ${run.paid_at ? bonusDayLabel(run.paid_at) : ""}`.trim()
      : run.status === "approved"
        ? `Awaiting payment · ${bonusPaydayText(run.expected_payday, run.payday_salary_month)}`
        : "Run to approve";
  return (
    <span className="text-xs px-2 py-0.5 rounded-full border border-[var(--bz-border)] text-[var(--bz-text-2)]">
      {text}
    </span>
  );
}

export default function BonusesPage() {
  const [bonuses, setBonuses] = useState<Bonus[]>([]);
  const [historical, setHistorical] = useState<BonusHistoricalRecord[]>([]);
  // Bonus runs by YYYY-MM. A failed read leaves no chip; the page does not depend on it.
  const [runs, setRuns] = useState<Map<string, BonusRun>>(new Map());
  const [loading, setLoading] = useState(true);
  const [year, setYear] = useState<string>(ALL);
  const [status, setStatus] = useState<string>(ALL);
  const [member, setMember] = useState<string>(ALL);
  const [department, setDepartment] = useState<string>(ALL);
  const [employees, setEmployees] = useState<HREmployee[]>([]);
  // Employees whose card says not on payroll: their old bonus rows stay in the ledger, but they
  // are no row of the member table and no line of the CSV.
  const [offPayroll, setOffPayroll] = useState<ReadonlySet<number>>(new Set());
  const [practiceTypes, setPracticeTypes] = useState<BonusPracticeType[]>([]);
  const [addOpen, setAddOpen] = useState(false);
  const { capabilities } = useHrCapabilities();
  const isAdmin = capabilities.hr_edit;
  const [openMonths, setOpenMonths] = useState<Record<string, boolean>>({});
  const [openMembers, setOpenMembers] = useState<Record<string, boolean>>({});
  const editorial = useEditorialTabs();

  // The ledger itself did not load. Nothing on the page may then be read as "this
  // month is not in the ledger": an empty ledger and a failed load look the same.
  const [ledgerFailed, setLedgerFailed] = useState(false);

  const [recapFailed, setRecapFailed] = useState(false);
  // Without the employee list nobody can be told apart as off payroll, so
  // neither the CSV nor the member table may be built.
  const [rosterFailed, setRosterFailed] = useState(false);

  const loadRecap = React.useCallback(async () => {
    try {
      // HR-admin only. Team members get a 403 and the reconciliation strip
      // simply stays hidden for them.
      const hist = await hrApi.listBonusHistorical();
      if (!Array.isArray(hist?.records)) throw new Error("No list of records");
      setHistorical(hist.records);
      setRecapFailed(false);
    } catch (err) {
      setHistorical([]);
      setRecapFailed(!isForbidden(err));
    }
  }, []);

  const loadRoster = React.useCallback(async () => {
    try {
      // HR-admin only: every active member is a row of the per-member table,
      // the tax team included, and the Add bonus form picks from the same list.
      const emp = await hrApi.listEmployees();
      if (!Array.isArray(emp?.employees)) {
        throw new Error("No list of employees");
      }
      // Off-payroll people never get a payroll bonus, so they are no row and no option.
      const all = emp.employees;
      setEmployees(all.filter((e) => e.on_payroll !== false));
      setOffPayroll(
        new Set(all.filter((e) => e.on_payroll === false).map((e) => e.id)),
      );
      setRosterFailed(false);
    } catch (err) {
      setEmployees([]);
      setOffPayroll(new Set());
      setRosterFailed(!isForbidden(err));
    }
  }, []);

  const loadBonuses = React.useCallback(async () => {
    try {
      const data = await hrApi.listBonuses();
      // An answer that carries no list is not an empty ledger.
      if (!Array.isArray(data?.bonuses)) {
        throw new Error("The bonus ledger answer carries no list of bonuses");
      }
      setBonuses(data.bonuses);
      setLedgerFailed(false);
    } catch {
      // Nothing of an earlier load stays behind the alert.
      setBonuses([]);
      setLedgerFailed(true);
    }
  }, []);

  useEffect(() => {
    async function load() {
      await loadBonuses();
      try {
        const data = await hrApi.listBonusRuns();
        setRuns(new Map(data.runs.map((r) => [r.bonus_month.slice(0, 7), r])));
      } catch {
        setRuns(new Map());
      }
      await loadRecap();
      await loadRoster();
      try {
        const types = await hrApi.listBonusPracticeTypes();
        setPracticeTypes(types.practice_types || []);
      } catch {
        setPracticeTypes([]);
      }
      setLoading(false);
    }
    load();
  }, [loadBonuses, loadRecap, loadRoster]);

  const handleApprove = async (id: number) => {
    try {
      await hrApi.approveBonus(id);
      setBonuses((prev) =>
        prev.map((b) => (b.id === id ? { ...b, status: "approved" } : b)),
      );
      toast.success("Bonus approved");
    } catch (err) {
      toast.error(
        err instanceof Error ? err.message : "Failed to approve bonus",
      );
    }
  };

  const handleReject = async (id: number) => {
    try {
      await hrApi.rejectBonus(id);
      setBonuses((prev) =>
        prev.map((b) => (b.id === id ? { ...b, status: "rejected" } : b)),
      );
      toast.success("Bonus rejected");
    } catch (err) {
      toast.error(
        err instanceof Error ? err.message : "Failed to reject bonus",
      );
    }
  };

  const handleDelete = async (id: number) => {
    try {
      await hrApi.deleteBonus(id);
      setBonuses((prev) => prev.filter((b) => b.id !== id));
      toast.success("Bonus deleted");
    } catch (err) {
      toast.error(
        err instanceof Error ? err.message : "Failed to delete bonus",
      );
    }
  };

  /**
   * The reconciliation verdict is a property of the WHOLE month, computed once
   * from the UNFILTERED ledger + PDF. It must never be recomputed from a
   * filtered slice: filtering to one member drops the very members whose
   * absence defines the incompleteness, which would flip a PDF-authoritative
   * month to "ledger authoritative" and headline the wrong (smaller) number.
   * Filters below change only what is DISPLAYED, never this verdict.
   */
  const reconByMonth = useMemo(
    () => buildMonthlyReconciliation(bonuses, historical),
    [bonuses, historical],
  );

  /** WITA month keys that have at least one ledger row in the UNFILTERED data. */
  const ledgerMonthKeys = useMemo(() => {
    const set = new Set<string>();
    for (const b of bonuses) set.add(witaMonthKey(b.awarded_at));
    return set;
  }, [bonuses]);

  // ─── Filter options (derived from the unfiltered payload) ───────────

  const years = useMemo(() => {
    const set = new Set<string>();
    for (const m of groupBonusesByMonth(bonuses)) {
      if (m.key !== UNDATED_KEY) set.add(m.key.slice(0, 4));
    }
    // Include years that exist only in the PDF recap — otherwise a PDF-only
    // month's year could show under "All years" yet not be selectable.
    for (const key of reconByMonth.keys()) set.add(key.slice(0, 4));
    return [...set].sort().reverse();
  }, [bonuses, reconByMonth]);

  const members = useMemo(
    () =>
      aggregateByMember(bonuses).map((m) => ({
        key: m.memberKey,
        name: m.employeeName,
      })),
    [bonuses],
  );

  // ─── Filtered aggregation ───────────────────────────────────────────

  const filtered = useMemo(
    () =>
      bonuses.filter((b) => {
        if (status !== ALL && b.status !== status) return false;
        // Year is read off the WITA month key, so the filter and the month
        // buckets always agree on rows near a month/year boundary.
        if (year !== ALL && !witaMonthKey(b.awarded_at).startsWith(year))
          return false;
        if (member !== ALL && memberKeyOf(b) !== member) return false;
        if (department !== ALL && b.employee_department !== department)
          return false;
        return true;
      }),
    [bonuses, status, year, member, department],
  );

  const months = useMemo(() => groupBonusesByMonth(filtered), [filtered]);
  const payrollFiltered = useMemo(
    () =>
      filtered.filter(
        (b) => b.employee_id == null || !offPayroll.has(b.employee_id),
      ),
    [filtered, offPayroll],
  );
  const csvMonths = useMemo(
    () => groupBonusesByMonth(payrollFiltered),
    [payrollFiltered],
  );
  const memberTotals = useMemo(
    () => aggregateByMember(payrollFiltered),
    [payrollFiltered],
  );

  /** Every active member in the current department/member scope, bonus or not. */
  const memberRows = useMemo(
    () =>
      buildMemberTable(
        memberTotals,
        employees.filter(
          (e) =>
            (department === ALL || e.department === department) &&
            (member === ALL || member === `id:${e.id}`),
        ),
      ),
    [memberTotals, employees, department, member],
  );

  const grandTotal = months.reduce((s, m) => s + m.total, 0);
  const grandPending = months.reduce((s, m) => s + m.pendingTotal, 0);
  const memberGrandTotal = csvMonths.reduce((s, m) => s + m.total, 0);
  const memberGrandPending = csvMonths.reduce((s, m) => s + m.pendingTotal, 0);
  const grandApproved = memberTotals.reduce(
    (s, m) => s + m.byStatus.approved,
    0,
  );

  const filtersNarrowView =
    status !== ALL || member !== ALL || department !== ALL;

  /**
   * Months to render = the filtered ledger months UNION any month that has a
   * PDF verdict but NO ledger rows AT ALL (a month the ledger never captured).
   * "No ledger rows at all" is judged against the UNFILTERED ledger
   * (`ledgerMonthKeys`), never the filtered view — otherwise a real ledger
   * month that a status/member filter emptied would be mislabeled "PDF recap
   * only". A real ledger month with no rows in the current filter simply does
   * not render (a narrow filter legitimately hides it); it is never relabeled.
   * Year is a legitimate scope; status/member never hide a whole-month verdict.
   */
  const displayMonths = useMemo<MonthAggregate[]>(() => {
    const present = new Set(months.map((m) => m.key));
    const extras: MonthAggregate[] = [];
    for (const recon of reconByMonth.values()) {
      if (present.has(recon.monthKey)) continue;
      if (ledgerMonthKeys.has(recon.monthKey)) continue; // real ledger month, just filtered out
      if (year !== ALL && !recon.monthKey.startsWith(year)) continue;
      extras.push({
        key: recon.monthKey,
        label: recon.monthLabel,
        count: 0,
        memberCount: 0,
        total: 0,
        pendingTotal: 0,
        approvedTotal: 0,
        members: [],
      });
    }
    return [...months, ...extras].sort((a, b) => {
      if (a.key === UNDATED_KEY) return 1;
      if (b.key === UNDATED_KEY) return -1;
      return b.key.localeCompare(a.key);
    });
  }, [months, reconByMonth, ledgerMonthKeys, year]);

  // Newest month starts expanded, the rest collapsed — DERIVED, not set by an
  // effect: an effect would paint one frame with everything closed and only
  // then expand. An explicit toggle writes a boolean and always wins.
  const newestMonthKey = displayMonths.length > 0 ? displayMonths[0].key : null;

  if (loading) {
    return (
      <div className="space-y-4">
        <h1
          className="text-2xl font-bold"
          style={{ color: "var(--bz-text-1)" }}
        >
          Bonuses
        </h1>
        <div className="animate-pulse space-y-3">
          {[...Array(5)].map((_, i) => (
            <div key={i} className="h-16 rounded-lg" style={PANEL} />
          ))}
        </div>
      </div>
    );
  }

  // Without the ledger the page shows the alert and nothing else: no month, no
  // total, no export, and no PDF recap read as "missing from the ledger".
  if (ledgerFailed) {
    return (
      <div className="space-y-4">
        <h1
          className="text-2xl font-bold"
          style={{ color: "var(--bz-text-1)" }}
        >
          Bonuses
        </h1>
        <div
          role="alert"
          className="border rounded-xl p-4 text-sm flex flex-wrap items-center justify-between gap-3"
          style={{ ...PANEL, color: "var(--bz-text-1)" }}
        >
          <span>
            The bonus ledger could not be loaded. This page is not showing the
            ledger: do not pay from it until it loads.
          </span>
          <button
            type="button"
            onClick={() => void loadBonuses()}
            className="border rounded-lg px-3 py-1.5 text-sm font-medium"
            style={{ borderColor: "var(--bz-border)" }}
          >
            Retry
          </button>
        </div>
      </div>
    );
  }

  const selectCls = "border rounded-lg px-2 py-1.5 text-sm";
  const selectStyle: React.CSSProperties = {
    background: "var(--bz-surface)",
    borderColor: "var(--bz-border)",
    color: "var(--bz-text-1)",
  };

  const kpis: { label: string; value: React.ReactNode }[] = [
    { label: "Total", value: <Money value={grandTotal} /> },
    { label: "Pending", value: <Money value={grandPending} /> },
    { label: "Months", value: months.length },
    { label: "Bonuses", value: filtered.length },
  ];

  if (editorial.tab !== "all") {
    return (
      <div className="sentry-block space-y-5" data-sentry-block="">
        <h1
          className="text-2xl font-bold"
          style={{ color: "var(--bz-text-1)" }}
        >
          Bonuses
        </h1>
        <EditorialTabs state={editorial} />
        <EditorialTabPanel
          state={editorial}
          onBooked={() => void loadBonuses()}
        />
      </div>
    );
  }

  return (
    <div className="sentry-block space-y-5" data-sentry-block="">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1
          className="text-2xl font-bold"
          style={{ color: "var(--bz-text-1)" }}
        >
          Bonuses
        </h1>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Filter by year"
            value={year}
            onChange={(e) => setYear(e.target.value)}
            className={selectCls}
            style={selectStyle}
          >
            <option value={ALL}>All years</option>
            {years.map((y) => (
              <option key={y} value={y}>
                {y}
              </option>
            ))}
          </select>
          <select
            aria-label="Filter by status"
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            className={selectCls}
            style={selectStyle}
          >
            <option value={ALL}>All statuses</option>
            {["pending", "approved", "paid", "rejected", "reversed"].map(
              (s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ),
            )}
          </select>
          <select
            aria-label="Filter by member"
            value={member}
            onChange={(e) => setMember(e.target.value)}
            className={selectCls}
            style={selectStyle}
          >
            <option value={ALL}>All members</option>
            {members.map((m) => (
              <option key={m.key} value={m.key}>
                {m.name}
              </option>
            ))}
          </select>
          {isAdmin && (
            <button
              type="button"
              onClick={() => setAddOpen(true)}
              className="flex items-center gap-1.5 rounded-full bg-[var(--bz-accent)] px-4 py-1.5 text-sm font-semibold text-[var(--bz-on-warm)]"
            >
              <Plus size={14} />
              Add bonus
            </button>
          )}
          <button
            onClick={() =>
              downloadCsv(
                `bali-zero-bonuses-${year === ALL ? "all" : year}.csv`,
                bonusesToCsv(csvMonths),
              )
            }
            disabled={rosterFailed || csvMonths.length === 0}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[var(--bz-surface)] text-[var(--bz-text-1)] hover:bg-[var(--surface-raised)] text-sm transition-colors disabled:opacity-40"
          >
            <Download size={14} />
            CSV
          </button>
        </div>
      </div>

      <EditorialTabs state={editorial} />

      {(rosterFailed || recapFailed) && (
        <div
          role="alert"
          className="border rounded-xl p-4 text-sm flex flex-wrap items-center justify-between gap-3"
          style={{ ...PANEL, color: "var(--bz-text-1)" }}
        >
          <span>
            {rosterFailed &&
              "The employee list could not be loaded, so off-payroll people cannot be left out: the CSV export and the member totals are off until it loads. "}
            {recapFailed &&
              "The PDF recap could not be loaded: an incomplete month shows no warning. Check before paying."}
          </span>
          <button
            type="button"
            onClick={() => {
              if (rosterFailed) void loadRoster();
              if (recapFailed) void loadRecap();
            }}
            className="border rounded-lg px-3 py-1.5 text-sm font-medium"
            style={{ borderColor: "var(--bz-border)" }}
          >
            Retry
          </button>
        </div>
      )}

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        {kpis.map((kpi) => (
          <div key={kpi.label} className="border rounded-xl p-3" style={PANEL}>
            <div
              className="text-xs uppercase tracking-wide"
              style={{ color: "var(--bz-text-2)" }}
            >
              {kpi.label}
            </div>
            <div
              className="text-lg font-semibold mt-0.5"
              style={{ color: "var(--bz-text-1)" }}
            >
              {kpi.value}
            </div>
          </div>
        ))}
      </div>

      <div
        role="group"
        aria-label="Filter by department"
        className="flex flex-wrap items-center gap-2"
      >
        {DEPARTMENT_CHIPS.map((c) => {
          const active = department === c.id;
          return (
            <button
              key={c.id}
              type="button"
              aria-pressed={active}
              onClick={() => setDepartment(c.id)}
              className="rounded-full border px-3.5 py-1 text-sm font-semibold transition-colors"
              style={
                active
                  ? {
                      background: "var(--bz-accent)",
                      borderColor: "var(--bz-accent)",
                      color: "var(--bz-on-warm)",
                    }
                  : {
                      background: "var(--bz-card)",
                      borderColor: "var(--bz-border)",
                      color: "var(--bz-text-2)",
                    }
              }
            >
              {c.label}
            </button>
          );
        })}
      </div>

      {isAdmin && (
        <DeliveryReviews
          employees={employees}
          onResolved={() => void loadBonuses()}
        />
      )}
      {displayMonths.length === 0 && (
        <div
          className="border rounded-xl p-8 text-center"
          style={{ ...PANEL, color: "var(--bz-text-2)" }}
        >
          <Gift size={20} className="mx-auto mb-2 opacity-50" />
          No bonuses for this selection. New visas earn a bonus at Electronic
          Visa issuance. Other services earn it at final delivery
          {isAdmin ? ", or add one by hand" : ""}.
        </div>
      )}

      {/* ─── Total per member, across the selected months ─────────── */}
      {!rosterFailed && memberRows.length > 0 && (
        <MemberTable
          rows={memberRows}
          monthCount={csvMonths.length}
          bonusCount={payrollFiltered.length}
          grandPending={memberGrandPending}
          grandApproved={grandApproved}
          grandTotal={memberGrandTotal}
        />
      )}

      {displayMonths.length > 0 && (
        <>
          {/* ─── Month by month → member by member ────────────────────── */}
          <div className="space-y-3">
            {displayMonths.map((month) => {
              const isOpen =
                openMonths[month.key] ?? month.key === newestMonthKey;
              // Global, filter-independent verdict for the whole month.
              const recon = reconByMonth.get(month.key) ?? null;
              // "PDF only" = the ledger never captured this month at all (judged
              // on the UNFILTERED ledger), NOT merely "no rows in this filter".
              const pdfOnly = recon != null && !ledgerMonthKeys.has(month.key);
              return (
                <section
                  key={month.key || "undated"}
                  className="border rounded-xl overflow-hidden"
                  style={PANEL}
                >
                  <button
                    onClick={() =>
                      setOpenMonths((p) => ({ ...p, [month.key]: !isOpen }))
                    }
                    aria-expanded={isOpen}
                    className="w-full flex items-center justify-between gap-3 px-4 py-3 hover:bg-[var(--surface-raised)] transition-colors text-left"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      {isOpen ? (
                        <ChevronDown
                          size={16}
                          className="shrink-0"
                          style={{ color: "var(--bz-text-2)" }}
                        />
                      ) : (
                        <ChevronRight
                          size={16}
                          className="shrink-0"
                          style={{ color: "var(--bz-text-2)" }}
                        />
                      )}
                      <span
                        className="font-semibold"
                        style={{ color: "var(--bz-text-1)" }}
                      >
                        {month.label}
                      </span>
                      <span
                        className="text-xs truncate"
                        style={{ color: "var(--bz-text-2)" }}
                      >
                        {pdfOnly ? (
                          "PDF recap only — not yet in the ledger"
                        ) : (
                          <>
                            {month.memberCount} member
                            {month.memberCount === 1 ? "" : "s"} · {month.count}{" "}
                            bonus
                            {month.count === 1 ? "" : "es"}
                          </>
                        )}
                      </span>
                    </div>
                    <div className="flex items-center gap-3 shrink-0">
                      <BonusRunChip run={runs.get(month.key)} />
                      {month.pendingTotal > 0 && (
                        <span className="text-xs px-2 py-0.5 rounded-full border bg-[color-mix(in_srgb,var(--state-warning)_12%,transparent)] text-[var(--state-warning)] border-[color-mix(in_srgb,var(--state-warning)_30%,transparent)]">
                          <Money value={month.pendingTotal} /> pending
                        </span>
                      )}
                      {pdfOnly && recon && !recon.pdfTotalReliable ? (
                        // A PDF-only month with an unreadable amount headlines
                        // "—", NOT the understated total — showing it would
                        // contradict the strip and imply a wrong pay figure.
                        <span
                          className="text-base font-semibold"
                          style={{ color: "var(--bz-accent)" }}
                        >
                          —
                        </span>
                      ) : (
                        <Money
                          value={
                            pdfOnly && recon ? recon.pdfTotal : month.total
                          }
                          className="text-base font-semibold"
                          style={{ color: "var(--bz-accent)" }}
                        />
                      )}
                    </div>
                  </button>

                  {isOpen && (
                    <div
                      className="border-t"
                      style={{ borderColor: "var(--bz-border)" }}
                    >
                      {recon &&
                        (recon.ledgerAuthoritative ? (
                          <div
                            className="flex items-start gap-2 px-4 py-2.5 border-b text-xs"
                            style={{
                              background: "var(--bz-glass-rim)",
                              borderColor:
                                "color-mix(in srgb, var(--bz-border) 70%, transparent)",
                              color: "var(--bz-text-2)",
                            }}
                          >
                            <AlertTriangle
                              size={14}
                              className="mt-0.5 shrink-0"
                            />
                            <span>
                              No PDF-only paid members detected for this month,
                              so per the ruling the{" "}
                              <strong>ledger is authoritative</strong>. A
                              pre-system PDF recap (
                              <strong className="tabular-nums">
                                <Money value={recon.pdfTotal} />
                              </strong>
                              , {recon.pdfTasks} tasks —{" "}
                              {recon.sources.join(", ")}) is shown for
                              reference, <strong>not summed</strong>{" "}
                              (whole-month ledger{" "}
                              <Money value={recon.ledgerTotal} />, delta{" "}
                              <Money
                                value={recon.ledgerTotal - recon.pdfTotal}
                              />
                              ).
                              {filtersNarrowView && (
                                <>
                                  {" "}
                                  This verdict is for the whole month; the rows
                                  below are filtered.
                                </>
                              )}
                            </span>
                          </div>
                        ) : (
                          <div
                            className="flex items-start gap-2 px-4 py-2.5 border-b text-xs"
                            style={{
                              background:
                                "color-mix(in srgb, var(--state-warning) 10%, transparent)",
                              borderColor:
                                "color-mix(in srgb, var(--state-warning) 30%, transparent)",
                              color:
                                "color-mix(in srgb, var(--state-warning) 40%, var(--bz-text-pure))",
                            }}
                          >
                            <AlertTriangle
                              size={14}
                              className="mt-0.5 shrink-0"
                            />
                            <span>
                              <strong>Ledger incomplete for this month.</strong>{" "}
                              {recon.missingPaidMembers > 0 && (
                                <>
                                  {recon.missingPaidMembers} member
                                  {recon.missingPaidMembers === 1
                                    ? ""
                                    : "s"}{" "}
                                  the PDF paid{" "}
                                  {recon.missingPaidMembers === 1
                                    ? "has"
                                    : "have"}{" "}
                                  no ledger rows.{" "}
                                </>
                              )}
                              {recon.unresolvedPaidRecords > 0 && (
                                <>
                                  {recon.unresolvedPaidRecords} PDF payment
                                  {recon.unresolvedPaidRecords === 1
                                    ? ""
                                    : "s"}{" "}
                                  could not be matched to a member — verify
                                  manually.{" "}
                                </>
                              )}
                              {recon.pdfTotalReliable ? (
                                <>
                                  The pre-system PDF list (
                                  <strong className="tabular-nums">
                                    <Money value={recon.pdfTotal} />
                                  </strong>
                                  , {recon.pdfTasks} tasks —{" "}
                                  {recon.sources.join(", ")}) is the{" "}
                                  <strong>authoritative record</strong>; the
                                  ledger (
                                  <Money value={recon.ledgerTotal} />) is a
                                  partial backfill —{" "}
                                  <strong>
                                    use the PDF total for this month
                                  </strong>{" "}
                                  until the ledger is backfilled. Not summed.
                                </>
                              ) : (
                                <>
                                  The pre-system PDF list (
                                  {recon.sources.join(", ")}) is the{" "}
                                  <strong>authoritative record</strong>, but at
                                  least one PDF amount could not be read, so{" "}
                                  <strong>
                                    the PDF total shown is incomplete
                                  </strong>{" "}
                                  — do not pay from it;{" "}
                                  <strong>
                                    verify the source PDF manually
                                  </strong>
                                  .
                                </>
                              )}
                              {filtersNarrowView && (
                                <>
                                  {" "}
                                  This verdict is for the whole month; the rows
                                  below are filtered.
                                </>
                              )}
                            </span>
                          </div>
                        ))}

                      {month.members.map((m) => {
                        const mKey = `${month.key}|${m.memberKey}`;
                        const mOpen = openMembers[mKey] ?? false;
                        return (
                          <div
                            key={m.memberKey}
                            className="border-b last:border-b-0"
                            style={{
                              borderColor:
                                "color-mix(in srgb, var(--bz-border) 70%, transparent)",
                            }}
                          >
                            <button
                              onClick={() =>
                                setOpenMembers((p) => ({
                                  ...p,
                                  [mKey]: !mOpen,
                                }))
                              }
                              aria-expanded={mOpen}
                              className="w-full flex items-center justify-between gap-3 px-4 py-2.5 pl-9 hover:bg-[var(--surface-raised)] transition-colors text-left"
                            >
                              <div className="flex items-center gap-2 min-w-0">
                                {mOpen ? (
                                  <ChevronDown
                                    size={14}
                                    className="shrink-0"
                                    style={{ color: "var(--bz-text-3)" }}
                                  />
                                ) : (
                                  <ChevronRight
                                    size={14}
                                    className="shrink-0"
                                    style={{ color: "var(--bz-text-3)" }}
                                  />
                                )}
                                <span
                                  className="truncate"
                                  style={{ color: "var(--bz-text-1)" }}
                                >
                                  {m.employeeName}
                                </span>
                                <span
                                  className="text-xs"
                                  style={{ color: "var(--bz-text-2)" }}
                                >
                                  {m.count} bonus{m.count === 1 ? "" : "es"}
                                </span>
                              </div>
                              <div className="flex items-center gap-3 shrink-0 text-sm">
                                {m.byStatus.pending > 0 && (
                                  <span className="text-xs">
                                    <Money
                                      value={m.byStatus.pending}
                                      style={{ color: "var(--state-warning)" }}
                                    />{" "}
                                    <span
                                      style={{ color: "var(--state-warning)" }}
                                    >
                                      pending
                                    </span>
                                  </span>
                                )}
                                <Money
                                  value={m.total}
                                  className="font-semibold"
                                  style={{ color: "var(--bz-text-1)" }}
                                />
                              </div>
                            </button>

                            {mOpen && (
                              <ul
                                style={{
                                  background:
                                    "color-mix(in srgb, var(--surface-deep) 40%, transparent)",
                                }}
                              >
                                {m.bonuses.map((bonus) => (
                                  <BonusRow
                                    key={bonus.id}
                                    bonus={bonus}
                                    isAdmin={isAdmin}
                                    onApprove={handleApprove}
                                    onReject={handleReject}
                                    onDelete={handleDelete}
                                  />
                                ))}
                              </ul>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  )}
                </section>
              );
            })}
          </div>
        </>
      )}
      <AddBonusDialog
        open={addOpen}
        onOpenChange={setAddOpen}
        employees={employees}
        types={practiceTypes}
        onCreated={loadBonuses}
      />
    </div>
  );
}
