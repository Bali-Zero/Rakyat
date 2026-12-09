/**
 * The desk's "Due this period": the read of `GET /api/crm/duties/due` (proposals and duties only), the
 * answers of the two writes the desk makes, and the small helpers the section draws with.
 *
 * The parser is strict about every field it reads and ignores keys it does not know: the desk turns
 * these values into writes that open practices and record decisions, so an id, key or ref that is
 * missing or of the wrong type must never become a request body, while a key a later API adds must
 * not blank the desk. Only display names may be null (a database column copied as it is).
 */

import { isTeamRole } from "@/hooks/useTeamMembers";
import { ApiError } from "@/lib/api/error-handler";

export type DutyUnit = "month" | "quarter" | "year";

/** A practice the viewer may see, or one they may not (never a number for a hidden one). */
export type DutyRef = { practice_id: number } | { hidden: true };

export interface DutyOpenType {
  practice_type_id: number;
  code: string;
  name: string;
}

export interface DutyKind {
  key: string;
  label: string;
  unit: DutyUnit;
  open_types: DutyOpenType[];
}

export interface DutyDate {
  rule_id: string;
  rule_name: string;
  due_date: string;
  overdue: boolean;
  condition: { attrs: string[]; label: string } | null;
  needs_review_reason: string | null;
}

export interface DutyProposal {
  company_id: number;
  company_name: string | null;
  duty_key: string;
  duty_label: string;
  unit: DutyUnit;
  period_key: string;
  period_label: string;
  title: string;
  due_date: string | null;
  overdue: boolean;
  dates: DutyDate[];
  consultant: { email: string; name: string | null } | null;
  latest_claim: { practice_type_id: number };
  client_id: number | null;
  clients: { client_id: number; client_name: string | null }[];
  add_to: DutyRef | null;
  set_period_of: DutyRef[];
  closure_on_file: DutyRef[];
  earlier_without_practice: number;
}

export interface DutyDesk {
  as_of: string;
  duties: DutyKind[];
  proposals: DutyProposal[];
}

export interface OpenAnswer {
  practice_id: number;
  already: boolean;
  assigned_to: string | null;
}

export interface DecisionAnswer {
  id: number;
  already: boolean;
}

const UNITS: readonly string[] = ["month", "quarter", "year"];
/** The backend's pattern (`crm_duties.py` PERIOD_KEY), by unit. */
const PERIOD_OF_UNIT: Record<DutyUnit, RegExp> = {
  month: /^[0-9]{4}-(0[1-9]|1[0-2])$/,
  quarter: /^[0-9]{4}-Q[1-4]$/,
  year: /^FY[0-9]{4}$/,
};

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isId(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value) && value > 0;
}

function isText(value: unknown): value is string {
  return typeof value === "string";
}

function isTextOrNull(value: unknown): value is string | null {
  return value === null || typeof value === "string";
}

/** A real calendar day, "YYYY-MM-DD": what `dayOf` can draw without throwing. */
function isDay(value: unknown): value is string {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    return false;
  }
  const [y, m, d] = value.split("-").map(Number);
  const at = new Date(Date.UTC(y, m - 1, d));
  return (
    at.getUTCFullYear() === y &&
    at.getUTCMonth() === m - 1 &&
    at.getUTCDate() === d
  );
}

function isUnit(value: unknown): value is DutyUnit {
  return typeof value === "string" && UNITS.includes(value);
}

function isOpenType(entry: unknown): entry is DutyOpenType {
  return (
    isPlainObject(entry) &&
    isId(entry.practice_type_id) &&
    isText(entry.code) &&
    isText(entry.name)
  );
}

function isKind(entry: unknown): entry is DutyKind {
  return (
    isPlainObject(entry) &&
    isText(entry.key) &&
    isText(entry.label) &&
    isUnit(entry.unit) &&
    Array.isArray(entry.open_types) &&
    entry.open_types.every(isOpenType)
  );
}

function isCondition(value: unknown): boolean {
  return (
    value === null ||
    (isPlainObject(value) &&
      isText(value.label) &&
      Array.isArray(value.attrs) &&
      value.attrs.every(isText))
  );
}

function isDate(entry: unknown): entry is DutyDate {
  return (
    isPlainObject(entry) &&
    isSentence(entry.rule_id) &&
    isText(entry.rule_name) &&
    isDay(entry.due_date) &&
    typeof entry.overdue === "boolean" &&
    isCondition(entry.condition) &&
    isTextOrNull(entry.needs_review_reason)
  );
}

function isRef(entry: unknown): entry is DutyRef {
  if (!isPlainObject(entry)) return false;
  if (entry.hidden === undefined) return isId(entry.practice_id);
  return entry.hidden === true && entry.practice_id === undefined;
}

function isConsultant(value: unknown): boolean {
  return (
    value === null ||
    (isPlainObject(value) && isText(value.email) && isTextOrNull(value.name))
  );
}

function isClient(entry: unknown): boolean {
  return (
    isPlainObject(entry) &&
    isId(entry.client_id) &&
    isTextOrNull(entry.client_name)
  );
}

function isProposalBase(entry: Record<string, unknown>): boolean {
  return (
    isId(entry.company_id) &&
    isTextOrNull(entry.company_name) &&
    isText(entry.duty_key) &&
    isText(entry.duty_label) &&
    isUnit(entry.unit) &&
    isText(entry.period_label) &&
    isText(entry.title) &&
    (entry.due_date === null || isDay(entry.due_date)) &&
    typeof entry.overdue === "boolean" &&
    isConsultant(entry.consultant) &&
    (entry.client_id === null || isId(entry.client_id))
  );
}

function isProposalLists(entry: Record<string, unknown>): boolean {
  const claim = entry.latest_claim;
  const earlier = entry.earlier_without_practice;
  return (
    Array.isArray(entry.dates) &&
    entry.dates.every(isDate) &&
    isPlainObject(claim) &&
    isId(claim.practice_type_id) &&
    Array.isArray(entry.clients) &&
    entry.clients.every(isClient) &&
    (entry.add_to === null || isRef(entry.add_to)) &&
    Array.isArray(entry.set_period_of) &&
    entry.set_period_of.every(isRef) &&
    Array.isArray(entry.closure_on_file) &&
    entry.closure_on_file.every(isRef) &&
    typeof earlier === "number" &&
    Number.isInteger(earlier) &&
    earlier >= 0
  );
}

function isProposal(entry: unknown): entry is DutyProposal {
  if (!isPlainObject(entry)) return false;
  if (!isProposalBase(entry) || !isProposalLists(entry)) return false;
  const unit = entry.unit as DutyUnit;
  return (
    typeof entry.period_key === "string" &&
    PERIOD_OF_UNIT[unit].test(entry.period_key)
  );
}

/** The read, or null when the body is not the shape above. Unknown extra keys are ignored. */
export function parseDutyDesk(raw: unknown): DutyDesk | null {
  if (!isPlainObject(raw)) return null;
  const { as_of: asOf, duties, proposals } = raw;
  if (!isDay(asOf)) return null;
  if (!Array.isArray(duties) || !duties.every(isKind)) return null;
  if (!Array.isArray(proposals) || !proposals.every(isProposal)) return null;
  const known = new Set(duties.map((duty) => duty.key));
  const seen = new Set<string>();
  for (const proposal of proposals) {
    if (!known.has(proposal.duty_key)) return null;
    const key = proposalKey(proposal);
    if (seen.has(key)) return null;
    seen.add(key);
  }
  return {
    as_of: asOf,
    duties,
    proposals: proposals.map((proposal) => ({
      ...proposal,
      add_to: proposal.add_to === null ? null : cleanRef(proposal.add_to),
      set_period_of: proposal.set_period_of.map(cleanRef),
      closure_on_file: proposal.closure_on_file.map(cleanRef),
    })),
  };
}

/** A ref with only the keys it is read by: a hidden ref never carries an id. */
function cleanRef(ref: DutyRef): DutyRef {
  return "practice_id" in ref
    ? { practice_id: ref.practice_id }
    : { hidden: true };
}

/** One (company, duty, period): what the server keys a proposal by. */
export function proposalKey(proposal: DutyProposal): string {
  return `${proposal.company_id}|${proposal.duty_key}|${proposal.period_key}`;
}

/** The answer of `POST /api/crm/duties/open` (201 created, 200 replay), or null. */
export function parseOpenAnswer(raw: unknown): OpenAnswer | null {
  if (!isPlainObject(raw)) return null;
  if (!isId(raw.practice_id) || typeof raw.already !== "boolean") return null;
  if (!isTextOrNull(raw.assigned_to)) return null;
  return {
    practice_id: raw.practice_id,
    already: raw.already,
    assigned_to: raw.assigned_to,
  };
}

/** The answer of `POST /api/crm/duties/decisions`, or null. */
export function parseDecisionAnswer(raw: unknown): DecisionAnswer | null {
  if (!isPlainObject(raw)) return null;
  if (!isId(raw.id) || typeof raw.already !== "boolean") return null;
  return { id: raw.id, already: raw.already };
}

/** The practice a ref names, or null for a hidden one: a hidden ref never gets a number. */
export function refOf(ref: DutyRef | null): number | null {
  if (ref === null || (ref as { hidden?: unknown }).hidden === true)
    return null;
  return "practice_id" in ref && isId(ref.practice_id) ? ref.practice_id : null;
}

/** For each proposal, whether it is the first of its (company, duty) in the list. */
export function firstOfPair(proposals: readonly DutyProposal[]): boolean[] {
  const seen = new Set<string>();
  return proposals.map((proposal) => {
    const pair = `${proposal.company_id}|${proposal.duty_key}`;
    if (seen.has(pair)) return false;
    seen.add(pair);
    return true;
  });
}

const dayFormat = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

/** "2027-01-15" to "15 Jan 2027", the same civil day whatever the browser's zone. */
export function dayOf(day: string): string {
  const [y, m, d] = day.split("-").map(Number);
  return dayFormat.format(new Date(Date.UTC(y, m - 1, d)));
}

export interface TaxMember {
  email: string;
  label: string;
}

/**
 * The active tax members of a roster read, by lowercased email: the backend's predicate for an
 * assignee (department tax, an allowed role), mirrored so the form offers only what can succeed.
 * The server stays the judge.
 */
export function parseTaxMembers(raw: unknown): TaxMember[] {
  if (!Array.isArray(raw)) return [];
  const out = new Map<string, TaxMember>();
  for (const entry of raw) {
    if (!isPlainObject(entry)) continue;
    const { email, department, role, active } = entry;
    if (typeof email !== "string" || active === false) continue;
    const key = email.trim().toLowerCase();
    if (!key || out.has(key)) continue;
    if (typeof department !== "string") continue;
    if (department.trim().toLowerCase() !== "tax") continue;
    if (!isTeamRole(typeof role === "string" ? role : null)) continue;
    const named = [entry.full_name, entry.name].find(
      (value) => typeof value === "string" && value.trim() !== "",
    );
    out.set(key, { email: key, label: (named as string | undefined) ?? key });
  }
  return [...out.values()];
}

export interface DutyRefusal {
  status: number | null;
  code: string | null;
  /** The API's own sentence: a 409's `message`, or the string `detail` of a 403 or 404. */
  message: string | null;
  /** The practice holding the period, when the API named one the viewer may see. */
  holder: number | null;
}

function isSentence(value: unknown): value is string {
  return typeof value === "string" && value.trim() !== "";
}

/** What an API error says, read from its body; a non-ApiError reads as nothing. */
export function refusalOf(err: unknown): DutyRefusal {
  const none = { status: null, code: null, message: null, holder: null };
  if (!(err instanceof ApiError)) return none;
  const detail = (err.data as { detail?: unknown } | undefined)?.detail;
  const base = { ...none, status: err.status };
  if (isSentence(detail)) return { ...base, message: detail };
  if (!isPlainObject(detail)) return base;
  const holder = isPlainObject(detail.holder)
    ? detail.holder.practice_id
    : null;
  return {
    ...base,
    code: isSentence(detail.code) ? detail.code : null,
    message: isSentence(detail.message) ? detail.message : null,
    holder: isId(holder) ? holder : null,
  };
}
