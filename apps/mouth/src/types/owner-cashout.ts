export interface OwnerCashoutKpi {
  margin_bz_total_idr: number;
  margin_bz_last_week_idr: number;
  margin_bs_total_idr: number;
  practices_total: number;
  practices_last_week: number;
}

export interface OwnerCashoutTrendPoint {
  week_start: string; // ISO date
  margin_bz: number;
  margin_bs: number;
  practices: number;
}

export interface OwnerCashoutOverview {
  total_weeks: number;
  first_week: string | null;
  last_week: string | null;
  kpi: OwnerCashoutKpi;
  trend: OwnerCashoutTrendPoint[];
}

export interface OwnerCashoutWeek {
  id: number;
  week_start: string;
  tab_name_bz: string | null;
  tab_name_bs: string | null;
  total_practices: number;
  total_income_idr: number;
  total_margin_bz_idr: number;
  total_margin_bs_idr: number;
  last_synced_at: string;
}

export interface OwnerCashoutRow {
  entity: "BZ" | "BS";
  row_index: number;
  client_name: string;
  process: string | null;
  pnbp_idr: number;
  urgent_idr: number;
  rptka_imta_idr: number;
  total_income_idr: number;
  margin_bs_idr: number;
  margin_bz_idr: number;
  final_price_idr: number;
  note: string | null;
}

export interface OwnerCashoutSubtotal {
  process: string;
  count: number;
  margin_bz_idr: number;
}

export interface OwnerCashoutWeekDetail {
  week: OwnerCashoutWeek;
  rows_bz: OwnerCashoutRow[];
  rows_bs: OwnerCashoutRow[];
  subtotals_by_process: OwnerCashoutSubtotal[];
}

export interface OwnerCashoutVisaType {
  process: string;
  count: number;
  margin_bz_total_idr: number;
}

export interface OwnerCashoutSyncLog {
  id: number;
  started_at: string;
  finished_at: string | null;
  status: "running" | "success" | "partial" | "failed";
  weeks_processed: number;
  weeks_skipped: number;
  rows_upserted: number;
  unknown_tabs: string | null;
  error: string | null;
  triggered_by: string;
}

export interface OwnerAgentRow {
  client_name: string;
  process: string;
  total_income_idr: number;
  pnbp_idr: number;
  urgent_idr: number;
  rptka_imta_idr: number;
  margin_bs_idr: number;
  margin_idr: number;
  sheet_margin_idr: number;
  negative_margin: boolean;
  sheet_differs: boolean;
  pnbp_unusual: boolean;
  usual_pnbp_idr: number | null;
}

export interface OwnerAgentTotals {
  count: number;
  total_income_idr: number;
  pnbp_idr: number;
  urgent_idr: number;
  rptka_imta_idr: number;
  margin_bs_idr: number;
  margin_idr: number;
}

export interface OwnerAgentWeek {
  week_start: string;
  rows: OwnerAgentRow[];
  totals: OwnerAgentTotals;
  /** Optional: Vercel can serve this page before Fly serves the backend that sends it. */
  received_idr?: number;
}

export interface OwnerAgentReceived {
  set_aside_count: number;
  set_aside_idr: number;
  invoices_paid_count: number;
  invoices_paid_idr: number;
  total_idr: number;
  days_from: string;
  days_to: string;
}

export interface OwnerAgentBankGap {
  company_name: string;
  data_through: string | null;
}

export interface OwnerAgentMargin {
  label: string | null;
  date_from: string;
  date_to: string;
  weeks: OwnerAgentWeek[];
  totals: OwnerAgentTotals;
  received?: OwnerAgentReceived;
  channel_configured?: boolean;
  bank_gaps?: OwnerAgentBankGap[];
}
