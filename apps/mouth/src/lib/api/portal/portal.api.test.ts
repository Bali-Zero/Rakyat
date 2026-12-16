import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { PortalApi } from "./portal.api";
import type { ApiClientBase } from "../client";
import type {
  PortalDashboard,
  VisaInfo,
  PortalCompany,
  TaxOverview,
  PortalDocument,
  MessagesResponse,
  PortalMessage,
  SendMessageRequest,
  PortalPreferences,
  PortalProfile,
  InviteValidationResponse,
  CompleteRegistrationRequest,
  PortalMatterDetail,
} from "./portal.types";

// ============================================================================
// Mock Data Factory - aligned with portal.types.ts
// ============================================================================

const createMockDashboard = (
  overrides?: Partial<PortalDashboard>,
): PortalDashboard => ({
  visa: {
    status: "active",
    type: "KITAS",
    expiryDate: "2025-12-31",
    daysRemaining: 365,
  },
  company: {
    status: "active",
    primaryCompanyName: "Test Co",
    totalCompanies: 1,
  },
  taxes: {
    status: "upcoming",
    nextDeadline: null,
    daysToDeadline: null,
  },
  documents: {
    total: 10,
    pending: 2,
  },
  messages: {
    unread: 3,
  },
  actions: [],
  ...overrides,
});

const createMockProfile = (
  overrides?: Partial<PortalProfile>,
): PortalProfile => ({
  id: 1,
  fullName: "Test User",
  email: "test@example.com",
  phone: "+62840002200",
  whatsapp: "+62840002200",
  nationality: "US",
  passportNumber: "ABC123456",
  address: "123 Test Street",
  memberSince: "2024-01-01",
  ...overrides,
});

const createMockVisaInfo = (overrides?: Partial<VisaInfo>): VisaInfo => ({
  current: {
    type: "KITAS",
    status: "active",
    issueDate: "2024-01-01",
    expiryDate: "2025-12-31",
    daysRemaining: 365,
    permitNumber: "PERMIT-001",
    sponsor: "PT Test Company",
  },
  history: [],
  documents: [],
  ...overrides,
});

const createMockCompany = (
  overrides?: Partial<PortalCompany>,
): PortalCompany => ({
  id: 1,
  name: "Test Company",
  type: "PT",
  status: "active",
  isPrimary: true,
  address: "123 Business Street",
  directors: ["John Doe"],
  licenses: [],
  compliance: [],
  ...overrides,
});

const createMockTaxOverview = (
  overrides?: Partial<TaxOverview>,
): TaxOverview => ({
  summary: {
    status: "none",
    totalDue: 0,
    nextDeadline: null,
    daysToDeadline: null,
    pendingCount: 0,
    overdueCount: 0,
  },
  obligations: [],
  ...overrides,
});

const createMockDocument = (
  overrides?: Partial<PortalDocument>,
): PortalDocument => ({
  id: "doc-001",
  name: "test.pdf",
  type: "passport",
  category: "personal",
  status: "verified",
  uploadDate: new Date().toISOString(),
  size: "1.2 MB",
  downloadUrl: "/documents/doc-001",
  ...overrides,
});

const createMockMessage = (
  overrides?: Partial<PortalMessage>,
): PortalMessage => ({
  id: "msg-001",
  content: "Test message",
  direction: "client_to_team",
  sentBy: "Test User",
  subject: "Test Subject",
  createdAt: new Date().toISOString(),
  ...overrides,
});

const createMockPreferences = (
  overrides?: Partial<PortalPreferences>,
): PortalPreferences => ({
  // Locale only: notification consent lives in `notification_prefs`
  // (portal audit F-04, 2026-09-11).
  language: "en",
  timezone: "Asia/Jakarta",
  ...overrides,
});

// Mock ApiClientBase
const createMockClient = (): ApiClientBase => {
  const mockRequest = vi.fn();
  return {
    request: mockRequest,
  } as unknown as ApiClientBase;
};

// ============================================================================
// Tests
// ============================================================================

describe("PortalApi", () => {
  let portalApi: PortalApi;
  let mockClient: ApiClientBase;
  let mockRequest: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    mockRequest = vi.fn();
    mockClient = createMockClient();
    (mockClient.request as ReturnType<typeof vi.fn>) = mockRequest;
    portalApi = new PortalApi(mockClient);
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  // ============================================================================
  // Dashboard Tests
  // ============================================================================

  describe("getDashboard", () => {
    it("should fetch dashboard data successfully", async () => {
      const mockDashboard = createMockDashboard();
      mockRequest.mockResolvedValue({ data: mockDashboard });

      const result = await portalApi.getDashboard();

      expect(mockRequest).toHaveBeenCalledWith("/api/portal/dashboard", {
        method: "GET",
      });
      expect(result).toEqual(mockDashboard);
    });

    it("should handle API errors gracefully", async () => {
      mockRequest.mockRejectedValue(new Error("API Error"));

      await expect(portalApi.getDashboard()).rejects.toThrow("API Error");
    });
  });

  describe("getMatterDetail", () => {
    it("should fetch a matter detail with approved intelligence", async () => {
      const mockMatter: PortalMatterDetail = {
        id: 9,
        title: "Company Setup",
        status: "in_progress",
        type: "company",
        progress: 60,
        pending_docs: ["Company registry"],
        next_deadline: null,
        next_step: "Review filing date",
        status_label: "In progress",
        description: "We are working on this now.",
        approved_intelligence: {
          available: true,
          status: "approved",
          company_name: "PT Safe Client Story",
          summary: "The company profile is approved for client review.",
          last_reviewed_at: "2026-05-17T00:00:00+00:00",
          facts: [
            {
              category: "identity",
              label: "Company status",
              detail: "The company profile is approved for client review.",
              confidence: "confirmed",
            },
          ],
          missing_items: [],
          next_steps: ["Confirm the next filing date."],
        },
      };
      mockRequest.mockResolvedValue({ matter: mockMatter });

      const result = await portalApi.getMatterDetail(9);

      expect(mockRequest).toHaveBeenCalledWith("/api/portal/matters/9", {
        method: "GET",
      });
      expect(result).toEqual(mockMatter);
    });
  });

  describe("proposeEntryDay", () => {
    it("posts the input's own day to the entry-day route of the matter", async () => {
      mockRequest.mockResolvedValue({ stay: null });

      const result = await portalApi.proposeEntryDay(1, "2026-12-12");

      expect(mockRequest).toHaveBeenCalledTimes(1);
      expect(mockRequest).toHaveBeenCalledWith(
        "/api/portal/matters/1/entry-day",
        { method: "POST", body: '{"entry_date":"2026-12-12"}' },
      );
      expect(result).toEqual({ stay: null });
    });
  });

  // ============================================================================
  // Profile Tests
  // ============================================================================

  describe("getProfile", () => {
    it("should fetch profile data successfully", async () => {
      // Backend returns snake_case
      const mockBackendProfile = {
        id: 1,
        full_name: "Test User",
        email: "test@example.com",
        phone: "+62840002200",
        whatsapp: "+62840002200",
        nationality: "US",
        passport_number: "ABC123456",
        address: "123 Test Street",
        member_since: "2024-01-01",
      };
      mockRequest.mockResolvedValue({ data: mockBackendProfile });

      const result = await portalApi.getProfile();

      expect(mockRequest).toHaveBeenCalledWith("/api/portal/profile", {
        method: "GET",
      });
      // Result should be camelCase
      expect(result.fullName).toBe("Test User");
      expect(result.passportNumber).toBe("ABC123456");
      expect(result.memberSince).toBe("2024-01-01");
    });
  });

  // ============================================================================
  // Visa Tests
  // ============================================================================

  describe("getVisaStatus", () => {
    it("should fetch visa status successfully", async () => {
      // Backend returns snake_case; getVisaStatus maps to camelCase VisaInfo
      const backendResponse = {
        summary: { days_until_expiry: 365, status: "active" },
        current_visa: {
          id: 1,
          visa_type: "KITAS",
          status: "active",
          issue_date: "2024-01-01",
          expiry_date: "2025-12-31",
          visa_number: "PERMIT-001",
          sponsor_name: "PT Test Company",
        },
        history: [],
      };
      mockRequest.mockResolvedValue(backendResponse);

      const result = await portalApi.getVisaStatus();

      expect(mockRequest).toHaveBeenCalledWith("/api/portal/visa", {
        method: "GET",
      });
      expect(result).toEqual(createMockVisaInfo());
    });

    it("keeps daysRemaining null when the permit has no expiry date", async () => {
      // A null countdown is how the page knows not to render "Expired 0d ago"
      // for a permit whose expiry was never recorded.
      mockRequest.mockResolvedValue({
        success: true,
        data: {
          current: {
            type: "visa",
            status: "active",
            issueDate: "-",
            expiryDate: "-",
            daysRemaining: null,
            permitNumber: "-",
            sponsor: "-",
          },
          history: [],
          documents: [],
        },
      });

      const result = await portalApi.getVisaStatus();

      expect(result.current?.status).toBe("active");
      expect(result.current?.daysRemaining).toBeNull();
    });
  });

  // ============================================================================
  // Companies Tests
  // ============================================================================

  describe("getCompanies", () => {
    it("should fetch companies list successfully", async () => {
      const mockCompanies: PortalCompany[] = [createMockCompany()];
      mockRequest.mockResolvedValue({ data: mockCompanies });

      const result = await portalApi.getCompanies();

      expect(mockRequest).toHaveBeenCalledWith("/api/portal/companies", {
        method: "GET",
      });
      expect(result).toEqual(mockCompanies);
    });
  });

  describe("getCompanyDetail", () => {
    it("should fetch company detail successfully", async () => {
      const mockCompany = createMockCompany();
      mockRequest.mockResolvedValue({ data: mockCompany });

      const result = await portalApi.getCompanyDetail(1);

      expect(mockRequest).toHaveBeenCalledWith("/api/portal/company/1", {
        method: "GET",
      });
      expect(result).toEqual(mockCompany);
    });

    it.each([
      ["snake_case", { expiry_date: "2027-06-15" }, "2027-06-15"],
      ["camelCase", { expiryDate: "2027-06-15" }, "2027-06-15"],
      ["null", { expiry_date: null }, null],
    ])("reads a %s license expiry date", async (_, license, expected) => {
      mockRequest.mockResolvedValue({
        data: { id: 1, licenses: [{ id: 1, ...license }] },
      });

      const result = await portalApi.getCompanyDetail(1);

      expect(result.licenses![0].expiryDate).toBe(expected);
      expect(result.licenses![0]).not.toHaveProperty("tied_to_company");
    });
  });

  describe("setPrimaryCompany", () => {
    it("should set primary company successfully", async () => {
      mockRequest.mockResolvedValue({ data: undefined });

      await portalApi.setPrimaryCompany(1);

      expect(mockRequest).toHaveBeenCalledWith("/api/portal/company/1/select", {
        method: "POST",
      });
    });
  });

  // ============================================================================
  // Taxes Tests
  // ============================================================================

  describe("getTaxOverview", () => {
    it("should fetch tax overview successfully", async () => {
      const mockTaxes = createMockTaxOverview();
      mockRequest.mockResolvedValue({ data: mockTaxes });

      const result = await portalApi.getTaxOverview();

      expect(mockRequest).toHaveBeenCalledWith("/api/portal/taxes", {
        method: "GET",
      });
      expect(result).toEqual(mockTaxes);
    });
  });

  // ============================================================================
  // Documents Tests
  // ============================================================================

  describe("getDocuments", () => {
    it("should fetch all documents when no type specified", async () => {
      const mockDocuments: PortalDocument[] = [];
      mockRequest.mockResolvedValue({ data: mockDocuments });

      await portalApi.getDocuments();

      expect(mockRequest).toHaveBeenCalledWith("/api/portal/documents", {
        method: "GET",
      });
    });

    it("should fetch documents filtered by type", async () => {
      const mockDocuments: PortalDocument[] = [];
      mockRequest.mockResolvedValue({ data: mockDocuments });

      await portalApi.getDocuments("passport");

      expect(mockRequest).toHaveBeenCalledWith(
        "/api/portal/documents?document_type=passport",
        {
          method: "GET",
        },
      );
    });

    it("should URL encode document type correctly", async () => {
      const mockDocuments: PortalDocument[] = [];
      mockRequest.mockResolvedValue({ data: mockDocuments });

      await portalApi.getDocuments("passport copy");

      expect(mockRequest).toHaveBeenCalledWith(
        "/api/portal/documents?document_type=passport%20copy",
        { method: "GET" },
      );
    });
  });

  describe("uploadDocument", () => {
    it("should upload document successfully", async () => {
      const file = new File(["test"], "test.pdf", { type: "application/pdf" });
      const mockDocument = createMockDocument();
      mockRequest.mockResolvedValue({ data: mockDocument });

      const result = await portalApi.uploadDocument(file, "passport");

      expect(mockRequest).toHaveBeenCalledWith("/api/portal/documents/upload", {
        method: "POST",
        body: expect.any(FormData),
      });
      expect(result).toEqual(mockDocument);
    });

    it("should upload document with practice ID", async () => {
      const file = new File(["test"], "test.pdf", { type: "application/pdf" });
      const mockDocument = createMockDocument();
      mockRequest.mockResolvedValue({ data: mockDocument });

      await portalApi.uploadDocument(file, "passport", 123);

      expect(mockRequest).toHaveBeenCalledWith("/api/portal/documents/upload", {
        method: "POST",
        body: expect.any(FormData),
      });
    });
  });

  // ============================================================================
  // Messages Tests
  // ============================================================================

  describe("getMessages", () => {
    it("should fetch messages with default pagination", async () => {
      const mockMessages: MessagesResponse = {
        messages: [],
        total: 0,
        unreadCount: 0,
      };
      mockRequest.mockResolvedValue({ data: mockMessages });

      const result = await portalApi.getMessages();

      expect(mockRequest).toHaveBeenCalledWith(
        "/api/portal/messages?limit=50&offset=0",
        {
          method: "GET",
        },
      );
      expect(result).toEqual(mockMessages);
    });

    it("should fetch messages with custom pagination", async () => {
      const mockMessages: MessagesResponse = {
        messages: [],
        total: 0,
        unreadCount: 0,
      };
      mockRequest.mockResolvedValue({ data: mockMessages });

      await portalApi.getMessages(20, 10);

      expect(mockRequest).toHaveBeenCalledWith(
        "/api/portal/messages?limit=20&offset=10",
        {
          method: "GET",
        },
      );
    });

    it("should normalize snake_case messages from the production portal API", async () => {
      mockRequest.mockResolvedValue({
        data: {
          messages: [
            {
              id: 1659,
              content: "Kaiser Test portal QA",
              from_team: false,
              sent_by: "uxxxxxxxxxxxxxxxx1@gmail.com",
              subject: null,
              practice_id: 603,
              practice_name: "Kaiser Test - B1 VOA",
              created_at: "2026-06-25T10:37:28.266006+00:00",
              is_read: false,
            },
          ],
          total: 1,
          unread_count: 0,
        },
      });

      const result = await portalApi.getMessages();

      expect(result).toEqual({
        messages: [
          {
            id: "1659",
            content: "Kaiser Test portal QA",
            direction: "client_to_team",
            sentBy: "uxxxxxxxxxxxxxxxx1@gmail.com",
            subject: undefined,
            practiceId: 603,
            practiceName: "Kaiser Test - B1 VOA",
            createdAt: "2026-06-25T10:37:28.266006+00:00",
            readAt: undefined,
          },
        ],
        total: 1,
        unreadCount: 0,
      });
    });

    it("carries is_system through as isSystem, and only when the API says true (DAI-217)", async () => {
      const row = {
        content: "x",
        from_team: true,
        sent_by: "Bali Zero",
        created_at: "2026-11-26T06:00:00+00:00",
      };
      mockRequest.mockResolvedValue({
        data: {
          messages: [
            { ...row, id: 1, is_system: true },
            { ...row, id: 2, is_system: false },
            { ...row, id: 3 },
          ],
          total: 3,
          unread_count: 0,
        },
      });

      const result = await portalApi.getMessages();

      expect(result.messages.map((m) => m.isSystem)).toEqual([
        true,
        undefined,
        undefined,
      ]);
    });
  });

  describe("sendMessage", () => {
    it("should send message successfully", async () => {
      const request: SendMessageRequest = {
        content: "Test message",
        subject: "Test Subject",
        practiceId: 1,
      };

      const mockMessage = createMockMessage();
      mockRequest.mockResolvedValue({ data: mockMessage });

      const result = await portalApi.sendMessage(request);

      expect(mockRequest).toHaveBeenCalledWith("/api/portal/messages", {
        method: "POST",
        body: JSON.stringify(request),
      });
      expect(result).toEqual(mockMessage);
    });

    it("should normalize a snake_case sent message response", async () => {
      const request: SendMessageRequest = {
        content: "Test message",
      };

      mockRequest.mockResolvedValue({
        data: {
          id: 1660,
          content: "Test message",
          from_team: true,
          sent_by: "zero@balizero.com",
          created_at: "2026-06-25T10:40:84.000000+00:00",
          read_at: null,
        },
      });

      const result = await portalApi.sendMessage(request);

      expect(result).toEqual({
        id: "1660",
        content: "Test message",
        direction: "team_to_client",
        sentBy: "zero@balizero.com",
        subject: undefined,
        practiceId: undefined,
        practiceName: undefined,
        createdAt: "2026-06-25T10:40:84.000000+00:00",
        readAt: undefined,
      });
    });
  });

  describe("markMessageRead", () => {
    it("should mark message as read successfully", async () => {
      mockRequest.mockResolvedValue({ data: undefined });

      await portalApi.markMessageRead(1);

      expect(mockRequest).toHaveBeenCalledWith("/api/portal/messages/1/read", {
        method: "POST",
      });
    });
  });

  // ============================================================================
  // Settings Tests
  // ============================================================================

  describe("getPreferences", () => {
    it("should fetch preferences successfully", async () => {
      const mockPreferences = createMockPreferences();
      mockRequest.mockResolvedValue({ data: mockPreferences });

      const result = await portalApi.getPreferences();

      expect(mockRequest).toHaveBeenCalledWith("/api/portal/settings", {
        method: "GET",
      });
      expect(result).toEqual(mockPreferences);
    });
  });

  describe("updatePreferences", () => {
    it("should update preferences successfully", async () => {
      const updates: Partial<PortalPreferences> = {
        language: "id",
      };

      const mockPreferences = createMockPreferences({
        language: "id",
      });
      mockRequest.mockResolvedValue({ data: mockPreferences });

      const result = await portalApi.updatePreferences(updates);

      expect(mockRequest).toHaveBeenCalledWith("/api/portal/settings", {
        method: "PATCH",
        body: JSON.stringify(updates),
      });
      expect(result).toEqual(mockPreferences);
    });
  });

  // ============================================================================
  // Invitation Flow Tests (Public endpoints)
  // ============================================================================

  describe("validateInviteToken", () => {
    it("should validate invite token successfully", async () => {
      const mockResponse: InviteValidationResponse = {
        valid: true,
        clientName: "Test Client",
        email: "test@example.com",
        message: "Valid token",
      };
      mockRequest.mockResolvedValue(mockResponse);

      const result = await portalApi.validateInviteToken("test-token");

      expect(mockRequest).toHaveBeenCalledWith(
        "/api/portal/invite/validate/test-token",
        {
          method: "GET",
        },
      );
      expect(result).toEqual(mockResponse);
    });

    it("should handle invalid token", async () => {
      const mockResponse: InviteValidationResponse = {
        valid: false,
        message: "Invalid or expired token",
      };
      mockRequest.mockResolvedValue(mockResponse);

      const result = await portalApi.validateInviteToken("invalid-token");

      expect(result.valid).toBe(false);
    });
  });

  describe("completeRegistration", () => {
    it("should complete registration successfully", async () => {
      const request: CompleteRegistrationRequest = {
        token: "test-token",
        pin: "1234",
      };

      const mockResponse = {
        success: true,
        message: "Registration completed",
      };
      mockRequest.mockResolvedValue(mockResponse);

      const result = await portalApi.completeRegistration(request);

      expect(mockRequest).toHaveBeenCalledWith("/api/portal/invite/complete", {
        method: "POST",
        body: JSON.stringify(request),
      });
      expect(result).toEqual(mockResponse);
    });
  });

  describe("video guides", () => {
    it("fetches portal video guides with optional category filter", async () => {
      const payload = {
        items: [
          {
            video_id: "PTL-01",
            title: "Welcome & Live Milestones",
            summary: "Track every milestone in your portal.",
            category: "onboarding",
            duration_sec: 18.21,
            milestone_tags: ["inquiry"],
          },
        ],
        total: 1,
      };
      mockRequest.mockResolvedValue({ success: true, data: payload });

      const result = await portalApi.getVideoGuides("onboarding");

      expect(mockRequest).toHaveBeenCalledWith(
        "/api/portal/media/guides?category=onboarding",
        { method: "GET" },
      );
      expect(result).toEqual(payload);
    });

    it("fetches short-lived presigned playback URL for a guide", async () => {
      const payload = {
        video_id: "PTL-01",
        title: "Welcome & Live Milestones",
        summary: "Track every milestone in your portal.",
        category: "onboarding",
        duration_sec: 18.21,
        milestone_tags: ["inquiry"],
        video_url:
          "https://0123456789abcdef0123456789abcdef.r2.cloudflarestorage.com/balizero-portal-media/portal/ptl-01/PTL-01.mp4",
        poster_url:
          "https://0123456789abcdef0123456789abcdef.r2.cloudflarestorage.com/balizero-portal-media/posters/portal/ptl-01/PTL-01.jpg",
        expires_in: 300,
      };
      mockRequest.mockResolvedValue({ success: true, data: payload });

      const result = await portalApi.getVideoGuidePlay("PTL-01");

      expect(mockRequest).toHaveBeenCalledWith(
        "/api/portal/media/guides/PTL-01/play",
        { method: "GET" },
      );
      expect(result.expires_in).toBe(300);
      expect(result.video_url).toContain("r2.cloudflarestorage.com");
    });
  });
});
