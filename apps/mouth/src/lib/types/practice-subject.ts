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
