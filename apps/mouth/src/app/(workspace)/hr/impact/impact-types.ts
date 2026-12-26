export type Step = [number, number];
export type Action =
  "submit" | "verify" | "reject" | "dispute" | "sign" | "release";
export type State =
  | "observed"
  | "unavailable"
  | "changed"
  | "unconfigured"
  | "missing"
  | "pending"
  | "disputed"
  | "verified"
  | "rejected";

export type Reading = {
  origin: string;
  token: string;
  detail: string;
  baseline_note?: string;
  status: string;
  observed_at: string | null;
  through: string | null;
  counted: number;
  expected: number;
  period: [string, string];
  comparison: [string, string] | null;
};

export type Measure = {
  correction?: string;
  moved?: boolean;
  can_refile?: boolean;
  reading?: Reading;
  provisional?: number | null;
  related?: string | null;
  source_name?: string;
  key: string;
  title: string;
  state: State;
  actions: Exclude<Action, "sign">[];
  fields: Record<string, string>;
  measure: string;
  evidence: string;
  example: string;
  unit: string;
  steps: Step[];
  // Baseline, then one goal (two for a measure with two steps), in basis points.
  target: number[] | null;
  amount: number | null;
  observed: number | null;
  rates: [string, string] | null;
  values: Record<string, number> | null;
  source: string | null;
  history: {
    revision: number;
    at: string;
    by: string;
    reason: string;
    state: State;
  }[];
};
export type Group = {
  provisional?: number | null;
  name: string;
  title: string;
  items: Measure[];
  amount: number | null;
  cap: number;
};
type Activity = Record<
  | "handoffs"
  | "matched_day"
  | "writers"
  | "settled"
  | "dated_invoices"
  | "matched",
  number
>;
export type Context = {
  days: number;
  handoff_days: number;
  from: [string, string];
  samples: [Activity, Activity];
};

type BonusQuote = { month: string; amount_idr: number };

export type Statement = {
  usage_preview?: {
    service: string;
    baseline: [string, string];
    before: [uploads: number, clients: number];
    current: [uploads: number, clients: number];
  };
  bonus_enabled?: boolean;
  bonus?: BonusQuote & {
    status: "ready" | "approved" | "paid" | "reversed";
    run?: string | null;
  };
  view_only?: boolean;
  observer?: boolean;
  checked_at?: string;
  automatic?: number;
  provisional?: number | null;
  month: string;
  months: string[];
  owner: boolean;
  period: [string, string];
  closed: boolean;
  plan: string;
  revision: number;
  groups: Group[];
  award: Measure;
  // Computed from six measures, with no reading or record of its own.
  extra?: {
    title: string;
    measures: string[];
    cap: number;
    amount: number | null;
    provisional: number | null;
  };
  amount: number | null;
  cap: number;
  pending: number;
  missing: number;
  unconfigured: number;
  can_sign: boolean;
  signed_at: string | null;
  reasons: Record<"dispute" | "reject", Record<string, string>>;
  context?: Context | null;
};

export type Decision = {
  bonus?: BonusQuote;
  reading?: string;
  action: Action;
  plan: string;
  revision: number;
  metric: string;
  attested: boolean;
  source?: string;
  benefits?: string[];
  values?: Record<string, number>;
  reason?: string;
};

export type Save = (decision: Decision) => Promise<void>;
export const money = (amount: number) => "Rp " + amount.toLocaleString("id-ID");
export const dateLabel = (day: string) =>
  new Date(day + "T12:00:00Z").toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    timeZone: "Asia/Makassar",
  });
export const monthLabel = (key: string) =>
  new Date(key + "-01T12:00:00Z").toLocaleDateString("en-GB", {
    month: "long",
    year: "numeric",
    timeZone: "Asia/Makassar",
  });
export const at = (value: string) =>
  new Date(value).toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Makassar",
  }) + " WITA";
export const stateLabel: Record<State, string> = {
  observed: "Measured",
  unavailable: "Waiting for data",
  changed: "Check again",
  unconfigured: "Target not agreed",
  missing: "Needs evidence",
  pending: "Awaiting review",
  disputed: "Review requested",
  verified: "Verified",
  rejected: "Rejected",
};
export const actions: Record<Action, string> = {
  submit: "Add evidence",
  verify: "Check source",
  reject: "Reject",
  release: "Allow month correction",
  dispute: "Ask for a review",
  sign: "Sign off month",
};
