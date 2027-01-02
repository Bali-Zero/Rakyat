import {
  acceptResponse,
  readSessionIdentity,
  type SessionIdentity,
} from "@/lib/auth/session-identity";
import type { IApiClient } from "../types/api-client.types";
import { ApiError } from "../error-handler";
import { isClientMessages, isMailboxLink } from "./client-messages";
import { isRenewals } from "./renewals";
import type {
  Practice,
  Interaction,
  PracticeStats,
  InteractionStats,
  Client,
  CreateClientParams,
  CreatePracticeParams,
  InvoiceCompanyParams,
  InvoiceCompanyMatch,
  InvoiceCompanySuggestion,
  PphSelection,
  RenewalAlert,
  RenewalReview,
  ClientSummary,
  ClientProfile,
  FamilyMember,
  FamilyMemberCreate,
  ClientDocument,
  DocumentCreate,
  DocumentCategory,
  ExpiryAlert,
  ExpiryAlertsSummary,
  Company,
  ClientCompanyLink,
  CompanyDocument,
  CompanyDriveSources,
  TaxRecord,
  PortalAccessStatus,
  PortalMessageThread,
  PassportOcrResult,
  PassportBirthplaceResult,
  TaxCompanyPilotMap,
  AiSummaryResponse,
  ClientOutboundDraft,
  ClientOutboundDraftLanguage,
  ClientOutboundDraftList,
  ClientMessages,
  Renewals,
  ClientRecap,
  WaCaseIntelligenceResponse,
  WorkspaceAiAutoApproveResult,
  WorkspaceAiSnapshotReviewItem,
  WorkspaceAiSnapshotReviewStatus,
} from "./crm.types";
import type { PracticeDesk } from "@/lib/types/practice-summary";
import type {
  RequiredDocument,
  RequiredDocumentCreate,
  RequiredDocumentUpdate,
  ClientDocumentUpload,
  ClientRequiredDocument,
} from "@/lib/types/required-documents";

export interface ClientUploadSlot {
  slot_id: number;
  label: string;
  uploaded_at: string | null;
}

export interface ClientUploadPractice {
  practice_id: number;
  client_id: number;
  client_name: string;
  service: string | null;
  slots: ClientUploadSlot[];
  latest_uploaded_at: string | null;
}

export interface ClientUploadsToCheck {
  practices: ClientUploadPractice[];
  total_slots: number;
}

export interface ReuseProposalToConfirm {
  slot_id: number;
  document_type: string;
  label: string;
  from_practice_id: number;
  from_service: string | null;
  source: "case" | "whatsapp" | "drive" | "intake" | "company";
}

export interface ReuseProposalPractice {
  practice_id: number;
  client_id: number;
  client_name: string;
  service: string | null;
  proposals: ReuseProposalToConfirm[];
}

export interface ReuseProposalsToConfirm {
  practices: ReuseProposalPractice[];
  total_proposals: number;
}

/**
 * Revenue growth statistics response
 */
interface RevenueGrowthResponse {
  current_month: {
    total_revenue: number;
    paid_revenue: number;
    outstanding_revenue: number;
  };
  previous_month: {
    total_revenue: number;
    paid_revenue: number;
    outstanding_revenue: number;
  };
  growth_percentage: number;
  monthly_breakdown: Array<{
    month: string;
    total_revenue: number;
    paid_revenue: number;
    outstanding_revenue: number;
    practice_count: number;
  }>;
}

/** Team route shape (backend PortalMixin.get_messages): `from_team` + `is_read`;
 * the older `direction` + `read_at` shape is still accepted. */
type RawPortalMessage = Partial<PortalMessageThread> & {
  from_team?: boolean;
};

export function normalizePortalMessage(
  raw: RawPortalMessage,
): PortalMessageThread {
  const { from_team, ...rest } = raw;
  return {
    ...rest,
    direction:
      raw.direction ?? (from_team ? "team_to_client" : "client_to_team"),
    is_read: raw.is_read ?? Boolean(raw.read_at),
  } as PortalMessageThread;
}

export class CrmApi {
  constructor(private client: IApiClient) {}

  /**
   * Generic request passthrough for admin/notification endpoints
   */
  async request<T = unknown>(
    url: string,
    options?: Parameters<IApiClient["request"]>[1],
  ): Promise<T> {
    return this.client.request<T>(url, options);
  }

  /**
   * Get all practices with optional filtering
   */
  async getPractices(
    params: {
      status?: string;
      assigned_to?: string;
      limit?: number;
      offset?: number;
      month?: string;
      search?: string;
      include_history?: boolean;
      session?: SessionIdentity;
    } = {},
  ): Promise<Practice[]> {
    const queryParams = new URLSearchParams();
    if (params.status) queryParams.append("status", params.status);
    if (params.assigned_to)
      queryParams.append("assigned_to", params.assigned_to);
    if (params.limit) queryParams.append("limit", params.limit.toString());
    if (params.offset) queryParams.append("offset", params.offset.toString());
    if (params.month) queryParams.append("month", params.month);
    if (params.search) queryParams.append("search", params.search);
    if (params.include_history) queryParams.append("include_history", "true");

    const queryString = queryParams.toString();
    const url = `/api/crm/practices${queryString ? `?${queryString}` : ""}`;

    if (params.session) {
      const response =
        await this.client.requestWithCredential?.<Practice[]>(url);
      if (!response || !acceptResponse(response, params.session)) {
        throw new ApiError(
          "Your session changed. Reload the process board.",
          403,
        );
      }
      return response.data;
    }
    return this.client.request<Practice[]>(url);
  }

  /**
   * Every open practice the caller may see, by whose turn it is (the Desk view).
   *
   * Backend endpoint: GET /api/crm/practices/desk
   */
  async getPracticeDesk({
    session,
  }: {
    session: SessionIdentity;
  }): Promise<PracticeDesk> {
    const response = await this.client.requestWithCredential?.<PracticeDesk>(
      "/api/crm/practices/desk",
    );
    if (!response || !acceptResponse(response, session)) {
      throw new ApiError(
        "Your session changed. Reload the process board.",
        403,
      );
    }
    return response.data;
  }

  /**
   * Get a single practice by ID
   *
   * Backend endpoint: GET /api/crm/practices/{id}
   * Returns practice with full client and type info joined.
   */
  async getPractice(id: number): Promise<Practice> {
    return this.client.request<Practice>(`/api/crm/practices/${id}`);
  }

  /**
   * Get interactions (e.g. WhatsApp messages)
   */
  async getInteractions(
    params: {
      interaction_type?: string;
      limit?: number;
      offset?: number;
    } = {},
  ): Promise<Interaction[]> {
    const queryParams = new URLSearchParams();
    if (params.interaction_type)
      queryParams.append("interaction_type", params.interaction_type);
    if (params.limit) queryParams.append("limit", params.limit.toString());
    if (params.offset) queryParams.append("offset", params.offset.toString());

    // Trailing slash required: backend router is APIRouter(prefix=".../interactions")
    // with @router.get("/"), which matches only the slash variant. Without it
    // FastAPI issues a 307 that the browser client does not re-auth on,
    // surfacing as a 404 in the UI.
    const queryString = queryParams.toString();
    const url = `/api/crm/interactions/${queryString ? `?${queryString}` : ""}`;

    return this.client.request<Interaction[]>(url);
  }

  /**
   * Get practice statistics
   */
  async getPracticeStats(): Promise<PracticeStats> {
    return this.client.request<PracticeStats>(
      "/api/crm/practices/stats/overview",
    );
  }

  /**
   * Get client team assignees (emails with client count)
   */
  async getClientAssignees(): Promise<
    Array<{ assigned_to: string; count: number }>
  > {
    const stats = await this.client.request<{
      by_team_member: Array<{ assigned_to: string; count: number }>;
    }>("/api/crm/clients/stats/overview");
    return stats.by_team_member || [];
  }

  /**
   * Get interaction statistics
   */
  async getInteractionStats(): Promise<InteractionStats> {
    return this.client.request<InteractionStats>(
      "/api/crm/interactions/stats/overview",
    );
  }

  async getRenewalReview(session: SessionIdentity): Promise<RenewalReview> {
    const response = await this.client.requestWithCredential?.<RenewalReview>(
      "/api/crm/practices/renewals/review",
    );
    if (!response || !acceptResponse(response, session)) {
      throw new ApiError("Your session changed. Reload the process board.", 403);
    }
    return response.data;
  }

  /**
   * Get upcoming renewals/critical deadlines
   */
  async getUpcomingRenewals(days: number = 90): Promise<RenewalAlert[]> {
    return this.client.request<RenewalAlert[]>(
      `/api/crm/practices/renewals/upcoming?days=${days}`,
    );
  }

  /**
   * Get revenue growth statistics (monthly comparison)
   */
  async getRevenueGrowth(): Promise<RevenueGrowthResponse> {
    return this.client.request<RevenueGrowthResponse>(
      "/api/crm/practices/stats/revenue-growth",
    );
  }

  async getEvidenceDossiers({
    companies = [],
    limit = 10,
  }: {
    companies?: string[];
    limit?: number;
  } = {}): Promise<TaxCompanyPilotMap[]> {
    const queryParams = new URLSearchParams();
    companies.forEach((company) => queryParams.append("company", company));
    queryParams.append("limit", limit.toString());
    return this.client.request<TaxCompanyPilotMap[]>(
      `/api/crm/intelligence/evidence-dossiers?${queryParams.toString()}`,
    );
  }

  async getWorkspaceAiReviewQueue({
    status = "draft",
    limit = 25,
  }: {
    status?: WorkspaceAiSnapshotReviewStatus;
    limit?: number;
  } = {}): Promise<WorkspaceAiSnapshotReviewItem[]> {
    const queryParams = new URLSearchParams();
    queryParams.append("status", status);
    queryParams.append("limit", limit.toString());
    return this.client.request<WorkspaceAiSnapshotReviewItem[]>(
      `/api/crm/intelligence/workspace-ai-snapshots/review?${queryParams.toString()}`,
    );
  }

  async approveWorkspaceAiSnapshot(
    snapshotId: string,
  ): Promise<WorkspaceAiSnapshotReviewItem> {
    return this.client.request<WorkspaceAiSnapshotReviewItem>(
      `/api/crm/intelligence/workspace-ai-snapshots/${encodeURIComponent(snapshotId)}/approve`,
      { method: "POST" },
    );
  }

  async autoApproveWorkspaceAiSnapshots({
    dryRun = true,
    limit = 25,
  }: {
    dryRun?: boolean;
    limit?: number;
  } = {}): Promise<WorkspaceAiAutoApproveResult> {
    return this.client.request<WorkspaceAiAutoApproveResult>(
      "/api/crm/intelligence/workspace-ai-snapshots/auto-approve",
      {
        method: "POST",
        body: JSON.stringify({ dry_run: dryRun, limit }),
      },
    );
  }

  /**
   * Delete an interaction
   */
  async deleteInteraction(
    interactionId: number,
    deletedBy: string,
  ): Promise<{ success: boolean }> {
    return this.client.request<{ success: boolean }>(
      `/api/crm/interactions/${interactionId}?deleted_by=${encodeURIComponent(deletedBy)}`,
      { method: "DELETE" },
    );
  }

  /**
   * Get all clients with optional search and filtering
   */
  async getClients(
    params: {
      search?: string;
      status?: string;
      assigned_to?: string;
      nationality?: string;
      passport_expiring_days?: number;
      unnamed?: boolean;
      limit?: number;
      offset?: number;
    } = {},
  ): Promise<Client[]> {
    const queryParams = new URLSearchParams();
    if (params.search) queryParams.append("search", params.search);
    if (params.status) queryParams.append("status", params.status);
    if (params.assigned_to)
      queryParams.append("assigned_to", params.assigned_to);
    if (params.unnamed) queryParams.append("unnamed", "true");
    if (params.nationality)
      queryParams.append("nationality", params.nationality);
    if (params.passport_expiring_days !== undefined)
      queryParams.append(
        "passport_expiring_days",
        params.passport_expiring_days.toString(),
      );
    if (params.limit) queryParams.append("limit", params.limit.toString());
    if (params.offset) queryParams.append("offset", params.offset.toString());

    const queryString = queryParams.toString();
    const url = `/api/crm/clients${queryString ? `?${queryString}` : ""}`;

    return this.client.request<Client[]>(url, undefined, 30000);
  }

  /**
   * Create a new client
   */
  async createClient(
    data: CreateClientParams,
    createdBy: string,
  ): Promise<Client> {
    const queryParams = new URLSearchParams();
    queryParams.append("created_by", createdBy);

    return this.client.request<Client>(
      `/api/crm/clients?${queryParams.toString()}`,
      {
        method: "POST",
        body: JSON.stringify(data),
      },
      60000, // 60 second timeout for creation
    );
  }

  /**
   * Extract passport data from image via OCR (preview mode — no DB write).
   */
  async extractPassportPreview(
    imageBase64: string,
    mimeType: string = "image/jpeg",
  ): Promise<PassportOcrResult> {
    return this.client.request<PassportOcrResult>(
      "/api/crm/clients/extract-passport-enhanced",
      {
        method: "POST",
        body: JSON.stringify({
          image_base64: imageBase64,
          mime_type: mimeType,
        }),
      },
      120000, // Gemini Vision OCR can take up to ~60s
    );
  }

  /**
   * Extract passport data from an existing client document and persist it.
   * When the passport name is far from the record's the server saves nothing and
   * answers `name_confirmation_required`; sending `confirmNameMismatch` asks it to
   * read the image again and save anyway.
   */
  async extractPassportForClient(
    imageBase64: string,
    mimeType: string,
    clientId: number,
    options?: { confirmNameMismatch?: boolean },
  ): Promise<PassportOcrResult> {
    return this.client.request<PassportOcrResult>(
      "/api/crm/clients/extract-passport-enhanced",
      {
        method: "POST",
        body: JSON.stringify({
          image_base64: imageBase64,
          mime_type: mimeType,
          client_id: clientId,
          ...(options?.confirmNameMismatch
            ? { confirm_name_mismatch: true }
            : {}),
        }),
      },
      120000,
    );
  }

  /**
   * Second step of the passport scan: read the birthplace (slow, ~10-15 s).
   * Read-only: it writes nothing, the value is a proposal for a human to confirm.
   */
  async extractPassportBirthplace(
    imageBase64: string,
    mimeType: string,
  ): Promise<PassportBirthplaceResult> {
    return this.client.request<PassportBirthplaceResult>(
      "/api/crm/clients/extract-passport-birthplace",
      {
        method: "POST",
        body: JSON.stringify({
          image_base64: imageBase64,
          mime_type: mimeType,
        }),
      },
      120000,
    );
  }

  /**
   * Get practice types catalog grouped by category (for process creation form)
   */
  async getPracticeTypesCatalog(): Promise<{
    categories: Array<{
      code: string;
      label: string;
      services: Array<{
        code: string;
        name: string;
        description: string | null;
        base_price: number | null;
        typical_duration_days: number | null;
        match_terms?: string[];
      }>;
    }>;
    total_services: number;
  }> {
    return this.client.request(`/api/crm/practices/types/catalog`);
  }

  /**
   * Companies the client is linked to and what the "Invoice to company" field
   * should prefill for this service (rule lives on the backend only).
   */
  async getInvoiceCompanySuggestion(
    clientId: number,
    practiceTypeCode?: string,
  ): Promise<InvoiceCompanySuggestion> {
    const params = new URLSearchParams({ client_id: String(clientId) });
    if (practiceTypeCode) params.set("practice_type_code", practiceTypeCode);
    return this.client.request<InvoiceCompanySuggestion>(
      `/api/crm/practices/invoice-company/suggestion?${params.toString()}`,
    );
  }

  /**
   * Existing companies matching what is typed in the invoice-company field.
   * Matching (case, PT/CV/Tbk, word order, NPWP) lives on the backend only.
   */
  async searchInvoiceCompanies(
    clientId: number,
    query: string,
  ): Promise<{ companies: InvoiceCompanyMatch[] }> {
    const params = new URLSearchParams({
      client_id: String(clientId),
      q: query,
    });
    return this.client.request<{ companies: InvoiceCompanyMatch[] }>(
      `/api/crm/practices/invoice-company/search?${params.toString()}`,
    );
  }

  /**
   * Create a new practice/case
   */
  async createPractice(data: CreatePracticeParams): Promise<Practice> {
    // Note: trailing slash required to avoid 307 redirect which converts POST to GET
    return this.client.request<Practice>(
      `/api/crm/practices/`,
      {
        method: "POST",
        body: JSON.stringify(data),
      },
      60000, // 60 second timeout for creation
    );
  }

  /**
   * Update a practice/case (status, priority, notes, etc.)
   */
  async updatePractice(
    practiceId: number,
    updates: Partial<{
      status: string;
      practice_type_code: string; // pick/change the service after creation
      priority: string;
      quoted_price: number;
      actual_price: number;
      payment_status: string;
      assigned_to: string | null;
      notes: string;
      client_visible: boolean; // true shows the practice in the client portal
      start_date: string | null;
      pph: PphSelection | null; // null clears it; tax team and CRM admins only
    }> &
      InvoiceCompanyParams,
  ): Promise<Practice> {
    // Note: trailing slash required to avoid 307 redirect which converts PATCH to GET
    return this.client.request<Practice>(
      `/api/crm/practices/${practiceId}/`,
      {
        method: "PATCH",
        body: JSON.stringify(updates),
      },
      60000, // 60 second timeout
    );
  }

  /**
   * Get a single client by ID
   */
  async getClient(clientId: number): Promise<Client> {
    return this.client.request<Client>(
      `/api/crm/clients/${clientId}`,
      undefined,
      10000,
    );
  }

  /**
   * Get client by email address (returns null if not found)
   */
  async getClientByEmail(email: string): Promise<Client | null> {
    try {
      return await this.client.request<Client>(
        `/api/crm/clients/by-email/${encodeURIComponent(email)}`,
      );
    } catch (error) {
      // 404 means client not found - return null instead of throwing.
      // Must be the STATUS, not the message: `message.includes("404")` also
      // matches a 5xx whose detail happens to mention 404 (e.g. an upstream
      // error), and returning null there reports "no such client" for what was
      // actually a service failure.
      if (error instanceof ApiError && error.statusCode === 404) {
        return null;
      }
      throw error;
    }
  }

  /**
   * Get full client summary with cases, interactions, renewals
   */
  async getClientSummary(clientId: number): Promise<ClientSummary> {
    return this.client.request<ClientSummary>(
      `/api/crm/clients/${clientId}/summary`,
      undefined,
      10000,
    );
  }

  async getClientRecap(
    clientId: number,
    scope: "immigration" | "company",
    companyId?: number,
  ): Promise<ClientRecap> {
    const q = new URLSearchParams({ scope });
    if (companyId != null) q.set("company_id", String(companyId));
    return this.client.request<ClientRecap>(
      `/api/crm/clients/${clientId}/recap?${q.toString()}`,
      undefined,
      15000,
    );
  }

  /**
   * Get AI-generated L1 cross-folder summary for a client.
   *
   * Produced by the CRM-Guardian gemini CLI worker:
   *   scripts/crm_guardian_gemini_cli_worker.py
   *
   * Returns one of three states (per response.status):
   *   - 'available'     → summary populated, render full L1ClientSummary
   *   - 'not_generated' → worker never ran on this client; show CTA
   *   - 'pending'       → queue row in 'pending' or 'running' state
   *
   * 404 if client missing or RBAC denies.
   */
  async getClientAiSummary(clientId: number): Promise<AiSummaryResponse> {
    return this.client.request<AiSummaryResponse>(
      `/api/crm/clients/${clientId}/ai-summary`,
      undefined,
      10000,
    );
  }

  /**
   * Get Zantara Captain WhatsApp case cards for a client.
   */
  async getClientWaCaseIntelligence(
    clientId: number,
    limit: number = 12,
  ): Promise<WaCaseIntelligenceResponse> {
    return this.client.request<WaCaseIntelligenceResponse>(
      `/api/crm/clients/${clientId}/wa-case-intelligence?limit=${limit}`,
      undefined,
      10000,
    );
  }

  /**
   * Get client interaction timeline
   */
  async getClientTimeline(
    clientId: number,
    limit: number = 50,
  ): Promise<Interaction[]> {
    // Backend returns {client_id, total_interactions, timeline: Interaction[]}
    const response = await this.client.request<{ timeline: Interaction[] }>(
      `/api/crm/interactions/client/${clientId}/timeline?limit=${limit}`,
      undefined,
      10000,
    );
    return Array.isArray(response.timeline) ? response.timeline : [];
  }

  /**
   * Get practices for a specific client
   */
  async getClientPractices(clientId: number): Promise<Practice[]> {
    return this.client.request<Practice[]>(
      `/api/crm/practices/?client_id=${clientId}`,
    );
  }

  // ============================================
  // CLIENT PROFILE (Enhanced)
  // ============================================

  /**
   * Get enhanced client profile with family, documents, alerts
   */
  async getClientProfile(clientId: number): Promise<ClientProfile> {
    return this.client.request<ClientProfile>(
      `/api/crm/clients/${clientId}/profile`,
    );
  }

  /**
   * Update client profile (avatar, Google Drive folder, etc.)
   */
  async updateClientProfile(
    clientId: number,
    updates: Partial<{
      avatar_url: string;
      google_drive_folder_id: string;
      date_of_birth: string;
      passport_expiry: string;
      company_name: string;
    }>,
  ): Promise<{ success: boolean }> {
    return this.client.request<{ success: boolean }>(
      `/api/crm/clients/${clientId}/profile`,
      {
        method: "PATCH",
        body: JSON.stringify(updates),
      },
    );
  }

  // ============================================
  // FAMILY MEMBERS
  // ============================================

  /**
   * Get family members for a client
   */
  async getFamilyMembers(clientId: number): Promise<FamilyMember[]> {
    return this.client.request<FamilyMember[]>(
      `/api/crm/clients/${clientId}/family`,
    );
  }

  /**
   * Add a family member
   */
  async createFamilyMember(
    clientId: number,
    data: FamilyMemberCreate,
  ): Promise<{ id: number; success: boolean }> {
    return this.client.request<{ id: number; success: boolean }>(
      `/api/crm/clients/${clientId}/family`,
      {
        method: "POST",
        body: JSON.stringify(data),
      },
    );
  }

  /**
   * Update a family member
   */
  async updateFamilyMember(
    clientId: number,
    memberId: number,
    updates: Partial<FamilyMemberCreate>,
  ): Promise<{ success: boolean }> {
    return this.client.request<{ success: boolean }>(
      `/api/crm/clients/${clientId}/family/${memberId}`,
      {
        method: "PATCH",
        body: JSON.stringify(updates),
      },
    );
  }

  /**
   * Delete a family member
   */
  async deleteFamilyMember(
    clientId: number,
    memberId: number,
  ): Promise<{ success: boolean }> {
    return this.client.request<{ success: boolean }>(
      `/api/crm/clients/${clientId}/family/${memberId}`,
      { method: "DELETE" },
    );
  }

  // ============================================
  // DOCUMENTS
  // ============================================

  /**
   * Get documents for a client
   */
  async getClientDocuments(
    clientId: number,
    category?: string,
    includeArchived?: boolean,
  ): Promise<ClientDocument[]> {
    const params = new URLSearchParams();
    if (category) params.append("category", category);
    if (includeArchived) params.append("include_archived", "true");
    const query = params.toString();
    return this.client.request<ClientDocument[]>(
      `/api/crm/clients/${clientId}/documents${query ? `?${query}` : ""}`,
    );
  }

  /**
   * Add a document
   */
  async createDocument(
    clientId: number,
    data: DocumentCreate,
  ): Promise<{ id: number; success: boolean }> {
    return this.client.request<{ id: number; success: boolean }>(
      `/api/crm/clients/${clientId}/documents`,
      {
        method: "POST",
        body: JSON.stringify(data),
      },
    );
  }

  /**
   * Upload a document via base64 with optional subfolder hint for visa rotation
   */
  async uploadDocumentBase64(
    clientId: number,
    data: {
      file: string;
      file_name: string;
      document_type: string;
      mime_type?: string;
      notes?: string;
      subfolder_hint?: string;
      document_category?: string;
      expiry_date?: string;
      family_member_id?: number;
    },
  ): Promise<{
    success: boolean;
    document_id?: number;
    file_url?: string;
    ocr_triggered?: boolean;
  }> {
    return this.client.request<{
      success: boolean;
      document_id?: number;
      file_url?: string;
      ocr_triggered?: boolean;
    }>(`/api/crm/clients/${clientId}/documents/upload`, {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  /**
   * Update a document
   */
  async updateDocument(
    clientId: number,
    docId: number,
    updates: Omit<
      Partial<
        DocumentCreate & {
          status: string;
          is_archived: boolean;
          client_visible: boolean;
        }
      >,
      "expiry_date" | "family_member_id"
    > & {
      issue_date?: string | null;
      expiry_date?: string | null;
      // null files the document under the client in person (be-crm-h43b).
      family_member_id?: number | null;
    },
  ): Promise<{ success: boolean }> {
    return this.client.request<{ success: boolean }>(
      `/api/crm/clients/${clientId}/documents/${docId}`,
      {
        method: "PATCH",
        body: JSON.stringify(updates),
      },
    );
  }

  /**
   * Archive or delete a document
   */
  async deleteDocument(
    clientId: number,
    docId: number,
    permanent?: boolean,
  ): Promise<{ success: boolean; action: string }> {
    return this.client.request<{ success: boolean; action: string }>(
      `/api/crm/clients/${clientId}/documents/${docId}${permanent ? "?permanent=true" : ""}`,
      { method: "DELETE" },
    );
  }

  /**
   * Queue again the client's passports whose reading stopped because the
   * reader was unavailable (`ClientDocument.passport_reread`).
   */
  async rereadPassports(clientId: number): Promise<{ queued: number }> {
    return this.client.request<{ queued: number }>(
      `/api/crm/clients/${clientId}/passport-reread`,
      { method: "POST" },
    );
  }

  /**
   * Upload a document directly into one of the client's (or linked company's)
   * Drive tax folders. Requires an admin or a team member associated with the
   * client profile.
   */
  async uploadClientTaxDocument(
    clientId: number,
    folderId: string,
    file: File,
  ): Promise<{
    success: boolean;
    file: {
      id: string;
      name: string;
      mime_type: string;
      size: number;
      modified_time?: string | null;
      web_view_link?: string | null;
      is_folder: boolean;
    };
  }> {
    const formData = new FormData();
    formData.append("file", file);
    formData.append("folder_id", folderId);
    return this.client.request(
      `/api/crm/clients/${clientId}/tax-documents/upload`,
      {
        method: "POST",
        body: formData,
      },
      60000,
    );
  }

  /**
   * Rename a document inside the client's (or linked company's) Drive tax folders.
   */
  async renameClientTaxDocument(
    clientId: number,
    fileId: string,
    name: string,
  ): Promise<{
    success: boolean;
    file: {
      id: string;
      name: string;
      mime_type: string;
      size: number;
      modified_time?: string | null;
      web_view_link?: string | null;
      is_folder: boolean;
    };
  }> {
    return this.client.request(
      `/api/crm/clients/${clientId}/tax-documents/${encodeURIComponent(fileId)}`,
      {
        method: "PATCH",
        body: JSON.stringify({ name }),
      },
    );
  }

  /**
   * Replace a document's file content in-place (and optionally rename it) inside
   * the client's (or linked company's) Drive tax folders.
   */
  async replaceClientTaxDocument(
    clientId: number,
    fileId: string,
    file: File,
    name?: string,
  ): Promise<{
    success: boolean;
    file: {
      id: string;
      name: string;
      mime_type: string;
      size: number;
      modified_time?: string | null;
      web_view_link?: string | null;
      is_folder: boolean;
    };
  }> {
    const formData = new FormData();
    formData.append("file", file);
    if (name && name.trim()) {
      formData.append("name", name.trim());
    }
    return this.client.request(
      `/api/crm/clients/${clientId}/tax-documents/${encodeURIComponent(fileId)}/content`,
      {
        method: "PUT",
        body: formData,
      },
      60000,
    );
  }

  /**
   * Move a document in the client's (or linked company's) Drive tax folders to
   * Google Drive Trash (recoverable).
   */
  async deleteClientTaxDocument(
    clientId: number,
    fileId: string,
  ): Promise<{ success: boolean; file_id: string; trashed: boolean }> {
    return this.client.request(
      `/api/crm/clients/${clientId}/tax-documents/${encodeURIComponent(fileId)}`,
      { method: "DELETE" },
    );
  }

  /**
   * Get document categories for dropdowns
   */
  async getDocumentCategories(): Promise<DocumentCategory[]> {
    return this.client.request<DocumentCategory[]>(
      "/api/crm/document-categories",
    );
  }

  // ============================================
  // EXPIRY ALERTS
  // ============================================

  /**
   * Get all expiry alerts (for team dashboard)
   */
  async getExpiryAlerts(params?: {
    alertColor?: "expired" | "red" | "yellow";
    assignedTo?: string;
    limit?: number;
  }): Promise<ExpiryAlert[]> {
    const queryParams = new URLSearchParams();
    if (params?.alertColor)
      queryParams.append("alert_color", params.alertColor);
    if (params?.assignedTo)
      queryParams.append("assigned_to", params.assignedTo);
    if (params?.limit) queryParams.append("limit", params.limit.toString());
    const query = queryParams.toString();
    return this.client.request<ExpiryAlert[]>(
      `/api/crm/expiry-alerts${query ? `?${query}` : ""}`,
    );
  }

  /**
   * Get expiry alerts summary for dashboard
   */
  async getExpiryAlertsSummary(): Promise<ExpiryAlertsSummary> {
    return this.client.request<ExpiryAlertsSummary>(
      "/api/crm/expiry-alerts/summary",
    );
  }

  // ============================================
  // CLIENT MANAGEMENT
  // ============================================

  /**
   * Delete a client (soft delete - marks as inactive)
   * Only admins or authorized team members should call this
   */
  async deleteClient(
    clientId: number,
    deletedBy: string,
  ): Promise<{ success: boolean; message: string }> {
    return this.client.request<{ success: boolean; message: string }>(
      `/api/crm/clients/${clientId}?deleted_by=${encodeURIComponent(deletedBy)}`,
      { method: "DELETE" },
    );
  }

  /**
   * Update a client's basic information
   */
  async updateClient(
    clientId: number,
    updates: Partial<{
      full_name: string;
      email: string;
      phone: string;
      whatsapp: string;
      nationality: string;
      passport_number: string;
      status: string;
      client_type: string;
      assigned_to: string;
      tax_consultant: string | null;
      address: string;
      notes: string;
      tags: string[];
      google_drive_folder_id: string;
      avatar_url: string;
      passport_expiry: string;
      date_of_birth: string;
      birthplace: string;
      company_name: string;
      allow_duplicate_phone?: boolean;
    }>,
    updatedBy: string,
  ): Promise<Client> {
    return this.client.request<Client>(
      `/api/crm/clients/${clientId}?updated_by=${encodeURIComponent(updatedBy)}`,
      {
        method: "PATCH",
        body: JSON.stringify(updates),
      },
    );
  }

  /**
   * Delete a practice/case (soft delete - marks as cancelled)
   * Only admins or the client's lead can delete practices
   */
  async deletePractice(
    practiceId: number,
    deletedBy: string,
  ): Promise<{ success: boolean; message: string }> {
    return this.client.request<{ success: boolean; message: string }>(
      `/api/crm/practices/${practiceId}?deleted_by=${encodeURIComponent(deletedBy)}`,
      { method: "DELETE" },
    );
  }

  /**
   * Create an interaction/note for a client
   */
  async createInteraction(data: {
    client_id: number;
    interaction_type:
      "note" | "chat" | "email" | "whatsapp" | "call" | "meeting";
    summary: string;
    subject?: string;
    team_member: string;
    direction?: "inbound" | "outbound";
    practice_id?: number;
    /** Backend allows web_chat, gmail, whatsapp, phone, in_person; omitted keeps in_person. */
    channel?: "web_chat" | "gmail" | "whatsapp" | "phone" | "in_person" | null;
  }): Promise<Interaction> {
    return this.client.request<Interaction>("/api/crm/interactions/", {
      method: "POST",
      body: JSON.stringify({
        ...data,
        direction: data.direction || "outbound",
        channel: data.channel === undefined ? "in_person" : data.channel,
      }),
    });
  }

  /**
   * Upload a client avatar image to storage (Tigris) and set avatar_url to the
   * returned public URL. Replaces the legacy base64-into-avatar_url path that
   * bloated the clients list. Backend: POST /api/crm/clients/{id}/avatar.
   */
  async uploadClientAvatar(
    clientId: number,
    file: File,
  ): Promise<{ success: boolean; avatar_url: string }> {
    const formData = new FormData();
    formData.append("file", file);
    return this.client.request(`/api/crm/clients/${clientId}/avatar`, {
      method: "POST",
      body: formData,
    });
  }

  // ============================================
  // COMPANIES (Company-Centric CRM)
  // ============================================

  /**
   * Search for a company by name (ILIKE match, returns first match with associates)
   */
  async searchCompanyByName(name: string): Promise<
    | (Company & {
        associates: Array<{
          link_id: number;
          client_id: number;
          client_name: string;
          role: string;
          is_primary: boolean;
          ownership_percentage?: number;
          shares_count?: number;
          share_nominal_value?: number;
          start_date?: string;
          status: string;
        }>;
      })
    | null
  > {
    return this.client.request(
      `/api/crm/companies/by-name?name=${encodeURIComponent(name)}`,
    );
  }

  /**
   * Get all companies for a client
   */
  async getClientCompanies(clientId: number): Promise<ClientCompanyLink[]> {
    return this.client.request<ClientCompanyLink[]>(
      `/api/crm/companies/by-client/${clientId}`,
    );
  }

  /**
   * Create a new company
   */
  async createCompany(data: {
    company_name: string;
    company_type?: string;
    kbli_code?: string;
    nib?: string;
    npwp_company?: string;
    registered_address?: string;
    city?: string;
    province?: string;
    company_email?: string;
    company_phone?: string;
    /** The same-name warning was shown and it is a different company. */
    confirm_duplicate_name?: boolean;
  }): Promise<{
    id: number;
    uuid: string;
    company_name: string;
    status: string;
    message: string;
  }> {
    return this.client.request<{
      id: number;
      uuid: string;
      company_name: string;
      status: string;
      message: string;
    }>("/api/crm/companies", {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  /**
   * Link a client to a company
   */
  async linkClientToCompany(
    clientId: number,
    companyId: number,
    data: {
      role?: string;
      is_primary?: boolean;
      ownership_percentage?: number;
      shares_count?: number;
      start_date?: string;
    },
  ): Promise<{ link_id: number; message: string }> {
    return this.client.request<{ link_id: number; message: string }>(
      `/api/crm/companies/${companyId}/clients/${clientId}/link`,
      {
        method: "POST",
        body: JSON.stringify(data),
      },
    );
  }

  /**
   * Unlink a client from a company
   */
  async unlinkClientFromCompany(
    clientId: number,
    companyId: number,
  ): Promise<{ message: string }> {
    return this.client.request<{ message: string }>(
      `/api/crm/companies/${companyId}/clients/${clientId}/link`,
      { method: "DELETE" },
    );
  }

  /**
   * Get company details
   */
  async getCompany(companyId: number): Promise<
    Company & {
      associates: ClientCompanyLink[];
      documents: CompanyDocument[];
      tax_record?: TaxRecord;
    }
  > {
    return this.client.request<
      Company & {
        associates: ClientCompanyLink[];
        documents: CompanyDocument[];
        tax_record?: TaxRecord;
      }
    >(`/api/crm/companies/${companyId}`);
  }

  /**
   * Get informational Drive source links (staff only)
   */
  async getCompanyDriveSources(
    companyId: number,
  ): Promise<CompanyDriveSources> {
    return this.client.request<CompanyDriveSources>(
      `/api/crm/companies/${companyId}/drive-sources`,
    );
  }

  /** Get company documents. */
  async getCompanyDocuments(
    companyId: number,
    docType?: string,
  ): Promise<CompanyDocument[]> {
    const params = new URLSearchParams();
    if (docType) params.append("doc_type", docType);
    const query = params.toString();
    return this.client.request<CompanyDocument[]>(
      `/api/crm/companies/${companyId}/documents${query ? `?${query}` : ""}`,
    );
  }

  /**
   * Update company details
   */
  async updateCompany(
    companyId: number,
    data: Partial<{
      company_name: string;
      company_type: string;
      kbli_code: string;
      nib: string;
      npwp_company: string;
      akta_pendirian_no: string;
      akta_pendirian_date: string | null;
      akta_perubahan_no: string;
      akta_perubahan_date: string | null;
      sk_menhumkam_no: string;
      sk_menhumkam_date: string | null;
      registered_address: string;
      office_address: string;
      city: string;
      province: string;
      postal_code: string;
      company_phone: string;
      company_email: string;
      status: string;
    }>,
  ): Promise<{
    id: number;
    company_name: string;
    message: string;
    warnings?: { code: string; message: string }[];
  }> {
    return this.client.request<{
      id: number;
      company_name: string;
      message: string;
      warnings?: { code: string; message: string }[];
    }>(`/api/crm/companies/${companyId}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    });
  }

  /**
   * Get company tax record
   */
  async getCompanyTax(companyId: number): Promise<TaxRecord> {
    return this.client.request<TaxRecord>(
      `/api/crm/companies/${companyId}/tax`,
    );
  }

  // ============================================
  // REQUIRED DOCUMENTS
  // ============================================

  /**
   * Get required documents for a practice (CRM view)
   */
  async getRequiredDocuments(practiceId: number): Promise<RequiredDocument[]> {
    return this.client.request<RequiredDocument[]>(
      `/api/crm/practices/${practiceId}/required-documents`,
    );
  }

  /**
   * Add a required document to a practice
   */
  async addRequiredDocument(
    practiceId: number,
    data: RequiredDocumentCreate,
  ): Promise<RequiredDocument> {
    return this.client.request<RequiredDocument>(
      `/api/crm/practices/${practiceId}/required-documents`,
      {
        method: "POST",
        body: JSON.stringify(data),
      },
    );
  }

  /**
   * Update a required document (team member review)
   */
  async updateRequiredDocument(
    practiceId: number,
    docId: number,
    data: RequiredDocumentUpdate,
  ): Promise<RequiredDocument> {
    return this.client.request<RequiredDocument>(
      `/api/crm/practices/${practiceId}/required-documents/${docId}`,
      {
        method: "PATCH",
        body: JSON.stringify(data),
      },
    );
  }

  /**
   * Delete a required document
   */
  async deleteRequiredDocument(
    practiceId: number,
    docId: number,
  ): Promise<{ success: boolean; message: string }> {
    return this.client.request<{ success: boolean; message: string }>(
      `/api/crm/practices/${practiceId}/required-documents/${docId}`,
      { method: "DELETE" },
    );
  }

  /**
   * Client: Get required documents across all practices (Portal view)
   */
  async getClientRequiredDocuments(
    clientId: number,
  ): Promise<ClientRequiredDocument[]> {
    return this.client.request<ClientRequiredDocument[]>(
      `/api/crm/clients/client/${clientId}/required-documents`,
    );
  }

  /**
   * Client: Upload a document for a required field
   */
  async uploadClientDocument(
    practiceId: number,
    data: ClientDocumentUpload,
  ): Promise<{ success: boolean; document_id: number; message: string }> {
    return this.client.request<{
      success: boolean;
      document_id: number;
      message: string;
    }>(`/api/crm/practices/${practiceId}/upload-client-document`, {
      method: "POST",
      body: JSON.stringify(data),
    });
  }

  // ============================================================================
  // Portal Access (invitation to my.balizero.com)
  // ============================================================================

  /**
   * Does this client have portal access yet, and is an invite already pending?
   * Read-only: RBAC requires the caller to be the client's assigned team
   * member, its creator, or a CRM admin.
   */
  async getPortalStatus(clientId: number): Promise<PortalAccessStatus> {
    const resp = await this.client.request<{
      success: boolean;
      data: PortalAccessStatus;
    }>(`/api/crm/portal/clients/${clientId}/status`);
    return resp.data;
  }

  /**
   * Mint a portal invitation and mail it to the client through Brevo.
   *
   * DELIBERATELY calls `/api/portal/invite/send` rather than the
   * namespace-matching `/api/crm/portal/clients/{id}/invite`. Both mint the
   * same invitation through the same InviteService, but only this one reports
   * `email_sent` / `email_error`; the CRM-namespace twin answers a flat
   * `{success: true}` whether or not the mail actually left. Since the whole
   * point of this control is that a consultant knows the client can now get in,
   * a UI that says "sent" when nothing was sent is the failure mode worth
   * paying one namespace inconsistency to avoid.
   *
   * `email` is required by this endpoint (the CRM twin defaults it from
   * `clients.email`), so callers pass the client's own address.
   *
   * The raw invite token is never in the response: the backend strips `token`
   * and `invite_url` at the router boundary because the email is their only
   * legitimate channel.
   *
   * Expect 403 when the caller is not the client's assigned team member.
   */
  async sendPortalInvite(
    clientId: number,
    email: string,
  ): Promise<{ emailSent: boolean; emailError: string | null }> {
    const resp = await this.client.request<{
      success: boolean;
      message: string;
      email_sent: boolean;
      email_error: string | null;
    }>(`/api/portal/invite/send`, {
      method: "POST",
      body: JSON.stringify({ client_id: clientId, email }),
    });
    return {
      emailSent: Boolean(resp.email_sent),
      emailError: resp.email_error ?? null,
    };
  }

  // ============================================================================
  // Portal Messages (team ↔ client messaging bridge)
  // ============================================================================

  async getPortalMessages(
    clientId: number,
    limit = 50,
    offset = 0,
  ): Promise<{ messages: PortalMessageThread[]; total: number }> {
    const resp = await this.client.request<{
      success: boolean;
      data: { messages: RawPortalMessage[]; total: number };
    }>(
      `/api/crm/portal/clients/${clientId}/messages?limit=${limit}&offset=${offset}`,
    );
    return {
      ...resp.data,
      messages: (resp.data.messages ?? []).map(normalizePortalMessage),
    };
  }

  async sendPortalMessage(
    clientId: number,
    content: string,
    subject?: string,
    practiceId?: number,
  ): Promise<PortalMessageThread> {
    const resp = await this.client.request<{
      success: boolean;
      data: PortalMessageThread;
    }>(`/api/crm/portal/clients/${clientId}/messages`, {
      method: "POST",
      body: JSON.stringify({ content, subject, practice_id: practiceId }),
    });
    return resp.data;
  }

  async markPortalMessageRead(
    clientId: number,
    messageId: number,
  ): Promise<void> {
    await this.client.request(
      `/api/crm/portal/clients/${clientId}/messages/${messageId}/read`,
      { method: "POST" },
    );
  }

  async getClientUploadsToCheck(limit = 10): Promise<ClientUploadsToCheck> {
    return this.client.request<ClientUploadsToCheck>(
      `/api/crm/notifications/client-uploads?limit=${limit}`,
    );
  }

  async getReuseProposalsToConfirm(
    limit = 10,
  ): Promise<ReuseProposalsToConfirm> {
    return this.client.request<ReuseProposalsToConfirm>(
      `/api/crm/notifications/reuse-proposals?limit=${limit}`,
    );
  }

  async getPortalUnreadCount(): Promise<{
    total_unread: number;
    total_pending?: number;
    pending_by_client?: {
      client_id: number;
      client_name: string;
      pending_count: number;
    }[];
    team_total_pending?: number;
    team_pending_by_client?: {
      client_id: number;
      client_name: string;
      pending_count: number;
      assigned_to_name: string | null;
    }[];
    by_client: {
      client_id: number;
      client_name: string;
      unread_count: number;
    }[];
  }> {
    const resp = await this.client.request<{
      success: boolean;
      data: {
        total_unread: number;
        total_pending?: number;
        pending_by_client?: {
          client_id: number;
          client_name: string;
          pending_count: number;
        }[];
        team_total_pending?: number;
        team_pending_by_client?: {
          client_id: number;
          client_name: string;
          pending_count: number;
          assigned_to_name: string | null;
        }[];
        by_client: {
          client_id: number;
          client_name: string;
          unread_count: number;
        }[];
      };
    }>("/api/crm/portal/messages/unread-count");
    return resp.data;
  }

  /**
   * An answer asked as `sub`, still theirs when it comes, and of the shape it was promised in;
   * nobody else's is taken, nor one that a page would break on.
   */
  private async readAs<T>(
    sub: string,
    endpoint: string,
    isRight: (value: unknown) => value is T,
  ): Promise<T> {
    const response = await this.client.requestWithCredential?.<T>(endpoint);
    if (
      !response ||
      response.sentSub !== sub ||
      !acceptResponse(response, readSessionIdentity())
    ) {
      throw new ApiError("Your session changed. Reload the messages.", 403);
    }
    if (!isRight(response.data)) {
      throw new ApiError("The answer could not be read.", 502);
    }
    return response.data;
  }

  /** The messages waiting for `sub`, written from today's facts. */
  async getClientMessages(sub: string): Promise<ClientMessages> {
    return this.readAs(sub, "/api/crm/client-messages", isClientMessages);
  }

  /** Whose stay ends, and what `sub` should do about it. */
  async getRenewals(sub: string): Promise<Renewals> {
    return this.readAs(sub, "/api/crm/renewals", isRenewals);
  }

  /** Where `sub` goes to connect their own mailbox. */
  async getMailboxConnectUrl(sub: string): Promise<{ auth_url: string }> {
    return this.readAs(sub, "/api/integrations/zoho/auth/url", isMailboxLink);
  }

  /** List outbound client follow-up drafts (Legge 5 human approval queue). */
  async getClientDrafts(
    clientId: number,
    status:
      | "pending_review"
      | "queued"
      | "needs_reconciliation"
      | "actionable"
      | "sent"
      | "dismissed"
      | "all" = "actionable",
    limit = 15,
  ): Promise<ClientOutboundDraftList> {
    const params = new URLSearchParams({ status, limit: String(limit) });
    return this.client.request<ClientOutboundDraftList>(
      `/api/crm/clients/${clientId}/drafts?${params.toString()}`,
    );
  }

  /** Human staff edit of a pending_review or send_failed outbound draft. */
  async updateClientDraft(
    clientId: number,
    draftId: number,
    data: {
      language?: ClientOutboundDraftLanguage;
      subject?: string;
      body?: string;
    },
  ): Promise<ClientOutboundDraft> {
    return this.client.request<ClientOutboundDraft>(
      `/api/crm/clients/${clientId}/drafts/${draftId}`,
      {
        method: "PATCH",
        body: JSON.stringify(data),
      },
    );
  }

  /** Dismiss a pending_review or send_failed outbound draft without contacting client. */
  async dismissClientDraft(
    clientId: number,
    draftId: number,
  ): Promise<ClientOutboundDraft> {
    return this.client.request<ClientOutboundDraft>(
      `/api/crm/clients/${clientId}/drafts/${draftId}/dismiss`,
      {
        method: "POST",
      },
    );
  }

  /** Approve and send an outbound draft strictly under the human staff member's session. */
  async approveAndSendClientDraft(
    clientId: number,
    draftId: number,
    data?: {
      subject?: string;
      body?: string;
      confirm_manual_whatsapp?: boolean;
      confirm_manual_sent?: boolean;
      force_retry_after_reconciliation?: boolean;
      by_email?: boolean;
      facts?: string;
    },
  ): Promise<ClientOutboundDraft> {
    return this.client.request<ClientOutboundDraft>(
      `/api/crm/clients/${clientId}/drafts/${draftId}/approve-send`,
      {
        method: "POST",
        body: JSON.stringify(data ?? {}),
      },
      // The server gives Zoho two minutes: giving up before it would leave the outcome unknown.
      data?.by_email ? 130_000 : undefined,
    );
  }
}
