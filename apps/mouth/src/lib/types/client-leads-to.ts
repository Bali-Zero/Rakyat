import {
  coveredListOf,
  type LeadsToCovered,
  type LeadsToOnePer,
  type LeadsToPeriod,
} from "./practice-leads-to";

type Company = { id: number; name: string } | null;
export interface ClientLeadsToPractice {
  id: number;
  type: { code: string | null; name: string | null };
  completed: boolean;
  company: Company;
  unanswered: number;
  suggested: number;
}
export interface ClientLeadsToRow {
  company: Company;
  to: { key: string; label: string };
  reason: string | null;
  earliest: string | null;
  one_per: LeadsToOnePer;
  period: LeadsToPeriod | null;
  state: "missing" | "unclear" | "periodic" | "covered";
  from: { practice_id: number; type_name: string | null; link_id: number }[];
  has: {
    practice_id: number;
    type_name: string | null;
    completed: boolean;
    company_id: number | null;
    created_at: string;
  }[];
  /** The periods the row's company holds, on a period row; [] from an older API. */
  covered_periods: LeadsToCovered[];
}
export interface ClientLeadsTo {
  practices: ClientLeadsToPractice[];
  rows: ClientLeadsToRow[];
}
const object = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);
const number = (v: unknown): v is number =>
  typeof v === "number" && Number.isInteger(v);
const text = (v: unknown): v is string => typeof v === "string";
const nullableText = (v: unknown): v is string | null => v === null || text(v);
const company = (v: unknown): v is Company =>
  v === null || (object(v) && number(v.id) && text(v.name));
const oneOf = (v: unknown, values: string[]) => text(v) && values.includes(v);
function practice(v: unknown): v is ClientLeadsToPractice {
  return (
    object(v) &&
    number(v.id) &&
    object(v.type) &&
    nullableText(v.type.code) &&
    nullableText(v.type.name) &&
    typeof v.completed === "boolean" &&
    company(v.company) &&
    number(v.unanswered) &&
    number(v.suggested)
  );
}
function from(v: unknown): v is ClientLeadsToRow["from"][number] {
  return (
    object(v) &&
    number(v.practice_id) &&
    nullableText(v.type_name) &&
    number(v.link_id)
  );
}
function has(v: unknown): v is ClientLeadsToRow["has"][number] {
  return (
    object(v) &&
    number(v.practice_id) &&
    nullableText(v.type_name) &&
    typeof v.completed === "boolean" &&
    (v.company_id === null || number(v.company_id)) &&
    text(v.created_at)
  );
}
function row(v: unknown): v is ClientLeadsToRow {
  return (
    object(v) &&
    company(v.company) &&
    object(v.to) &&
    text(v.to.key) &&
    text(v.to.label) &&
    nullableText(v.reason) &&
    nullableText(v.earliest) &&
    oneOf(v.one_per, ["case", "person", "period"]) &&
    (v.period === null || oneOf(v.period, ["month", "quarter", "year"])) &&
    oneOf(v.state, ["missing", "unclear", "periodic", "covered"]) &&
    Array.isArray(v.from) &&
    v.from.every(from) &&
    Array.isArray(v.has) &&
    v.has.every(has) &&
    (v.covered_periods === undefined ||
      coveredListOf(v.covered_periods) !== null)
  );
}
export function parseClientLeadsTo(raw: unknown): ClientLeadsTo | null {
  if (
    !object(raw) ||
    !Array.isArray(raw.practices) ||
    !raw.practices.every(practice) ||
    !Array.isArray(raw.rows) ||
    !raw.rows.every(row)
  )
    return null;
  return {
    practices: raw.practices,
    rows: raw.rows.map((r) => ({
      ...r,
      covered_periods: coveredListOf(r.covered_periods) ?? [],
    })),
  };
}
