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
