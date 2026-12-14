export type Step = [number, number];
export type Action = "submit" | "verify" | "reject" | "dispute" | "sign";
export type State =
  "unconfigured" | "missing" | "pending" | "disputed" | "verified" | "rejected";

export type Measure = {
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
  target: Step | null;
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

export type Statement = {
  month: string;
  months: string[];
  owner: boolean;
  period: [string, string];
  closed: boolean;
  plan: string;
  revision: number;
  groups: Group[];
  award: Measure;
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
  dispute: "Ask for a review",
  sign: "Sign off month",
};
