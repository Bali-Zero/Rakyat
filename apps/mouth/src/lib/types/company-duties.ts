/**
 * The read of `GET /api/crm/duties/companies?client_id=`: per company actively linked to a client,
 * per duty, the last claims (with their practice), the next due period, the stop and the latest
 * decisions. Strict on every field the client tab draws (one wrong and the whole read is null:
 * nothing is drawn rather than half a history); keys the tab does not draw are ignored, so the
 * backend may add keys without breaking it.
 */

export type DutyUnit = "month" | "quarter" | "year";
export type DutyDecisionKind = "not_needed" | "stop_from" | "resume";
export type ClaimPracticeState = "open" | "done" | "cancelled";

export type ClaimPractice =
  | { hidden: true }
  | { hidden: false; practice_id: number; state: ClaimPracticeState };

export interface DutyClaim {
  claim_id: number;
  period_key: string;
  period_label: string;
  discharged_on: string | null;
  practice: ClaimPractice;
}

export interface DutyDecision {
  id: number;
  decision: DutyDecisionKind;
  period_key: string;
  reason: string;
  decided_by: string;
  decided_at: string;
}

export interface DutyNextDue {
  period_key: string;
  period_label: string;
}

export interface CompanyDuty {
  duty_key: string;
  duty_label: string;
  unit: DutyUnit;
  carried: boolean;
  claims: DutyClaim[];
  decisions: DutyDecision[];
  stopped_from: string | null;
  next_due: DutyNextDue | null;
}

export interface CompanyDuties {
  company_id: number;
  company_name: string;
  active: boolean;
  duties: CompanyDuty[];
}

export interface CompanyDutiesRead {
  client_id: number;
  companies: CompanyDuties[];
}

const MONTHS = [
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
] as const;

/** The unit a period key belongs to: `YYYY-MM`, `YYYY-Qn` or `FYyyyy`; null for anything else. */
export function unitOfKey(key: string): DutyUnit | null {
  if (/^\d{4}-(0[1-9]|1[0-2])$/.test(key)) return "month";
  if (/^\d{4}-Q[1-4]$/.test(key)) return "quarter";
  if (/^FY\d{4}$/.test(key)) return "year";
  return null;
}

/**
 * The words of a period key, by the backend's rule (`duty_reads.period_label`): a month reads
 * "December 2026", a quarter or a year stays its key. No Date, no Intl: the output cannot drift.
 */
export function periodLabel(key: string): string {
  return unitOfKey(key) === "month"
    ? `${MONTHS[Number(key.slice(5, 7)) - 1]} ${key.slice(0, 4)}`
    : key;
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isInt(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value);
}

function isUnit(value: unknown): value is DutyUnit {
  return value === "month" || value === "quarter" || value === "year";
}

function isKeyOf(value: unknown, unit: DutyUnit): value is string {
  return typeof value === "string" && unitOfKey(value) === unit;
}

function parsePractice(raw: unknown): ClaimPractice | null {
  if (!isPlainObject(raw)) return null;
  if (raw.hidden === true) return { hidden: true };
  const { practice_id: id, state } = raw;
  if (!isInt(id) || id <= 0) return null;
  if (state !== "open" && state !== "done" && state !== "cancelled") {
    return null;
  }
  return { hidden: false, practice_id: id, state };
}

function parseClaim(raw: unknown, unit: DutyUnit): DutyClaim | null {
  if (!isPlainObject(raw)) return null;
  const practice = parsePractice(raw.practice);
  const filed = raw.discharged_on;
  if (
    !isInt(raw.claim_id) ||
    !isKeyOf(raw.period_key, unit) ||
    typeof raw.period_label !== "string" ||
    !practice ||
    !(
      filed === null ||
      (typeof filed === "string" && /^\d{4}-\d{2}-\d{2}$/.test(filed))
    )
  ) {
    return null;
  }
  return {
    claim_id: raw.claim_id,
    period_key: raw.period_key,
    period_label: raw.period_label,
    discharged_on: filed,
    practice,
  };
}

function parseDecision(raw: unknown, unit: DutyUnit): DutyDecision | null {
  if (!isPlainObject(raw)) return null;
  const { decision } = raw;
  if (
    !isInt(raw.id) ||
    (decision !== "not_needed" &&
      decision !== "stop_from" &&
      decision !== "resume") ||
    !isKeyOf(raw.period_key, unit) ||
    typeof raw.reason !== "string" ||
    typeof raw.decided_by !== "string" ||
    typeof raw.decided_at !== "string"
  ) {
    return null;
  }
  return {
    id: raw.id,
    decision,
    period_key: raw.period_key,
    reason: raw.reason,
    decided_by: raw.decided_by,
    decided_at: raw.decided_at,
  };
}

function parseList<T>(
  raw: unknown,
  one: (entry: unknown) => T | null,
): T[] | null {
  if (!Array.isArray(raw)) return null;
  const out: T[] = [];
  for (const entry of raw) {
    const parsed = one(entry);
    if (!parsed) return null;
    out.push(parsed);
  }
  return out;
}

function parseDuty(raw: unknown): CompanyDuty | null {
  if (!isPlainObject(raw)) return null;
  const unit = raw.unit;
  if (
    typeof raw.duty_key !== "string" ||
    typeof raw.duty_label !== "string" ||
    !isUnit(unit) ||
    typeof raw.carried !== "boolean"
  ) {
    return null;
  }
  const claims = parseList(raw.claims, (e) => parseClaim(e, unit));
  const decisions = parseList(raw.decisions, (e) => parseDecision(e, unit));
  if (!claims || !decisions) return null;
  const stop = raw.stopped_from;
  if (!(stop === null || isKeyOf(stop, unit))) return null;
  const due = raw.next_due;
  let nextDue: DutyNextDue | null = null;
  if (due !== null) {
    if (
      !isPlainObject(due) ||
      !isKeyOf(due.period_key, unit) ||
      typeof due.period_label !== "string"
    ) {
      return null;
    }
    nextDue = { period_key: due.period_key, period_label: due.period_label };
  }
  return {
    duty_key: raw.duty_key,
    duty_label: raw.duty_label,
    unit,
    carried: raw.carried,
    claims,
    decisions,
    stopped_from: stop,
    next_due: nextDue,
  };
}

function parseCompany(raw: unknown): CompanyDuties | null {
  if (!isPlainObject(raw)) return null;
  if (
    !isInt(raw.company_id) ||
    typeof raw.company_name !== "string" ||
    typeof raw.active !== "boolean"
  ) {
    return null;
  }
  const duties = parseList(raw.duties, parseDuty);
  if (!duties) return null;
  if (new Set(duties.map((d) => d.duty_key)).size !== duties.length)
    return null;
  return {
    company_id: raw.company_id,
    company_name: raw.company_name,
    active: raw.active,
    duties,
  };
}

/** The read for `clientId`, or null when the body is not exactly the shape above. */
export function parseCompanyDuties(
  raw: unknown,
  clientId: number,
): CompanyDutiesRead | null {
  if (!isPlainObject(raw) || raw.client_id !== clientId) return null;
  const companies = parseList(raw.companies, parseCompany);
  if (!companies) return null;
  if (new Set(companies.map((c) => c.company_id)).size !== companies.length) {
    return null;
  }
  return { client_id: clientId, companies };
}
