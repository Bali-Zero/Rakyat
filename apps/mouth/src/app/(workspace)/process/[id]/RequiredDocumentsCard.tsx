"use client";

import { useEffect, useId, useRef, useState, memo } from "react";
import Link from "next/link";
import {
  FileText,
  Plus,
  Trash2,
  CheckCircle,
  Upload,
  AlertCircle,
  FileCheck,
  X,
  ChevronDown,
  Eye,
  Pencil,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { toast } from "sonner";
import { ApiError } from "@/lib/api/error-handler";
import { useRequiredDocuments } from "@/lib/hooks/useRequiredDocuments";
import { nameOf, shortDate } from "@/lib/document-request-format";
import { fileToBase64 } from "@/lib/utils";
import {
  BASE64_UPLOAD_MAX_BYTES,
  BASE64_UPLOAD_MAX_LABEL,
} from "@/lib/upload/base64UploadLimit";
import { UPLOAD_ACCEPT, isAllowedUploadMime } from "@/lib/vault/uploadLimits";
import styles from "./RequiredDocumentsCard.module.css";
import {
  CardDocumentOffer,
  CompanyConfirmedSlot,
  CompanyPaperOption,
  CompanyProposalGroup,
  ReuseProposal,
  RequiredDocument,
  WaitingSlot,
  DocumentRequestCreate,
  DocumentRequestState,
  DocumentStatus,
  PracticeDocumentRequest,
  RequiredDocumentUpdate,
  SituationQuestion,
  DOCUMENT_TYPE_OPTIONS,
} from "@/lib/types/required-documents";
import { CaseQuestions } from "./CaseQuestions";

const NO_CARD_SENTENCE =
  "No card for this service: the list below is what you asked for.";

interface RequiredDocumentsCardProps {
  readOnly?: boolean;
  practiceId: number;
  onDocumentsChanged?: () => void;
  /** Called once each time the backend accepted an answer about the case. */
  onSituationAnswered?: () => void;
  /** Staff can put a file into a pending or rejected slot (absent means false). */
  staffUpload?: boolean;
  /** The approved Kita look (absent means the legacy look). */
  cockpit?: boolean;
  /** The client's whole name, for the sentences of the cockpit look. */
  clientName?: string;
  /** True when the client's portal does not list this practice's slots. */
  portalHidden?: boolean;
  /** A number the page raises when something outside the card changed what it offers (the
   * subject company). Each rise reads the documents again, quietly; the first value reads nothing. */
  refreshToken?: number;
  /** True for a Custom practice: no service card, the list is what was asked for. */
  noCard?: boolean;
}

// Status Badge Component
const StatusBadge = memo(({ status }: { status: DocumentStatus }) => {
  const configs: Record<
    DocumentStatus,
    { color: string; icon: React.ReactNode; label: string }
  > = {
    pending: {
      color:
        "bg-[color-mix(in_srgb,var(--state-warning)_10%,transparent)] text-[var(--state-warning)]",
      icon: <AlertCircle className="w-3 h-3" />,
      label: "Pending",
    },
    uploaded: {
      color:
        "bg-[color-mix(in_srgb,var(--state-info)_10%,transparent)] text-[var(--state-info)]",
      icon: <Upload className="w-3 h-3" />,
      label: "Uploaded",
    },
    verified: {
      color:
        "bg-[color-mix(in_srgb,var(--state-success)_10%,transparent)] text-[var(--state-success)]",
      icon: <CheckCircle className="w-3 h-3" />,
      label: "Verified",
    },
    rejected: {
      color:
        "bg-[color-mix(in_srgb,var(--state-danger)_10%,transparent)] text-[var(--state-danger)]",
      icon: <X className="w-3 h-3" />,
      label: "Rejected",
    },
  };
  const config = configs[status];
  return (
    <Badge
      variant="secondary"
      className={`${config.color} flex items-center gap-1`}
    >
      {config.icon}
      {config.label}
    </Badge>
  );
});
StatusBadge.displayName = "StatusBadge";

// Ask for one more document
const SUGGESTIONS = DOCUMENT_TYPE_OPTIONS.filter((o) => o.value !== "other");

/** The message a failed request shows; a 409 is picked from `detail.code`. */
function requestErrorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 409) {
      const code = (err.data as { detail?: { code?: unknown } } | undefined)
        ?.detail?.code;
      if (code === "already_on_practice")
        return "This document is already on this practice.";
      if (code === "practice_closed")
        return "This practice is closed: no document can be asked on it.";
      return "This request conflicts with the practice as it is now.";
    }
    if (err.status === 403)
      return "You do not have permission to ask for documents on this practice.";
    if (err.status === 422)
      return "Check the fields: one of them is empty or too long.";
  }
  return "The request could not be sent. Please try again.";
}

function AddDocumentModal({
  isOpen,
  onClose,
  onRequest,
  isLoading,
}: {
  isOpen: boolean;
  onClose: () => void;
  onRequest: (data: DocumentRequestCreate) => Promise<unknown>;
  isLoading: boolean;
}) {
  const [name, setName] = useState("");
  const [clientText, setClientText] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);

  const trimmed = {
    name: name.trim(),
    text: clientText.trim(),
    why: reason.trim(),
  };
  const ready = !!trimmed.name && !!trimmed.text && !!trimmed.why;

  const close = () => {
    setError(null);
    onClose();
  };

  const handleSubmit = async () => {
    if (!ready) return;
    const suggestion = SUGGESTIONS.find((o) => o.label === trimmed.name);
    setError(null);
    try {
      await onRequest({
        document_label: trimmed.name,
        client_text: trimmed.text,
        reason: trimmed.why,
        ...(suggestion ? { document_type: suggestion.value } : {}),
      });
    } catch (err) {
      setError(requestErrorMessage(err));
      return;
    }
    setName("");
    setClientText("");
    setReason("");
    close();
  };

  return (
    <Dialog open={isOpen} onOpenChange={close}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Ask for a document</DialogTitle>
        </DialogHeader>
        <div className="space-y-4">
          <div>
            <Label htmlFor="request-document-name">Document</Label>
            <Input
              id="request-document-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              list="request-document-suggestions"
              placeholder="Passport, proof of accommodation..."
              maxLength={100}
              required
            />
            <datalist id="request-document-suggestions">
              {SUGGESTIONS.map((option) => (
                <option key={option.value} value={option.label} />
              ))}
            </datalist>
          </div>

          <div>
            <Label htmlFor="request-client-text">What the client reads</Label>
            <Textarea
              id="request-client-text"
              value={clientText}
              onChange={(e) => setClientText(e.target.value)}
              placeholder="Tell the client what to send..."
              rows={3}
              maxLength={2000}
              required
            />
          </div>

          <div>
            <Label htmlFor="request-reason">Why this case needs it</Label>
            <Textarea
              id="request-reason"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              rows={2}
              maxLength={1000}
              required
            />
            <p className="text-xs text-muted-foreground mt-1">
              Do not write the client&apos;s name here.
            </p>
          </div>

          {error && (
            <p role="alert" className="text-sm text-[var(--state-danger)]">
              {error}
            </p>
          )}

          <div className="flex gap-2 justify-end">
            <Button variant="outline" onClick={close} disabled={isLoading}>
              Cancel
            </Button>
            <Button onClick={handleSubmit} disabled={!ready || isLoading}>
              {isLoading ? "Sending..." : "Ask for document"}
            </Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}

const PROVIDER_TEXT: Record<CardDocumentOffer["provider"], string> = {
  client: "From the client",
  us: "We prepare it",
  sponsor: "From the sponsor",
};

function offerErrorCode(err: unknown): string | undefined {
  if (!(err instanceof ApiError) || err.status !== 409) return undefined;
  const code = (err.data as { detail?: { code?: unknown } } | undefined)?.detail
    ?.code;
  return typeof code === "string" ? code : undefined;
}

/** A refusal that means the block is stale: the list is read again. */
const STALE_CODES = [
  "already_on_practice",
  "practice_closed",
  "no_card",
  "not_on_card",
];

/** The message a failed add from the card shows; a 409 is picked from `detail.code`. */
function offerErrorMessage(err: unknown): string {
  const code = offerErrorCode(err);
  if (code === "already_on_practice")
    return "This document is already on the practice.";
  if (code === "practice_closed")
    return "This practice is closed: no document can be added.";
  if (code === "no_card" || code === "not_on_card")
    return "The card of this service changed. The list is being refreshed.";
  if (err instanceof ApiError && err.status === 403)
    return "You cannot add documents to this practice.";
  if (err instanceof ApiError && err.status === 404)
    return "This practice is no longer available.";
  return "The document was not added. Try again.";
}

function reuseErrorMessage(err: unknown): string {
  const code = offerErrorCode(err);
  if (code === "proposal_changed") return "This proposal changed. Look again.";
  if (code === "practice_closed")
    return "This practice is closed: no document can be added.";
  if (code === "no_card")
    return "The card of this service changed. The list is being refreshed.";
  if (err instanceof ApiError && err.status === 403)
    return "You cannot change documents on this practice.";
  if (err instanceof ApiError && err.status === 404)
    return "This practice is no longer available.";
  return "Could not save. Try again.";
}

const INTAKE_ORIGIN = {
  whatsapp: "WhatsApp",
  drive: "Drive",
  intake: "an intake document",
} as const;

function reuseOrigin(proposal: ReuseProposal): string {
  return proposal.source === "case"
    ? (proposal.from_service ?? "another practice of this client")
    : INTAKE_ORIGIN[proposal.source];
}

/** A paper proposed on the row of the slot it would fill: verified in the case, or taken in by intake. */
function ReuseProposalLine({
  proposal,
  cockpit,
  canDecide,
  decidingSlot,
  decision,
  onDecision,
}: {
  proposal: ReuseProposal;
  cockpit: boolean;
  canDecide: boolean;
  decidingSlot: number | null;
  decision: "confirm" | "decline" | null;
  onDecision: (
    proposal: ReuseProposal,
    decision: "confirm" | "decline",
  ) => void;
}) {
  const active = decidingSlot === proposal.slot_id;
  const cx = (quiet: string, utility: string) => (cockpit ? quiet : utility);
  return (
    <div
      className={cx(
        styles.reuse,
        "mt-2 text-xs text-muted-foreground [overflow-wrap:anywhere]",
      )}
      data-testid="reuse-proposal"
    >
      <span>{`Proposed by Kita · from ${reuseOrigin(proposal)}${proposal.file_name !== null ? ` · ${proposal.file_name}` : ""}`}</span>
      {canDecide && (
        <div className={cx(styles.reuseActions, "flex flex-wrap gap-2 mt-2")}>
          <Button
            size="sm"
            variant="outline"
            data-testid="reuse-confirm"
            disabled={decidingSlot !== null}
            aria-busy={active && decision === "confirm" ? true : undefined}
            aria-label={`${active && decision === "confirm" ? "Using" : "Use"} the proposed ${proposal.document_label}`}
            onClick={() => onDecision(proposal, "confirm")}
          >
            {active && decision === "confirm" ? "Using…" : "Use it"}
          </Button>
          <Button
            size="sm"
            variant="outline"
            data-testid="reuse-decline"
            disabled={decidingSlot !== null}
            aria-busy={active && decision === "decline" ? true : undefined}
            aria-label={`${active && decision === "decline" ? "Declining" : "Decline"} the proposed ${proposal.document_label}`}
            onClick={() => onDecision(proposal, "decline")}
          >
            {active && decision === "decline" ? "Declining…" : "Not this one"}
          </Button>
        </div>
      )}
    </div>
  );
}

const COMPANY_PAPER_LABELS: Record<string, string> = {
  akta_pendirian: "Deed of establishment",
  akta_perubahan: "Deed of amendment",
  nib: "NIB",
  npwp: "NPWP",
  sk_decree: "Establishment decree",
  sk_menhumkam: "Establishment decree",
};

/** A readable name for a company paper type; an unknown type shows its key, never nothing. */
function companyPaperLabel(type: string | null): string {
  if (type === null || type === "") return "Company paper";
  return COMPANY_PAPER_LABELS[type] ?? type;
}

function companyPaperText(option: CompanyPaperOption): string {
  return [
    companyPaperLabel(option.company_document_type),
    option.file_name,
    option.fiscal_year !== null ? `FY ${option.fiscal_year}` : null,
    option.expiry_date ? `expires ${option.expiry_date}` : null,
  ]
    .filter((part): part is string => !!part)
    .join(" · ");
}

/**
 * The papers typed on the practice's subject company, offered for a slot. Nothing is chosen for
 * the person: with several papers the buttons wait until one is picked, and then act on that one.
 */
function CompanyProposalLine({
  group,
  cockpit,
  canDecide,
  decidingSlot,
  decision,
  onDecision,
}: {
  group: CompanyProposalGroup;
  cockpit: boolean;
  canDecide: boolean;
  decidingSlot: number | null;
  decision: "confirm" | "decline" | null;
  onDecision: (
    group: CompanyProposalGroup,
    paper: number,
    decision: "confirm" | "decline",
  ) => void;
}) {
  const selectId = useId();
  const [picked, setPicked] = useState("");
  const cx = (quiet: string, utility: string) => (cockpit ? quiet : utility);
  const single = group.options.length === 1 && group.total === 1;
  // A choice that is no longer among the options (the list was read again) is the placeholder
  const chosen = single
    ? group.options[0]
    : group.options.find((o) => String(o.company_document_id) === picked);
  const active = decidingSlot === group.slot_id;
  const act = (choice: "confirm" | "decline") =>
    chosen && onDecision(group, chosen.company_document_id, choice);
  return (
    <div
      className={cx(
        styles.reuse,
        "mt-2 text-xs text-muted-foreground [overflow-wrap:anywhere]",
      )}
      data-testid="company-proposal"
    >
      {single ? (
        <span>{`Proposed by Kita · from the company file · ${companyPaperText(group.options[0])}`}</span>
      ) : !canDecide ? (
        <span>{`Proposed by Kita · from the company file · ${group.total} papers to pick from`}</span>
      ) : (
        <>
          <label htmlFor={selectId}>
            {"Proposed by Kita · from the company file · pick the paper"}
          </label>
          <select
            id={selectId}
            data-testid="company-paper-select"
            className={cx(
              styles.reuseSelect,
              "mt-1 block w-full max-w-md rounded-md border bg-background px-2 py-1 text-xs",
            )}
            value={chosen ? picked : ""}
            disabled={decidingSlot !== null}
            onChange={(event) => setPicked(event.target.value)}
          >
            <option value="">Choose a paper</option>
            {group.options.map((o) => (
              <option
                key={o.company_document_id}
                value={String(o.company_document_id)}
              >
                {companyPaperText(o)}
              </option>
            ))}
          </select>
        </>
      )}
      {canDecide && !single && group.total > group.options.length && (
        <div>{`Showing the newest ${group.options.length} of ${group.total}.`}</div>
      )}
      {group.amendments.length > 0 && (
        <div data-testid="company-amendments">
          {`Not offered, they are not the deed: ${group.amendments
            .map(companyPaperText)
            .join("; ")}.`}
        </div>
      )}
      {canDecide && (
        <div className={cx(styles.reuseActions, "flex flex-wrap gap-2 mt-2")}>
          <Button
            size="sm"
            variant="outline"
            data-testid="company-confirm"
            disabled={decidingSlot !== null || !chosen}
            aria-busy={active && decision === "confirm" ? true : undefined}
            aria-label={`${active && decision === "confirm" ? "Using" : "Use"} the company paper for ${group.label}`}
            onClick={() => act("confirm")}
          >
            {active && decision === "confirm" ? "Using…" : "Use it"}
          </Button>
          <Button
            size="sm"
            variant="outline"
            data-testid="company-decline"
            disabled={decidingSlot !== null || !chosen}
            aria-busy={active && decision === "decline" ? true : undefined}
            aria-label={`${active && decision === "decline" ? "Declining" : "Decline"} the company paper for ${group.label}`}
            onClick={() => act("decline")}
          >
            {active && decision === "decline" ? "Declining…" : "Not this one"}
          </Button>
        </div>
      )}
    </div>
  );
}

/** Which company paper filled a verified slot; no control, the slot is not touched here. */
function CompanyConfirmedLine({
  slot,
  cockpit,
}: {
  slot: CompanyConfirmedSlot;
  cockpit: boolean;
}) {
  const named = [companyPaperLabel(slot.company_document_type), slot.file_name]
    .filter((part): part is string => !!part)
    .join(", ");
  return (
    <div
      className={
        cockpit
          ? styles.reuse
          : "mt-2 text-xs text-muted-foreground [overflow-wrap:anywhere]"
      }
      data-testid="company-confirmed"
    >
      {slot.removed
        ? "The company paper was removed."
        : `From the company file: ${named}`}
    </div>
  );
}

/** The practice of the case whose result is the paper of this slot; a link to it. */
function ComesFromLine({
  slot,
  cockpit,
}: {
  slot: WaitingSlot;
  cockpit: boolean;
}) {
  return (
    <div
      className={
        cockpit
          ? styles.reuse
          : "mt-2 text-xs text-muted-foreground [overflow-wrap:anywhere]"
      }
      data-testid="comes-from"
    >
      {"Comes from "}
      <Link
        href={`/process/${slot.from_practice_id}`}
        className={cockpit ? undefined : "underline underline-offset-2"}
      >
        {slot.from_service?.trim() || "another practice of this case"}
      </Link>
      {slot.from_person?.trim() ? ` of ${slot.from_person.trim()}` : ""}
    </div>
  );
}

const NO_REUSE_PROPOSALS: ReuseProposal[] = [];
const NO_COMPANY_PROPOSALS: CompanyProposalGroup[] = [];
const NO_COMPANY_CONFIRMED: CompanyConfirmedSlot[] = [];
const NO_WAITING_SLOTS: WaitingSlot[] = [];
const NO_OFFERS: CardDocumentOffer[] = [];
const NO_QUESTIONS: SituationQuestion[] = [];

/** Where the focus goes when the row that had it leaves the block. */
interface FocusPlan {
  gone: string;
  candidates: string[];
  /** The add was refused: the row stays, the clicked button gets the focus back. */
  refused: boolean;
}

/** The rows of the service card that are not on this practice, one click to add. */
function CardOffers({
  offers,
  onAdd,
  onStale,
  cockpit,
  buttons,
  focusPlan,
  adding,
  setAdding,
}: {
  offers: CardDocumentOffer[];
  onAdd: (documentType: string) => Promise<unknown>;
  onStale?: () => unknown;
  cockpit: boolean;
  buttons: React.MutableRefObject<Map<string, HTMLButtonElement>>;
  focusPlan: React.MutableRefObject<FocusPlan | null>;
  adding: string | null;
  setAdding: (documentType: string | null) => void;
}) {
  const [open, setOpen] = useState(offers.length <= 4);
  const busy = useRef(false);

  const add = async (offer: CardDocumentOffer) => {
    if (busy.current) return;
    busy.current = true;
    setAdding(offer.document_type);
    const at = offers.findIndex((o) => o.document_type === offer.document_type);
    const plan: FocusPlan = {
      gone: offer.document_type,
      candidates: [
        ...offers.slice(at + 1),
        ...offers.slice(0, at).reverse(),
      ].map((o) => o.document_type),
      refused: false,
    };
    focusPlan.current = plan;
    try {
      await onAdd(offer.document_type);
      toast.success(`${offer.label} added.`);
    } catch (err) {
      plan.refused = true;
      toast.error(offerErrorMessage(err));
      const code = offerErrorCode(err);
      if (code && STALE_CODES.includes(code)) await onStale?.();
    } finally {
      busy.current = false;
      setAdding(null);
    }
  };

  const cx = (quiet: string, utility: string) => (cockpit ? quiet : utility);

  return (
    <details
      className={cx(styles.offers, "border-t p-3")}
      data-testid="card-offers"
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary
        className={cx(
          styles.offersSummary,
          "cursor-pointer text-sm font-medium",
        )}
      >
        {`The card also has ${offers.length} ${offers.length === 1 ? "document" : "documents"}`}
      </summary>
      <p
        className={cx(styles.offersNote, "text-xs text-muted-foreground mt-1")}
      >
        Documents of this service that are not on this practice. An older
        practice may already hold one under another name: check the list before
        adding.
      </p>
      {offers.map((offer) => {
        const condition = offer.condition_text
          ? offer.condition_text.charAt(0).toUpperCase() +
            offer.condition_text.slice(1)
          : "Asked of every applicant";
        return (
          <div
            key={offer.document_type}
            className={cx(
              styles.offer,
              "flex items-start justify-between gap-2 py-2",
            )}
            data-testid="card-offer"
          >
            <div
              className={cx(
                styles.text,
                "flex-1 min-w-0 [overflow-wrap:anywhere]",
              )}
            >
              <span className={cx(styles.label, "font-medium")}>
                {offer.label}
              </span>
              <p
                className={cx(
                  styles.description,
                  "text-xs text-muted-foreground",
                )}
              >
                {condition}
              </p>
              <p
                className={cx(
                  styles.description,
                  "text-xs text-muted-foreground",
                )}
              >
                {`Client reads: ${offer.client_text}`}
              </p>
              <p className={cx(styles.added, "text-xs text-muted-foreground")}>
                {PROVIDER_TEXT[offer.provider]}
              </p>
            </div>
            <Button
              size="sm"
              variant="outline"
              ref={(element) => {
                if (element) buttons.current.set(offer.document_type, element);
                else buttons.current.delete(offer.document_type);
              }}
              disabled={adding !== null}
              aria-busy={adding === offer.document_type || undefined}
              aria-label={`${
                adding === offer.document_type ? "Adding" : "Add"
              } ${offer.label} to this practice`}
              onClick={() => void add(offer)}
            >
              {adding === offer.document_type ? "Adding…" : "Add"}
            </Button>
          </div>
        );
      })}
    </details>
  );
}

// Where a request stands, in the words the consultant reads
const REQUEST_STATE_TEXT: Record<DocumentRequestState, string> = {
  pending: "waiting for the card review",
  added_to_card: "now on the card",
  case_only: "this case only",
};

/** The slot states in which the text can still be corrected (the client has not answered). */
const CORRECTABLE_STATUSES: DocumentStatus[] = ["pending", "rejected"];

/** The slot states in which staff can put a file into the slot. */
const UPLOADABLE_STATUSES: DocumentStatus[] = ["pending", "rejected"];

const COCKPIT_STATUS_TEXT: Record<DocumentStatus, string> = {
  pending: "Missing",
  uploaded: "To review",
  verified: "Verified",
  rejected: "Rejected",
};

/** The message a failed correction shows; a 409 or a 404 is picked from `detail.code`. */
function correctionErrorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    const code = (err.data as { detail?: { code?: unknown } } | undefined)
      ?.detail?.code;
    if (code === "practice_closed")
      return "This practice is closed: its documents can no longer be changed.";
    if (code === "slot_withdrawn")
      return "This document was removed from the practice.";
    if (code === "slot_answered")
      return "The client already sent this document: mark it rejected first.";
    if (code === "request_not_found") return "This request no longer exists.";
    if (err.status === 403)
      return "You cannot change documents on this practice.";
  }
  return "Could not save the text. Try again.";
}

function CorrectTextDialog({
  document,
  request,
  onClose,
  onCorrect,
}: {
  document: RequiredDocument;
  request: PracticeDocumentRequest;
  onClose: () => void;
  onCorrect: (requestId: number, clientText: string) => Promise<unknown>;
}) {
  const current = document.description ?? "";
  const [text, setText] = useState(current);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const trimmed = text.trim();
  const canSave = !!trimmed && trimmed !== current.trim() && !sending;

  const save = async () => {
    if (!canSave) return;
    setSending(true);
    setError(null);
    try {
      await onCorrect(request.id, trimmed);
    } catch (err) {
      setError(correctionErrorMessage(err));
      setSending(false);
      return;
    }
    setSending(false);
    toast.success("Text corrected");
    onClose();
  };

  return (
    <Dialog open onOpenChange={(open) => !open && !sending && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Correct the text for the client</DialogTitle>
        </DialogHeader>
        <div className="space-y-4">
          <div className="text-sm text-muted-foreground space-y-1">
            <p>
              The client sees the new text in the portal at once; nothing is
              sent to them. The reviewers are not emailed again.
            </p>
            {request.state === "added_to_card" && (
              <p>
                The service card keeps its own text: only this practice changes.
              </p>
            )}
          </div>
          <div>
            <Label htmlFor="correct-client-text">What the client reads</Label>
            <Textarea
              id="correct-client-text"
              value={text}
              onChange={(e) => setText(e.target.value)}
              rows={4}
              maxLength={2000}
            />
          </div>
          {error && (
            <p role="alert" className="text-sm text-[var(--state-danger)]">
              {error}
            </p>
          )}
          <div className="flex gap-2 justify-end">
            <Button variant="outline" onClick={onClose} disabled={sending}>
              Cancel
            </Button>
            <Button onClick={() => void save()} disabled={!canSave}>
              Save text
            </Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}

// Document Review Modal
function DocumentReviewModal({
  document,
  isOpen,
  onClose,
  onUpdate,
  isLoading,
  opener,
}: {
  document: RequiredDocument | null;
  isOpen: boolean;
  onClose: () => void;
  onUpdate: (docId: number, data: RequiredDocumentUpdate) => Promise<void>;
  isLoading: boolean;
  /** The control that opened the dialog: the focus returns to it on close, while it is drawn. */
  opener: React.RefObject<HTMLElement | null>;
}) {
  const [status, setStatus] = useState<DocumentStatus>(
    document?.status ?? "pending",
  );
  const [notes, setNotes] = useState(document?.team_member_notes ?? "");

  const handleOpenChange = (open: boolean) => {
    if (!open) onClose();
  };

  const handleSubmit = async () => {
    if (!document) return;
    // The slot may have changed while the dialog was open: only what the person
    // changed is sent, so an untouched field never writes the old value over the new.
    const data: RequiredDocumentUpdate = {};
    if (status !== document.status) data.status = status;
    if (notes !== (document.team_member_notes ?? ""))
      data.team_member_notes = notes;
    if (Object.keys(data).length === 0) {
      onClose();
      return;
    }
    try {
      await onUpdate(document.id, data);
    } catch (err) {
      // The dialog stays open with the person's choices; one toast says it.
      toast.error(
        err instanceof ApiError && err.detail
          ? err.detail
          : "The review was not saved. Try again.",
      );
      return;
    }
    onClose();
  };

  if (!document) return null;

  return (
    <Dialog open={isOpen} onOpenChange={handleOpenChange}>
      <DialogContent
        className="sm:max-w-md"
        onCloseAutoFocus={(event) => {
          const control = opener.current;
          if (!control?.isConnected) return;
          event.preventDefault();
          control.focus();
        }}
      >
        <DialogHeader>
          <DialogTitle>Review Document</DialogTitle>
        </DialogHeader>
        <div className="space-y-4">
          <div className="p-3 bg-muted rounded-lg">
            <p className="font-medium">{document.document_label}</p>
            <p className="text-sm text-muted-foreground">
              {document.document_type}
            </p>
            {document.client_notes && (
              <p className="text-sm mt-2">
                <strong>Client notes:</strong> {document.client_notes}
              </p>
            )}
            {!document.uploaded_by_client && (
              <p className="text-sm mt-2 text-muted-foreground">
                Not uploaded through this slot. Mark it Verified only after
                checking the file in the client&apos;s Documents.
              </p>
            )}
          </div>

          <div>
            <Label>Status</Label>
            <Select
              value={status}
              onValueChange={(v) => setStatus(v as DocumentStatus)}
            >
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="pending">Pending</SelectItem>
                <SelectItem value="uploaded">Uploaded</SelectItem>
                <SelectItem value="verified">Verified</SelectItem>
                <SelectItem value="rejected">Rejected</SelectItem>
              </SelectContent>
            </Select>
          </div>

          <div>
            <Label>Team Notes</Label>
            <Textarea
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Add notes for the team..."
              rows={3}
            />
          </div>

          <div className="flex gap-2 justify-end">
            <Button variant="outline" onClick={onClose} disabled={isLoading}>
              Cancel
            </Button>
            <Button onClick={handleSubmit} disabled={isLoading}>
              {isLoading ? "Saving..." : "Save Review"}
            </Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}

// Main Component
export function RequiredDocumentsCard({
  practiceId,
  readOnly = false,
  onDocumentsChanged,
  onSituationAnswered,
  staffUpload = false,
  cockpit = false,
  clientName,
  portalHidden = false,
  refreshToken,
  noCard = false,
}: RequiredDocumentsCardProps) {
  const {
    documents,
    isLoading,
    error,
    stats,
    requestDocument,
    updateDocument,
    deleteDocument,
    uploadClientDocument,
    requestsBySlot,
    correctRequestText: correctRequestTextOrAbsent,
    cardOffers: cardOffersOrAbsent,
    addCardDocument: addCardDocumentOrAbsent,
    reuseProposals: reuseProposalsOrAbsent,
    confirmReuse: confirmReuseOrAbsent,
    declineReuse: declineReuseOrAbsent,
    companyProposals: companyProposalsOrAbsent,
    companyConfirmed: companyConfirmedOrAbsent,
    confirmCompanyReuse: confirmCompanyReuseOrAbsent,
    declineCompanyReuse: declineCompanyReuseOrAbsent,
    waitingSlots: waitingSlotsOrAbsent,
    situationQuestions: situationQuestionsOrAbsent,
    answerSituation: answerSituationOrAbsent,
    refetch,
    refreshQuietly: refreshQuietlyOrAbsent,
  } = useRequiredDocuments({
    practiceId,
    onDocumentsChanged,
    onSituationAnswered,
  });
  // A test may mock the hook with its base shape: absent means no states and no button.
  const requestStates = requestsBySlot ?? {};
  const correctRequestText = correctRequestTextOrAbsent as
    typeof correctRequestTextOrAbsent | undefined;
  const cardOffers = cardOffersOrAbsent ?? NO_OFFERS;
  const addCardDocument = addCardDocumentOrAbsent as
    typeof addCardDocumentOrAbsent | undefined;
  const refreshQuietly = refreshQuietlyOrAbsent as
    typeof refreshQuietlyOrAbsent | undefined;
  const situationQuestions = situationQuestionsOrAbsent ?? NO_QUESTIONS;
  const answerSituation = answerSituationOrAbsent as
    typeof answerSituationOrAbsent | undefined;
  const reuseProposals = reuseProposalsOrAbsent ?? NO_REUSE_PROPOSALS;
  const confirmReuse = confirmReuseOrAbsent as
    typeof confirmReuseOrAbsent | undefined;
  const declineReuse = declineReuseOrAbsent as
    typeof declineReuseOrAbsent | undefined;
  const companyProposals = companyProposalsOrAbsent ?? NO_COMPANY_PROPOSALS;
  const companyConfirmed = companyConfirmedOrAbsent ?? NO_COMPANY_CONFIRMED;
  const confirmCompanyReuse = confirmCompanyReuseOrAbsent as
    typeof confirmCompanyReuseOrAbsent | undefined;
  const declineCompanyReuse = declineCompanyReuseOrAbsent as
    typeof declineCompanyReuseOrAbsent | undefined;
  const waitingSlots = waitingSlotsOrAbsent ?? NO_WAITING_SLOTS;
  const [decidingSlot, setDecidingSlot] = useState<number | null>(null);
  const [decision, setDecision] = useState<"confirm" | "decline" | null>(null);
  const reuseBusy = useRef(false);
  // One decision at a time. Every 409 means the line is stale: the rows and the
  // proposals are read again. Nothing is retried by itself.
  const decideReuse = async (
    proposal: ReuseProposal,
    choice: "confirm" | "decline",
  ) => {
    if (reuseBusy.current || !confirmReuse || !declineReuse) return;
    reuseBusy.current = true;
    setDecidingSlot(proposal.slot_id);
    setDecision(choice);
    try {
      if (choice === "confirm") {
        await confirmReuse(proposal);
        toast.success(
          `${proposal.document_label}: verified with the paper already on file`,
        );
      } else await declineReuse(proposal);
    } catch (err) {
      toast.error(reuseErrorMessage(err));
      if (err instanceof ApiError && err.status === 409)
        await refreshQuietly?.();
    } finally {
      reuseBusy.current = false;
      setDecidingSlot(null);
      setDecision(null);
    }
  };
  // The same one-at-a-time rule and the same wording of failures, for the company papers.
  const decideCompany = async (
    group: CompanyProposalGroup,
    paper: number,
    choice: "confirm" | "decline",
  ) => {
    if (reuseBusy.current || !confirmCompanyReuse || !declineCompanyReuse)
      return;
    reuseBusy.current = true;
    setDecidingSlot(group.slot_id);
    setDecision(choice);
    try {
      if (choice === "confirm") {
        await confirmCompanyReuse(group, paper);
        toast.success(
          `${group.label}: verified with the paper on the company file`,
        );
      } else await declineCompanyReuse(group, paper);
    } catch (err) {
      toast.error(reuseErrorMessage(err));
      if (err instanceof ApiError && err.status === 409)
        await refreshQuietly?.();
    } finally {
      reuseBusy.current = false;
      setDecidingSlot(null);
      setDecision(null);
    }
  };
  // A change made outside the card (the subject company) reads the documents again, quietly:
  // no spinner, no remount. The value the card first sees reads nothing.
  const seenToken = useRef(refreshToken);
  useEffect(() => {
    if (refreshToken === seenToken.current) return;
    seenToken.current = refreshToken;
    void refreshQuietly?.();
  }, [refreshToken, refreshQuietly]);
  // A proposal is drawn on the row of its slot, and only while that row is pending.
  // Without one, a pending slot whose paper comes out of another practice of the case
  // names that practice: a proposed paper is checked before anything is waited for.
  const slotLine = (doc: RequiredDocument) => {
    if (doc.status === "verified") {
      const filled = companyConfirmed.find((c) => c.slot_id === doc.id);
      return filled ? (
        <CompanyConfirmedLine slot={filled} cockpit={cockpit} />
      ) : null;
    }
    if (doc.status !== "pending") return null;
    const proposal = reuseProposals.find((p) => p.slot_id === doc.id);
    if (proposal)
      return (
        <ReuseProposalLine
          proposal={proposal}
          cockpit={cockpit}
          canDecide={!readOnly && !!confirmReuse && !!declineReuse}
          decidingSlot={decidingSlot}
          decision={decision}
          onDecision={decideReuse}
        />
      );
    const company = companyProposals.find((g) => g.slot_id === doc.id);
    if (company)
      return (
        <CompanyProposalLine
          group={company}
          cockpit={cockpit}
          canDecide={
            !readOnly && !!confirmCompanyReuse && !!declineCompanyReuse
          }
          decidingSlot={decidingSlot}
          decision={decision}
          onDecision={decideCompany}
        />
      );
    const waiting = waitingSlots.find((s) => s.slot_id === doc.id);
    return waiting ? <ComesFromLine slot={waiting} cockpit={cockpit} /> : null;
  };
  const offerButtons = useRef(new Map<string, HTMLButtonElement>());
  const focusPlan = useRef<FocusPlan | null>(null);
  const [addingOffer, setAddingOffer] = useState<string | null>(null);
  const addDocumentButton = useRef<HTMLButtonElement>(null);
  const offersBlock = (look: boolean) =>
    !readOnly && addCardDocument && cardOffers.length > 0 ? (
      <CardOffers
        offers={cardOffers}
        onAdd={addCardDocument}
        onStale={() => (refreshQuietly ? refreshQuietly(true) : refetch())}
        cockpit={look}
        buttons={offerButtons}
        focusPlan={focusPlan}
        adding={addingOffer}
        setAdding={setAddingOffer}
      />
    ) : null;
  const caseBlock = (look: boolean) =>
    !readOnly && answerSituation ? (
      <CaseQuestions
        key={practiceId}
        practiceId={practiceId}
        questions={situationQuestions}
        onAnswer={answerSituation}
        onStale={() => (refreshQuietly ? refreshQuietly(true) : refetch())}
        cockpit={look}
      />
    ) : null;

  const [showAddModal, setShowAddModal] = useState(false);
  const [reviewDoc, setReviewDoc] = useState<RequiredDocument | null>(null);
  // The control that opened the review dialog: the focus returns to it on close.
  const reviewOpener = useRef<HTMLElement | null>(null);
  const openReview = (doc: RequiredDocument, control: HTMLElement) => {
    reviewOpener.current = control;
    setReviewDoc(doc);
  };
  const [correctDoc, setCorrectDoc] = useState<RequiredDocument | null>(null);
  const [processingId, setProcessingId] = useState<number | null>(null);
  const [uploadingId, setUploadingId] = useState<number | null>(null);
  const uploadBusy = useRef(false);
  useEffect(() => {
    const plan = focusPlan.current;
    // The add still runs: this effect may even belong to a commit before the click
    if (!plan || addingOffer !== null) return;
    const active = document.activeElement;
    const onBody = !active || active === document.body;
    // The plan lives until its row has left the block (or the add was refused):
    // the focus moves only if the consultant has not put it somewhere else
    if (!cardOffers.some((o) => o.document_type === plan.gone)) {
      focusPlan.current = null;
      const next = plan.candidates
        .map((type) => offerButtons.current.get(type))
        .find((button) => button);
      if (onBody) (next ?? addDocumentButton.current)?.focus();
    } else if (plan.refused) {
      focusPlan.current = null;
      if (onBody) offerButtons.current.get(plan.gone)?.focus();
    }
  }, [cardOffers, addingOffer]);
  const uploadTarget = useRef<RequiredDocument | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const canUpload = staffUpload && !readOnly;

  const attach = async (doc: RequiredDocument, file: File) => {
    if (uploadBusy.current) return;
    if (
      !file.size ||
      file.size > BASE64_UPLOAD_MAX_BYTES ||
      !isAllowedUploadMime(file.type)
    ) {
      toast.error(
        `Choose a PDF, JPG, PNG or DOCX file up to ${BASE64_UPLOAD_MAX_LABEL}.`,
      );
      return;
    }
    uploadBusy.current = true;
    setUploadingId(doc.id);
    try {
      let encoded: string;
      try {
        encoded = await fileToBase64(file);
      } catch {
        toast.error("The file could not be read. Choose it again.");
        return;
      }
      try {
        await uploadClientDocument({
          required_doc_id: doc.id,
          file: encoded,
          file_name: file.name,
        });
      } catch (err) {
        toast.error(
          err instanceof ApiError && err.detail
            ? err.detail
            : "The upload did not go through. Try again.",
        );
        return;
      }
      toast.success(`${doc.document_label} uploaded.`);
    } finally {
      uploadBusy.current = false;
      setUploadingId(null);
    }
  };

  const handleDelete = (docId: number) => {
    toast("Remove this document requirement?", {
      action: {
        label: "Remove",
        onClick: async () => {
          setProcessingId(docId);
          try {
            await deleteDocument(docId);
          } catch {
            toast.error("Failed to delete document");
          } finally {
            setProcessingId(null);
          }
        },
      },
      cancel: { label: "Cancel", onClick: () => toast.dismiss() },
    });
  };

  if (cockpit) {
    const required = documents.filter((d) => d.is_required);
    const ready = required.filter(
      (d) => d.status === "uploaded" || d.status === "verified",
    ).length;
    const hasRows = documents.length > 0;
    const name = clientName?.trim() || undefined;
    const who = name ?? "The client";
    return (
      <section className={styles.card} data-testid="practice-documents-card">
        <header className={styles.head}>
          <div>
            <h2 className={styles.title}>Documents</h2>
            <p className={styles.subtitle}>
              {noCard
                ? NO_CARD_SENTENCE
                : name
                  ? `What this practice needs, and what we already hold for ${name}`
                  : "What this practice needs, and what we already hold"}
            </p>
          </div>
          {!error && required.length > 0 && (
            <span
              className={styles.pill}
              data-testid="documents-ready-pill"
              data-state={ready === required.length ? "done" : "advisory"}
            >
              {`${ready} of ${required.length} ready`}
            </span>
          )}
        </header>

        {caseBlock(true)}

        {hasRows ? (
          <div className={styles.list}>
            {documents.map((doc, index) => {
              const request = requestStates[doc.id];
              return (
                <div
                  key={doc.id}
                  className={styles.row}
                  data-testid="document-row"
                  data-state={doc.status}
                >
                  <span
                    className={styles.square}
                    data-testid="document-square"
                    data-state={doc.status}
                  >
                    {index + 1}
                  </span>
                  <div className={styles.text}>
                    <span className={styles.label}>
                      {doc.document_label}
                      {!doc.is_required && (
                        <span className={styles.optional}>Optional</span>
                      )}
                    </span>
                    {doc.description && (
                      <p className={styles.description}>{doc.description}</p>
                    )}
                    {request && (
                      <p className={styles.added}>
                        {`Added by ${nameOf(request.requested_by)} · ${shortDate(
                          request.requested_at,
                        )} · ${REQUEST_STATE_TEXT[request.state] ?? ""}`}
                      </p>
                    )}
                  </div>
                  <div className={styles.actions}>
                    <span
                      className={styles.status}
                      data-testid="document-status"
                      data-state={doc.status}
                    >
                      {COCKPIT_STATUS_TEXT[doc.status]}
                    </span>
                    {canUpload && UPLOADABLE_STATUSES.includes(doc.status) && (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={uploadingId !== null}
                        aria-label={`${
                          uploadingId === doc.id ? "Uploading" : "Upload"
                        } ${doc.document_label}`}
                        onClick={() => {
                          uploadTarget.current = doc;
                          fileInput.current?.click();
                        }}
                      >
                        {uploadingId === doc.id ? "Uploading…" : "Upload"}
                      </Button>
                    )}
                    {!readOnly && doc.status === "uploaded" && (
                      <Button
                        size="sm"
                        aria-label={`Review ${doc.document_label}`}
                        onClick={(event) =>
                          openReview(doc, event.currentTarget)
                        }
                      >
                        Review
                      </Button>
                    )}
                    {!readOnly && (
                      <div className={styles.quiet}>
                        {request &&
                          correctRequestText &&
                          CORRECTABLE_STATUSES.includes(doc.status) && (
                            <Button
                              size="icon"
                              variant="ghost"
                              onClick={() => setCorrectDoc(doc)}
                              aria-label="Correct the text for the client"
                              title="Correct the text for the client"
                            >
                              <Pencil className={styles.icon} />
                            </Button>
                          )}
                        <Button
                          size="icon"
                          variant="ghost"
                          onClick={(event) =>
                            openReview(doc, event.currentTarget)
                          }
                          aria-label={
                            doc.uploaded_by_client
                              ? "Review document"
                              : "Update status"
                          }
                          title={
                            doc.uploaded_by_client
                              ? "Review document"
                              : "Update status"
                          }
                        >
                          <Eye className={styles.icon} />
                        </Button>
                        <Button
                          size="icon"
                          variant="ghost"
                          onClick={() => handleDelete(doc.id)}
                          disabled={processingId === doc.id}
                          aria-label="Delete document"
                        >
                          <Trash2 className={styles.icon} />
                        </Button>
                      </div>
                    )}
                  </div>
                  {slotLine(doc)}
                </div>
              );
            })}
          </div>
        ) : (
          <p className={styles.note}>
            {error
              ? "The documents could not be loaded."
              : isLoading
                ? "Loading documents…"
                : "No documents asked yet."}
          </p>
        )}
        {error && hasRows && (
          <p className={styles.stale}>
            This list may be out of date. Reload the page.
          </p>
        )}

        {offersBlock(true)}

        <footer className={styles.foot}>
          {!readOnly && (
            <Button
              ref={addDocumentButton}
              variant="outline"
              size="sm"
              onClick={() => setShowAddModal(true)}
            >
              + Add a document
            </Button>
          )}
          {hasRows && !portalHidden && !error && (
            <p className={styles.portal}>
              {`${who} sees these same lines in the portal, in the client's wording.`}
            </p>
          )}
        </footer>

        {canUpload && (
          <input
            ref={fileInput}
            type="file"
            className={styles.visuallyHidden}
            tabIndex={-1}
            aria-hidden="true"
            accept={UPLOAD_ACCEPT}
            onChange={(event) => {
              const file = event.currentTarget.files?.[0];
              event.currentTarget.value = "";
              const target = uploadTarget.current;
              uploadTarget.current = null;
              if (file && target) void attach(target, file);
            }}
          />
        )}

        <AddDocumentModal
          isOpen={showAddModal}
          onClose={() => setShowAddModal(false)}
          onRequest={requestDocument}
          isLoading={isLoading}
        />

        {correctDoc && requestStates[correctDoc.id] && correctRequestText && (
          <CorrectTextDialog
            key={correctDoc.id}
            document={
              documents.find((d) => d.id === correctDoc.id) ?? correctDoc
            }
            request={requestStates[correctDoc.id]}
            onClose={() => setCorrectDoc(null)}
            onCorrect={correctRequestText}
          />
        )}

        <DocumentReviewModal
          key={reviewDoc?.id}
          document={reviewDoc}
          isOpen={!!reviewDoc}
          onClose={() => setReviewDoc(null)}
          onUpdate={updateDocument}
          isLoading={isLoading}
          opener={reviewOpener}
        />
      </section>
    );
  }

  return (
    <div className="bg-card rounded-xl border shadow-sm">
      {/* Header */}
      <div className="p-4 border-b">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <FileCheck className="w-5 h-5 text-[var(--accent)]" />
            <h3 className="font-semibold">Required Documents</h3>
            <Badge variant="secondary" className="ml-2">
              {stats.verified}/{stats.total}
            </Badge>
          </div>
          {!readOnly && (
            <Button
              ref={addDocumentButton}
              size="sm"
              onClick={() => setShowAddModal(true)}
            >
              <Plus className="w-4 h-4 mr-1" />
              Add
            </Button>
          )}
        </div>
        {noCard && (
          <p
            className="mt-1 text-xs text-muted-foreground"
            data-testid="no-card-sentence"
          >
            {NO_CARD_SENTENCE}
          </p>
        )}

        {/* Progress Bar */}
        {stats.total > 0 && (
          <div className="mt-3">
            <div className="flex justify-between text-xs text-muted-foreground mb-1">
              <span>Completion</span>
              <span>{stats.completionPercentage}%</span>
            </div>
            <div className="h-2 bg-muted rounded-full overflow-hidden">
              <div
                className="h-full bg-[var(--accent)] transition-all"
                style={{ width: `${stats.completionPercentage}%` }}
              />
            </div>
          </div>
        )}
      </div>

      {caseBlock(false)}

      {/* Document List */}
      <div className="divide-y">
        {isLoading ? (
          <div className="p-8 text-center text-muted-foreground">
            <div className="animate-spin w-6 h-6 border-2 border-[var(--accent)] border-t-transparent rounded-full mx-auto mb-2" />
            Loading documents...
          </div>
        ) : documents.length === 0 ? (
          <div className="p-8 text-center text-muted-foreground">
            <FileText className="w-12 h-12 mx-auto mb-3 opacity-30" />
            <p>No required documents set</p>
            {!readOnly && (
              <>
                <p className="text-sm">
                  Add documents that the client needs to provide
                </p>
                <Button
                  variant="outline"
                  size="sm"
                  className="mt-4"
                  onClick={() => setShowAddModal(true)}
                >
                  <Plus className="w-4 h-4 mr-1" />
                  Add First Document
                </Button>
              </>
            )}
          </div>
        ) : (
          documents.map((doc) => {
            const request = requestStates[doc.id];
            return (
              <div
                key={doc.id}
                className={`p-3 hover:bg-muted/50 transition-colors ${
                  doc.is_required
                    ? "border-l-2 border-l-[var(--state-warning)]"
                    : ""
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="font-medium truncate">
                        {doc.document_label}
                      </span>
                      {doc.is_required && (
                        <Badge
                          variant="secondary"
                          className="text-[10px] bg-[color-mix(in_srgb,var(--state-warning)_10%,transparent)] text-[var(--state-warning)]"
                        >
                          Required
                        </Badge>
                      )}
                    </div>
                    {doc.description && (
                      <p className="text-xs text-muted-foreground truncate">
                        {doc.description}
                      </p>
                    )}
                    <div className="flex items-center gap-2 mt-1">
                      <StatusBadge status={doc.status} />
                      {doc.uploaded_by_client && (
                        <span className="text-xs text-[var(--state-success)] flex items-center gap-1">
                          <CheckCircle className="w-3 h-3" />
                          Uploaded
                        </span>
                      )}
                    </div>
                    {request && (
                      <p className="text-xs text-muted-foreground mt-1">
                        {`Added by ${nameOf(request.requested_by)} · ${shortDate(
                          request.requested_at,
                        )} · ${REQUEST_STATE_TEXT[request.state] ?? ""}`}
                      </p>
                    )}
                  </div>

                  {!readOnly && (
                    <div className="flex items-center gap-1">
                      {canUpload &&
                        UPLOADABLE_STATUSES.includes(doc.status) && (
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={uploadingId !== null}
                            aria-label={`${
                              uploadingId === doc.id ? "Uploading" : "Upload"
                            } ${doc.document_label}`}
                            onClick={() => {
                              uploadTarget.current = doc;
                              fileInput.current?.click();
                            }}
                          >
                            {uploadingId === doc.id ? "Uploading…" : "Upload"}
                          </Button>
                        )}
                      {request &&
                        correctRequestText &&
                        CORRECTABLE_STATUSES.includes(doc.status) && (
                          <Button
                            size="icon"
                            variant="ghost"
                            className="h-8 w-8"
                            onClick={() => setCorrectDoc(doc)}
                            aria-label="Correct the text for the client"
                            title="Correct the text for the client"
                          >
                            <Pencil className="w-4 h-4" />
                          </Button>
                        )}
                      {/* Every slot gets the status action: a document can reach
                      the team through the Vault, WhatsApp or email, not only
                      through this slot's upload button. */}
                      <Button
                        size="icon"
                        variant="ghost"
                        className="h-8 w-8"
                        onClick={(event) =>
                          openReview(doc, event.currentTarget)
                        }
                        aria-label={
                          doc.uploaded_by_client
                            ? "Review document"
                            : "Update status"
                        }
                        title={
                          doc.uploaded_by_client
                            ? "Review document"
                            : "Update status"
                        }
                      >
                        <Eye className="w-4 h-4" />
                      </Button>
                      <Button
                        size="icon"
                        variant="ghost"
                        className="h-8 w-8 text-destructive hover:text-destructive"
                        onClick={() => handleDelete(doc.id)}
                        disabled={processingId === doc.id}
                        aria-label="Delete document"
                      >
                        <Trash2 className="w-4 h-4" />
                      </Button>
                    </div>
                  )}
                </div>
                {slotLine(doc)}
              </div>
            );
          })
        )}
      </div>

      {offersBlock(false)}

      {canUpload && (
        <input
          ref={fileInput}
          type="file"
          className="sr-only"
          tabIndex={-1}
          aria-hidden="true"
          accept={UPLOAD_ACCEPT}
          onChange={(event) => {
            const file = event.currentTarget.files?.[0];
            event.currentTarget.value = "";
            const target = uploadTarget.current;
            uploadTarget.current = null;
            if (file && target) void attach(target, file);
          }}
        />
      )}

      {/* Modals */}
      <AddDocumentModal
        isOpen={showAddModal}
        onClose={() => setShowAddModal(false)}
        onRequest={requestDocument}
        isLoading={isLoading}
      />

      {correctDoc && requestStates[correctDoc.id] && correctRequestText && (
        <CorrectTextDialog
          key={correctDoc.id}
          document={documents.find((d) => d.id === correctDoc.id) ?? correctDoc}
          request={requestStates[correctDoc.id]}
          onClose={() => setCorrectDoc(null)}
          onCorrect={correctRequestText}
        />
      )}

      <DocumentReviewModal
        key={reviewDoc?.id}
        document={reviewDoc}
        isOpen={!!reviewDoc}
        onClose={() => setReviewDoc(null)}
        onUpdate={updateDocument}
        isLoading={isLoading}
        opener={reviewOpener}
      />
    </div>
  );
}
