import type { Practice } from "@/lib/api/crm/crm.types";

const SERVICE_FIELDS = [
  "practice_type_id",
  "practice_type_code",
  "practice_type_name",
  "practice_category",
] as const;

function shouldTakeStatusHistory(
  held: Practice["status_history"],
  answer: unknown,
): answer is NonNullable<Practice["status_history"]> {
  if (!Array.isArray(answer)) return false;
  if (!held?.length) return true;
  if (!answer.length) return false;

  const answerAt = Date.parse(answer[0].at);
  const heldAt = Date.parse(held[0].at);
  if (Number.isNaN(answerAt) || Number.isNaN(heldAt)) {
    return answer.length > held.length;
  }
  return answerAt >= heldAt;
}

/**
 * Merge the response of a practice save into the page state.
 *
 * Two groups of fields have a single owner and are never taken from an unrelated
 * save's response, because a delayed older response carries a stale copy:
 * the invoice company pair (owned by the "Invoice to company" card) and the
 * service (owned by the service picker, which passes ``service: true``).
 */
export function mergePracticeUpdate(
  current: Practice | null,
  updated: Practice,
  options: { service?: boolean } = {},
): Practice {
  if (!current) return updated;
  const {
    invoice_company_id,
    invoice_company_name,
    status_history: answerStatusHistory,
    ...rest
  } = updated;
  void invoice_company_id;
  void invoice_company_name;
  const merged: Practice = { ...current, ...rest };
  if (
    Object.prototype.hasOwnProperty.call(updated, "status_history") &&
    shouldTakeStatusHistory(current.status_history, answerStatusHistory)
  ) {
    merged.status_history = answerStatusHistory;
  }
  if (!options.service) {
    for (const field of SERVICE_FIELDS) {
      (merged as unknown as Record<string, unknown>)[field] = (
        current as unknown as Record<string, unknown>
      )[field];
    }
  }
  if (
    (options.service && current.practice_type_id !== merged.practice_type_id) ||
    (merged.voa_stage !== "refunded" &&
      (merged.status === "cancelled" || merged.status === "rejected"))
  ) {
    delete merged.voa_stage;
  }
  return merged;
}
