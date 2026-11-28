export type PracticeTurnWho = "client" | "ours" | "accounting" | "done";

export interface PracticeTurn {
  who: PracticeTurnWho;
  label: string;
  detail: string | null;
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
}
