"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, ChevronDown, ChevronRight } from "lucide-react";

import * as api from "@/lib/api/hr/owner-cashout";
import type {
  OwnerAgentMargin,
  OwnerAgentRow,
  OwnerAgentTotals,
  OwnerAgentWeek,
} from "@/types/owner-cashout";
import { Money } from "@balizero/core";
import { formatIDR } from "@balizero/core/utils";
import { useOwnerGate } from "@/lib/auth/use-owner-gate";

/** Dashboard panel recipe, as the other owner pages. */
const PANEL: React.CSSProperties = {
  background: "var(--bz-card)",
  borderColor: "var(--bz-border)",
};

const DEFAULT_WEEKS = 8;
const GRID =
  "grid grid-cols-2 gap-x-3 gap-y-1 md:grid-cols-[minmax(0,2fr)_minmax(0,2fr)_repeat(4,minmax(0,1fr))] md:gap-y-0";

const isoDay = (d: Date) => d.toLocaleDateString("sv-SE");

function defaultPeriod(): { from: string; to: string } {
  const to = new Date();
  const from = new Date(to);
  from.setDate(from.getDate() - DEFAULT_WEEKS * 7);
  return { from: isoDay(from), to: isoDay(to) };
}

/** The plain reasons a row is flagged, in words. */
export function flagReasons(row: OwnerAgentRow): string[] {
  const reasons: string[] = [];
  if (row.negative_margin) reasons.push("Margin below zero");
  if (row.sheet_differs)
    reasons.push(
      `The sheet says ${formatIDR(row.sheet_margin_idr)}, the numbers give ${formatIDR(row.margin_idr)}`,
    );
  if (row.pnbp_unusual && row.usual_pnbp_idr !== null)
    reasons.push(
      `PNBP ${formatIDR(row.pnbp_idr)}, usually ${formatIDR(row.usual_pnbp_idr)} for this service`,
    );
  return reasons;
}

const costs = (
  t: Pick<OwnerAgentTotals, "pnbp_idr" | "urgent_idr" | "rptka_imta_idr">,
) => t.pnbp_idr + t.urgent_idr + t.rptka_imta_idr;

function Total({
  label,
  value,
  sub,
}: {
  label: string;
  value: React.ReactNode;
  sub?: string;
}) {
  return (
    <div className="border rounded-xl p-4" style={PANEL}>
      <div className="text-xs text-[var(--bz-text-2)] mb-1">{label}</div>
      <div className="text-xl font-bold text-[var(--bz-text-1)]">{value}</div>
      {sub && <div className="text-xs text-[var(--bz-text-3)] mt-1">{sub}</div>}
    </div>
  );
}

function Cell({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="min-w-0">
      <span className="block text-xs text-[var(--bz-text-3)] md:hidden">
        {label}
      </span>
      <span className="tabular-nums md:block md:text-right">{children}</span>
    </div>
  );
}

function RowView({ row }: { row: OwnerAgentRow }) {
  const reasons = flagReasons(row);
  return (
    <li
      data-testid="agent-row"
      data-flagged={reasons.length > 0}
      className="border-t px-4 py-3 text-sm border-l-4"
      style={{
        borderTopColor: "var(--bz-border)",
        borderLeftColor: reasons.length
          ? "var(--state-warning)"
          : "transparent",
      }}
    >
      <div className={GRID}>
        <div className="col-span-2 min-w-0 font-medium break-words md:col-span-1">
          {row.client_name}
        </div>
        <div className="col-span-2 min-w-0 text-[var(--bz-text-2)] break-words md:col-span-1">
          {row.process}
        </div>
        <Cell label="Paid">
          <Money value={row.total_income_idr} />
        </Cell>
        <Cell label="Costs">
          <Money value={costs(row)} />
        </Cell>
        <Cell label="Partner share">
          <Money value={row.margin_bs_idr} />
        </Cell>
        <Cell label="Our margin">
          <Money value={row.margin_idr} />
        </Cell>
      </div>
      {reasons.length > 0 && (
        <ul className="mt-2 space-y-0.5 text-xs text-[var(--state-warning)]">
          {reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
      )}
    </li>
  );
}

function WeekCard({
  week,
  defaultOpen,
}: {
  week: OwnerAgentWeek;
  defaultOpen: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <section
      className="border rounded-xl overflow-hidden"
      style={PANEL}
      data-testid="agent-week"
    >
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className="flex w-full items-center justify-between gap-3 p-4 text-left"
      >
        <span className="flex items-center gap-2 font-semibold text-[var(--bz-text-1)]">
          {open ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
          Week of {week.week_start}
        </span>
        <span className="text-sm text-[var(--bz-text-2)]">
          {week.totals.count} {week.totals.count === 1 ? "client" : "clients"} ·
          margin <Money value={week.totals.margin_idr} />
        </span>
      </button>
      {open && (
        <div>
          <div
            className={`hidden md:grid px-4 pb-2 text-xs uppercase text-[var(--bz-text-2)] ${GRID}`}
            aria-hidden="true"
          >
            <span>Client</span>
            <span>Service</span>
            <span className="text-right">Paid</span>
            <span className="text-right">Costs</span>
            <span className="text-right">Partner share</span>
            <span className="text-right">Our margin</span>
          </div>
          <ul>
            {week.rows.map((row, i) => (
              <RowView key={`${row.client_name}-${i}`} row={row} />
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

function AgentMarginInner() {
  const initial = defaultPeriod();
  const [from, setFrom] = useState(initial.from);
  const [to, setTo] = useState(initial.to);
  const [data, setData] = useState<OwnerAgentMargin | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!from || !to || from > to) return;
    let current = true;
    setLoading(true);
    setError(null);
    api
      .getAgentMargin(from, to)
      .then((result) => current && setData(result))
      .catch((e: unknown) => {
        if (!current) return;
        setData(null);
        setError(
          (e as { code?: string } | null)?.code === "agent_not_configured"
            ? "This page is not set up yet. Ask Zero to set the agent in the settings."
            : "The page could not be loaded. Reload and try again; if it happens again, tell Zero.",
        );
      })
      .finally(() => current && setLoading(false));
    return () => {
      current = false;
    };
  }, [from, to]);

  const totals = data?.totals;
  const percent =
    totals && totals.total_income_idr > 0
      ? `${((totals.margin_idr / totals.total_income_idr) * 100).toFixed(1)}% of paid`
      : undefined;

  return (
    <div className="space-y-6">
      <div>
        <Link
          href="/hr/owner-cashout"
          className="inline-flex items-center gap-1 text-sm text-[var(--bz-text-2)]"
        >
          <ArrowLeft size={14} /> Owner Cashout
        </Link>
        <h1 className="mt-2 text-2xl font-bold text-[var(--bz-text-1)]">
          {data?.label ?? "Agent"}: margin
        </h1>
      </div>

      <div className="flex flex-wrap items-end gap-3 text-sm">
        <label className="flex flex-col gap-1">
          From
          <input
            type="date"
            value={from}
            max={to}
            onChange={(e) => setFrom(e.target.value)}
            className="rounded border px-2 py-1 bg-[var(--bz-card)] border-[var(--bz-border)]"
          />
        </label>
        <label className="flex flex-col gap-1">
          To
          <input
            type="date"
            value={to}
            min={from}
            onChange={(e) => setTo(e.target.value)}
            className="rounded border px-2 py-1 bg-[var(--bz-card)] border-[var(--bz-border)]"
          />
        </label>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-xl border p-4 text-sm text-[var(--state-danger)]"
          style={PANEL}
        >
          {error}
        </div>
      )}

      {!error && loading && !data && (
        <div className="h-24 animate-pulse rounded-xl" style={PANEL} />
      )}

      {data && totals && (
        <>
          <div
            className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4"
            data-testid="agent-totals"
          >
            <Total
              label="Paid"
              value={<Money value={totals.total_income_idr} />}
            />
            <Total
              label="PNBP + urgent + RPTKA"
              value={<Money value={costs(totals)} />}
            />
            <Total
              label="Partner share"
              value={<Money value={totals.margin_bs_idr} />}
            />
            <Total
              label="Our margin"
              value={<Money value={totals.margin_idr} />}
              sub={percent}
            />
          </div>

          {data.weeks.length === 0 ? (
            <p className="text-sm text-[var(--bz-text-2)]">
              No clients of this agent in these dates.
            </p>
          ) : (
            <div className="space-y-4">
              {data.weeks.map((week, i) => (
                <WeekCard
                  key={week.week_start}
                  week={week}
                  defaultOpen={i === 0}
                />
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}

/** Owner-only in the UI as well as in the API: nothing is rendered or requested for anyone else. */
export default function AgentMarginPage() {
  const gate = useOwnerGate();
  if (gate !== "owner") return null;
  return <AgentMarginInner />;
}
