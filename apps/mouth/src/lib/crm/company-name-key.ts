/**
 * The key two records of one company share, as the backend compares them
 * (`apps/backend-rag/backend/company_names.py`, `company_name_key`): a leading
 * dotted "P.T." reads as "PT", then casefold, trim non-alphanumeric edges, drop
 * a leading "pt"/"cv" token and a trailing "tbk" token (each only as a separate
 * word), and keep letters and digits. "Stetsyuk X" and "PT Stetsyuk X" share a
 * key, so the backend resolves both to the same company.
 */

const DOTTED_PT = /^\s*p\s*\.\s*t\s*\.?(?=[^\p{L}\p{N}_])/iu;
const EDGE_NON_ALNUM = /^[^a-z0-9]+|[^a-z0-9]+$/g;
const LEADING_LEGAL_TOKEN = /^(?:pt|cv)(?![a-z0-9])[^a-z0-9]*/;
const TRAILING_TBK_TOKEN = /(?<![a-z0-9])tbk$/;

export function companyNameKey(name: string | null | undefined): string {
  const folded = (name ?? "").replace(DOTTED_PT, "PT ");
  const text = folded
    .toLowerCase()
    .replace(/ß/g, "ss")
    .replace(EDGE_NON_ALNUM, "")
    .replace(LEADING_LEGAL_TOKEN, "")
    .replace(TRAILING_TBK_TOKEN, "");
  return text.replace(/[^a-z0-9]/g, "");
}
