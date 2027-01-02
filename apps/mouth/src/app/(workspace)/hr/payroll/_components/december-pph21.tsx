"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { toast } from "sonner";
import { Money } from "@balizero/core";

import * as hrApi from "@/lib/api/hr/hr";
import type { PayrollPeriod, Payslip } from "@/types/hr";

/** Every December from 2026 on takes its PPh21 from the tax team (server: needs_final_pph21). */
export const isDecemberTaxPeriod = (
  p: Pick<PayrollPeriod, "payroll_month" | "payroll_year">,
) => p.payroll_month === 12 && p.payroll_year >= 2026;

/** Whole rupiah only: "75.000" would be read as 75, so separators are refused. */
const isRupiah = (typed: string) => /^-?\d{1,9}$/.test(typed.trim());

/**
 * The December PPh21 of each person, typed by a payroll writer while the period
 * is calculated. The server refuses to approve until every line has its figure.
 */
export function DecemberPph21({
  period,
  onSaved,
}: {
  period: PayrollPeriod;
  onSaved: () => void;
}) {
  const [slips, setSlips] = useState<Payslip[] | null>([]);
  // By employee, not by slip: a recalculation gives every slip a new id.
  const [typed, setTyped] = useState<Record<number, string>>({});
  const [saving, setSaving] = useState<number | null>(null);
  const inFlight = useRef(false);

  // The page hands over a new period object each time it reads the list again.
  useEffect(() => {
    let current = true;
    hrApi
      .listPayslips({ period_id: period.id })
      .then((data) => {
        if (current) setSlips(data.payslips || []);
      })
      .catch(() => {
        if (current) setSlips(null);
      });
    return () => {
      current = false;
    };
  }, [period]);

  if (slips === null) {
    return (
      <p role="alert" className="text-sm text-[var(--bz-text-3)]">
        The December payslips could not be loaded.
      </p>
    );
  }
  if (slips.length === 0) return null;

  const missing = slips.filter((s) => s.december_pph21_idr == null).length;

  const save = async (event: React.FormEvent, slip: Payslip) => {
    event.preventDefault();
    const value = typed[slip.employee_id] ?? "";
    if (!isRupiah(value) || inFlight.current) return;
    inFlight.current = true;
    setSaving(slip.id);
    try {
      await hrApi.setDecemberPph21(slip.id, Number(value.trim()));
      setTyped((prev) => ({ ...prev, [slip.employee_id]: "" }));
      toast.success("PPh21 saved");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to save PPh21");
    } finally {
      inFlight.current = false;
      setSaving(null);
      onSaved();
    }
  };

  return (
    <section
      aria-labelledby="december-pph21-title"
      className="border rounded-lg p-4 space-y-3"
      style={{ background: "var(--bz-card)", borderColor: "var(--bz-border)" }}
    >
      <div>
        <h2
          id="december-pph21-title"
          className="font-medium text-[var(--bz-text-1)]"
        >
          PPh21 {period.payroll_month}/{period.payroll_year}: {missing} of{" "}
          {slips.length} missing
        </h2>
        <p className="text-sm text-[var(--bz-text-2)] mt-1">
          The year&apos;s tax minus what January to November withheld, from the
          Tax Team. Digits only, no dots. 0 when nothing is due, minus for a
          refund. Approve works once none is missing.
        </p>
      </div>
      <ul className="space-y-2">
        {slips.map((slip) => {
          const value = typed[slip.employee_id] ?? "";
          const name = slip.employee_name;
          return (
            <li
              key={slip.employee_id}
              className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t pt-2"
              style={{ borderColor: "var(--bz-border)" }}
            >
              <div className="flex-1 min-w-48 text-sm">
                <Link
                  href={`/hr/payroll/${slip.id}`}
                  className="text-[var(--bz-text-1)] hover:underline"
                >
                  {name}
                </Link>
                <div className="text-[var(--bz-text-2)]">
                  Base <Money value={slip.base_salary_idr} /> · Net{" "}
                  <Money value={slip.net_salary_idr} /> · PPh21{" "}
                  {slip.december_pph21_idr == null ? (
                    "missing"
                  ) : (
                    <Money value={slip.december_pph21_idr} />
                  )}
                </div>
              </div>
              <form onSubmit={(e) => void save(e, slip)} className="flex gap-2">
                <input
                  aria-label={`PPh21 ${name}`}
                  aria-invalid={value !== "" && !isRupiah(value)}
                  autoComplete="off"
                  value={value}
                  onChange={(e) => {
                    const next = e.target.value;
                    setTyped((prev) => ({ ...prev, [slip.employee_id]: next }));
                  }}
                  className="w-36 rounded-lg border px-3 py-1.5 text-sm bg-transparent tabular-nums text-[var(--bz-text-1)]"
                  style={{ borderColor: "var(--bz-border)" }}
                />
                <button
                  type="submit"
                  aria-label={`Save PPh21 ${name}`}
                  disabled={!isRupiah(value) || saving !== null}
                  className="px-3 py-1.5 rounded-lg bg-[var(--bz-accent)]/10 text-[var(--bz-accent)] hover:bg-[var(--bz-accent)]/20 text-sm disabled:opacity-50"
                >
                  {saving === slip.id ? "Saving..." : "Save"}
                </button>
              </form>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
