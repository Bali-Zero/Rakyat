"use client";

import { useAccountingPeriod } from "./accountingPeriod";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  accountingApi,
  type AccountingCompany,
  type AccountingPeriod,
} from "@/lib/api/workspace/accounting.api";
import { logger } from "@/lib/logger";
import { ccDayDate } from "./ccFormat";

export type CompaniesState =
  | { status: "loading" | "failed"; rows: AccountingCompany[] }
  | { status: "ok"; rows: AccountingCompany[] };

export function useCompanies() {
  const period = useAccountingPeriod();
  const [state, setState] = useState<CompaniesState>({
    status: "loading",
    rows: [],
  });
  const request = useRef(0);
  const load = useCallback(async () => {
    const token = ++request.current;
    try {
      const rows = await accountingApi.getCompanies(period);
      if (request.current !== token) return;
      setState(
        Array.isArray(rows)
          ? { status: "ok", rows }
          : { status: "failed", rows: [] },
      );
    } catch (err) {
      if (request.current !== token) return;
      setState((cur) => ({ status: "failed", rows: cur.rows }));
      logger.error("accounting companies load failed", {}, err as Error);
    }
  }, [period]);
  useEffect(() => {
    void load();
  }, [load]);
  return { ...state, reload: load };
}

const CARD =
  "flex min-w-0 flex-col items-start gap-0.5 rounded-xl border px-4 py-3 text-left";
const CARD_ON = `${CARD} border-[var(--cc-act)] bg-[var(--cc-sel)]`;
const CARD_OFF = `${CARD} border-[var(--cc-edge)] bg-[var(--cc-card)] hover:bg-[var(--cc-sel)]`;

function Card({
  testId,
  selected,
  disabled,
  title,
  count,
  countTestId,
  coverage,
  bank,
  onClick,
}: {
  testId: string;
  selected: boolean;
  disabled: boolean;
  title: string;
  count?: string | null;
  countTestId?: string;
  coverage?: string;
  bank?: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      role="radio"
      aria-checked={selected}
      data-testid={testId}
      disabled={disabled}
      onClick={onClick}
      className={selected ? CARD_ON : CARD_OFF}
    >
      <span className="flex w-full items-start gap-2">
        <span
          data-testid={`${testId}-name`}
          className="min-w-0 flex-1 break-words text-sm font-semibold text-[var(--cc-tx)]"
        >
          {title}
        </span>
        <span
          data-testid="cc-company-mark"
          aria-hidden="true"
          className={`mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border ${
            selected
              ? "border-[var(--cc-act)]"
              : "border-[var(--cc-line-control)]"
          }`}
        >
          {selected && (
            <span
              data-testid="cc-company-dot"
              className="h-2 w-2 rounded-full bg-[var(--cc-act)]"
            />
          )}
        </span>
      </span>
      {count && (
        <span
          data-testid={countTestId}
          className="w-full text-sm font-medium text-[var(--cc-tx)]"
        >
          {count}
        </span>
      )}
      {coverage && (
        <span className="w-full text-xs text-[var(--cc-tx-2)]">{coverage}</span>
      )}
      {bank && (
        <span
          title={bank}
          className="w-full truncate text-xs text-[var(--cc-tx-2)]"
        >
          {bank}
        </span>
      )}
    </button>
  );
}

function todo(n: number, period?: AccountingPeriod): string {
  if (n > 0) return `${n} to do`;
  return period ? "Nothing to do in this period" : "All done";
}

/** What waits on this company; null when nothing waits and no statement says so. */
export function companyCount(
  row: AccountingCompany,
  period?: AccountingPeriod,
): string | null {
  if (row.to_reconcile > 0) return todo(row.to_reconcile, period);
  return row.data_through === null ? null : todo(0, period);
}

export function companyCoverage(
  row: AccountingCompany,
  period: AccountingPeriod | undefined,
): string {
  if (row.has_partial_export && row.data_through)
    return `Partial export · latest ${ccDayDate(row.data_through)}`;
  if (row.data_through !== null)
    return `Data through ${ccDayDate(row.data_through)}`;
  return period ? "No statement in this period" : "No statement yet";
}

export function CompanyStrip({
  companies,
  selected,
  allowAll = true,
  locked = false,
  count = true,
  namesOnly = false,
  labelledBy,
  foldOnPhone = false,
  onSelect,
}: {
  companies: CompaniesState;
  selected: string | null;
  allowAll?: boolean;
  /** A write is pending or a dialog is open: the company cannot change under it. */
  locked?: boolean;
  /** Show the count line on each card. */
  count?: boolean;
  /** Each card holds only the company name. */
  namesOnly?: boolean;
  labelledBy?: string;
  /** Below md the cards fold into one line, the picked company and its count, opened by a tap. */
  foldOnPhone?: boolean;
  onSelect: (key: string | null) => void;
}) {
  const period = useAccountingPeriod();
  const [unfolded, setUnfolded] = useState(false);
  const foldRef = useRef<HTMLButtonElement>(null);
  if (companies.status === "failed" && companies.rows.length === 0)
    return (
      <p
        data-testid="cc-companies-failed"
        className="mt-6 text-sm text-[var(--cc-tx-2)]"
      >
        Companies could not be loaded.
      </p>
    );
  if (companies.rows.length === 0) return null;
  const waiting = companies.rows.reduce((sum, r) => sum + r.to_reconcile, 0);
  const allCount =
    count &&
    !namesOnly &&
    (waiting > 0 || companies.rows.some((r) => r.data_through !== null))
      ? todo(waiting, period)
      : null;
  const picked = companies.rows.find((r) => r.key === selected) ?? null;
  const choose = (key: string | null) => {
    // The picked card is about to hide: the focus goes back to the line that folds it.
    if (unfolded) foldRef.current?.focus();
    setUnfolded(false);
    onSelect(key);
  };
  const strip = (
    <div
      role="radiogroup"
      id={foldOnPhone ? "cc-companies" : undefined}
      aria-label={labelledBy ? undefined : "Company"}
      aria-labelledby={labelledBy}
      data-testid="cc-companies"
      className={`cc-root mt-6 grid grid-cols-[repeat(auto-fit,minmax(180px,1fr))] gap-3${
        foldOnPhone ? " max-md:mt-2" + (unfolded ? "" : " max-md:hidden") : ""
      }`}
    >
      {allowAll && (
        <Card
          testId="cc-company-all"
          selected={selected === null}
          disabled={locked}
          title="All companies"
          count={allCount}
          countTestId="cc-company-count-all"
          coverage={
            namesOnly ? undefined : `${companies.rows.length} bank accounts`
          }
          onClick={() => choose(null)}
        />
      )}
      {companies.rows.map((row) => (
        <Card
          key={row.key}
          testId={`cc-company-${row.key}`}
          selected={selected === row.key}
          disabled={locked}
          title={row.company_name}
          count={count && !namesOnly ? companyCount(row, period) : null}
          countTestId={`cc-company-count-${row.key}`}
          coverage={namesOnly ? undefined : companyCoverage(row, period)}
          bank={
            namesOnly
              ? undefined
              : [row.bank_name, row.account_number].filter(Boolean).join(" · ")
          }
          onClick={() => {
            if (selected === row.key) {
              if (allowAll) choose(null);
              return;
            }
            choose(row.key);
          }}
        />
      ))}
    </div>
  );
  if (!foldOnPhone) return strip;
  const foldCount = picked
    ? count && !namesOnly
      ? companyCount(picked, period)
      : null
    : allCount;
  return (
    <>
      <button
        type="button"
        ref={foldRef}
        data-testid="cc-companies-fold"
        aria-expanded={unfolded}
        aria-controls="cc-companies"
        disabled={locked}
        onClick={() => setUnfolded(!unfolded)}
        className="cc-root mt-4 flex min-h-11 w-full items-center justify-between gap-3 rounded-[12px] border border-[var(--cc-edge)] bg-[var(--cc-card)] px-4 py-2 text-left text-sm text-[var(--cc-tx)] md:hidden"
      >
        <span className="min-w-0 break-words">
          <span className="sr-only">Company:</span>{" "}
          <span className="font-semibold">
            {picked ? picked.company_name : "All companies"}
          </span>
          {foldCount && <> · {foldCount}</>}
        </span>
        <span aria-hidden="true" className="shrink-0 text-[var(--cc-tx-2)]">
          {unfolded ? "\u25B4" : "\u25BE"}
        </span>
      </button>
      {strip}
    </>
  );
}
