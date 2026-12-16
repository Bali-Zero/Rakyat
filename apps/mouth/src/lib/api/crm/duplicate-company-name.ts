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

const IN_USE_FIELDS = new Set(["nib", "npwp_company"]);

/**
 * The backend refuses a NIB or NPWP that another company already has
 * (`duplicate_nib` / `duplicate_npwp_company`), and no confirm flag overrides
 * it. Returns that company's id, the form field and the backend message, or
 * null for any other error or when the backend could not name the company.
 */
export function companyIdentifierInUse(error: unknown): {
  companyId: number;
  field: "nib" | "npwp_company";
  message: string;
} | null {
  const detail = (error as { data?: { detail?: unknown } } | null)?.data
    ?.detail as
    | {
        error?: unknown;
        field?: unknown;
        message?: unknown;
        existing_company_id?: unknown;
      }
    | undefined;
  if (!detail || typeof detail !== "object") return null;
  const field = detail.field;
  if (typeof field !== "string" || !IN_USE_FIELDS.has(field)) return null;
  if (detail.error !== `duplicate_${field}`) return null;
  const id = detail.existing_company_id;
  if (typeof id !== "number" || !Number.isInteger(id)) return null;
  return {
    companyId: id,
    field: field as "nib" | "npwp_company",
    message:
      typeof detail.message === "string"
        ? detail.message
        : `This ${field === "nib" ? "NIB" : "NPWP"} is already used by company #${id}.`,
  };
}
