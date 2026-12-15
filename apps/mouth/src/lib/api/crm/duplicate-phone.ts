export interface ExistingClient {
  id: number;
  name?: string;
  assignedTo?: string;
}

export interface DuplicatePhoneDetail {
  message?: string;
  existing: ExistingClient;
}

/**
 * POST /api/crm/clients and PATCH /api/crm/clients/{id} refuse a phone that
 * another client already holds with 409 and a DICT detail:
 * {error: "duplicate_phone", message, existing_client_id, existing_full_name,
 * existing_assigned_to} (crm_clients.py). The ApiError keeps that body on
 * `.data`. Read it so the form can name and link the existing record instead
 * of leaving staff to search for it.
 */
export function duplicatePhoneDetail(
  error: unknown,
): DuplicatePhoneDetail | null {
  const detail = (error as { data?: { detail?: unknown } } | null)?.data
    ?.detail as Record<string, unknown> | undefined;
  if (!detail || typeof detail !== "object") return null;
  if (detail.error !== "duplicate_phone") return null;
  const id = detail.existing_client_id;
  if (typeof id !== "number") return null;
  return {
    message: typeof detail.message === "string" ? detail.message : undefined,
    existing: {
      id,
      name:
        typeof detail.existing_full_name === "string"
          ? detail.existing_full_name
          : undefined,
      assignedTo:
        typeof detail.existing_assigned_to === "string"
          ? detail.existing_assigned_to
          : undefined,
    },
  };
}
