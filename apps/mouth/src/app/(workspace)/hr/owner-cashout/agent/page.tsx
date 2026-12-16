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
import { useOwnerGate } from "@/lib/auth/use-owner-gate";
import { flagReasons } from "./flagReasons";

/** Dashboard panel recipe, as the other owner pages. */
const PANEL: React.CSSProperties = {
  background: "var(--bz-card)",
  borderColor: "var(--bz-border)",
};

const DEFAULT_WEEKS = 8;
const GRID =
  "grid grid-cols-2 gap-x-3 gap-y-1 @min-[46rem]:grid-cols-[minmax(0,2fr)_minmax(0,2fr)_repeat(4,minmax(6.5rem,1fr))] @min-[46rem]:gap-y-0";

const DAY_MS = 86_400_000;

/** Today in UTC and eight weeks before it: the endpoint's own default on the server's clock. */
function defaultPeriod(): { from: string; to: string } {
  const to = new Date().toISOString().slice(0, 10);
  const from = new Date(
    Date.parse(`${to}T00:00:00Z`) - DEFAULT_WEEKS * 7 * DAY_MS,
  )
    .toISOString()
    .slice(0, 10);
  return { from, to };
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
  sub?: React.ReactNode;
}) {
  return (
    <div className="border rounded-xl p-4" style={PANEL}>
      <div className="text-xs text-[var(--bz-text-2)] mb-1">{label}</div>
      <div className="min-w-0 break-words text-xl font-bold text-[var(--bz-text-1)]">
        {value}
      </div>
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
      <span className="block text-xs text-[var(--bz-text-3)] @min-[46rem]:hidden">
        {label}
      </span>
      <span className="tabular-nums @min-[46rem]:block @min-[46rem]:text-right">
        {children}
      </span>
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
        <div className="col-span-2 min-w-0 font-medium break-words @min-[46rem]:col-span-1">
          {row.client_name}
        </div>
        <div className="col-span-2 min-w-0 text-[var(--bz-text-2)] break-words @min-[46rem]:col-span-1">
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
        className="flex w-full flex-wrap items-center justify-between gap-x-3 gap-y-1 p-4 text-left"
      >
        <span className="flex shrink-0 items-center gap-2 whitespace-nowrap font-semibold text-[var(--bz-text-1)]">
          {open ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
          Week of {week.week_start}
        </span>
        <span className="min-w-0 break-words text-sm text-[var(--bz-text-2)]">
          {week.totals.count} {week.totals.count === 1 ? "client" : "clients"} ·
          margin{" "}
          <Money value={week.totals.margin_idr} className="whitespace-nowrap" />
          {week.received_idr !== undefined && (
            <>
              {" "}
              ·{" "}
              <span data-testid="agent-week-received">
                Received <Money value={week.received_idr} />
              </span>
            </>
          )}
        </span>
      </button>
      {open && (
        <div>
          <div
            className={`hidden @min-[46rem]:grid px-4 pb-2 text-xs uppercase text-[var(--bz-text-2)] ${GRID}`}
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
  const [initial] = useState(defaultPeriod);
  const [from, setFrom] = useState(initial.from);
  const [to, setTo] = useState(initial.to);
  // Each answer carries the period it was asked for, so nothing of another period is shown.
  const [result, setResult] = useState<{
    key: string;
    data: OwnerAgentMargin;
  } | null>(null);
  const [failure, setFailure] = useState<{
    key: string;
    message: string;
  } | null>(null);
  const valid = Boolean(from && to && from <= to);
  const key = `${from}|${to}`;

  useEffect(() => {
    if (!valid) return;
    let current = true;
    api
      .getAgentMargin(from, to)
      .then((answer) => {
        if (!current) return;
        setResult({ key, data: answer });
        setFailure((f) => (f?.key === key ? null : f));
      })
      .catch((e: unknown) => {
        if (!current) return;
        setFailure({
          key,
          message:
            (e as { code?: string } | null)?.code === "agent_not_configured"
              ? "This page is not set up yet. Ask Zero to set the agent in the settings."
              : "The page could not be loaded. Reload and try again; if it happens again, tell Zero.",
        });
      });
    return () => {
      current = false;
    };
  }, [from, to, key, valid]);

  const data = valid && result?.key === key ? result.data : null;
  const error = valid && failure?.key === key ? failure.message : null;
  const loading = valid && !data && !error;

  const totals = data?.totals;
  const received = data?.received;
  const difference =
    totals && received ? totals.total_income_idr - received.total_idr : 0;
  const gaps = data?.bank_gaps ?? [];
  const percent =
    totals && totals.total_income_idr > 0
      ? `${((totals.margin_idr / totals.total_income_idr) * 100).toFixed(1)}% of paid`
      : undefined;

  return (
    <div className="@container space-y-6">
      <div>
        <Link
          href="/hr/owner-cashout"
          className="inline-flex items-center gap-1 text-sm text-[var(--bz-text-2)]"
        >
          <ArrowLeft size={14} /> Owner Cashout
        </Link>
        <h1 className="mt-2 text-2xl font-bold text-[var(--bz-text-1)]">
          {result?.data.label ?? "Agent"}: margin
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

      {!valid && (
        <p className="text-sm text-[var(--state-warning)]">
          Pick a start date on or before the end date.
        </p>
      )}

      {loading && (
        <div
          data-testid="agent-loading"
          className="h-24 animate-pulse rounded-xl"
          style={PANEL}
        />
      )}

      {data && totals && (
        <>
          <div
            className="grid grid-cols-[repeat(auto-fit,minmax(min(14rem,100%),1fr))] gap-3"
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
            {received && totals && (
              <Total
                label="Received on the bank"
                value={<Money value={received.total_idr} />}
                sub={
                  <>
                    Sheet says paid <Money value={totals.total_income_idr} /> ·
                    difference{" "}
                    <span
                      className="whitespace-nowrap"
                      data-testid="agent-received-difference"
                    >
                      {difference > 0 ? "+" : ""}
                      <Money value={difference} />
                    </span>
                  </>
                }
              />
            )}
          </div>

          {received && (
            <p
              data-testid="agent-bank-days"
              className="min-w-0 break-words text-sm text-[var(--bz-text-2)]"
            >
              Bank days {received.days_from} – {received.days_to}:{" "}
              {received.set_aside_count} transfers set aside,{" "}
              {received.invoices_paid_count} invoice payments.
              {data.channel_configured === false &&
                " Invoices of the agent's clients are not counted: the team is not set."}
            </p>
          )}

          {gaps.length > 0 && (
            <div
              data-testid="agent-bank-gaps"
              className="min-w-0 break-words text-sm text-[var(--state-warning)]"
            >
              The bank side is incomplete:
              <ul className="mt-1 space-y-0.5">
                {gaps.map((gap) => (
                  <li key={gap.company_name}>
                    {gap.data_through
                      ? `${gap.company_name} · last complete statement ends ${gap.data_through}`
                      : `${gap.company_name} · no complete statement`}
                  </li>
                ))}
              </ul>
            </div>
          )}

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
