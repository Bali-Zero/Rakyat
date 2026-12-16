/**
 * Assistants Control Board, Strictly Read-Only Finance Queue & Dux Command Deck API client.
 *
 * Backend: apps/backend-rag/backend/app/routers/assistants_control_board.py
 * - GET /api/assistants/control-board (CRM admin only)
 * - GET /api/assistants/finance-queue (CRM admin only, strictly read-only Legge 5)
 * - GET /api/assistants/dux/deck (CRM admin only, read-only Dux shadow cards & 70% scorecard)
 * - POST /api/assistants/dux/cards/{card_id}/feedback (CRM admin useful/noise rating only)
 *
 * Zero client-messaging or accounting mutations exist in this module by design: human
 * staff approves drafts inside /clients/{id} and reconciles movements inside /accounting.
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

export type DuxCardTier = "critical" | "discretionary" | "advisory";

export type DuxTargetBoundary = SecurityBoundary | "all";

export type DuxFeedbackValue = "useful" | "noise";

export type DuxFeedbackFilter = "all" | "unrated" | "useful" | "noise";

export interface DuxDecisionCardOut {
  card_id: string;
  utc_day: string;
  created_at: string;
  signal_key: string;
  tier: DuxCardTier;
  target_boundary: DuxTargetBoundary;
  title: string;
  recommended_action: string;
  reason: string;
  evidence_keys: string[];
  tainted: boolean;
  payload_hash: string;
  brain_family: string;
  shadow_only: boolean;
  touched_by_general: boolean;
  write_calls: number;
  owner_feedback: DuxFeedbackValue | null;
  owner_feedback_note: string | null;
  rated_by: string | null;
  rated_at: string | null;
  updated_at: string;
}

export interface DuxDailyBriefOut {
  wita_day: string;
  generated_at: string;
  brain_family: string;
  status: string;
  pro_ok: boolean | null;
  pro_disk_free_gib: number | null;
  pro_load_1m: number | null;
  summary_markdown: string;
  write_calls: number;
  updated_at: string;
}

export interface DuxScorecardOut {
  total_cards: number;
  rated_cards: number;
  useful_cards: number;
  noise_cards: number;
  unrated_cards: number;
  useful_ratio: number;
  threshold: number;
  observed_days: number;
  min_days: number;
  min_rated_cards: number;
  threshold_met: boolean;
}

export interface DuxCommandDeckOut {
  generated_at: string;
  latest_brief: DuxDailyBriefOut | null;
  cards: DuxDecisionCardOut[];
  scorecard: DuxScorecardOut;
  legge5_notice: string;
}

export function getDuxCommandDeck(params?: {
  feedback?: DuxFeedbackFilter;
  limit?: number;
}): Promise<DuxCommandDeckOut> {
  const query = new URLSearchParams();
  query.set("feedback", params?.feedback ?? "all");
  if (params?.limit !== undefined) {
    const safeLimit = Math.max(1, Math.min(100, Math.trunc(params.limit)));
    query.set("limit", String(safeLimit));
  }
  return api.get<DuxCommandDeckOut>(`${BASE}/dux/deck?${query.toString()}`);
}

export function rateDuxCard(
  cardId: string,
  payload: { feedback: DuxFeedbackValue | null; note?: string | null },
): Promise<DuxDecisionCardOut> {
  const encodedId = encodeURIComponent(cardId);
  return api.post<DuxDecisionCardOut>(
    `${BASE}/dux/cards/${encodedId}/feedback`,
    payload,
  );
}
