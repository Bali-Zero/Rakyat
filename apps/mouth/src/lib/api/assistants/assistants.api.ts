/**
 * Assistants Control Board & Strictly Read-Only Finance Queue API client (Wave 3B).
 *
 * Backend: apps/backend-rag/backend/app/routers/assistants_control_board.py
 * - GET /api/assistants/control-board (CRM admin only)
 * - GET /api/assistants/finance-queue (CRM admin only, strictly read-only Legge 5)
 *
 * Zero mutating or send methods exist in this module by design: human staff
 * approves drafts inside /clients/{id} and reconciles bank movements inside /accounting.
 */

import { api } from "@/lib/api";

export type AssistantEngine =
  | "dot_openai"
  | "remote_antigravity"
  | "grokbot"
  | "kimi_claw"
  | "local_worker";

export type SecurityBoundary =
  | "narsil:eng"
  | "naga:ops"
  | "vulcano:sre"
  | "athena:team"
  | "hermes:growth"
  | "finance:ops";

export type HeartbeatStatus =
  "healthy" | "idle" | "acted" | "degraded" | "blocked" | "offline";

export type FinanceDirectionFilter = "all" | "credit" | "debit";

export interface AssistantHeartbeatOut {
  assistant_id: string;
  display_name: string;
  engine: AssistantEngine;
  security_boundary: SecurityBoundary;
  host: string;
  status: HeartbeatStatus;
  last_run_at: string;
  last_outcome: string | null;
  actions_count: number;
  queue_depth: number;
  meta_json: Record<string, unknown>;
  is_stale: boolean;
  updated_at: string;
}

export interface BoundaryBoardEntry {
  security_boundary: SecurityBoundary;
  code_name: string;
  domain: string;
  primary_engines: AssistantEngine[];
  default_host: string;
  legge5_mode: string;
  live_status: string;
  is_stale: boolean;
  workers: AssistantHeartbeatOut[];
}

export interface DraftBoardItem {
  id: number;
  client_id: number;
  client_name: string | null;
  practice_id: number | null;
  channel: string;
  language: string;
  owner_team: string | null;
  status: string;
  created_by: string;
  created_at: string;
}

export interface DraftsQueueSummary {
  total_actionable: number;
  by_status: Record<string, number>;
  by_team: Record<string, number>;
  recent_actionable: DraftBoardItem[];
}

export interface FinanceReadOnlySummary {
  read_only: boolean;
  unpaid_practices_count: number;
  unmatched_credit_count: number;
  unmatched_credit_idr: number;
  unmatched_debit_count: number;
  unmatched_debit_idr: number;
}

export interface AssistantsControlBoardOut {
  generated_at: string;
  engines_supported: AssistantEngine[];
  boundaries: BoundaryBoardEntry[];
  drafts_summary: DraftsQueueSummary;
  finance_summary: FinanceReadOnlySummary;
  legge5_notice: string;
}

export interface FinancePracticeItem {
  practice_id: number;
  client_id: number;
  client_name: string | null;
  practice_type: string | null;
  status: string;
  payment_status: string | null;
  quoted_price_idr: number | null;
  paid_amount_idr: number | null;
  assigned_to: string | null;
  has_active_draft: boolean;
  updated_at: string | null;
}

export interface FinanceBankTxnItem {
  id: number;
  txn_date: string | null;
  direction: string;
  amount_idr: number;
  bank_account_id: string | null;
  description: string | null;
  reconciled_status: string;
}

export interface FinanceReadOnlyQueueOut {
  generated_at: string;
  read_only: boolean;
  legge5_notice: string;
  summary: FinanceReadOnlySummary;
  unpaid_practices: FinancePracticeItem[];
  unmatched_transactions: FinanceBankTxnItem[];
}

export const ENGINE_LABELS: Readonly<Record<AssistantEngine, string>> = {
  dot_openai: "DOT OpenAI",
  remote_antigravity: "Remote Antigravity",
  grokbot: "GrokBot",
  kimi_claw: "Kimi Claw",
  local_worker: "Local Worker",
};

const BASE = "/api/assistants";

export function getAssistantsControlBoard(
  draftsLimit = 20,
): Promise<AssistantsControlBoardOut> {
  const safeLimit = Math.max(1, Math.min(50, Math.trunc(draftsLimit)));
  return api.get<AssistantsControlBoardOut>(
    `${BASE}/control-board?drafts_limit=${safeLimit}`,
  );
}

export function getFinanceReadOnlyQueue(params?: {
  direction?: FinanceDirectionFilter;
  limit?: number;
}): Promise<FinanceReadOnlyQueueOut> {
  const query = new URLSearchParams();
  const direction = params?.direction ?? "all";
  query.set("direction", direction);
  if (params?.limit !== undefined) {
    const safeLimit = Math.max(1, Math.min(50, Math.trunc(params.limit)));
    query.set("limit", String(safeLimit));
  }
  return api.get<FinanceReadOnlyQueueOut>(
    `${BASE}/finance-queue?${query.toString()}`,
  );
}
