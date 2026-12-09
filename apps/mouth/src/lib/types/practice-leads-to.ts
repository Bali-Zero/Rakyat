/**
 * What a practice leads to: the read of `/api/crm/practices/{id}/leads-to`. The questions the
 * links ask (closed questions with the answer stored for this practice) and the links from the
 * practice's service to other services, each with what the stored answers say about it.
 *
 * The parser is strict about every field it reads and ignores keys it does not know, so a later
 * version of the API can add keys without breaking this one.
 */

export type LeadsToFactOf = "company" | "person" | "practice";
export type LeadsToOnePer = "case" | "person" | "period";
export type LeadsToPeriod = "month" | "quarter" | "year";
export type LeadsToSource = "official" | "house";
export type LeadsToApplies = "yes" | "no" | "unknown";
export type LeadsToDecisionState = "later" | "not_needed";

/** What a person decided about a link of this practice: a note for people, it changes nothing else. */
export interface LeadsToDecision {
  state: LeadsToDecisionState;
  reason: string | null;
  decided_by: string;
  decided_at: string;
}

export interface LeadsToAnswer {
  value: string;
  label: string;
}

export interface LeadsToQuestion {
  key: string;
  question: string;
  fact_of: LeadsToFactOf;
  answers: LeadsToAnswer[];
  value: string | null;
  source: string | null;
}

export interface LeadsToType {
  id: number;
  code: string;
  name: string;
}

/** A practice opened from a link of this practice. `code` and `name` are its type and may be null. */
export interface LeadsToOpened {
  practice_id: number;
  from_practice_id: number;
  code: string | null;
  name: string | null;
  status: string;
  opened_at: string;
}

/** Who holds a period: a practice the viewer may see, or one it may not. */
export type LeadsToHolder = { practice_id: number } | { hidden: true };

export interface LeadsToOffered {
  period_key: string;
  period_label: string;
  /** "YYYY-MM-DD", shown as sent; null when unknown or in need of review. */
  due_date: string | null;
  overdue: boolean;
  /** null: free. */
  held_by: LeadsToHolder | null;
}

export interface LeadsToCovered {
  period_key: string;
  held_by: LeadsToHolder;
}

export interface LeadsToCompany {
  id: number;
  name: string;
}

/** What a link kept by period offers: null on every other link. */
export interface LeadsToPeriods {
  duty_key: string;
  unit: LeadsToPeriod;
  company: LeadsToCompany | null;
  /** Empty whenever `company` is set. */
  company_candidates: LeadsToCompany[];
  offered: LeadsToOffered[];
  covered_periods: LeadsToCovered[];
}

export interface LeadsToLink {
  id: number;
  to: { key: string; label: string; types: LeadsToType[] };
  one_per: LeadsToOnePer;
  period: LeadsToPeriod | null;
  earliest: string | null;
  needs_document_type: string | null;
  reason: string;
  source: LeadsToSource;
  applies: LeadsToApplies;
  waits_for: string[];
  decision: LeadsToDecision | null;
  /** The practices opened from this link, oldest first. */
  opened: LeadsToOpened[];
  /** The periods of a link kept by period; null on any other link or from an older API. */
  periods: LeadsToPeriods | null;
}

export interface PracticeLeadsTo {
  questions: LeadsToQuestion[];
  links: LeadsToLink[];
  /** The practice is cancelled. A completed practice is not closed: it still leads. */
  closed: boolean;
  /** The caller may write a decision on a link. */
  can_act: boolean;
}

const FACTS: readonly string[] = ["company", "person", "practice"];
const ONE_PER: readonly string[] = ["case", "person", "period"];
const PERIODS: readonly string[] = ["month", "quarter", "year"];
const SOURCES: readonly string[] = ["official", "house"];
const APPLIES: readonly string[] = ["yes", "no", "unknown"];
const DECISION_STATES: readonly string[] = ["later", "not_needed"];

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isId(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value);
}

function isText(value: unknown): value is string {
  return typeof value === "string";
}

function isTextOrNull(value: unknown): value is string | null {
  return value === null || typeof value === "string";
}

function isOneOf(value: unknown, allowed: readonly string[]): boolean {
  return typeof value === "string" && allowed.includes(value);
}

function isAnswer(entry: unknown): entry is LeadsToAnswer {
  return isPlainObject(entry) && isText(entry.value) && isText(entry.label);
}

function isQuestion(entry: unknown): entry is LeadsToQuestion {
  if (!isPlainObject(entry)) return false;
  return (
    isText(entry.key) &&
    isText(entry.question) &&
    isOneOf(entry.fact_of, FACTS) &&
    Array.isArray(entry.answers) &&
    entry.answers.every(isAnswer) &&
    isTextOrNull(entry.value) &&
    isTextOrNull(entry.source)
  );
}

function isType(entry: unknown): entry is LeadsToType {
  return (
    isPlainObject(entry) &&
    isId(entry.id) &&
    isText(entry.code) &&
    isText(entry.name)
  );
}

function isTarget(entry: unknown): entry is LeadsToLink["to"] {
  return (
    isPlainObject(entry) &&
    isText(entry.key) &&
    isText(entry.label) &&
    Array.isArray(entry.types) &&
    entry.types.every(isType)
  );
}

function isDecision(entry: unknown): entry is LeadsToDecision {
  if (!isPlainObject(entry)) return false;
  if (!isOneOf(entry.state, DECISION_STATES)) return false;
  if (!isTextOrNull(entry.reason)) return false;
  if (entry.state === "not_needed" && entry.reason === null) return false;
  return isText(entry.decided_by) && isText(entry.decided_at);
}

/** The key may be absent (an older API): the link then has no decision. Present, it must be right. */
function isDecisionOrAbsent(value: unknown): boolean {
  return value === undefined || value === null || isDecision(value);
}

function isPositiveId(value: unknown): value is number {
  return isId(value) && value > 0;
}

function isOpened(entry: unknown): entry is LeadsToOpened {
  if (!isPlainObject(entry)) return false;
  return (
    isPositiveId(entry.practice_id) &&
    isPositiveId(entry.from_practice_id) &&
    isTextOrNull(entry.code) &&
    isTextOrNull(entry.name) &&
    isText(entry.status) &&
    isText(entry.opened_at)
  );
}

/** The key may be absent (an older API): the link then has none opened. Present, it must be right. */
function isOpenedListOrAbsent(value: unknown): boolean {
  return value === undefined || (Array.isArray(value) && value.every(isOpened));
}

export function holderOf(value: unknown): LeadsToHolder | null {
  if (!isPlainObject(value)) return null;
  if (isPositiveId(value.practice_id))
    return { practice_id: value.practice_id };
  return value.hidden === true ? { hidden: true } : null;
}

/** Every entry must read, else the whole list is refused (null). */
function listOf<T>(value: unknown, one: (entry: unknown) => T | null) {
  if (!Array.isArray(value)) return null;
  const out: T[] = [];
  for (const entry of value) {
    const read = one(entry);
    if (read === null) return null;
    out.push(read);
  }
  return out;
}

export function coveredOf(entry: unknown): LeadsToCovered | null {
  if (!isPlainObject(entry) || !isText(entry.period_key)) return null;
  const held = holderOf(entry.held_by);
  return held === null ? null : { period_key: entry.period_key, held_by: held };
}

export const coveredListOf = (value: unknown) => listOf(value, coveredOf);

function companyOf(entry: unknown): LeadsToCompany | null {
  if (!isPlainObject(entry) || !isPositiveId(entry.id)) return null;
  return isText(entry.name) ? { id: entry.id, name: entry.name } : null;
}

function offeredOf(entry: unknown): LeadsToOffered | null {
  if (!isPlainObject(entry)) return null;
  const { period_key, period_label, due_date, overdue } = entry;
  if (!isText(period_key) || !isText(period_label)) return null;
  if (!isTextOrNull(due_date) || typeof overdue !== "boolean") return null;
  const held = entry.held_by === null ? null : holderOf(entry.held_by);
  if (entry.held_by !== null && held === null) return null;
  return { period_key, period_label, due_date, overdue, held_by: held };
}

/** The periods of a link, or null when absent or not the shape. */
function periodsOf(value: unknown): LeadsToPeriods | null {
  if (!isPlainObject(value)) return null;
  const { duty_key, unit } = value;
  const company = value.company === null ? null : companyOf(value.company);
  const candidates = listOf(value.company_candidates, companyOf);
  const offered = listOf(value.offered, offeredOf);
  const covered = listOf(value.covered_periods, coveredOf);
  if (!isText(duty_key) || !isOneOf(unit, PERIODS)) return null;
  if (value.company !== null && company === null) return null;
  if (candidates === null || offered === null || covered === null) return null;
  return {
    duty_key,
    unit: unit as LeadsToPeriod,
    company,
    company_candidates: candidates,
    offered,
    covered_periods: covered,
  };
}

/** The key may be absent (an older API) or null: no picker. Present, it must be right. */
function isPeriodsOrAbsent(value: unknown): boolean {
  return value === undefined || value === null || periodsOf(value) !== null;
}

function isLinkBase(entry: Record<string, unknown>): boolean {
  return (
    isId(entry.id) &&
    isTarget(entry.to) &&
    isOneOf(entry.one_per, ONE_PER) &&
    (entry.period === null || isOneOf(entry.period, PERIODS)) &&
    isTextOrNull(entry.earliest) &&
    isTextOrNull(entry.needs_document_type) &&
    isText(entry.reason) &&
    isOneOf(entry.source, SOURCES) &&
    isOneOf(entry.applies, APPLIES) &&
    Array.isArray(entry.waits_for) &&
    entry.waits_for.every(isText) &&
    isDecisionOrAbsent(entry.decision) &&
    isOpenedListOrAbsent(entry.opened) &&
    isPeriodsOrAbsent(entry.periods)
  );
}

function isLink(entry: unknown): entry is LeadsToLink {
  return isPlainObject(entry) && isLinkBase(entry);
}

/** A flag the API may not send yet: absent is false, present must be a boolean. */
function flagOf(value: unknown): boolean | null {
  if (value === undefined) return false;
  return typeof value === "boolean" ? value : null;
}

/** The read, or null when the body is not the shape above. Unknown extra keys are ignored. */
export function parsePracticeLeadsTo(raw: unknown): PracticeLeadsTo | null {
  if (!isPlainObject(raw)) return null;
  const { questions, links } = raw;
  if (!Array.isArray(questions) || !questions.every(isQuestion)) return null;
  if (!Array.isArray(links) || !links.every(isLink)) return null;
  const closed = flagOf(raw.closed);
  const canAct = flagOf(raw.can_act);
  if (closed === null || canAct === null) return null;
  return {
    questions,
    links: links.map((link) => ({
      ...link,
      decision: link.decision ?? null,
      opened: link.opened ?? [],
      periods: periodsOf(link.periods),
    })),
    closed,
    can_act: canAct,
  };
}
