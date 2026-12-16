// Display label for a permit, e.g. "E28A · Investor KITAS".
// The taxonomy keeps qualifiers such as "(Standard)"; staff do not need them.
export function cleanPermitLabel(label: string | null | undefined): string {
  if (!label) return "";
  return label
    .replace(/\s*\([^)]*\)/g, "")
    .replace(/\s{2,}/g, " ")
    .trim();
}

/**
 * A document's server-resolved permit (`permit_label`, from OCR or a precise
 * `document_type`) as `<code> · <name>`; "" when the backend resolved none.
 * Never falls back to the raw `document_type`: a file with nothing extracted
 * is not a permit type. Shared by the Immigration panel and the Family rows.
 */
export function documentPermitLabel(doc: {
  permit_code?: string | null;
  permit_label?: string | null;
}): string {
  if (!doc.permit_label)
    return isIndex(doc.permit_code) ? doc.permit_code!.trim() : "";
  // A label that leads with its own visa index ("E23 — Working KITAS") reads
  // "E23 · Working KITAS" even when the backend sent no separate code.
  const code =
    doc.permit_code ||
    doc.permit_label.match(/^([A-Z][A-Z0-9]{1,7})\s*[—–-]\s/)?.[1];
  return permitDisplay(code, doc.permit_label);
}

export function permitDisplay(
  code: string | null | undefined,
  label: string | null | undefined,
): string {
  const clean = cleanPermitLabel(label);
  const c = (code ?? "").trim();
  if (!c) return clean;
  if (genericBucket.test(clean)) return c;
  if (clean.toLowerCase() === c.toLowerCase()) return c;
  const escaped = c.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const prefix = new RegExp(`^${escaped}\\s*[—–·-]\\s*`, "i");
  const rest = clean.replace(prefix, "").trim();
  return rest ? `${c} · ${rest}` : c;
}

const genericBucket = /^(?:(?:e|electronic)[-_ ]?)?visa$/i;
const isIndex = (code?: string | null) =>
  /^(?:[A-E]\d{1,2}[A-Z]?|F[14]|B211[A-Z]?)$/i.test(code?.trim() || "");

// Service codes can be selected explicitly but never take a printed stay suffix.
const isProduct = (code?: string | null) =>
  isIndex(code) ||
  /^(?:BRIDGING|KITAP-(?:INV|DEP|RET))$/i.test(code?.trim() || "");

/** The product and its stay suffix are resolved together by the reader. */
export function confirmedStayIndex(doc?: {
  permit_code?: string | null;
  permit_kind?: string;
  permit_stay_index?: string;
  ocr_status?: string | null;
  permit_reading?: boolean;
}): string | null {
  if (
    !doc ||
    doc.ocr_status !== "completed" ||
    doc.permit_reading ||
    !["itk", "itas", "itap"].includes(doc.permit_kind ?? "")
  )
    return null;
  const code = doc.permit_code?.trim().toUpperCase();
  const suffix = doc.permit_stay_index?.trim().toUpperCase();
  return code && isIndex(code) && suffix && /^2[A-Z][0-9]{0,2}$/.test(suffix)
    ? code + suffix
    : null;
}

/** Never present the upload bucket itself as a visa classification. */
export function unresolvedIndex(doc: {
  document_type?: string;
  permit_label?: string | null;
  permit_code?: string | null;
  ocr_status?: string | null;
  permit_reading?: boolean;
  permit_tracked?: boolean;
  permit_kind?: string;
  permit_delayed?: boolean;
  permit_preexisting_expiry?: boolean;
}): string | null {
  if (doc.permit_reading) {
    const state = doc.permit_delayed
      ? "Queued for visa reading"
      : "Reading visa index…";
    return (doc.permit_kind || doc.permit_preexisting_expiry) &&
      isProduct(doc.permit_code)
      ? `${documentPermitLabel(doc) || doc.permit_code} · ${state}`
      : state;
  }
  if (isProduct(doc.permit_code))
    return doc.ocr_status === "review"
      ? `${documentPermitLabel(doc) || doc.permit_code} · Check document`
      : null;
  const label = doc.permit_label?.trim();
  if (isIndex(label?.match(/^([A-Z]\d{1,3}[A-Z]?)\s*[—–·-]\s*/i)?.[1]))
    return null;
  const generic = genericBucket.test(label || doc.document_type?.trim() || "");
  if (
    !generic &&
    !doc.permit_tracked &&
    !doc.permit_kind &&
    doc.ocr_status !== "review"
  )
    return null;
  return doc.ocr_status === "processing"
    ? "Reading visa index…"
    : /^e[-_ ]?visa$/i.test(doc.document_type ?? "")
      ? "e-Visa · Index needs review"
      : "Visa index needs review";
}
