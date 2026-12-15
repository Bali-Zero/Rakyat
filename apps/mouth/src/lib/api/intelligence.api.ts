import { api } from "@/lib/api";
import { logger } from "@/lib/logger";

export { detectionKind, type DetectionKind } from "./detection-kind";

export interface StagingItem {
  id: string;
  type: "visa" | "news";
  title: string;
  status:
    | "pending"
    | "approved"
    | "rejected"
    | "publishing"
    | "publication_pending"
    | "published";
  detected_at: string;
  source: string;
  // "scraper_auto" is what the scraper writes; see detectionKind().
  detection_type: "NEW" | "UPDATED" | "scraper_auto" | (string & {});
  content?: string;
  is_critical?: boolean;
  cover_image?: string; // Optional for tests
  source_name?: string;
  category?: string; // Article category for publishing
}

export interface StagingResponse {
  items: StagingItem[];
  count: number;
}

export interface ApproveResponse {
  success: boolean;
  message: string;
  id: string;
  /** True when an earlier approve had already ingested the item (visa approve). */
  already_approved?: boolean;
  /** Who approved the item, recorded by the backend (visa approve). */
  approved_by?: string | null;
  approved_at?: string | null;
}

export interface PublishResponse {
  success: boolean;
  message: string;
  id: string;
  title: string;
  status?: StagingItem["status"];
  published_url: string | null;
  published_at: string | null;
  publication_requested_at?: string | null;
  collection: string;
  pull_request_number?: number | null;
  auto_merge_enabled?: boolean | null;
}

export type PublishPosition =
  | "latest"
  | "hero_main"
  | "hero_2"
  | "hero_3"
  | "hero_4"
  | "hero_5"
  | "insight_1"
  | "insight_2"
  | "insight_3";

export interface SystemMetrics {
  agent_status: "active" | "idle" | "error";
  last_run: string | null;
  items_processed_today: number;
}

export interface EditStagingItemRequest {
  title?: string;
  content?: string;
  category?: string;
}

export interface CoverImageUploadRequest {
  cover_image_base64: string;
  cover_image_filename?: string;
}

export interface IntelligenceAnalytics {
  period_days: number;
  summary: {
    total_processed: number;
    total_approved: number;
    total_rejected: number;
    total_published: number;
    approval_rate: number;
    rejection_rate: number;
  };
  daily_trends: Array<{
    date: string;
    processed: number;
    approved: number;
    rejected: number;
    published: number;
  }>;
  type_breakdown: {
    visa: { processed: number; approved: number; rejected: number };
    news: {
      processed: number;
      approved: number;
      rejected: number;
      published: number;
    };
  };
  detection_type_breakdown: {
    NEW: number;
    UPDATED: number;
  };
}

export const intelligenceApi = {
  /**
   * Get pending items from staging
   */
  getPendingItems: async (
    type: "all" | "visa" | "news" = "all",
  ): Promise<StagingResponse> => {
    const endpoint = `/api/intel/staging/pending?type=${type}`;
    const startTime = performance.now();

    logger.apiCall(endpoint, "GET", {
      itemType: type === "all" ? undefined : type,
    });

    try {
      const response = await api.request<StagingResponse>(endpoint);
      const responseTime = performance.now() - startTime;

      logger.apiSuccess(endpoint, responseTime, {
        itemType: type === "all" ? undefined : type,
        metadata: { count: response.count },
      });

      return response;
    } catch (error) {
      logger.apiError(endpoint, error as Error, {
        itemType: type === "all" ? undefined : type,
      });
      throw error;
    }
  },

  /**
   * Get preview of staging item (full content)
   */
  getPreview: async (
    type: "visa" | "news",
    id: string,
  ): Promise<StagingItem> => {
    const endpoint = `/api/intel/staging/preview/${type}/${id}`;
    const startTime = performance.now();

    logger.apiCall(endpoint, "GET", { itemType: type, itemId: id });

    try {
      const response = await api.request<StagingItem>(endpoint);
      const responseTime = performance.now() - startTime;

      logger.apiSuccess(endpoint, responseTime, {
        itemType: type,
        itemId: id,
        metadata: { title: response.title },
      });

      return response;
    } catch (error) {
      logger.apiError(endpoint, error as Error, { itemType: type, itemId: id });
      throw error;
    }
  },

  /**
   * Approve item and ingest to Qdrant
   */
  approveItem: async (
    type: "visa" | "news",
    id: string,
  ): Promise<ApproveResponse> => {
    const endpoint = `/api/intel/staging/approve/${type}/${id}`;
    const startTime = performance.now();

    logger.apiCall(endpoint, "POST", {
      itemType: type,
      itemId: id,
      action: "approve",
    });

    try {
      const response = await api.request<ApproveResponse>(endpoint, {
        method: "POST",
      });
      const responseTime = performance.now() - startTime;

      logger.apiSuccess(endpoint, responseTime, {
        itemType: type,
        itemId: id,
        action: "approve",
        metadata: { success: response.success },
      });

      logger.userAction("approve_item", type, id);

      return response;
    } catch (error) {
      logger.apiError(endpoint, error as Error, {
        itemType: type,
        itemId: id,
        action: "approve",
      });
      throw error;
    }
  },

  /**
   * Reject item and archive
   */
  rejectItem: async (
    type: "visa" | "news",
    id: string,
  ): Promise<ApproveResponse> => {
    const endpoint = `/api/intel/staging/reject/${type}/${id}`;
    const startTime = performance.now();

    logger.apiCall(endpoint, "POST", {
      itemType: type,
      itemId: id,
      action: "reject",
    });

    try {
      const response = await api.request<ApproveResponse>(endpoint, {
        method: "POST",
      });
      const responseTime = performance.now() - startTime;

      logger.apiSuccess(endpoint, responseTime, {
        itemType: type,
        itemId: id,
        action: "reject",
        metadata: { success: response.success },
      });

      logger.userAction("reject_item", type, id);

      return response;
    } catch (error) {
      logger.apiError(endpoint, error as Error, {
        itemType: type,
        itemId: id,
        action: "reject",
      });
      throw error;
    }
  },

  /**
   * Publish item to knowledge base and register in anti-duplicate system
   */
  publishItem: async (
    type: "visa" | "news",
    id: string,
    position?: PublishPosition,
  ): Promise<PublishResponse> => {
    if (type === "news" && !position) {
      throw new Error(
        "News Room publication requires an explicit homepage position",
      );
    }
    const resolvedPosition = position ?? "latest";
    const endpoint = `/api/intel/staging/publish/${type}/${id}`;
    const startTime = performance.now();

    logger.apiCall(endpoint, "POST", {
      itemType: type,
      itemId: id,
      action: "publish",
      metadata: { position: resolvedPosition },
    });

    try {
      const response = await api.request<PublishResponse>(endpoint, {
        method: "POST",
        body: JSON.stringify({ position: resolvedPosition }),
      });
      const responseTime = performance.now() - startTime;

      logger.apiSuccess(endpoint, responseTime, {
        itemType: type,
        itemId: id,
        action: "publish",
        metadata: {
          success: response.success,
          published_url: response.published_url,
          collection: response.collection,
        },
      });

      logger.userAction("publish_item", type, id);

      return response;
    } catch (error) {
      logger.apiError(endpoint, error as Error, {
        itemType: type,
        itemId: id,
        action: "publish",
      });
      throw error;
    }
  },

  /**
   * Get system metrics for System Pulse dashboard
   */
  getMetrics: async (): Promise<SystemMetrics> => {
    const endpoint = `/api/intel/metrics`;
    const startTime = performance.now();

    logger.apiCall(endpoint, "GET", { action: "get_metrics" });

    try {
      const response = await api.request<SystemMetrics>(endpoint);
      const responseTime = performance.now() - startTime;

      logger.apiSuccess(endpoint, responseTime, {
        action: "get_metrics",
        metadata: {
          agent_status: response.agent_status,
          items_processed: response.items_processed_today,
        },
      });

      return response;
    } catch (error) {
      logger.apiError(endpoint, error as Error, { action: "get_metrics" });
      throw error;
    }
  },

  /**
   * Get historical analytics and trends
   */
  getAnalytics: async (days: number = 30): Promise<IntelligenceAnalytics> => {
    const endpoint = `/api/intel/analytics?days=${days}`;
    const startTime = performance.now();

    logger.apiCall(endpoint, "GET", {
      action: "get_analytics",
      metadata: { days },
    });

    try {
      const response = await api.request<IntelligenceAnalytics>(endpoint);
      const responseTime = performance.now() - startTime;

      logger.apiSuccess(endpoint, responseTime, {
        action: "get_analytics",
        metadata: {
          days,
          total_processed: response.summary.total_processed,
          approval_rate: response.summary.approval_rate,
        },
      });

      return response;
    } catch (error) {
      logger.apiError(endpoint, error as Error, {
        action: "get_analytics",
        metadata: { days },
      });
      throw error;
    }
  },

  /**
   * Edit staging item (title, content, category)
   */
  editItem: async (
    type: "visa" | "news",
    id: string,
    updates: EditStagingItemRequest,
  ): Promise<{
    success: boolean;
    message: string;
    id: string;
    updated_fields: Record<string, unknown>;
  }> => {
    const endpoint = `/api/intel/staging/${type}/${id}`;
    const startTime = performance.now();

    logger.apiCall(endpoint, "PUT", {
      itemType: type,
      itemId: id,
      action: "edit",
    });

    try {
      const response = await api.request<{
        success: boolean;
        message: string;
        id: string;
        updated_fields: Record<string, unknown>;
      }>(endpoint, {
        method: "PUT",
        body: JSON.stringify(updates),
      });
      const responseTime = performance.now() - startTime;

      logger.apiSuccess(endpoint, responseTime, {
        itemType: type,
        itemId: id,
        action: "edit",
        metadata: { success: response.success },
      });

      logger.userAction("edit_item", type, id);

      return response;
    } catch (error) {
      logger.apiError(endpoint, error as Error, {
        itemType: type,
        itemId: id,
        action: "edit",
      });
      throw error;
    }
  },

  /**
   * Upload cover image for staging item
   */
  uploadCoverImage: async (
    type: "visa" | "news",
    id: string,
    base64: string,
    filename?: string,
  ): Promise<{
    success: boolean;
    message: string;
    id: string;
    cover_image_path: string;
    cover_image_url: string;
  }> => {
    const endpoint = `/api/intel/staging/${type}/${id}/cover`;
    const startTime = performance.now();

    logger.apiCall(endpoint, "POST", {
      itemType: type,
      itemId: id,
      action: "upload_cover",
    });

    try {
      const response = await api.request<{
        success: boolean;
        message: string;
        id: string;
        cover_image_path: string;
        cover_image_url: string;
      }>(endpoint, {
        method: "POST",
        body: JSON.stringify({
          cover_image_base64: base64,
          cover_image_filename: filename,
        }),
      });
      const responseTime = performance.now() - startTime;

      logger.apiSuccess(endpoint, responseTime, {
        itemType: type,
        itemId: id,
        action: "upload_cover",
        metadata: { success: response.success },
      });

      logger.userAction("upload_cover_image", type, id);

      return response;
    } catch (error) {
      logger.apiError(endpoint, error as Error, {
        itemType: type,
        itemId: id,
        action: "upload_cover",
      });
      throw error;
    }
  },
};
