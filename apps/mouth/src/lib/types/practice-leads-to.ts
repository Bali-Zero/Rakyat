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
}

export interface PracticeLeadsTo {
  questions: LeadsToQuestion[];
  links: LeadsToLink[];
}

const FACTS: readonly string[] = ["company", "person", "practice"];
const ONE_PER: readonly string[] = ["case", "person", "period"];
const PERIODS: readonly string[] = ["month", "quarter", "year"];
const SOURCES: readonly string[] = ["official", "house"];
const APPLIES: readonly string[] = ["yes", "no", "unknown"];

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

function isLink(entry: unknown): entry is LeadsToLink {
  if (!isPlainObject(entry)) return false;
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
    entry.waits_for.every(isText)
  );
}

/** The read, or null when the body is not the shape above. Unknown extra keys are ignored. */
export function parsePracticeLeadsTo(raw: unknown): PracticeLeadsTo | null {
  if (!isPlainObject(raw)) return null;
  const { questions, links } = raw;
  if (!Array.isArray(questions) || !questions.every(isQuestion)) return null;
  if (!Array.isArray(links) || !links.every(isLink)) return null;
  return { questions, links };
}
