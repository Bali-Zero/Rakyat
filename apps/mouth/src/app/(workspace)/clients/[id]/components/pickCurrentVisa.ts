import type { ClientDocument } from "@/lib/api/crm/crm.types";
import { workDayOf } from "@/lib/format/work-day";
import { isLive, parseCalendarDate } from "./documentValidity";

// The ONE rule for "which document is a person's current permit". The
// Overview card (`pickCurrentVisa`) and the Immigration tab (which badges the
// current permit and shows no countdown on anything older) both read it, so
// the two surfaces cannot name different permits again.
const VISA_TYPE_MARKERS = [
  "visa", // also "e-visa" / "evisa"
  "kitas",
  "kitap",
  "voa", // also "e-voa" / "evoa"
  "itk", // a stay permit (visit stay) like the KITAS family
];

const recordedStay = (doc: Pick<ClientDocument, "permit_date_role">): boolean =>
  doc.permit_date_role === "stay" || doc.permit_date_role === "itk";

// A MERP (re-entry permit) rides along with the current permit; it is never
// the permit itself, even when its stored document_type is a generic "visa".
export const isReentryDocument = (
  doc: Pick<
    ClientDocument,
    "document_type" | "permit_family" | "permit_kind" | "permit_date_role"
  >,
): boolean =>
  doc.permit_kind
    ? doc.permit_kind === "imk"
    : !recordedStay(doc) &&
      (doc.permit_family === "merp" ||
        (!doc.permit_family &&
          /\b(?:e[ -]?)?(?:merp|imk|(?:multiple[ -]?)?re[ -]?entry[ -]?permit)\b/i.test(
            (doc.document_type ?? "").replaceAll("_", " "),
          )));

/** An ITK is a stay permit (visit stay), a history kind like the KITAS family. */
export const isItkDocument = (
  d: Pick<ClientDocument, "document_type" | "permit_family">,
): boolean =>
  /(^|[^a-z])itk([^a-z]|$)/i.test(
    `${d.document_type ?? ""} ${d.permit_family ?? ""}`,
  );

export const isStayPermitType = (type?: string | null): boolean =>
  /\b(?:k?itas|k?itap|itk)\b/i.test((type ?? "").replaceAll("_", " "));

const isVisaDocument = (doc: ClientDocument): boolean =>
  // A resolved family is authoritative for uncategorized and generic intakes.
  !doc.permit_supporting &&
  !/passport|paspor/i.test(doc.document_type ?? "") &&
  !isReentryDocument(doc) &&
  (Boolean(
    doc.permit_family ||
    doc.permit_date_role ||
    doc.permit_kind ||
    doc.permit_tracked ||
    doc.permit_reading,
  ) ||
    ((!doc.document_category || doc.document_category === "immigration") &&
      (isStayPermitType(doc.document_type) ||
        VISA_TYPE_MARKERS.some((marker) =>
          doc.document_type?.toLowerCase().includes(marker),
        ))));

export const isElectronicEntryVisa = (doc: ClientDocument): boolean =>
  doc.permit_kind
    ? doc.permit_kind === "evisa"
    : doc.permit_date_role === "entry" ||
      Boolean(doc.entry_deadline) ||
      /^(?:e[ _-]?visa|electronic[ _-]?visa)(?:$|[ _-]|[a-f]?[0-9])/i.test(
        doc.document_type?.trim() ?? "",
      );

/** Reader-confirmed kinds do not depend on the upload bucket or practice. */
const hasStayEvidence = (doc: ClientDocument): boolean =>
  doc.permit_kind === "itk" ||
  doc.permit_kind === "itas" ||
  doc.permit_kind === "itap";

export const isPreviousVisa = (doc: ClientDocument): boolean =>
  doc.subfolder?.trim().toLowerCase() === "previous visa";

export const isEntryGrant = (doc: ClientDocument): boolean =>
  doc.permit_kind === "evisa" ||
  doc.permit_date_role === "entry" ||
  Boolean(doc.entry_deadline) ||
  (Boolean(doc.permit_tracked || doc.permit_reading) &&
    isElectronicEntryVisa(doc));

/** The deadline printed on a second grant says nothing about remaining entries. */
export const hasEntryDeadlineOnFile = (
  doc: ClientDocument,
  day: string,
): boolean => {
  const issue = parseCalendarDate(doc.issue_date);
  const deadline = parseCalendarDate(doc.entry_deadline);
  return (
    doc.permit_kind === "evisa" &&
    doc.ocr_status === "completed" &&
    !doc.permit_reading &&
    !isPreviousVisa(doc) &&
    (!doc.issue_date || (issue !== null && issue <= day)) &&
    deadline !== null &&
    deadline >= day
  );
};

/** A date on an unread attachment may concern entry, re-entry or the stay. */
export const isUnconfirmedUpload = (doc: ClientDocument): boolean =>
  Boolean(
    doc.permit_reading || (doc.permit_tracked && doc.ocr_status === "review"),
  ) &&
  !doc.permit_kind &&
  !doc.entry_deadline &&
  !(
    doc.permit_preexisting_expiry &&
    isStayPermitDocument(doc) &&
    !isReentryDocument(doc)
  ) &&
  (isVisaDocument(doc) || isReentryDocument(doc));

const typeOf = (doc: ClientDocument): string =>
  `${doc.document_type ?? ""} ${doc.permit_family ?? ""}`.toLowerCase();

/** A stay-permit document (the card itself): KITAS/ITAS, KITAP/ITAP, ITK. */
export const isStayPermitDocument = (doc: ClientDocument): boolean =>
  !isElectronicEntryVisa(doc) &&
  !isReentryDocument(doc) &&
  (hasStayEvidence(doc) ||
    recordedStay(doc) ||
    // A cached pre-role profile can default a bare E index to the evisa
    // family. Preserve only the existing expiry, never infer a printed kind.
    (!doc.permit_date_role &&
      !doc.permit_kind &&
      Boolean(doc.expiry_date) &&
      /^E[0-9]{1,2}[A-Z]?$/i.test(doc.permit_code?.trim() ?? "") &&
      !/(?:e|electronic)[ _-]?visa|telex/i.test(doc.document_type ?? "")) ||
    isStayPermitType(typeOf(doc)) ||
    /\bstay\b/.test(typeOf(doc).replaceAll("_", " ")));

/**
 * Two documents of the SAME permit: same holder and the same permit number
 * when both carry one, otherwise the same permit code (or document type) and
 * the same expiry date. A re-upload or an e-Visa of the same KITAS is a copy
 * of the permit, not another permit.
 */
export function isSamePermit(a: ClientDocument, b: ClientDocument): boolean {
  if (a.id === b.id) return false;
  if ((a.family_member_id ?? null) !== (b.family_member_id ?? null))
    return false;
  // The entry visa and stay permit have different official numbers.
  if (
    a.client_id === b.client_id &&
    a.practice_id &&
    a.practice_id === b.practice_id
  ) {
    const [entry, stay] = isElectronicEntryVisa(a) ? [a, b] : [b, a];
    if (
      isElectronicEntryVisa(entry) &&
      isStayPermitDocument(stay) &&
      toTime(entry.issue_date) > 0 &&
      toTime(stay.issue_date) >= toTime(entry.issue_date)
    )
      return true;
  }
  if (a.permit_number && b.permit_number)
    return a.permit_number === b.permit_number;
  if (!a.expiry_date || a.expiry_date !== b.expiry_date) return false;
  const kind = (d: ClientDocument) =>
    (d.permit_code || d.document_type || "").trim().toLowerCase();
  return kind(a) === kind(b);
}

const toTime = (value?: string | null): number =>
  value ? Date.parse(value) || 0 : 0;

// A recovered entry visa keeps its official issue date when determining recency.
const receivedOrIssued = (doc: ClientDocument): number =>
  toTime(
    isElectronicEntryVisa(doc) && doc.issue_date
      ? doc.issue_date
      : doc.created_at,
  );

// The client's current visa/KITAS for the Overview card.
//
// Candidates: the client's own immigration visa/KITAS/KITAP documents (no
// family member) that are live (Rule L: not removed, archived or rejected).
//
// Among dated documents the farthest expiry wins, as before. A document with
// no expiry_date yet wins only when it was uploaded AFTER that one: a new
// KITAS whose dates are not filled in is the current permit, and selecting it
// shows progress while the worker reads it. Before this, an undated document
// always sorted last, so a new KITAS stayed hidden behind the old visa and was
// never sent to OCR (client 10247, 6 Oct).
export const pickCurrentVisa = (
  documents: ClientDocument[],
  day?: string,
): ClientDocument | undefined => pickCurrentPermitFor(documents, null, day);

/**
 * The current permit of ONE holder: the client themselves (`null`) or a
 * family member (`family_member_id`). Same candidates and tie-breaks as
 * `pickCurrentVisa`, which is this function for the client.
 */
export const pickCurrentPermitFor = (
  documents: ClientDocument[],
  familyMemberId: number | null,
  day?: string,
): ClientDocument | undefined => {
  const today = day ?? workDayOf();
  const candidates = documents.filter(
    (doc) =>
      isVisaDocument(doc) &&
      !isPreviousVisa(doc) &&
      // Filing-only registrations carry no reading mandate or dated stay.
      !(
        (doc.ocr_status === "skipped" || doc.ocr_status === "not_applicable") &&
        !doc.expiry_date &&
        !doc.permit_kind
      ) &&
      (doc.family_member_id ?? null) === familyMemberId &&
      !(familyMemberId === null && doc.family_member_name) &&
      (!doc.multiple_reentry_expiry ||
        (doc.issue_date &&
          doc.issue_date.slice(0, 10) <= today &&
          doc.expiry_date)) &&
      isLive(doc),
  );

  let dated: ClientDocument | undefined;
  let undated: ClientDocument | undefined;
  // Staff registrations can have a reliable stay expiry without an issue
  // date. A later attachment cannot displace that stay while still unread.
  const activePermits = candidates.filter((d) => {
    const issue = parseCalendarDate(d.issue_date);
    const expiry = parseCalendarDate(d.expiry_date);
    return (
      (isStayPermitDocument(d) ||
        (d.permit_date_role === "visit" && !isEntryGrant(d))) &&
      !isUnconfirmedUpload(d) &&
      (!d.issue_date || (issue && issue <= today)) &&
      expiry &&
      expiry >= today
    );
  });
  for (const doc of candidates) {
    if (isEntryGrant(doc)) continue;
    if (
      isUnconfirmedUpload(doc) &&
      activePermits.some((stay) => stay.client_id === doc.client_id)
    )
      continue;
    if (
      isElectronicEntryVisa(doc) &&
      activePermits.some(
        (stay) => stay.client_id === doc.client_id && hasStayEvidence(stay),
      )
    )
      continue;
    if (doc.expiry_date && !isUnconfirmedUpload(doc)) {
      const diff = dated
        ? toTime(doc.expiry_date) - toTime(dated.expiry_date)
        : 1;
      if (diff > 0 || (diff === 0 && dated && doc.id > dated.id)) dated = doc;
    } else {
      const diff = undated
        ? receivedOrIssued(doc) - receivedOrIssued(undated)
        : 1;
      if (diff > 0 || (diff === 0 && undated && doc.id > undated.id))
        undated = doc;
    }
  }

  const winner =
    !dated || (undated && receivedOrIssued(undated) > receivedOrIssued(dated))
      ? undated
      : dated;
  // An upload timestamp can never make a grant current. Restrict the
  // ordinary date and upload comparison to permit records. When there is
  // only entry paperwork we still show the best document on file.
  const grants = candidates
    .filter(isEntryGrant)
    .sort(
      (a, b) =>
        toTime(b.issue_date) - toTime(a.issue_date) ||
        toTime(b.entry_deadline) - toTime(a.entry_deadline) ||
        b.id - a.id,
    );
  if (
    !activePermits.length &&
    (!dated || (parseCalendarDate(dated.expiry_date) ?? today) < today)
  ) {
    const grant = grants.find(
      (d) =>
        (!winner || d.client_id === winner.client_id) &&
        hasEntryDeadlineOnFile(d, today) &&
        Boolean(parseCalendarDate(d.issue_date)),
    );
    if (grant) return grant;
  }
  if (!winner) return grants[0];
  if (isUnconfirmedUpload(winner) || isStayPermitDocument(winner))
    return winner;

  // Among documents of the same permit the stay-permit document is the permit;
  // an e-Visa (entry visa) is only a copy of it. Then the latest issue date,
  // upload date and id.
  const validMultiEntry =
    isElectronicEntryVisa(winner) &&
    /^D\d{1,2}[A-Z]?$/i.test(winner.permit_code?.trim() ?? "") &&
    Boolean(winner.expiry_date && winner.expiry_date.slice(0, 10) >= today);
  const stay = candidates
    .filter((d) => {
      if (!isStayPermitDocument(d) || isUnconfirmedUpload(d)) return false;
      // An active visit permit can arrive before a process has been linked.
      // Its official issue date establishes precedence for the same holder.
      const embeddedItas = Boolean(d.multiple_reentry_expiry);
      const currentStay =
        isElectronicEntryVisa(winner) &&
        (isItkDocument(d) || embeddedItas) &&
        d.client_id === winner.client_id &&
        (!d.practice_id ||
          !winner.practice_id ||
          d.practice_id === winner.practice_id) &&
        d.issue_date &&
        winner.issue_date &&
        d.expiry_date &&
        d.issue_date.slice(0, 10) >= winner.issue_date.slice(0, 10) &&
        d.issue_date.slice(0, 10) <= today &&
        (!(validMultiEntry || embeddedItas) ||
          d.expiry_date.slice(0, 10) >= today ||
          (embeddedItas &&
            (!winner.expiry_date || winner.expiry_date.slice(0, 10) < today)));
      if (embeddedItas && isElectronicEntryVisa(winner))
        return Boolean(currentStay);
      if (!currentStay && !isSamePermit(d, winner)) return false;
      // A finished visit never displaces a still-valid multiple-entry visa.
      const visit = /\bitk\b/.test(typeOf(d).replaceAll("_", " "));
      return !(
        validMultiEntry &&
        visit &&
        d.expiry_date &&
        d.expiry_date.slice(0, 10) < today
      );
    })
    .sort(
      (x, y) =>
        toTime(y.issue_date) - toTime(x.issue_date) ||
        toTime(y.created_at) - toTime(x.created_at) ||
        y.id - x.id,
    );
  return stay[0] ?? winner;
};

/**
 * How many permit documents of ONE holder the pick drops because they are
 * void (removed, archived or rejected): the number the "removed or rejected
 * files are in Documents" signpost states.
 */
export const countVoidPermitsFor = (
  documents: ClientDocument[],
  familyMemberId: number | null,
): number =>
  documents.filter(
    (doc) =>
      isVisaDocument(doc) &&
      (doc.family_member_id ?? null) === familyMemberId &&
      !isLive(doc),
  ).length;
