export type PracticeTurnWho = "client" | "ours" | "accounting" | "done";

export interface PracticeTurn {
  who: PracticeTurnWho;
  label: string;
  detail: string | null;
}

export interface PracticeFactText {
  main: string;
  detail: string | null;
}

export interface PracticeFacts {
  code: string;
  stage: "new" | "extension" | "conversion";
  stay: {
    initial_days: number | null;
    options: Array<{
      unit: "day" | "month" | "year";
      value: number;
    }>;
    extendable: boolean | null;
    max_total_days: number | null;
    max_total_months: number | null;
  };
  entry: "single" | "multiple" | null;
  sponsor: "required" | "not_required" | "conditional" | null;
  usual_time: string | null;
  // Absent is treated as null: a backend that does not send them yet.
  allowed?: PracticeFactText | null;
  not_allowed?: PracticeFactText | null;
}

export interface PracticeSummary {
  practice_id: number;
  status: string | null;
  stage: {
    key:
      | "inquiry"
      | "documents"
      | "invoice"
      | "processing"
      | "done"
      | "cancelled"
      | null;
    since: string | null;
    days: number | null;
  };
  turn: PracticeTurn | null;
  counts: {
    total: number;
    ready: number;
    to_check: number;
    to_send: number;
    to_prepare: number;
  };
  facts?: PracticeFacts | null;
  // The filing waiting for an answer from the authority (V4); absent is treated as null.
  filing?: { filed_on: string; expected_by: string | null } | null;
}

export type PracticeDeskColumnKey =
  "ours" | "client" | "accounting" | "authority";

export interface PracticeDeskRow {
  practice_id: number;
  service: string | null;
  practice_type_code: string | null;
  client_name: string | null;
  family_member_name: string | null;
  assigned_to: string | null;
  stage: { key: PracticeSummary["stage"]["key"]; days: number | null };
  turn: PracticeTurn | null;
  // The filing waiting for an answer: day counts the working days since it was filed.
  filing: {
    filed_on: string;
    expected_by: string | null;
    late_days: number;
    day: number | null;
  } | null;
}

// GET /api/crm/practices/desk: every open practice the caller may see, by whose turn it is.
export interface PracticeDesk {
  today: string;
  total: number;
  columns: Record<PracticeDeskColumnKey, PracticeDeskRow[]>;
}
