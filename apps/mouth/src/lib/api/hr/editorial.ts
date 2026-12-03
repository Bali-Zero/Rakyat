/** Client for `/api/hr/editorial` — the published-content bonus entries. */

import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";

const BASE = "/api/hr/editorial";

export type EditorialKind = "article" | "carousel";
export type EditorialOrigin = "manual" | "excel_bulk" | "news_room" | "wr2";
export type EditorialDecision = "approved" | "good" | "excellent" | "rejected";
export type EditorialLedgerStatus =
  "approved" | "paid" | "reversed" | "cancelled" | "rejected";
/** Derived by the server: pending while undecided, then rejected or the ledger row's status. */
export type EditorialStatus = "pending" | EditorialLedgerStatus;

export interface EditorialEntry {
  id: string;
  team_member_id: string;
  member_name: string | null;
  /** YYYY-MM-DD */
  published_on: string;
  kind: EditorialKind;
  origin: EditorialOrigin;
  title: string;
  proof_url: string;
  canonical_proof_url: string;
  decision: EditorialDecision | null;
  approved_idr: number | null;
  decision_note: string | null;
  decided_by: string | null;
  decided_at: string | null;
  ledger_id: number | null;
  ledger_status: EditorialLedgerStatus | null;
  status: EditorialStatus;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface EditorialRun {
  /** YYYY-MM-01 */
  bonus_month: string;
  closed: boolean;
  /** YYYY-MM-DD */
  approval_opens_on: string;
}

export interface EditorialRates {
  article_approved: number;
  carousel_good: number;
  carousel_excellent: number;
}

export interface EditorialAccess {
  can_contribute: boolean;
  can_review: boolean;
  can_configure: boolean;
}

export interface EditorialTotals {
  approved_idr: number;
  approved_count: number;
  pending_count: number;
  rejected_count: number;
  articles: number;
  carousels: number;
}

export interface EditorialEntryList {
  /** YYYY-MM */
  month: string;
  run: EditorialRun;
  items: EditorialEntry[];
  totals: EditorialTotals;
}

export interface EditorialEntryCreate {
  /** Client-generated UUID, so a retry of the same row is a no-op. */
  id: string;
  published_on: string;
  kind: EditorialKind;
  title: string;
  proof_url: string;
  origin?: EditorialOrigin;
}

export interface EditorialEntryUpdate {
  published_on: string;
  kind: EditorialKind;
  title: string;
  proof_url: string;
  version: number;
}

export interface EditorialCandidate {
  kind: EditorialKind;
  origin: EditorialOrigin;
  published_on: string;
  title: string;
  proof_url: string;
  canonical_proof_url: string;
}

export type EditorialQueueItem = EditorialEntry & { has_visa_hold: boolean };

export interface EditorialBookedRow {
  ledger_id: number;
  entry_id: string;
  member_name: string | null;
  kind: EditorialKind;
  decision: EditorialDecision;
  amount_idr: number;
  ledger_status: EditorialLedgerStatus;
  bonus_month: string;
}

export interface EditorialQueue {
  items: EditorialQueueItem[];
  booked: EditorialBookedRow[];
  rates: EditorialRates;
  run: EditorialRun;
}

export interface EditorialReview {
  decision: EditorialDecision;
  amount_idr?: number;
  note?: string;
  version: number;
}

export interface EditorialHistoricalRow {
  id: number;
  team_member_id: string;
  member_name: string | null;
  source_sheet: string;
  source_row: number;
  published_on: string | null;
  kind: EditorialKind;
  title: string;
  proof_url: string | null;
  decision: EditorialDecision | null;
  source_idr: number | null;
  needs_reconciliation: boolean;
}

export interface EditorialHistoricalPage {
  items: EditorialHistoricalRow[];
  total: number;
  /** YYYY-MM */
  months: string[];
}

export interface EditorialContributor {
  team_member_id: string;
  member_name: string | null;
  role_label: string | null;
  enabled: boolean;
}

export interface EditorialConfig {
  contributors: EditorialContributor[];
  rates: EditorialRates;
  can_configure: boolean;
}

function query(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

export const getEditorialAccess = () =>
  api.get<EditorialAccess>(`${BASE}/access`);

export const listEditorialEntries = (params: {
  month: string;
  team_member_id?: string;
  status?: EditorialStatus;
}) => api.get<EditorialEntryList>(`${BASE}/entries${query(params)}`);

export const createEditorialEntry = (entry: EditorialEntryCreate) =>
  api.post<EditorialEntry>(`${BASE}/entries`, entry);

export const createEditorialEntriesBulk = (entries: EditorialEntryCreate[]) =>
  api.post<{ items: EditorialEntry[] }>(`${BASE}/entries/bulk`, { entries });

export const updateEditorialEntry = (id: string, data: EditorialEntryUpdate) =>
  api.put<EditorialEntry>(`${BASE}/entries/${encodeURIComponent(id)}`, data);

export const deleteEditorialEntry = (id: string) =>
  api.delete<unknown>(`${BASE}/entries/${encodeURIComponent(id)}`);

export const listEditorialCandidates = () =>
  api.get<{ items: EditorialCandidate[] }>(`${BASE}/candidates`);

export const getEditorialQueue = (month?: string) =>
  api.get<EditorialQueue>(`${BASE}/queue${query({ month })}`);

export const reviewEditorialEntry = (id: string, review: EditorialReview) =>
  api.post<EditorialEntry>(
    `${BASE}/entries/${encodeURIComponent(id)}/review`,
    review,
  );

/** Puts a decided entry back to pending (a booked bonus is withdrawn); the answer is the pending entry. */
export const reopenEditorialEntry = (id: string, version: number) =>
  api.post<EditorialEntry>(`${BASE}/entries/${encodeURIComponent(id)}/reopen`, {
    version,
  });

export const listEditorialHistorical = (
  params: {
    month?: string;
    team_member_id?: string;
    q?: string;
    limit?: number;
    offset?: number;
  } = {},
) => api.get<EditorialHistoricalPage>(`${BASE}/historical${query(params)}`);

export const getEditorialConfig = () =>
  api.get<EditorialConfig>(`${BASE}/config`);

export const setEditorialContributor = (
  teamMemberId: string,
  enabled: boolean,
) =>
  api.put<{ team_member_id: string; enabled: boolean }>(
    `${BASE}/config/contributors/${encodeURIComponent(teamMemberId)}`,
    { enabled },
  );

export const setEditorialRates = (rates: EditorialRates) =>
  api.put<EditorialRates>(`${BASE}/config/rates`, rates);

export const EDITORIAL_ERROR_MESSAGES: Record<string, string> = {
  duplicate_url:
    "This published link is already on another entry. One piece earns one bonus.",
  batch_duplicate_url:
    "Two rows in this list point to the same published link. Remove one of them.",
  version_conflict:
    "This entry changed since you opened it. Check the latest version and try again.",
  already_reviewed: "This entry has already been reviewed and is locked.",
  not_reviewed:
    "This entry has not been decided yet, so there is nothing to change.",
  not_reopenable:
    "The bonus of this entry was already paid, reversed or withdrawn, so the decision cannot be changed.",
  id_conflict:
    "This entry was already saved with different details. Check the list before saving again.",
  not_contributor: "You are not enabled as an editorial contributor.",
  bonus_period_locked:
    "The bonus run for that month is closed, so it takes no new or changed entries.",
  off_payroll: "This person is not on payroll.",
  self_approval: "You cannot approve your own entry.",
  bonus_run_editorial_pending:
    "Editorial entries in this month still need a decision before the bonus run can be approved.",
  forbidden: "You do not have permission to do this.",
  not_found: "This entry was not found. Refresh the list and try again.",
  validation_error: "Some details were not accepted. Check them and try again.",
  unauthorized: "Your session has expired. Sign in again.",
  rate_limited: "Too many requests. Wait a moment and try again.",
  payload_too_large: "This request is too large. Send fewer entries at once.",
  bad_request: "The request was not accepted. Check the details and try again.",
};

/** Machine-readable `code` of a refused request, and the batch row indexes (0-based) it names. */
export function editorialErrorInfo(error: unknown): {
  code: string | null;
  rows: number[];
} {
  if (!(error instanceof ApiError)) return { code: null, rows: [] };
  const rows = (error.data as { rows?: unknown } | undefined)?.rows;
  return {
    code: error.code ?? null,
    rows: Array.isArray(rows)
      ? rows.filter((row): row is number => Number.isInteger(row))
      : [],
  };
}

export function editorialErrorMessage(
  error: unknown,
  fallback = "Something went wrong. Please try again.",
): string {
  const { code } = editorialErrorInfo(error);
  // Only the server's detail says which field a validation refusal is about.
  if (
    code === "validation_error" &&
    error instanceof ApiError &&
    error.detail
  ) {
    return `${EDITORIAL_ERROR_MESSAGES.validation_error} (${error.detail})`;
  }
  // A 5xx, with a code or without, carries internal text: the caller's fallback only.
  if (error instanceof ApiError && error.statusCode >= 500) return fallback;
  if (
    code &&
    Object.prototype.hasOwnProperty.call(EDITORIAL_ERROR_MESSAGES, code)
  ) {
    return EDITORIAL_ERROR_MESSAGES[code];
  }
  return error instanceof Error && error.message ? error.message : fallback;
}
