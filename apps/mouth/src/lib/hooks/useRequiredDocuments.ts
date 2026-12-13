"use client";

/**
 * Required Documents Hook
 *
 * Manages required documents for practice workflows with optimized caching
 * and TypeScript safety.
 *
 * @ai_onboarding - Strict TypeScript, useMemo for stats, proper error handling
 */

import { useState, useCallback, useEffect, useMemo, useRef } from "react";
import { api } from "@/lib/api";
import {
  RequiredDocument,
  RequiredDocumentCreate,
  RequiredDocumentUpdate,
  DocumentRequestCreate,
  DocumentRequestResult,
  DocumentRequestTextCorrection,
  CardDocumentOffer,
  CardDocumentsResult,
  CompanyConfirmedSlot,
  CompanyPaperOption,
  CompanyProposalGroup,
  ReuseProposal,
  ReuseProposalsResult,
  ReuseSource,
  WaitingSlot,
  WaitsForResult,
  SituationAnswerResult,
  SituationQuestion,
  SituationResult,
  PracticeDocumentRequest,
  ClientDocumentUpload,
  ClientRequiredDocument,
} from "@/lib/types/required-documents";

const OFFER_PROVIDERS = ["client", "us", "sponsor"];

function isCardOffer(entry: unknown): entry is CardDocumentOffer {
  if (typeof entry !== "object" || entry === null) return false;
  const offer = entry as Record<string, unknown>;
  return (
    typeof offer.document_type === "string" &&
    offer.document_type !== "" &&
    typeof offer.label === "string" &&
    offer.label !== "" &&
    typeof offer.client_text === "string" &&
    (offer.condition_text === null ||
      typeof offer.condition_text === "string") &&
    typeof offer.provider === "string" &&
    OFFER_PROVIDERS.includes(offer.provider)
  );
}

/** The offers of a body, or none: one invalid entry invalidates the whole body. */
function parseCardOffers(result: CardDocumentsResult | undefined) {
  if (result?.available !== true || !Array.isArray(result.documents)) return [];
  if (!result.documents.every(isCardOffer)) return [];
  const keys = new Set(result.documents.map((d) => d.document_type));
  return keys.size === result.documents.length ? result.documents : [];
}

const REUSE_SOURCES: readonly ReuseSource[] = [
  "case",
  "whatsapp",
  "drive",
  "intake",
];

function isReuseProposal(entry: unknown): entry is ReuseProposal {
  if (!isPlainObject(entry)) return false;
  const positiveInteger = (value: unknown) =>
    typeof value === "number" && Number.isInteger(value) && value > 0;
  const fromCase = entry.source === "case";
  const fromIntake =
    REUSE_SOURCES.includes(entry.source as ReuseSource) && !fromCase;
  return (
    positiveInteger(entry.slot_id) &&
    (fromCase
      ? positiveInteger(entry.from_practice_id)
      : fromIntake &&
        entry.from_practice_id === 0 &&
        positiveInteger(entry.document_id)) &&
    isNonEmptyString(entry.document_type) &&
    isNonEmptyString(entry.document_label) &&
    (entry.from_service === null || typeof entry.from_service === "string") &&
    (entry.file_name === null || typeof entry.file_name === "string") &&
    (entry.document_id === null || positiveInteger(entry.document_id))
  );
}

/** The proposals of a body, or none if any entry is invalid. */
function parseReuseProposals(
  result: ReuseProposalsResult | undefined,
): ReuseProposal[] {
  if (result?.available !== true || !Array.isArray(result.proposals)) return [];
  // A backend from before intake proposals sends no source: all its proposals come from the case.
  const proposals: unknown[] = result.proposals.map((p: unknown) =>
    isPlainObject(p) && p.source === undefined
      ? { ...p, source: "case" as const }
      : p,
  );
  if (!proposals.every(isReuseProposal)) return [];
  return new Set(proposals.map((p) => p.slot_id)).size === proposals.length
    ? proposals
    : [];
}

const NO_PROPOSALS: ReuseProposal[] = [];
const NO_COMPANY_PROPOSALS: CompanyProposalGroup[] = [];
const NO_COMPANY_CONFIRMED: CompanyConfirmedSlot[] = [];

function positiveInteger(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value) && value > 0;
}

function isCompanyPaperOption(entry: unknown): entry is CompanyPaperOption {
  if (!isPlainObject(entry)) return false;
  return (
    positiveInteger(entry.company_document_id) &&
    isNonEmptyString(entry.company_document_type) &&
    (entry.file_name === null || typeof entry.file_name === "string") &&
    (entry.fiscal_year === null || Number.isInteger(entry.fiscal_year)) &&
    (entry.expiry_date === null || typeof entry.expiry_date === "string")
  );
}

function isCompanyProposalGroup(entry: unknown): entry is CompanyProposalGroup {
  if (!isPlainObject(entry)) return false;
  const { options, amendments } = entry;
  if (!Array.isArray(options) || !Array.isArray(amendments)) return false;
  return (
    positiveInteger(entry.slot_id) &&
    isNonEmptyString(entry.document_type) &&
    isNonEmptyString(entry.label) &&
    positiveInteger(entry.company_id) &&
    options.length > 0 &&
    options.every(isCompanyPaperOption) &&
    new Set(options.map((o) => o.company_document_id)).size ===
      options.length &&
    positiveInteger(entry.total) &&
    entry.total >= options.length &&
    amendments.every(isCompanyPaperOption)
  );
}

/** The company proposals of a body: none if the key is absent, any entry is bad or a slot repeats. */
function parseCompanyProposals(
  result: ReuseProposalsResult | undefined,
): CompanyProposalGroup[] {
  const list: unknown = result?.company_proposals;
  if (result?.available !== true || !Array.isArray(list))
    return NO_COMPANY_PROPOSALS;
  if (!list.every(isCompanyProposalGroup)) return NO_COMPANY_PROPOSALS;
  return new Set(list.map((g) => g.slot_id)).size === list.length
    ? list
    : NO_COMPANY_PROPOSALS;
}

function isCompanyConfirmed(entry: unknown): entry is CompanyConfirmedSlot {
  if (!isPlainObject(entry)) return false;
  return (
    positiveInteger(entry.slot_id) &&
    isNonEmptyString(entry.document_type) &&
    (entry.company_document_type === null ||
      typeof entry.company_document_type === "string") &&
    (entry.file_name === null || typeof entry.file_name === "string") &&
    typeof entry.removed === "boolean"
  );
}

/** The slots filled from the company file: none if the key is absent, any entry is bad or a slot repeats. */
function parseCompanyConfirmed(
  result: ReuseProposalsResult | undefined,
): CompanyConfirmedSlot[] {
  // Not gated on `available`: a closed practice answers false and still names the papers
  // that filled its slots
  const list: unknown = result?.company_confirmed;
  if (!Array.isArray(list)) return NO_COMPANY_CONFIRMED;
  if (!list.every(isCompanyConfirmed)) return NO_COMPANY_CONFIRMED;
  return new Set(list.map((c) => c.slot_id)).size === list.length
    ? list
    : NO_COMPANY_CONFIRMED;
}

/** True when the body carried the company keys, even empty: only then is the company side known. */
function carriesCompanyKeys(result: unknown): boolean {
  return (
    isPlainObject(result) &&
    (result.company_proposals !== undefined ||
      result.company_confirmed !== undefined)
  );
}

function isWaitingSlot(entry: unknown): entry is WaitingSlot {
  if (!isPlainObject(entry)) return false;
  const positiveInteger = (value: unknown) =>
    typeof value === "number" && Number.isInteger(value) && value > 0;
  const nameOrNull = (value: unknown) =>
    value === null || typeof value === "string";
  return (
    positiveInteger(entry.slot_id) &&
    positiveInteger(entry.from_practice_id) &&
    nameOrNull(entry.from_service) &&
    nameOrNull(entry.from_person) &&
    typeof entry.from_is_client === "boolean"
  );
}

/** The waiting slots of a body, or none if any entry is invalid or a slot repeats. */
function parseWaitingSlots(result: WaitsForResult | undefined): WaitingSlot[] {
  if (result?.available !== true || !Array.isArray(result.slots)) return [];
  if (!result.slots.every(isWaitingSlot)) return [];
  return new Set(result.slots.map((s) => s.slot_id)).size ===
    result.slots.length
    ? result.slots
    : [];
}

const NO_WAITS: WaitingSlot[] = [];

/** What a writer says when it is called after the hook moved to another practice. */
const PRACTICE_CHANGED = "The practice changed";

const NO_QUESTIONS: SituationQuestion[] = [];
const SITUATION_SOURCES = ["proposed", "confirmed"];

function isNonEmptyString(value: unknown): value is string {
  return typeof value === "string" && value !== "";
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isSituationAddRow(entry: unknown): boolean {
  if (!isPlainObject(entry)) return false;
  return (
    isNonEmptyString(entry.document_type) &&
    isNonEmptyString(entry.label) &&
    Array.isArray(entry.also_needs) &&
    entry.also_needs.every(isNonEmptyString)
  );
}

function isSituationQuestion(entry: unknown): entry is SituationQuestion {
  if (!isPlainObject(entry)) return false;
  if (
    !isNonEmptyString(entry.key) ||
    !isNonEmptyString(entry.question) ||
    typeof entry.fact_of !== "string"
  )
    return false;
  if (
    !Array.isArray(entry.answers) ||
    entry.answers.length === 0 ||
    !entry.answers.every(
      (answer) =>
        isPlainObject(answer) &&
        isNonEmptyString(answer.value) &&
        isNonEmptyString(answer.label),
    )
  )
    return false;
  const values = (entry.answers as { value: string }[]).map(
    (answer) => answer.value,
  );
  if (entry.value !== null && typeof entry.value !== "string") return false;
  if (
    entry.source !== null &&
    !(
      typeof entry.source === "string" &&
      SITUATION_SOURCES.includes(entry.source)
    )
  )
    return false;
  const adds = entry.adds;
  if (!isPlainObject(adds)) return false;
  // Every declared answer has its list, and every list is made of well-formed rows
  if (!values.every((value) => Array.isArray(adds[value]))) return false;
  return Object.values(adds).every(
    (rows) => Array.isArray(rows) && rows.every(isSituationAddRow),
  );
}

/** The questions of a body, or none: one invalid entry invalidates the whole body. */
function parseSituation(result: SituationResult | undefined) {
  if (result?.available !== true || !Array.isArray(result.questions)) return [];
  if (!result.questions.every(isSituationQuestion)) return [];
  const keys = new Set(result.questions.map((q) => q.key));
  if (keys.size !== result.questions.length) return [];
  // The schema permits a repeated answer value: it is shown once, the first one wins
  return result.questions.map((question) => {
    const seen = new Set<string>();
    const answers = question.answers.filter((answer) => {
      if (seen.has(answer.value)) return false;
      seen.add(answer.value);
      return true;
    });
    return answers.length === question.answers.length
      ? question
      : { ...question, answers };
  });
}

interface UseRequiredDocumentsOptions {
  practiceId?: number;
  clientId?: number;
  onDocumentsChanged?: () => void;
  /** Called once each time the backend accepted an answer about the case. */
  onSituationAnswered?: () => void;
}

export function useRequiredDocuments(
  options: UseRequiredDocumentsOptions = {},
) {
  const { practiceId, clientId, onDocumentsChanged, onSituationAnswered } =
    options;
  const [documents, setDocuments] = useState<RequiredDocument[]>([]);
  const [clientDocuments, setClientDocuments] = useState<
    ClientRequiredDocument[]
  >([]);
  const [requests, setRequests] = useState<PracticeDocumentRequest[]>([]);
  const [cardOffers, setCardOffers] = useState<CardDocumentOffer[]>([]);
  // The questions belong to the practice they were read for: another practice's
  // questions are never exposed, not even for the moment before its own read.
  const [situation, setSituation] = useState<{
    practiceId: number;
    questions: SituationQuestion[];
  } | null>(null);
  const situationQuestions =
    situation !== null && situation.practiceId === practiceId
      ? situation.questions
      : NO_QUESTIONS;
  const [reuse, storeReuse] = useState<{
    practiceId: number;
    proposals: ReuseProposal[];
    companyProposals: CompanyProposalGroup[];
    companyConfirmed: CompanyConfirmedSlot[];
    /** Whether the last read carried the company keys. */
    carriesCompany: boolean;
  } | null>(null);
  const current = reuse !== null && reuse.practiceId === practiceId;
  const companyConfirmed = current
    ? reuse.companyConfirmed
    : NO_COMPANY_CONFIRMED;
  // One line per slot, decided once here: a case proposal beats a company one, and a company
  // proposal beats an intake one, so the card never has to choose.
  const companyProposals = useMemo(() => {
    if (!current) return NO_COMPANY_PROPOSALS;
    const cased = new Set(
      reuse.proposals.filter((p) => p.source === "case").map((p) => p.slot_id),
    );
    return reuse.companyProposals.filter((g) => !cased.has(g.slot_id));
  }, [current, reuse]);
  const reuseProposals = useMemo(() => {
    if (!current) return NO_PROPOSALS;
    const company = new Set(companyProposals.map((g) => g.slot_id));
    return reuse.proposals.filter(
      (p) => p.source === "case" || !company.has(p.slot_id),
    );
  }, [current, reuse, companyProposals]);
  // What was last set, known at once. A decline can be answered in the same tick as a read
  // that just landed, before React renders it, so this is not copied in an effect.
  const reuseRef = useRef(reuse);
  const setReuse = useCallback((next: NonNullable<typeof reuse>) => {
    reuseRef.current = next;
    storeReuse(next);
  }, []);
  const [waits, setWaits] = useState<{
    practiceId: number;
    slots: WaitingSlot[];
  } | null>(null);
  const waitingSlots =
    waits !== null && waits.practiceId === practiceId ? waits.slots : NO_WAITS;
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Only the newest read of the offers may set them; a change of practice and the
  // unmount make whatever is in flight stale.
  const offersGeneration = useRef(0);
  const proposalsGeneration = useRef(0);
  // Documents reads can land out of order: the number of the last one started, the newest
  // that landed (with rows or with an error), and the reads that one launched
  const documentsGeneration = useRef(0);
  const documentsLanded = useRef(0);
  const dependentReads = useRef<Promise<unknown> | null>(null);
  const waitsGeneration = useRef(0);
  const situationGeneration = useRef(0);
  const practiceEpoch = useRef(0);
  useEffect(
    () => () => {
      offersGeneration.current += 1;
      proposalsGeneration.current += 1;
      waitsGeneration.current += 1;
      situationGeneration.current += 1;
      practiceEpoch.current += 1;
    },
    [practiceId],
  );

  // The practice the hook serves right now. Every reader and writer below is bound to
  // the practice it was created for: one called after the hook moved to another practice
  // does nothing, because the epoch it would read at call time belongs to the new one.
  // It is not cleared on unmount: a call made after it (a confirmation toast that
  // outlives the page) has not moved to another practice and behaves as before.
  const livePractice = useRef<number | undefined>(undefined);
  useEffect(() => {
    livePractice.current = practiceId;
  }, [practiceId]);

  // Where each document request of the practice stands. Asked only after the documents
  // answered; a failure leaves the rows and the states as they were and says nothing.
  const fetchRequestStates = useCallback(async () => {
    if (!practiceId || livePractice.current !== practiceId) return;
    const epoch = practiceEpoch.current;
    try {
      const result = await api.get<PracticeDocumentRequest[]>(
        `/api/crm/practices/${practiceId}/document-requests`,
      );
      // The practice changed while this read was in flight: its states are not set
      if (epoch !== practiceEpoch.current) return;
      setRequests(Array.isArray(result) ? result : []);
    } catch {
      // swallowed on purpose: the documents of the practice must keep showing
    }
  }, [practiceId]);

  // The rows of the service card that are not on the practice. Any failure, or a body
  // that is not the expected shape, gives no offers and says nothing.
  const fetchCardOffers = useCallback(async () => {
    if (!practiceId || livePractice.current !== practiceId) return;
    const generation = ++offersGeneration.current;
    let offers: CardDocumentOffer[] = [];
    try {
      offers = parseCardOffers(
        await api.get<CardDocumentsResult>(
          `/api/crm/practices/${practiceId}/card-documents`,
        ),
      );
    } catch {
      // no offers: the documents of the practice must keep showing
    }
    if (generation === offersGeneration.current) setCardOffers(offers);
  }, [practiceId]);

  // The papers already verified in the case that could fill an open slot. Same rules as
  // the offers: only the newest read sets them, and any failure or malformed body gives
  // none and says nothing, unless the caller asks to keep what is there.
  const fetchReuseProposals = useCallback(
    async (keepOnFailure = false) => {
      if (!practiceId || livePractice.current !== practiceId) return;
      const generation = ++proposalsGeneration.current;
      let state = {
        proposals: NO_PROPOSALS,
        companyProposals: NO_COMPANY_PROPOSALS,
        companyConfirmed: NO_COMPANY_CONFIRMED,
        carriesCompany: false,
      };
      try {
        const result = await api.get<ReuseProposalsResult>(
          `/api/crm/practices/${practiceId}/reuse-proposals`,
        );
        // Each list stands or falls alone: a bad company list never empties the case ones
        state = {
          proposals: parseReuseProposals(result),
          companyProposals: parseCompanyProposals(result),
          companyConfirmed: parseCompanyConfirmed(result),
          carriesCompany: carriesCompanyKeys(result),
        };
      } catch {
        // A failed read leaves the documents visible.
        if (keepOnFailure) return;
      }
      if (generation === proposalsGeneration.current)
        setReuse({ practiceId, ...state });
    },
    [practiceId, setReuse],
  );

  // The slots whose paper comes out of another practice of the case. Same rules as the
  // offers: only the newest read sets them, and any failure or malformed body gives none.
  const fetchWaitsFor = useCallback(async () => {
    if (!practiceId || livePractice.current !== practiceId) return;
    const generation = ++waitsGeneration.current;
    let slots: WaitingSlot[] = [];
    try {
      slots = parseWaitingSlots(
        await api.get<WaitsForResult>(
          `/api/crm/practices/${practiceId}/waits-for`,
        ),
      );
    } catch {
      // A failed read leaves the documents visible.
    }
    if (generation === waitsGeneration.current) setWaits({ practiceId, slots });
  }, [practiceId]);

  // The closed questions of the case. Same rules as the offers: only the newest read
  // sets them, and any failure or malformed body gives no questions and says nothing.
  const fetchSituation = useCallback(async () => {
    if (!practiceId || livePractice.current !== practiceId) return;
    const generation = ++situationGeneration.current;
    let questions: SituationQuestion[] = [];
    try {
      questions = parseSituation(
        await api.get<SituationResult>(
          `/api/crm/practices/${practiceId}/situation`,
        ),
      );
    } catch {
      // no questions: the documents of the practice must keep showing
    }
    if (generation === situationGeneration.current)
      setSituation({ practiceId, questions });
  }, [practiceId]);

  // Read the practice's documents. A quiet read (after an upload) keeps the list drawn:
  // `isLoading` stays as it is, so no spinner replaces the rows. The offers and the
  // questions reads it launches are detached, unless the caller asks to wait for them.
  const loadPracticeDocuments = useCallback(
    async (quiet: boolean, settleOffers = false) => {
      if (!practiceId || livePractice.current !== practiceId) return;

      if (!quiet) setIsLoading(true);
      setError(null);

      const epoch = practiceEpoch.current;
      const generation = ++documentsGeneration.current;
      // A newer read already landed: it was made after this one, so this one changes nothing,
      // and a caller who asked to settle waits for the reads the newer one launched
      const overtaken = () => generation < documentsLanded.current;
      const launchReads = () =>
        (dependentReads.current = Promise.all([
          fetchCardOffers(),
          fetchSituation(),
          fetchReuseProposals(),
          fetchWaitsFor(),
        ]));
      try {
        const result = await api.get<RequiredDocument[]>(
          `/api/crm/practices/${practiceId}/required-documents`,
        );
        // The practice changed while this read was in flight: nothing of it is set
        // (the `finally` below still ends the spinner this load started)
        if (epoch !== practiceEpoch.current) return;
        if (overtaken()) {
          if (settleOffers) await dependentReads.current;
          return;
        }
        documentsLanded.current = generation;
        setDocuments(result || []);
        void fetchRequestStates();
        const reads = launchReads();
        if (settleOffers) await reads;
      } catch (err) {
        if (epoch !== practiceEpoch.current) return;
        if (overtaken()) {
          if (settleOffers) await dependentReads.current;
          return;
        }
        documentsLanded.current = generation;
        dependentReads.current = null;
        // With a newer read in flight, the error is that one's to say
        if (generation === documentsGeneration.current)
          setError(
            err instanceof Error ? err.message : "Failed to load documents",
          );
        if (settleOffers) await launchReads();
      } finally {
        if (!quiet) setIsLoading(false);
      }
    },
    [
      practiceId,
      fetchRequestStates,
      fetchCardOffers,
      fetchSituation,
      fetchReuseProposals,
      fetchWaitsFor,
    ],
  );

  // The same read without a spinner, which also re-reads the offers; the caller may ask
  // to wait for that offers read too
  const refreshQuietly = useCallback(
    (settleOffers = false) => loadPracticeDocuments(true, settleOffers),
    [loadPracticeDocuments],
  );

  // After a write that changes the slots: which card rows are missing, and what an answer
  // would add, both depend on them. Detached offers and questions reads, unless the
  // practice changed while the write was in flight.
  const rereadAfterSlotWrite = useCallback(
    (epoch: number) => {
      if (epoch !== practiceEpoch.current) return;
      void fetchCardOffers();
      void fetchSituation();
      void fetchReuseProposals();
      void fetchWaitsFor();
    },
    [fetchCardOffers, fetchSituation, fetchReuseProposals, fetchWaitsFor],
  );

  // Fetch required documents for a practice (CRM view)
  const fetchPracticeDocuments = useCallback(
    () => loadPracticeDocuments(false),
    [loadPracticeDocuments],
  );

  // Fetch client's required documents across all practices (Portal view)
  const fetchClientDocuments = useCallback(async () => {
    if (!clientId) return;

    setIsLoading(true);
    setError(null);

    try {
      const result = await api.get<ClientRequiredDocument[]>(
        `/api/crm/clients/client/${clientId}/required-documents`,
      );
      setClientDocuments(result || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load documents");
    } finally {
      setIsLoading(false);
    }
  }, [clientId]);

  // Add a required document (team member)
  const addDocument = useCallback(
    async (data: RequiredDocumentCreate) => {
      if (!practiceId) throw new Error("Practice ID required");
      if (livePractice.current !== practiceId)
        throw new Error(PRACTICE_CHANGED);

      setIsLoading(true);
      const epoch = practiceEpoch.current;
      try {
        const created = await api.post<RequiredDocument>(
          `/api/crm/practices/${practiceId}/required-documents`,
          data,
        );
        // The practice changed during the request: nothing of it is set or announced
        if (epoch !== practiceEpoch.current) return;
        setDocuments((current) => {
          const existingIndex = current.findIndex(
            (document) => document.id === created.id,
          );
          if (existingIndex === -1) {
            return [...current, created];
          }

          return current.map((document, index) =>
            index === existingIndex ? created : document,
          );
        });
        rereadAfterSlotWrite(epoch);
        onDocumentsChanged?.();
      } catch (err) {
        throw err;
      } finally {
        setIsLoading(false);
      }
    },
    [practiceId, rereadAfterSlotWrite, onDocumentsChanged],
  );

  // Ask the client for one more document, with the reason (team member)
  const requestDocument = useCallback(
    async (data: DocumentRequestCreate) => {
      if (!practiceId) throw new Error("Practice ID required");
      if (livePractice.current !== practiceId)
        throw new Error(PRACTICE_CHANGED);

      setIsLoading(true);
      const epoch = practiceEpoch.current;
      try {
        const result = await api.post<DocumentRequestResult>(
          `/api/crm/practices/${practiceId}/document-requests`,
          data,
        );
        if (epoch !== practiceEpoch.current) return result;
        setDocuments((current) =>
          current.some((document) => document.id === result.document.id)
            ? current
            : [...current, result.document],
        );
        void fetchRequestStates();
        rereadAfterSlotWrite(epoch);
        onDocumentsChanged?.();
        return result;
      } finally {
        setIsLoading(false);
      }
    },
    [practiceId, fetchRequestStates, rereadAfterSlotWrite, onDocumentsChanged],
  );

  // Correct the text the client reads for a slot a request created (team member).
  const correctRequestText = useCallback(
    async (requestId: number, clientText: string) => {
      if (!practiceId) throw new Error("Practice ID required");
      if (livePractice.current !== practiceId)
        throw new Error(PRACTICE_CHANGED);

      const epoch = practiceEpoch.current;
      const body: DocumentRequestTextCorrection = { client_text: clientText };
      const result = await api.patch<DocumentRequestResult>(
        `/api/crm/practices/${practiceId}/document-requests/${requestId}`,
        body,
      );
      if (epoch !== practiceEpoch.current) return result;
      setDocuments((current) =>
        current.map((document) =>
          document.id === result.document.id ? result.document : document,
        ),
      );
      onDocumentsChanged?.();
      return result;
    },
    [practiceId, onDocumentsChanged],
  );

  // Update a required document (team member review)
  const updateDocument = useCallback(
    async (docId: number, data: RequiredDocumentUpdate) => {
      if (!practiceId) throw new Error("Practice ID required");
      if (livePractice.current !== practiceId)
        throw new Error(PRACTICE_CHANGED);

      setIsLoading(true);
      const epoch = practiceEpoch.current;
      try {
        const updated = await api.patch<RequiredDocument>(
          `/api/crm/practices/${practiceId}/required-documents/${docId}`,
          data,
        );
        if (epoch !== practiceEpoch.current) return;
        setDocuments((current) =>
          current.map((document) =>
            document.id === updated.id ? updated : document,
          ),
        );
        onDocumentsChanged?.();
      } catch (err) {
        throw err;
      } finally {
        setIsLoading(false);
      }
    },
    [practiceId, onDocumentsChanged],
  );

  // Delete a required document
  const deleteDocument = useCallback(
    async (docId: number) => {
      if (!practiceId) throw new Error("Practice ID required");
      if (livePractice.current !== practiceId)
        throw new Error(PRACTICE_CHANGED);

      setIsLoading(true);
      const epoch = practiceEpoch.current;
      try {
        await api.delete<void>(
          `/api/crm/practices/${practiceId}/required-documents/${docId}`,
        );
        if (epoch !== practiceEpoch.current) return;
        setDocuments((current) =>
          current.filter((document) => document.id !== docId),
        );
        rereadAfterSlotWrite(epoch);
        onDocumentsChanged?.();
      } catch (err) {
        throw err;
      } finally {
        setIsLoading(false);
      }
    },
    [practiceId, rereadAfterSlotWrite, onDocumentsChanged],
  );

  // Upload a file into a slot. Neither the request nor the reload after it raises
  // `isLoading`: the caller keeps the rows drawn and shows its own busy state.
  const uploadClientDocument = useCallback(
    async (data: ClientDocumentUpload) => {
      if (!practiceId) throw new Error("Practice ID required");
      if (livePractice.current !== practiceId)
        throw new Error(PRACTICE_CHANGED);

      const epoch = practiceEpoch.current;
      await api.post<RequiredDocument>(
        `/api/crm/practices/${practiceId}/upload-client-document`,
        data,
      );
      if (epoch !== practiceEpoch.current) return;
      await loadPracticeDocuments(true);
      if (epoch !== practiceEpoch.current) return;
      onDocumentsChanged?.();
    },
    [practiceId, loadPracticeDocuments, onDocumentsChanged],
  );

  // Put one row of the service card on the practice. The reload is quiet and also
  // re-reads the offers; a failure is rethrown for the card to word.
  const addCardDocument = useCallback(
    async (documentType: string) => {
      if (!practiceId) throw new Error("Practice ID required");
      if (livePractice.current !== practiceId)
        throw new Error(PRACTICE_CHANGED);

      const epoch = practiceEpoch.current;
      const created = await api.post<RequiredDocument>(
        `/api/crm/practices/${practiceId}/card-documents`,
        { document_type: documentType },
      );
      // The practice changed during the request or during the reload: the result is
      // returned, but nothing of the old practice is read again or announced
      if (epoch !== practiceEpoch.current) return created;
      await loadPracticeDocuments(true, true);
      if (epoch !== practiceEpoch.current) return created;
      onDocumentsChanged?.();
      return created;
    },
    [practiceId, loadPracticeDocuments, onDocumentsChanged],
  );

  // Fill a slot with the paper the proposal names. The body is exactly what was read
  // (`document_id: null` included); the slots, the offers, the questions and the
  // proposals are read again; a failure is rethrown for the card to word.
  const confirmReuse = useCallback(
    async (proposal: ReuseProposal) => {
      if (!practiceId) throw new Error("Practice ID required");
      if (livePractice.current !== practiceId)
        throw new Error(PRACTICE_CHANGED);
      const epoch = practiceEpoch.current;
      const result = await api.post<ReuseProposalsResult>(
        `/api/crm/practices/${practiceId}/reuse-proposals/${encodeURIComponent(proposal.document_type)}/confirm`,
        {
          from_practice_id: proposal.from_practice_id,
          document_id: proposal.document_id,
        },
      );
      if (epoch !== practiceEpoch.current) return result;
      await loadPracticeDocuments(true, true);
      if (epoch !== practiceEpoch.current) return result;
      onDocumentsChanged?.();
      return result;
    },
    [practiceId, loadPracticeDocuments, onDocumentsChanged],
  );

  // Say this source is not wanted for the slot. No slot changes: the proposals are set
  // from the answer of the write, which is the read again, and nothing else is read.
  const declineReuse = useCallback(
    async (proposal: ReuseProposal) => {
      if (!practiceId) throw new Error("Practice ID required");
      if (livePractice.current !== practiceId)
        throw new Error(PRACTICE_CHANGED);
      const epoch = practiceEpoch.current;
      const reads = proposalsGeneration.current;
      const result = await api.post<ReuseProposalsResult>(
        `/api/crm/practices/${practiceId}/reuse-proposals/${encodeURIComponent(proposal.document_type)}/decline`,
        { from_practice_id: proposal.from_practice_id },
      );
      if (epoch !== practiceEpoch.current) return result;
      // A read started while the write was in flight may follow a change of subject that this
      // answer does not know: drop the answer and read again, after both
      if (reads !== proposalsGeneration.current) {
        void fetchReuseProposals();
        return result;
      }
      // An older read still in flight must not overwrite this answer
      proposalsGeneration.current += 1;
      const proposals = parseReuseProposals(result);
      if (carriesCompanyKeys(result)) {
        setReuse({
          practiceId,
          proposals,
          companyProposals: parseCompanyProposals(result),
          companyConfirmed: parseCompanyConfirmed(result),
          carriesCompany: true,
        });
        return result;
      }
      const last = reuseRef.current;
      if (last?.practiceId === practiceId && last.carriesCompany) {
        // This route answers without the company keys: keeping the company lists is right for
        // now, and the read again brings the company paper that the declined slot now offers.
        setReuse({ ...last, proposals });
        // A failure of this read says nothing about the company side: keep what is known
        void fetchReuseProposals(true);
      } else {
        setReuse({
          practiceId,
          proposals,
          companyProposals: NO_COMPANY_PROPOSALS,
          companyConfirmed: NO_COMPANY_CONFIRMED,
          carriesCompany: false,
        });
      }
      return result;
    },
    [practiceId, fetchReuseProposals, setReuse],
  );

  // Fill a slot with the company paper the person picked. Same rules as confirmReuse.
  const confirmCompanyReuse = useCallback(
    async (group: CompanyProposalGroup, companyDocumentId: number) => {
      if (!practiceId) throw new Error("Practice ID required");
      if (livePractice.current !== practiceId)
        throw new Error(PRACTICE_CHANGED);
      const epoch = practiceEpoch.current;
      const result = await api.post<ReuseProposalsResult>(
        `/api/crm/practices/${practiceId}/company-reuse/${encodeURIComponent(group.document_type)}/confirm`,
        {
          company_id: group.company_id,
          company_document_id: companyDocumentId,
        },
      );
      if (epoch !== practiceEpoch.current) return result;
      await loadPracticeDocuments(true, true);
      if (epoch !== practiceEpoch.current) return result;
      onDocumentsChanged?.();
      return result;
    },
    [practiceId, loadPracticeDocuments, onDocumentsChanged],
  );

  // Say this company paper is not wanted for the slot; the state is the answer of the write.
  const declineCompanyReuse = useCallback(
    async (group: CompanyProposalGroup, companyDocumentId: number) => {
      if (!practiceId) throw new Error("Practice ID required");
      if (livePractice.current !== practiceId)
        throw new Error(PRACTICE_CHANGED);
      const epoch = practiceEpoch.current;
      const reads = proposalsGeneration.current;
      const result = await api.post<ReuseProposalsResult>(
        `/api/crm/practices/${practiceId}/company-reuse/${encodeURIComponent(group.document_type)}/decline`,
        {
          company_id: group.company_id,
          company_document_id: companyDocumentId,
        },
      );
      if (epoch !== practiceEpoch.current) return result;
      // Same rule as the decline of a case paper
      if (reads !== proposalsGeneration.current) {
        void fetchReuseProposals();
        return result;
      }
      proposalsGeneration.current += 1;
      setReuse({
        practiceId,
        proposals: parseReuseProposals(result),
        companyProposals: parseCompanyProposals(result),
        companyConfirmed: parseCompanyConfirmed(result),
        carriesCompany: true,
      });
      return result;
    },
    [practiceId, fetchReuseProposals, setReuse],
  );

  // Confirm one answer about the case. The slots it added, the offers and the questions
  // are read again; a failure is rethrown for the card to word.
  const answerSituation = useCallback(
    async (key: string, value: string) => {
      if (!practiceId) throw new Error("Practice ID required");
      if (livePractice.current !== practiceId)
        throw new Error(PRACTICE_CHANGED);

      const epoch = practiceEpoch.current;
      const result = await api.put<SituationAnswerResult>(
        `/api/crm/practices/${practiceId}/situation/${encodeURIComponent(key)}`,
        { value },
      );
      try {
        onSituationAnswered?.();
      } catch {
        // A throwing listener must not make an accepted answer read as a refused one.
      }
      // The practice changed while the answer was in flight: its result is returned,
      // but nothing of the old practice is read again or announced
      if (epoch !== practiceEpoch.current) return result;
      await loadPracticeDocuments(true, true);
      if (epoch !== practiceEpoch.current) return result;
      onDocumentsChanged?.();
      return result;
    },
    [
      practiceId,
      loadPracticeDocuments,
      onDocumentsChanged,
      onSituationAnswered,
    ],
  );

  // Auto-fetch on mount
  useEffect(() => {
    if (practiceId) {
      fetchPracticeDocuments();
    }
  }, [practiceId, fetchPracticeDocuments]);

  useEffect(() => {
    if (clientId) {
      fetchClientDocuments();
    }
  }, [clientId, fetchClientDocuments]);

  // The newest request of each slot (the list comes newest first; the id decides anyway)
  const requestsBySlot = useMemo(() => {
    const bySlot: Record<number, PracticeDocumentRequest> = {};
    for (const request of requests) {
      const slot = request.required_document_id;
      if (slot === null || slot === undefined) continue;
      const known = bySlot[slot];
      if (!known || request.id > known.id) bySlot[slot] = request;
    }
    return bySlot;
  }, [requests]);

  // Stats - optimized with useMemo
  const stats = useMemo(
    () => ({
      total: documents.length,
      required: documents.filter((d) => d.is_required).length,
      uploaded: documents.filter((d) => d.uploaded_by_client).length,
      verified: documents.filter((d) => d.status === "verified").length,
      pending: documents.filter((d) => d.status === "pending").length,
      completionPercentage:
        documents.length > 0
          ? Math.round(
              (documents.filter((d) => d.status === "verified").length /
                documents.length) *
                100,
            )
          : 0,
    }),
    [documents],
  );

  return {
    documents,
    clientDocuments,
    isLoading,
    error,
    stats,
    addDocument,
    requestDocument,
    requestsBySlot,
    cardOffers,
    addCardDocument,
    reuseProposals,
    confirmReuse,
    declineReuse,
    companyProposals,
    companyConfirmed,
    confirmCompanyReuse,
    declineCompanyReuse,
    waitingSlots,
    situationQuestions,
    answerSituation,
    refreshQuietly,
    correctRequestText,
    updateDocument,
    deleteDocument,
    uploadClientDocument,
    refetch: fetchPracticeDocuments,
    refetchClient: fetchClientDocuments,
  };
}
