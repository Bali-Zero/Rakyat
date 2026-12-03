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
    isOpenedListOrAbsent(entry.opened)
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
    })),
    closed,
    can_act: canAct,
  };
}
