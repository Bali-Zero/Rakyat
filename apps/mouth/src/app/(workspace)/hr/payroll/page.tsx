"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  Banknote,
  Calculator,
  CheckCircle,
  ChevronRight,
  CreditCard,
} from "lucide-react";
import { toast } from "sonner";
import * as hrApi from "@/lib/api/hr/hr";
import { ApiError } from "@/lib/api/error-handler";
import { workDayOf } from "@/lib/format/work-day";
import { useHrCapabilities } from "@/lib/hr/use-hr-capabilities";
import type { BonusRun, PayrollPeriod, Payslip } from "@/types/hr";
import { BonusRuns } from "./_components/bonus-runs";
import {
  DecemberPph21,
  isDecemberTaxPeriod,
} from "./_components/december-pph21";
import { periodQuestion } from "./_components/period-question";
import { Money } from "@balizero/core";

/** Dashboard panel recipe — mirrors the day/dark-aware Kita surfaces. */
const PANEL: React.CSSProperties = {
  background: "var(--bz-card)",
  borderColor: "var(--bz-border)",
};

// Payroll period statuses, hue-preserving: draft -> neutral, calculated ->
// info, approved -> warning, paid -> success (same map as payroll/[slipId]).
const statusColors: Record<string, string> = {
  draft: "bg-[var(--bz-glass-rim)] text-[var(--bz-text-2)]",
  calculated: "bg-[var(--state-info)]/10 text-[var(--state-info)]",
  approved: "bg-[var(--state-warning)]/10 text-[var(--state-warning)]",
  paid: "bg-[var(--state-success)]/10 text-[var(--state-success)]",
};

// Recalculating rebuilds a period from today's salaries and roster, so it is
// offered for the current month only.
const PAST_MONTH_STALE =
  "This month changed after it was calculated (roster or bonuses). Recalculating a past month would use today's salaries and roster and remove payslips of people who have left, so it is not offered here. Ask the owner.";

/**
 * The month payroll is run for: the civil month in Bali, whatever zone the
 * browser is in. The server cuts the month's bonuses in Asia/Makassar too.
 */
function payrollMonthNow(): { month: number; year: number } {
  const [year, month] = workDayOf().split("-").map(Number);
  return { month, year };
}

// The server locks a period once it is approved or paid: a calculation of
// that month is refused, so the page does not offer one.
const CLOSED_STATUSES: ReadonlySet<string> = new Set(["approved", "paid"]);

/** What closes that month in the list, "approved" or "paid"; null when it is open or not there. */
function closedStatusOf(
  periods: PayrollPeriod[],
  month: number,
  year: number,
): string | null {
  const period = periods.find(
    (p) => p.payroll_month === month && p.payroll_year === year,
  );
  return period && CLOSED_STATUSES.has(period.status) ? period.status : null;
}

export default function PayrollPage() {
  const [periods, setPeriods] = useState<PayrollPeriod[]>([]);
  // Bonus runs load beside the periods; null = not read (failed), never an empty list.
  const [bonusRuns, setBonusRuns] = useState<BonusRun[] | null>(null);
  const [payslips, setPayslips] = useState<Payslip[]>([]);
  const { capabilities, loaded } = useHrCapabilities();
  const isAdmin = capabilities.hr_admin;
  // Calculate, approve and mark-paid belong to the owner and the accountant only.
  const canRunPayroll = capabilities.hr_payroll_write === true;
  const [loading, setLoading] = useState(true);
  // A list that could not be read is not an empty list: the empty state
  // invites a calculation, and nothing is known of the month it would be for.
  const [loadFailed, setLoadFailed] = useState(false);
  const [calculating, setCalculating] = useState(false);
  // One period action at a time. The ref refuses a second click that arrives
  // before the disabled buttons are rendered.
  const [busy, setBusy] = useState(false);
  const inFlight = useRef(false);
  const [, renderAgain] = useState(0);

  const loadBonusRuns = useCallback(async () => {
    try {
      setBonusRuns((await hrApi.listBonusRuns()).runs ?? []);
    } catch {
      setBonusRuns(null);
    }
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setLoadFailed(false);
    try {
      if (isAdmin) {
        const data = await hrApi.listPayrollPeriods();
        setPeriods(data.periods || []);
        await loadBonusRuns();
      } else {
        const data = await hrApi.listPayslips();
        setPayslips(data.payslips || []);
      }
    } catch {
      setLoadFailed(true);
    } finally {
      setLoading(false);
    }
  }, [isAdmin, loadBonusRuns]);

  useEffect(() => {
    if (!loaded) return;
    void load();
  }, [loaded, load]);

  const runAlone = async (action: () => Promise<void>) => {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    try {
      await action();
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  };

  const rereadPeriods = async () => {
    try {
      const data = await hrApi.listPayrollPeriods();
      setPeriods(data.periods || []);
    } catch {
      setLoadFailed(true);
    }
  };

  const calculate = (month: number, year: number) =>
    runAlone(async () => {
      setCalculating(true);
      try {
        try {
          await hrApi.calculatePayroll(month, year);
        } catch (err) {
          toast.error(
            err instanceof Error ? err.message : "Failed to calculate payroll",
          );
          // Refused or lost on the way: the period may have changed, and a
          // confirmation must not name the total from before.
          await rereadPeriods();
          return;
        }
        // Calculated. Reading the list again is another request: if it fails,
        // that is a list that could not be read, not a calculation that failed.
        toast.success("Payroll calculated");
        await rereadPeriods();
      } finally {
        setCalculating(false);
      }
    });

  const handleCalculate = () => {
    // The month is read again at the click, and so is its lock: a page left
    // open across the turn of the month in Bali still shows the button of
    // the month it was rendered in. A locked month is not sent; the page
    // renders again, so the button carries the lock of this month.
    const { month, year } = payrollMonthNow();
    if (closedStatusOf(periods, month, year) !== null) {
      renderAgain((n) => n + 1);
      return;
    }
    void calculate(month, year);
  };

  /** Asks, sends, and shows the status the server answers with. */
  const movePeriod = (
    period: PayrollPeriod,
    action: "approve" | "pay",
    send: typeof hrApi.approvePayroll,
    done: string,
    failed: string,
  ) =>
    runAlone(async () => {
      if (!window.confirm(periodQuestion(action, period))) return;
      try {
        const { period: saved } = await send(period.id);
        setPeriods((prev) =>
          prev.map((p) => (p.id === period.id ? { ...p, ...saved } : p)),
        );
        toast.success(done);
      } catch (err) {
        // Approve answers 409 only when bonuses or the roster moved.
        const now = payrollMonthNow();
        if (
          action === "approve" &&
          err instanceof ApiError &&
          err.status === 409 &&
          (period.payroll_month !== now.month ||
            period.payroll_year !== now.year)
        ) {
          toast.error(PAST_MONTH_STALE, { duration: 15000 });
        } else {
          toast.error(err instanceof Error ? err.message : failed);
        }
        await rereadPeriods();
      }
    });

  const handleApprove = (period: PayrollPeriod) =>
    movePeriod(
      period,
      "approve",
      hrApi.approvePayroll,
      "Payroll approved",
      "Failed to approve payroll",
    );

  const handleMarkPaid = (period: PayrollPeriod) =>
    movePeriod(
      period,
      "pay",
      hrApi.markPayrollPaid,
      "Payroll marked as paid",
      "Failed",
    );

  if (loading) {
    return (
      <div className="space-y-4">
        <h1 className="text-2xl font-bold text-[var(--bz-text-1)]">Payroll</h1>
        <div className="animate-pulse space-y-3">
          {[...Array(3)].map((_, i) => (
            <div key={i} className="h-20 bg-[var(--bz-glass-rim)] rounded-lg" />
          ))}
        </div>
      </div>
    );
  }

  if (loadFailed) {
    return (
      <div className="space-y-4">
        <h1 className="text-2xl font-bold text-[var(--bz-text-1)]">
          {isAdmin ? "Payroll Periods" : "My Payslips"}
        </h1>
        <div
          role="alert"
          className="border rounded-xl p-8 text-center text-[var(--bz-text-2)] space-y-3"
          style={PANEL}
        >
          <p>
            {isAdmin
              ? "The payroll periods could not be loaded."
              : "Your payslips could not be loaded."}
          </p>
          <button
            onClick={() => void load()}
            className="px-4 py-2 rounded-lg bg-[var(--bz-accent)]/10 text-[var(--bz-accent)] hover:bg-[var(--bz-accent)]/20 text-sm transition-colors"
          >
            Try again
          </button>
        </div>
      </div>
    );
  }

  if (isAdmin) {
    const { month, year } = payrollMonthNow();
    const closedAs = closedStatusOf(periods, month, year);
    return (
      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold text-[var(--bz-text-1)]">
            Payroll Periods
          </h1>
          {canRunPayroll && (
            <div className="flex flex-col items-end gap-1">
              <button
                onClick={handleCalculate}
                disabled={busy || closedAs !== null}
                aria-describedby={closedAs ? "payroll-month-closed" : undefined}
                className="flex items-center gap-2 px-4 py-2 rounded-lg bg-[var(--bz-accent)]/10 text-[var(--bz-accent)] hover:bg-[var(--bz-accent)]/20 text-sm transition-colors disabled:opacity-50"
              >
                <Calculator size={16} />
                {calculating ? "Calculating..." : "Calculate Current Month"}
              </button>
              {closedAs && (
                <p
                  id="payroll-month-closed"
                  className="text-xs text-[var(--bz-text-3)]"
                >
                  {String(month).padStart(2, "0")}/{year} is already {closedAs}.
                </p>
              )}
            </div>
          )}
        </div>

        {periods.length === 0 ? (
          <div
            className="border rounded-xl p-8 text-center text-[var(--bz-text-3)]"
            style={PANEL}
          >
            No payroll periods yet.
            {canRunPayroll && ' Click "Calculate Current Month" to start.'}
          </div>
        ) : (
          <div className="space-y-2">
            {periods.map((period) => (
              <div
                key={period.id}
                className="border rounded-lg p-4 flex items-center justify-between"
                style={PANEL}
              >
                <div>
                  <div className="flex items-center gap-3">
                    <Banknote size={18} className="text-[var(--bz-text-3)]" />
                    <span className="font-medium text-[var(--bz-text-1)]">
                      {String(period.payroll_month).padStart(2, "0")}/
                      {period.payroll_year}
                    </span>
                    <span
                      className={`text-xs px-2 py-0.5 rounded-full ${statusColors[period.status] || ""}`}
                    >
                      {period.status}
                    </span>
                  </div>
                  <div className="text-sm text-[var(--bz-text-3)] mt-1">
                    {period.payslip_count} payslips · Total:{" "}
                    <Money value={period.total_net || 0} />
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  {canRunPayroll && period.status === "calculated" && (
                    <button
                      onClick={() => void handleApprove(period)}
                      disabled={busy}
                      className="flex items-center gap-1 px-3 py-1.5 rounded-lg bg-[var(--state-warning)]/10 text-[var(--state-warning)] hover:bg-[var(--state-warning)]/20 text-sm disabled:opacity-50"
                    >
                      <CheckCircle size={14} />
                      Approve
                    </button>
                  )}
                  {canRunPayroll && period.status === "approved" && (
                    <button
                      onClick={() => void handleMarkPaid(period)}
                      disabled={busy}
                      className="flex items-center gap-1 px-3 py-1.5 rounded-lg bg-[var(--state-success)]/10 text-[var(--state-success)] hover:bg-[var(--state-success)]/20 text-sm disabled:opacity-50"
                    >
                      <CreditCard size={14} />
                      Mark Paid
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}

        {canRunPayroll &&
          periods
            .filter((p) => p.status === "calculated" && isDecemberTaxPeriod(p))
            .map((p) => (
              <DecemberPph21
                key={p.id}
                period={p}
                onSaved={() => void rereadPeriods()}
              />
            ))}

        {bonusRuns === null ? (
          <p role="alert" className="text-sm text-[var(--bz-text-3)]">
            The bonus runs could not be loaded.
          </p>
        ) : (
          bonusRuns.length > 0 && (
            <BonusRuns
              runs={bonusRuns}
              canWrite={canRunPayroll}
              onChanged={() => void loadBonusRuns()}
            />
          )
        )}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold text-[var(--bz-text-1)]">
        My Payslips
      </h1>
      {payslips.length === 0 ? (
        <div
          className="border rounded-xl p-8 text-center text-[var(--bz-text-3)]"
          style={PANEL}
        >
          No payslips available yet.
        </div>
      ) : (
        <div className="space-y-2">
          {payslips.map((slip) => (
            <Link
              key={slip.id}
              href={`/hr/payroll/${slip.id}`}
              className="border rounded-lg p-4 flex items-center justify-between group hover:bg-[var(--bz-glass-rim)] transition-colors"
              style={PANEL}
            >
              <div>
                <span className="font-medium text-[var(--bz-text-1)]">
                  {String(slip.payroll_month).padStart(2, "0")}/
                  {slip.payroll_year}
                </span>
                <div className="text-sm text-[var(--bz-text-3)] mt-1">
                  Base: <Money value={slip.base_salary_idr} /> + Bonus:{" "}
                  <Money value={slip.bonus_total_idr} /> - Deductions:{" "}
                  <Money value={slip.deduction_total_idr} />
                </div>
              </div>
              <div className="flex items-center gap-3">
                <div className="text-right">
                  <div className="text-lg font-semibold text-[var(--state-success)]">
                    <Money value={slip.net_salary_idr} />
                  </div>
                  <span
                    className={`text-xs px-2 py-0.5 rounded-full ${statusColors[slip.period_status] || ""}`}
                  >
                    {slip.period_status}
                  </span>
                </div>
                <ChevronRight
                  size={16}
                  className="text-[var(--bz-text-3)] group-hover:text-[var(--bz-text-2)] transition-colors"
                />
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
