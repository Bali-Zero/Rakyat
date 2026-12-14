import { formatIDR } from "@balizero/core/utils";
import type { PayrollPeriod } from "@/types/hr";

/** What the operator confirms: a confirm dialog takes text, not <Money />. */
export function periodQuestion(
  action: "approve" | "pay",
  period: PayrollPeriod,
): string {
  const name = `${String(period.payroll_month).padStart(2, "0")}/${period.payroll_year}`;
  const total = formatIDR(period.total_net || 0);
  return action === "approve"
    ? `Approve payroll ${name}, total net ${total}? This locks the period.`
    : `Mark payroll ${name} as paid: total net ${total}. This cannot be undone.`;
}
