import type { ClientDocument } from "@/lib/api/crm/crm.types";
import { isReentryDocument, isStayPermitType } from "./pickCurrentVisa";

/**
 * Whether a document's free-text `document_type` names an immigration
 * document. Shared by the Immigration tab (what it lists) and the Documents
 * tab (what it leaves out), so the two cannot disagree.
 *
 * "visa" and "permit" are matched as words, not substrings: a plain
 * `includes("permit")` took building / business / environmental permits, and
 * `includes("visa")` took the Indonesian "devisa" (foreign exchange). A
 * permit counts only with an immigration qualifier (stay, work, exit,
 * re-entry, residence). `document_category === "immigration"` still wins on
 * its own at each call site.
 */
const IMMIGRATION_SUBSTRINGS = ["kitas", "kitap", "imta", "rptka", "voa"];
const VISA_WORD = /(^|[^a-z])e?[-_ ]?visas?([^a-z]|$)/;
const IMMIGRATION_PERMIT =
  /(^|[^a-z])(stay|work|working|exit|re[-_ ]?entry|residence|residency|limited[-_ ]stay)[-_ ]*permits?([^a-z]|$)/;

export function isImmigrationDocType(
  documentType: string | null | undefined,
): boolean {
  const t = documentType?.toLowerCase() ?? "";
  if (!t) return false;
  return (
    IMMIGRATION_SUBSTRINGS.some((k) => t.includes(k)) ||
    /\b(?:itas|itap|itk|imk|merp)\b/.test(t.replaceAll("_", " ")) ||
    VISA_WORD.test(t) ||
    IMMIGRATION_PERMIT.test(t)
  );
}

/** An EPO (Exit Permit Only) document, matched case-insensitively on its
 * type, category, family and label. It belongs to the history, with its date,
 * never to a card grid of its own. */
export function isEpoDocument(
  d: Pick<
    ClientDocument,
    "document_type" | "document_category" | "permit_family" | "permit_label"
  >,
): boolean {
  return /(^|[^a-z])epo([^a-z]|$)|exit[\s_-]*permit/i.test(
    `${d.document_type ?? ""} ${d.document_category ?? ""} ${d.permit_family ?? ""} ${d.permit_label ?? ""}`,
  );
}

/** An ITK is a stay permit (visit stay), a history kind like the KITAS family. */
export const isItkDocument = (
  d: Pick<ClientDocument, "document_type" | "permit_family">,
): boolean =>
  /(^|[^a-z])itk([^a-z]|$)/i.test(
    `${d.document_type ?? ""} ${d.permit_family ?? ""}`,
  );

export function isImmigrationDocument(
  doc: Pick<
    ClientDocument,
    "document_type" | "document_category" | "permit_family" | "permit_label"
  >,
): boolean {
  if (doc.document_type?.toLowerCase().includes("passport")) return false;
  return (
    doc.document_category === "immigration" ||
    isImmigrationDocType(doc.document_type) ||
    isStayPermitType(doc.document_type) ||
    isReentryDocument(doc) ||
    isItkDocument(doc) ||
    isEpoDocument(doc)
  );
}
