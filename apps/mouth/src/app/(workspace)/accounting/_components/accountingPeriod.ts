import { createContext, useContext } from "react";

import type { AccountingPeriod } from "@/lib/api/workspace/accounting.api";

export const SINCE_NOVEMBER: AccountingPeriod = { since: "2026-11-01" };
export const OCTOBER = { start: "2026-10-01", end: "2026-10-31" } as const;
export const OCTOBER_PERIOD: AccountingPeriod = { month: OCTOBER.start };
/** Undefined means every date. */
export const AccountingPeriodContext = createContext<AccountingPeriod | undefined>(undefined);

export function useAccountingPeriod() {
  return useContext(AccountingPeriodContext);
}

/** The selector and cash book share the same calendar bounds, regardless of browser zone. */
export function accountingMonths(today: string) {
  const months: { value: `month-${string}`; label: string }[] = [];
  const cursor = new Date(today.slice(0, 7) + "-01T00:00:00Z");
  const label = new Intl.DateTimeFormat("en", {
    timeZone: "UTC", month: "long", year: "numeric",
  });
  // October already has its own shortcut. The default stays open from November.
  while (cursor.getTime() >= Date.UTC(2026, 10, 1)) {
    const start = cursor.toISOString().slice(0, 10);
    months.push({
      value: `month-${start.slice(0, 7)}`,
      label: label.format(cursor),
    });
    cursor.setUTCMonth(cursor.getUTCMonth() - 1);
  }
  return months;
}

export function monthEnd(first: string): string {
  const date = new Date(first + "T00:00:00Z");
  date.setUTCMonth(date.getUTCMonth() + 1, 0);
  return date.toISOString().slice(0, 10);
}
