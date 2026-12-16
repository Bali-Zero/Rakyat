/**
 * The desk's "Due this period": the read of `GET /api/crm/duties/due` (proposals and duties, and the three
 * lists to tidy: practices without a period, inactive company with an open duty, periods to review), the
 * answers of the two writes the desk makes, and the small helpers the section draws with.
 *
 * The parser is strict about every field it reads and ignores keys it does not know: the desk turns
 * these values into writes that open practices and record decisions, so an id, key or ref that is
 * missing or of the wrong type must never become a request body, while a key a later API adds must
 * not blank the desk. Only display names may be null (a database column copied as it is).
 */

import { isTeamRole } from "@/hooks/useTeamMembers";
import { ApiError } from "@/lib/api/error-handler";
import { isDay } from "@/lib/types/practice-periods";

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

/** An open practice of a duty-claiming type that holds no live period. */
export interface WithoutPeriodRow {
  practice_id: number;
  practice_type_name: string;
  client_id: number | null;
  client_name: string | null;
  company_id: number | null;
  company_name: string | null;
  assigned_to: string | null;
  duty_keys: string[];
  suggested_period_key: string | null;
}

export interface InactiveClaim {
  claim_id: number;
  duty_key: string;
  period_key: string;
}

/** An open practice holding a live period on a company that is not active. */
export interface InactiveOpenRow {
  practice_id: number;
  company_id: number;
  company_name: string | null;
  assigned_to: string | null;
  claims: InactiveClaim[];
}

/** A live period that needs a person's look, with the reasons the server gives. */
export interface ReviewRow {
  claim_id: number;
  practice_id: number;
  duty_key: string;
  duty_label: string;
  period_key: string;
  company_id: number;
  company_name: string | null;
  state: "open" | "done";
  assigned_to: string | null;
  reasons: string[];
  fiscal_year_end_at_claim: string | null;
  fiscal_year_end: string;
}

export interface DutyDesk {
  as_of: string;
  duties: DutyKind[];
  proposals: DutyProposal[];
  practices_without_period: WithoutPeriodRow[];
  inactive_company_open_duty: InactiveOpenRow[];
  to_review: ReviewRow[];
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

const MONTH_KEY = PERIOD_OF_UNIT.month;
const YEAR_END = /^(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$/;

/** A period key written in the unit of the duty it names. */
function periodFits(
  unitOf: ReadonlyMap<string, DutyUnit>,
  dutyKey: unknown,
  periodKey: unknown,
): boolean {
  if (typeof dutyKey !== "string" || typeof periodKey !== "string")
    return false;
  const unit = unitOf.get(dutyKey);
  return unit !== undefined && PERIOD_OF_UNIT[unit].test(periodKey);
}

/** The list as rows copied field by field, or null on the first bad row or a repeated key. */
function readList<T>(
  list: unknown,
  readRow: (entry: Record<string, unknown>) => T | null,
  identityOf: (row: T) => number,
): T[] | null {
  if (!Array.isArray(list)) return null;
  const rows: T[] = [];
  const seen = new Set<number>();
  for (const entry of list) {
    if (!isPlainObject(entry)) return null;
    const row = readRow(entry);
    if (row === null) return null;
    const id = identityOf(row);
    if (seen.has(id)) return null;
    seen.add(id);
    rows.push(row);
  }
  return rows;
}

function readWithoutPeriod(
  known: ReadonlyMap<string, DutyUnit>,
): (e: Record<string, unknown>) => WithoutPeriodRow | null {
  return (e) => {
    const keys = e.duty_keys;
    const suggested = e.suggested_period_key;
    if (
      !isId(e.practice_id) ||
      !isText(e.practice_type_name) ||
      !(e.client_id === null || isId(e.client_id)) ||
      !isTextOrNull(e.client_name) ||
      !(e.company_id === null || isId(e.company_id)) ||
      !isTextOrNull(e.company_name) ||
      !isTextOrNull(e.assigned_to) ||
      !Array.isArray(keys) ||
      keys.length === 0 ||
      !keys.every((k) => typeof k === "string" && known.has(k)) ||
      !(suggested === null || (isText(suggested) && MONTH_KEY.test(suggested)))
    )
      return null;
    return {
      practice_id: e.practice_id,
      practice_type_name: e.practice_type_name,
      client_id: e.client_id,
      client_name: e.client_name,
      company_id: e.company_id,
      company_name: e.company_name,
      assigned_to: e.assigned_to,
      duty_keys: [...(keys as string[])],
      suggested_period_key: suggested,
    };
  };
}

function readInactive(
  known: ReadonlyMap<string, DutyUnit>,
): (e: Record<string, unknown>) => InactiveOpenRow | null {
  return (e) => {
    const claims = e.claims;
    if (
      !isId(e.practice_id) ||
      !isId(e.company_id) ||
      !isTextOrNull(e.company_name) ||
      !isTextOrNull(e.assigned_to) ||
      !Array.isArray(claims) ||
      claims.length === 0
    )
      return null;
    const read: InactiveClaim[] = [];
    for (const claim of claims) {
      if (
        !isPlainObject(claim) ||
        !isId(claim.claim_id) ||
        !periodFits(known, claim.duty_key, claim.period_key)
      )
        return null;
      read.push({
        claim_id: claim.claim_id,
        duty_key: claim.duty_key as string,
        period_key: claim.period_key as string,
      });
    }
    return {
      practice_id: e.practice_id,
      company_id: e.company_id,
      company_name: e.company_name,
      assigned_to: e.assigned_to,
      claims: read,
    };
  };
}

function readReview(
  known: ReadonlyMap<string, DutyUnit>,
): (e: Record<string, unknown>) => ReviewRow | null {
  return (e) => {
    const reasons = e.reasons;
    const atClaim = e.fiscal_year_end_at_claim;
    if (
      !isId(e.claim_id) ||
      !isId(e.practice_id) ||
      !isText(e.duty_label) ||
      !periodFits(known, e.duty_key, e.period_key) ||
      !isId(e.company_id) ||
      !isTextOrNull(e.company_name) ||
      (e.state !== "open" && e.state !== "done") ||
      !isTextOrNull(e.assigned_to) ||
      !Array.isArray(reasons) ||
      reasons.length === 0 ||
      !reasons.every(isSentence) ||
      !(atClaim === null || (isText(atClaim) && YEAR_END.test(atClaim))) ||
      !isText(e.fiscal_year_end) ||
      !YEAR_END.test(e.fiscal_year_end)
    )
      return null;
    return {
      claim_id: e.claim_id,
      practice_id: e.practice_id,
      duty_key: e.duty_key as string,
      duty_label: e.duty_label,
      period_key: e.period_key as string,
      company_id: e.company_id,
      company_name: e.company_name,
      state: e.state,
      assigned_to: e.assigned_to,
      reasons: [...(reasons as string[])],
      fiscal_year_end_at_claim: atClaim,
      fiscal_year_end: e.fiscal_year_end,
    };
  };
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
  const units = new Map(duties.map((duty) => [duty.key, duty.unit] as const));
  const withoutPeriod = readList(
    raw.practices_without_period,
    readWithoutPeriod(units),
    (row) => row.practice_id,
  );
  const inactive = readList(
    raw.inactive_company_open_duty,
    readInactive(units),
    (row) => row.practice_id,
  );
  const review = readList(
    raw.to_review,
    readReview(units),
    (row) => row.claim_id,
  );
  if (withoutPeriod === null || inactive === null || review === null)
    return null;
  return {
    as_of: asOf,
    duties,
    practices_without_period: withoutPeriod,
    inactive_company_open_duty: inactive,
    to_review: review,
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

const MONTH_NAMES = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];

/** "12-31" becomes "31 December"; anything else is returned as it came. */
export function yearEndText(monthDay: string): string {
  if (!YEAR_END.test(monthDay)) return monthDay;
  const [m, d] = monthDay.split("-").map(Number);
  return `${d} ${MONTH_NAMES[m - 1]}`;
}

/** The words for one review reason of a row; a code this version does not know is shown as it is. */
export function reviewReasonText(code: string, row: ReviewRow): string {
  if (code === "type_not_claimer")
    return "This service no longer covers this duty";
  if (code === "fiscal_year_end_changed") {
    const now = yearEndText(row.fiscal_year_end);
    return row.fiscal_year_end_at_claim === null
      ? `Recorded under another year end; the company's is now ${now}`
      : `Recorded under the year end ${yearEndText(row.fiscal_year_end_at_claim)}; the company's is now ${now}`;
  }
  return `Needs review (${code})`;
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

/**
 * What stopping a duty from a row does to the desk: the rows of the same pair before it stay, and
 * each removed row is replaced by one earlier unclaimed period while any remain. Keys sort as
 * strings only inside one pair, whose unit is one.
 */
export function stopEffect(
  proposals: readonly DutyProposal[],
  proposal: DutyProposal,
): { before: DutyProposal[]; replacing: number } {
  const pair = proposals.filter(
    (p) =>
      p.company_id === proposal.company_id && p.duty_key === proposal.duty_key,
  );
  const before = pair
    .filter((p) => p.period_key < proposal.period_key)
    .sort((a, b) => (a.period_key < b.period_key ? -1 : 1));
  const removed = pair.length - before.length;
  return {
    before,
    replacing: Math.min(proposal.earlier_without_practice, removed),
  };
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
