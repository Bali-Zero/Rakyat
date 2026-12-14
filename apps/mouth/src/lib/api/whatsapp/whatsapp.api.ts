/**
 * WhatsApp API Client
 * Optimized for Omnichannel Dashboard using the conversations table.
 */

import type { IApiClient } from "../types/api-client.types";
import type {
  SendWaVideoResponse,
  WhatsAppConversation,
  WhatsAppMessage,
  WaMirrorMessagesResponse,
  WaVideoClipSearchResponse,
} from "./whatsapp.types";

export class WhatsAppApi {
  constructor(private client: IApiClient) {}

  /**
   * Get wa-mirror (Baileys) messages tied to a CRM client or practice.
   * Backend route: /api/wa/messages (CRM-safe allowlist, RBAC enforced).
   */
  async getMirrorMessages(params: {
    clientId?: number;
    practiceId?: number;
    limit?: number;
    offset?: number;
  }): Promise<WaMirrorMessagesResponse> {
    const qs = new URLSearchParams();
    if (params.clientId != null) qs.set("client_id", String(params.clientId));
    if (params.practiceId != null)
      qs.set("practice_id", String(params.practiceId));
    qs.set("limit", String(params.limit ?? 50));
    qs.set("offset", String(params.offset ?? 0));
    return await this.client.request<WaMirrorMessagesResponse>(
      `/api/wa/messages?${qs.toString()}`,
    );
  }

  /**
   * Get WhatsApp conversations (grouped by phone number)
   */
  async getConversations(
    params: {
      limit?: number;
      offset?: number;
    } = {},
  ): Promise<WhatsAppConversation[]> {
    return await this.client.request<WhatsAppConversation[]>(
      `/api/whatsapp/conversations?limit=${params.limit || 50}&offset=${params.offset || 0}`,
    );
  }

  /**
   * Get messages for a specific phone number
   */
  async getMessages(
    phone: string,
    limit: number = 100,
  ): Promise<WhatsAppMessage[]> {
    return await this.client.request<WhatsAppMessage[]>(
      `/api/whatsapp/messages/${phone}?limit=${limit}`,
    );
  }

  /**
   * Send a WhatsApp message
   */
  async sendMessage(
    phone: string,
    text: string,
    replyToMessageId?: string,
  ): Promise<{ success: boolean; message_id?: string }> {
    return await this.client.request<{ success: boolean; message_id?: string }>(
      "/api/whatsapp/send",
      {
        method: "POST",
        body: JSON.stringify({
          phone,
          message: text,
          ...(replyToMessageId ? { reply_to: replyToMessageId } : {}),
        }),
      },
    );
  }

  /**
   * Search validated R2 wa/* quick-reply video clips.
   */
  async getVideoClips(
    params: {
      q?: string;
      language?: "en" | "id";
      series?: string;
      limit?: number;
    } = {},
  ): Promise<WaVideoClipSearchResponse> {
    const qs = new URLSearchParams();
    if (params.q && params.q.trim()) qs.set("q", params.q.trim());
    if (params.language) qs.set("language", params.language);
    if (params.series && params.series.trim()) qs.set("series", params.series.trim());
    if (params.limit != null) qs.set("limit", String(params.limit));
    const suffix = qs.toString();
    return await this.client.request<WaVideoClipSearchResponse>(
      suffix ? `/api/whatsapp/video-clips?${suffix}` : "/api/whatsapp/video-clips",
    );
  }

  /**
   * Send a catalog-validated WA quick-reply video clip via Meta Cloud API.
   */
  async sendVideo(params: {
    phone: string;
    videoId: string;
    caption?: string;
    replyTo?: string;
  }): Promise<SendWaVideoResponse> {
    return await this.client.request<SendWaVideoResponse>(
      "/api/whatsapp/send-video",
      {
        method: "POST",
        body: JSON.stringify({
          phone: params.phone,
          video_id: params.videoId,
          ...(params.caption && params.caption.trim()
            ? { caption: params.caption.trim() }
            : {}),
          ...(params.replyTo ? { reply_to: params.replyTo } : {}),
        }),
      },
    );
  }
}
