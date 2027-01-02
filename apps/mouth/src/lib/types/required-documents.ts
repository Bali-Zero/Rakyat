// Required Documents Types for Process/Case Management

export type DocumentStatus = "pending" | "uploaded" | "verified" | "rejected";

export interface RequiredDocument {
  id: number;
  practice_id: number;
  document_type: string;
  document_label: string;
  description: string | null;
  is_required: boolean;
  uploaded_by_client: boolean;
  uploaded_file_id: number | null;
  uploaded_at: string | null;
  client_notes: string | null;
  team_member_notes: string | null;
  status: DocumentStatus;
  created_at: string;
  updated_at: string;
}

export interface RequiredDocumentCreate {
  document_type: string;
  document_label: string;
  description?: string;
  is_required?: boolean;
}

/** Ask the client for one more document, and say why this case needs it (V2). */
export interface DocumentRequestCreate {
  document_label: string;
  client_text: string;
  reason: string;
  /** Only when the typed name equals a suggestion; otherwise the server derives it. */
  document_type?: string;
}

export interface DocumentRequestResult {
  request_id: number;
  document: RequiredDocument;
}

/** Where a request stands for the card reviewers (the request's `decision`). */
export type DocumentRequestState = "pending" | "added_to_card" | "case_only";

/** One request made on a practice: its state, never its text, reason or client. */
export interface PracticeDocumentRequest {
  id: number;
  /** The slot the request created; null when the row has none. */
  required_document_id: number | null;
  state: DocumentRequestState;
  requested_by: string;
  requested_at: string;
}

/** A row of the service card that is not on the practice. */
export interface CardDocumentOffer {
  document_type: string;
  label: string;
  client_text: string;
  /** Null for a row asked of every applicant. */
  condition_text: string | null;
  provider: "client" | "us" | "sponsor";
}

/** Where a proposed paper comes from: another practice of the case, or an intake document. */
export type ReuseSource = "case" | "whatsapp" | "drive" | "intake";

/** A paper offered for a pending slot: verified on another practice, or taken in by intake. */
export interface ReuseProposal {
  slot_id: number;
  document_type: string;
  document_label: string;
  /** 0 when the paper is an intake document (`source` is not "case"). */
  from_practice_id: number;
  source: ReuseSource;
  from_service: string | null;
  document_id: number | null;
  file_name: string | null;
}

/** A slot whose paper comes out of another practice of the same case. */
export interface WaitingSlot {
  slot_id: number;
  document_type: string;
  document_label: string;
  from_practice_id: number;
  from_service: string | null;
  from_status: string;
  from_person: string | null;
  from_is_client: boolean;
}

/** Availability and the slots of a practice that wait for another practice of its case. */
export interface WaitsForResult {
  available: boolean;
  slots: WaitingSlot[];
}

/** Availability and current reusable papers for a practice. */
export interface ReuseProposalsResult {
  available: boolean;
  proposals: ReuseProposal[];
  /** Absent from a backend from before the company file: read as none. */
  company_proposals?: CompanyProposalGroup[];
  company_confirmed?: CompanyConfirmedSlot[];
}

/** One paper typed on the practice's subject company that could answer a slot. */
export interface CompanyPaperOption {
  company_document_id: number;
  company_document_type: string;
  file_name: string | null;
  fiscal_year: number | null;
  expiry_date: string | null;
}

/** The company papers a person can pick from for one pending slot; none is preselected. */
export interface CompanyProposalGroup {
  slot_id: number;
  document_type: string;
  label: string;
  company_id: number;
  /** Newest first, capped; `total` is the real count. */
  options: CompanyPaperOption[];
  total: number;
  /** Listed beside the deed and never pickable: they are not the deed. */
  amendments: CompanyPaperOption[];
}

/** A verified slot that was filled from a company paper; `removed` says the paper is gone. */
export interface CompanyConfirmedSlot {
  slot_id: number;
  document_type: string;
  company_document_type: string | null;
  file_name: string | null;
  removed: boolean;
}

export interface CardDocumentsResult {
  available: boolean;
  documents: CardDocumentOffer[];
}

/** One answer a closed question of the case accepts. */
export interface SituationAnswerOption {
  value: string;
  label: string;
}

/** A card row an answer concerns; `also_needs` lists the other questions it waits for. */
export interface SituationAddRow {
  document_type: string;
  label: string;
  also_needs: string[];
}

/** A closed question about the case, with what each answer would add to the practice. */
export interface SituationQuestion {
  key: string;
  question: string;
  fact_of: string;
  answers: SituationAnswerOption[];
  value: string | null;
  source: "proposed" | "confirmed" | null;
  adds: Record<string, SituationAddRow[]>;
}

export interface SituationResult {
  available: boolean;
  questions: SituationQuestion[];
}

/** What confirming one answer did: the slots it added and the slots it no longer calls for. */
export interface SituationAnswerResult {
  key: string;
  value: string;
  added: RequiredDocument[];
  no_longer_applies: { document_type: string; label: string }[];
}

/** The new text the client reads for a slot a request created. */
export interface DocumentRequestTextCorrection {
  client_text: string;
}

export interface RequiredDocumentUpdate {
  status?: DocumentStatus;
  team_member_notes?: string;
}

export interface ClientDocumentUpload {
  required_doc_id: number;
  file: string; // base64
  file_name: string;
  notes?: string;
}

export interface ClientRequiredDocument {
  id: number;
  practice_id: number;
  process_name: string;
  process_status: string;
  document_type: string;
  document_label: string;
  description: string | null;
  is_required: boolean;
  uploaded_by_client: boolean;
  status: DocumentStatus;
  client_notes: string | null;
  /** Present only on a slot a consultant's request created: who added it, and when. */
  case_request?: { added_by: string | null; added_at: string } | null;
  /** Present only on a pending slot the team can fill with a paper already verified for another of the client's services. */
  on_file?: { from_service: string | null } | null;
  /** Present only on a pending slot whose paper comes out of another open practice of the client's case. */
  comes_from?: {
    service: string | null;
    person: string | null;
    is_client: boolean;
  } | null;
}

// Predefined document types for selection
export const DOCUMENT_TYPE_OPTIONS = [
  { value: "passport", label: "Passport", description: "Valid passport copy" },
  { value: "photo", label: "Photo", description: "Recent passport-size photo" },
  {
    value: "bank_statement",
    label: "Bank Statement",
    description: "Last 3 months bank statement",
  },
  { value: "cv", label: "CV / Resume", description: "Curriculum Vitae" },
  {
    value: "diploma",
    label: "Diploma / Degree",
    description: "Educational certificates",
  },
  {
    value: "employment_letter",
    label: "Employment Letter",
    description: "Letter from current employer",
  },
  {
    value: "police_clearance",
    label: "Police Clearance",
    description: "Police clearance certificate",
  },
  {
    value: "medical_certificate",
    label: "Medical Certificate",
    description: "Health check certificate",
  },
  {
    value: "insurance",
    label: "Insurance",
    description: "Travel/health insurance",
  },
  {
    value: "flight_ticket",
    label: "Flight Ticket",
    description: "Confirmed flight booking",
  },
  {
    value: "hotel_booking",
    label: "Hotel Booking",
    description: "Accommodation confirmation",
  },
  {
    value: "invitation_letter",
    label: "Invitation Letter",
    description: "Invitation from sponsor/host",
  },
  {
    value: "business_license",
    label: "Business License",
    description: "Company business license",
  },
  {
    value: "deed_of_establishment",
    label: "Deed of Establishment",
    description: "AKTA Pendirian",
  },
  { value: "nib", label: "NIB", description: "Nomor Induk Berusaha" },
  { value: "npwp", label: "NPWP", description: "Tax identification number" },
  {
    value: "sk_kemenkumham",
    label: "SK Kemenkum (ex Kemenkumham)",
    description: "Ministry of Law (AHU) approval",
  },
  { value: "other", label: "Other", description: "Custom document type" },
] as const;

export type DocumentTypeOption =
  (typeof DOCUMENT_TYPE_OPTIONS)[number]["value"];
