/**
 * The subject company of a practice: the company the practice is about (not the company the
 * invoice is addressed to). The read of `/api/crm/practices/{id}/subject-company`, and the body
 * every write of that path answers with.
 */

export interface PracticeSubject {
  company_id: number;
  company_name: string;
  /** False when the stored company no longer has an active link to the client of the practice. */
  linked: boolean;
  set_by: string;
  set_at: string;
}

export interface PracticeSubjectCandidate {
  company_id: number;
  company_name: string;
  role: string | null;
  is_subject: boolean;
}

/**
 * The type codes of a company set-up: the company does not exist yet, so an existing company is
 * never proposed as its subject. It mirrors the service group `company_setup` (today
 * `company_pt_pma`) and the retired set-up type `new_pt`; no route returns the group to the page.
 */
export const COMPANY_SETUP_TYPE_CODES: readonly string[] = [
  "company_pt_pma",
  "new_pt",
];

/**
 * What the line draws while no subject is set: the only candidate proposed (`proposed`), a
 * choice among several (`choose`), a set-up whose company is not there yet (`being-created`), or
 * today's line (`plain`). Only an open company practice leaves `plain`; the category is compared
 * exactly, and a missing one is not a company practice.
 */
export type SubjectCase = "proposed" | "choose" | "being-created" | "plain";

export function subjectCaseOf(input: {
  category: string | null | undefined;
  typeCode: string | null | undefined;
  open: boolean;
  candidates: number;
}): SubjectCase {
  if (input.category !== "company" || !input.open) return "plain";
  if (input.typeCode && COMPANY_SETUP_TYPE_CODES.includes(input.typeCode)) {
    return "being-created";
  }
  if (input.candidates === 1) return "proposed";
  return input.candidates >= 2 ? "choose" : "plain";
}

export interface PracticeSubjectRead {
  subject: PracticeSubject | null;
  candidates: PracticeSubjectCandidate[];
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isId(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value);
}

function isSubject(entry: unknown): entry is PracticeSubject {
  if (!isPlainObject(entry)) return false;
  return (
    isId(entry.company_id) &&
    typeof entry.company_name === "string" &&
    typeof entry.linked === "boolean" &&
    typeof entry.set_by === "string" &&
    typeof entry.set_at === "string"
  );
}

function isCandidate(entry: unknown): entry is PracticeSubjectCandidate {
  if (!isPlainObject(entry)) return false;
  return (
    isId(entry.company_id) &&
    typeof entry.company_name === "string" &&
    (entry.role === null || typeof entry.role === "string") &&
    typeof entry.is_subject === "boolean"
  );
}

/** The read, or null when the body is not exactly the shape above. */
export function parsePracticeSubjectRead(
  raw: unknown,
): PracticeSubjectRead | null {
  if (!isPlainObject(raw)) return null;
  const { subject, candidates } = raw;
  if (subject !== null && !isSubject(subject)) return null;
  if (!Array.isArray(candidates) || !candidates.every(isCandidate)) return null;
  const ids = candidates.map((candidate) => candidate.company_id);
  if (new Set(ids).size !== ids.length) return null;
  if (candidates.filter((candidate) => candidate.is_subject).length > 1) {
    return null;
  }
  return { subject, candidates };
}
