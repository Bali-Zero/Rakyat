"use client";

/**
 * Required Documents Hook
 *
 * Manages required documents for practice workflows with optimized caching
 * and TypeScript safety.
 *
 * @ai_onboarding - Strict TypeScript, useMemo for stats, proper error handling
 */

import { useState, useCallback, useEffect, useMemo } from "react";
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
  PracticeDocumentRequest,
  ClientDocumentUpload,
  ClientRequiredDocument,
} from "@/lib/types/required-documents";

interface UseRequiredDocumentsOptions {
  practiceId?: number;
  clientId?: number;
  onDocumentsChanged?: () => void;
}

export function useRequiredDocuments(
  options: UseRequiredDocumentsOptions = {},
) {
  const { practiceId, clientId, onDocumentsChanged } = options;
  const [documents, setDocuments] = useState<RequiredDocument[]>([]);
  const [clientDocuments, setClientDocuments] = useState<
    ClientRequiredDocument[]
  >([]);
  const [requests, setRequests] = useState<PracticeDocumentRequest[]>([]);
  const [cardOffers, setCardOffers] = useState<CardDocumentOffer[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Where each document request of the practice stands. Asked only after the documents
  // answered; a failure leaves the rows and the states as they were and says nothing.
  const fetchRequestStates = useCallback(async () => {
    if (!practiceId) return;
    try {
      const result = await api.get<PracticeDocumentRequest[]>(
        `/api/crm/practices/${practiceId}/document-requests`,
      );
      setRequests(Array.isArray(result) ? result : []);
    } catch {
      // swallowed on purpose: the documents of the practice must keep showing
    }
  }, [practiceId]);

  // The rows of the service card that are not on the practice. Any failure, or a body
  // that is not the expected shape, gives no offers and says nothing.
  const fetchCardOffers = useCallback(async () => {
    if (!practiceId) return;
    try {
      const result = await api.get<CardDocumentsResult>(
        `/api/crm/practices/${practiceId}/card-documents`,
      );
      setCardOffers(
        result?.available === true && Array.isArray(result.documents)
          ? result.documents
          : [],
      );
    } catch {
      setCardOffers([]);
    }
  }, [practiceId]);

  // Read the practice's documents. A quiet read (after an upload) keeps the list drawn:
  // `isLoading` stays as it is, so no spinner replaces the rows.
  const loadPracticeDocuments = useCallback(
    async (quiet: boolean) => {
      if (!practiceId) return;

      if (!quiet) setIsLoading(true);
      setError(null);

      try {
        const result = await api.get<RequiredDocument[]>(
          `/api/crm/practices/${practiceId}/required-documents`,
        );
        setDocuments(result || []);
        void fetchRequestStates();
        void fetchCardOffers();
      } catch (err) {
        setError(
          err instanceof Error ? err.message : "Failed to load documents",
        );
      } finally {
        if (!quiet) setIsLoading(false);
      }
    },
    [practiceId, fetchRequestStates, fetchCardOffers],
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

      setIsLoading(true);
      try {
        const created = await api.post<RequiredDocument>(
          `/api/crm/practices/${practiceId}/required-documents`,
          data,
        );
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
        onDocumentsChanged?.();
      } catch (err) {
        throw err;
      } finally {
        setIsLoading(false);
      }
    },
    [practiceId, onDocumentsChanged],
  );

  // Ask the client for one more document, with the reason (team member)
  const requestDocument = useCallback(
    async (data: DocumentRequestCreate) => {
      if (!practiceId) throw new Error("Practice ID required");

      setIsLoading(true);
      try {
        const result = await api.post<DocumentRequestResult>(
          `/api/crm/practices/${practiceId}/document-requests`,
          data,
        );
        setDocuments((current) =>
          current.some((document) => document.id === result.document.id)
            ? current
            : [...current, result.document],
        );
        void fetchRequestStates();
        onDocumentsChanged?.();
        return result;
      } finally {
        setIsLoading(false);
      }
    },
    [practiceId, fetchRequestStates, onDocumentsChanged],
  );

  // Correct the text the client reads for a slot a request created (team member).
  const correctRequestText = useCallback(
    async (requestId: number, clientText: string) => {
      if (!practiceId) throw new Error("Practice ID required");

      const body: DocumentRequestTextCorrection = { client_text: clientText };
      const result = await api.patch<DocumentRequestResult>(
        `/api/crm/practices/${practiceId}/document-requests/${requestId}`,
        body,
      );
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

      setIsLoading(true);
      try {
        const updated = await api.patch<RequiredDocument>(
          `/api/crm/practices/${practiceId}/required-documents/${docId}`,
          data,
        );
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

      setIsLoading(true);
      try {
        await api.delete<void>(
          `/api/crm/practices/${practiceId}/required-documents/${docId}`,
        );
        setDocuments((current) =>
          current.filter((document) => document.id !== docId),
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

  // Upload a file into a slot. Neither the request nor the reload after it raises
  // `isLoading`: the caller keeps the rows drawn and shows its own busy state.
  const uploadClientDocument = useCallback(
    async (data: ClientDocumentUpload) => {
      if (!practiceId) throw new Error("Practice ID required");

      await api.post<RequiredDocument>(
        `/api/crm/practices/${practiceId}/upload-client-document`,
        data,
      );
      await loadPracticeDocuments(true);
      onDocumentsChanged?.();
    },
    [practiceId, loadPracticeDocuments, onDocumentsChanged],
  );

  // Put one row of the service card on the practice. The reload is quiet and also
  // re-reads the offers; a failure is rethrown for the card to word.
  const addCardDocument = useCallback(
    async (documentType: string) => {
      if (!practiceId) throw new Error("Practice ID required");

      const created = await api.post<RequiredDocument>(
        `/api/crm/practices/${practiceId}/card-documents`,
        { document_type: documentType },
      );
      await loadPracticeDocuments(true);
      onDocumentsChanged?.();
      return created;
    },
    [practiceId, loadPracticeDocuments, onDocumentsChanged],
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
    correctRequestText,
    updateDocument,
    deleteDocument,
    uploadClientDocument,
    refetch: fetchPracticeDocuments,
    refetchClient: fetchClientDocuments,
  };
}
