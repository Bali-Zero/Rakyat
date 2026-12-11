const CODES = new Set([
  "possible_duplicate_name", // POST /api/crm/companies
  "possible_duplicate_company_name", // POST /api/crm/clients, which inserts the company
]);

/**
 * The backend refuses once to create a company named like an existing one, and
 * creates it when the same form is sent again with the confirm flag. Returns
 * the warning text for the form, or null for any other error.
 */
export function duplicateCompanyNameWarning(error: unknown): string | null {
  const detail = (error as { data?: { detail?: unknown } } | null)?.data
    ?.detail as { error?: unknown; message?: unknown } | undefined;
  if (!detail || typeof detail !== "object") return null;
  if (typeof detail.error !== "string" || !CODES.has(detail.error)) return null;
  const message =
    typeof detail.message === "string"
      ? detail.message
      : "A company with the same name already exists.";
  return `${message} Submit again to create it anyway.`;
}

/**
 * Ids of the existing companies the same-name warning names, in the order the
 * backend sent them; empty for any other error.
 */
export function duplicateCompanyIds(error: unknown): number[] {
  if (duplicateCompanyNameWarning(error) === null) return [];
  const ids = (
    error as { data?: { detail?: { existing_company_ids?: unknown } } }
  ).data?.detail?.existing_company_ids;
  if (!Array.isArray(ids)) return [];
  return ids.filter(
    (id): id is number => typeof id === "number" && Number.isInteger(id),
  );
}
