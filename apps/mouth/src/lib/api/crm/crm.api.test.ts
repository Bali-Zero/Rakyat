import { describe, it, expect, beforeEach, vi } from "vitest";
import { CrmApi } from "./crm.api";
import { tokenFor } from "@/lib/auth/session-test-utils";
import { readSessionIdentity } from "@/lib/auth/session-identity";
import { ApiClientBase } from "../client";
import { ApiError } from "../error-handler";
import type { Practice, Interaction, RenewalAlert } from "./crm.types";

describe("CrmApi", () => {
  let crmApi: CrmApi;
  let mockClient: { request: ReturnType<typeof vi.fn> };

  beforeEach(() => {
    mockClient = {
      request: vi.fn(),
    } as any;
    crmApi = new CrmApi(mockClient as unknown as ApiClientBase);
  });

  it("reads company Drive sources without requesting a mutation", async () => {
    mockClient.request.mockResolvedValue({ company_id: 17, sources: [] });
    await crmApi.getCompanyDriveSources(17);
    expect(mockClient.request).toHaveBeenCalledExactlyOnceWith(
      "/api/crm/companies/17/drive-sources",
    );
  });

  describe("getUpcomingRenewals", () => {
    it("should fetch upcoming renewals with default 90 days", async () => {
      const mockRenewals: RenewalAlert[] = [
        {
          id: 1,
          practice_id: 1,
          client_id: 1,
          alert_type: "renewal_due",
          description: "Practice renewal due soon",
          target_date: "2025-01-15",
          alert_date: "2025-01-01",
          status: "pending",
        },
      ];

      mockClient.request.mockResolvedValue(mockRenewals);

      const result = await crmApi.getUpcomingRenewals();

      expect(mockClient.request).toHaveBeenCalledWith(
        "/api/crm/practices/renewals/upcoming?days=90",
      );
      expect(result).toEqual(mockRenewals);
    });

    it("should fetch upcoming renewals with custom days", async () => {
      const mockRenewals: RenewalAlert[] = [];
      mockClient.request.mockResolvedValue(mockRenewals);

      await crmApi.getUpcomingRenewals(30);

      expect(mockClient.request).toHaveBeenCalledWith(
        "/api/crm/practices/renewals/upcoming?days=30",
      );
    });
  });

  describe("getRevenueGrowth", () => {
    it("should fetch revenue growth data", async () => {
      const mockGrowth = {
        current_month: {
          total_revenue: 50000000,
          paid_revenue: 30000000,
          outstanding_revenue: 20000000,
        },
        previous_month: {
          total_revenue: 40000000,
          paid_revenue: 25000000,
          outstanding_revenue: 15000000,
        },
        growth_percentage: 25.0,
        monthly_breakdown: [],
      };

      (mockClient.request as ReturnType<typeof vi.fn>).mockResolvedValue(
        mockGrowth,
      );

      const result = await crmApi.getRevenueGrowth();

      expect(mockClient.request).toHaveBeenCalledWith(
        "/api/crm/practices/stats/revenue-growth",
      );
      expect(result).toEqual(mockGrowth);
      expect(result.growth_percentage).toBe(25.0);
    });
  });

  describe("getEvidenceDossiers", () => {
    it("should fetch team-only evidence dossiers with repeated company filters", async () => {
      const mockDossiers = [
        {
          key: "zz-test-company",
          company: { name: "zz-test-company", aliases: [] },
          tax_member: {
            name: "DEA",
            workspace_branch: "TAX DEPARTMENT/Members/Dea",
            source_folder_url: "https://drive.google.com/drive/folders/dea",
          },
          drive_folders: {},
          persons: [],
          documents: [],
          duplicate_candidates: [],
          gaps: [],
          evidence_links: [],
          ai_recap: [],
          read_only: true,
          confidence: "medium",
        },
      ];

      mockClient.request.mockResolvedValue(mockDossiers);

      const result = await crmApi.getEvidenceDossiers({
        companies: ["zz-test-company", "zz-test-other-company"],
        limit: 2,
      });

      expect(mockClient.request).toHaveBeenCalledWith(
        "/api/crm/intelligence/evidence-dossiers?company=zz-test-company&company=zz-test-other-company&limit=2",
      );
      expect(result).toEqual(mockDossiers);
    });
  });

  describe("workspace AI review", () => {
    it("should fetch workspace AI draft review queue", async () => {
      const mockQueue = [
        {
          id: "snapshot-draft",
          company_id: 7,
          client_id: null,
          company_name: "zz-test-other-company",
          provider: "gemini",
          source_file_ids: [],
          facts: [],
          status: "draft",
          created_by: "crm-drive-autowatcher",
          approved_by: null,
          approved_at: null,
          created_at: "2026-05-12T15:45:00+00:00",
        },
      ];
      mockClient.request.mockResolvedValue(mockQueue);

      const result = await crmApi.getWorkspaceAiReviewQueue({
        status: "draft",
        limit: 25,
      });

      expect(mockClient.request).toHaveBeenCalledWith(
        "/api/crm/intelligence/workspace-ai-snapshots/review?status=draft&limit=25",
      );
      expect(result).toEqual(mockQueue);
    });

    it("should approve a workspace AI draft", async () => {
      const mockApproved = {
        id: "snapshot-draft",
        company_id: 7,
        client_id: null,
        company_name: "zz-test-other-company",
        provider: "gemini",
        source_file_ids: [],
        facts: [],
        status: "approved",
        created_by: "crm-drive-autowatcher",
        approved_by: "team@balizero.com",
        approved_at: "2026-05-13T15:45:00+00:00",
        created_at: "2026-05-12T15:45:00+00:00",
      };
      mockClient.request.mockResolvedValue(mockApproved);

      const result = await crmApi.approveWorkspaceAiSnapshot("snapshot-draft");

      expect(mockClient.request).toHaveBeenCalledWith(
        "/api/crm/intelligence/workspace-ai-snapshots/snapshot-draft/approve",
        { method: "POST" },
      );
      expect(result).toEqual(mockApproved);
    });

    it("should run workspace AI auto-approve policy", async () => {
      const mockResult = {
        policy_version: "workspace-ai-v1-factual-structural",
        dry_run: true,
        evaluated: 2,
        eligible_count: 1,
        blocked_count: 1,
        approved_count: 0,
        decisions: [
          {
            snapshot_id: "snapshot-safe",
            company_id: 7,
            company_name: "zz-test-other-company",
            policy_version: "workspace-ai-v1-factual-structural",
            eligible: true,
            approved: false,
            reason: "factual_structural_snapshot",
            blocked_reasons: [],
            fact_count: 1,
          },
        ],
      };
      mockClient.request.mockResolvedValue(mockResult);

      const result = await crmApi.autoApproveWorkspaceAiSnapshots({
        dryRun: true,
        limit: 25,
      });

      expect(mockClient.request).toHaveBeenCalledWith(
        "/api/crm/intelligence/workspace-ai-snapshots/auto-approve",
        {
          method: "POST",
          body: JSON.stringify({ dry_run: true, limit: 25 }),
        },
      );
      expect(result).toEqual(mockResult);
    });
  });

  describe("Client CRUD Operations", () => {
    describe("getClients", () => {
      it("should fetch all clients without filters", async () => {
        const mockClients = [
          { id: 1, full_name: "John Doe", email: "john@example.com" },
          { id: 2, full_name: "Jane Smith", email: "jane@example.com" },
        ];

        mockClient.request.mockResolvedValue(mockClients);

        const result = await crmApi.getClients();

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/clients",
          undefined,
          30000,
        );
        expect(result).toEqual(mockClients);
      });

      it("should fetch clients with search filter", async () => {
        const mockClients = [
          { id: 1, full_name: "John Doe", email: "john@example.com" },
        ];

        mockClient.request.mockResolvedValue(mockClients);

        await crmApi.getClients({ search: "John", limit: 10 });

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/clients?search=John&limit=10",
          undefined,
          30000,
        );
      });
    });

    describe("createClient", () => {
      it("should create a new client", async () => {
        const newClient = {
          full_name: "New Client",
          email: "new@example.com",
          phone: "+1234567890",
          nationality: "US",
        };

        const mockResponse = {
          id: 123,
          ...newClient,
          created_at: "2026-02-04T10:00:00Z",
        };

        mockClient.request.mockResolvedValue(mockResponse);

        const result = await crmApi.createClient(
          newClient,
          "admin@balizero.com",
        );

        expect(mockClient.request).toHaveBeenCalledWith(
          expect.stringContaining(
            "/api/crm/clients?created_by=admin%40balizero.com",
          ),
          expect.objectContaining({
            method: "POST",
            body: JSON.stringify(newClient),
          }),
          60000,
        );
        expect(result.id).toBe(123);
      });
    });

    describe("updateClient", () => {
      it("should update client information", async () => {
        const updates = {
          full_name: "Updated Name",
          phone: "+9876543210",
        };

        const mockResponse = {
          id: 1,
          full_name: "Updated Name",
          email: "client@example.com",
          phone: "+9876543210",
        };

        mockClient.request.mockResolvedValue(mockResponse);

        const result = await crmApi.updateClient(
          1,
          updates,
          "admin@balizero.com",
        );

        expect(mockClient.request).toHaveBeenCalledWith(
          expect.stringContaining(
            "/api/crm/clients/1?updated_by=admin%40balizero.com",
          ),
          expect.objectContaining({
            method: "PATCH",
            body: JSON.stringify(updates),
          }),
        );
        expect(result.full_name).toBe("Updated Name");
      });
    });

    describe("deleteClient", () => {
      it("should soft delete a client", async () => {
        const mockResponse = {
          success: true,
          message: "Client deleted successfully",
        };

        mockClient.request.mockResolvedValue(mockResponse);

        const result = await crmApi.deleteClient(1, "admin@balizero.com");

        expect(mockClient.request).toHaveBeenCalledWith(
          expect.stringContaining(
            "/api/crm/clients/1?deleted_by=admin%40balizero.com",
          ),
          { method: "DELETE" },
        );
        expect(result.success).toBe(true);
      });
    });

    describe("getClientByEmail", () => {
      it("should fetch client by email", async () => {
        const mockClient = {
          id: 1,
          email: "test@example.com",
          full_name: "Test User",
        };

        (crmApi as any).client.request.mockResolvedValue(mockClient);

        const result = await crmApi.getClientByEmail("test@example.com");

        expect(result).toEqual(mockClient);
      });

      // These two now use ApiError with a real status, because that is what the
      // only IApiClient implementation (ApiClientBase) throws. They previously
      // used plain Errors whose MESSAGE contained "404"/"500", which is the
      // substring contract this method no longer relies on.
      it("should return null when client not found", async () => {
        const error = new ApiError("Client not found", 404, {
          detail: "Client not found",
        });
        (crmApi as any).client.request.mockRejectedValue(error);

        const result = await crmApi.getClientByEmail("notfound@example.com");

        expect(result).toBeNull();
      });

      it("does NOT return null for a 5xx whose detail mentions 404", async () => {
        // Innocence: the old `message.includes("404")` test read this as
        // not-found and returned null, reporting "no such client" for a service
        // failure. It must propagate.
        const error = new ApiError("upstream returned 404 from OSS", 502, {});
        (crmApi as any).client.request.mockRejectedValue(error);

        await expect(
          crmApi.getClientByEmail("someone@example.com"),
        ).rejects.toThrow("upstream returned 404 from OSS");
      });

      it("should throw error for non-404 errors", async () => {
        const error = new ApiError("Server Error", 500, {});
        (crmApi as any).client.request.mockRejectedValue(error);

        await expect(
          crmApi.getClientByEmail("error@example.com"),
        ).rejects.toThrow("Server Error");
      });
    });
  });

  describe("Practice CRUD Operations", () => {
    describe("getPractices", () => {
      it("should fetch practices with filters", async () => {
        const mockPractices = [
          { id: 1, practice_type: "KITAS", status: "active" },
          { id: 2, practice_type: "PMA", status: "pending" },
        ];

        mockClient.request.mockResolvedValue(mockPractices);

        await crmApi.getPractices({ status: "active", limit: 10 });

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/practices?status=active&limit=10",
        );
      });

      it("binds a scoped board response to the bearer actually sent", async () => {
        localStorage.setItem("auth_token", tokenFor("board-owner"));
        const session = readSessionIdentity()!;
        const requestWithCredential = vi.fn().mockResolvedValue({
          data: [{ id: 77 }],
          sentSub: session.sub,
          sentToken: null,
        });
        const bound = new CrmApi({
          ...mockClient,
          requestWithCredential,
        } as unknown as ApiClientBase);
        try {
          await expect(
            bound.getPractices({ session, limit: 200 }),
          ).resolves.toEqual([{ id: 77 }]);
          expect(requestWithCredential).toHaveBeenCalledWith(
            "/api/crm/practices?limit=200",
          );
          for (const sentSub of [null, "other-member"]) {
            requestWithCredential.mockResolvedValueOnce({
              data: [{ id: 78 }],
              sentSub,
            });
            await expect(bound.getPractices({ session })).rejects.toMatchObject(
              { statusCode: 403 },
            );
          }
          expect(mockClient.request).not.toHaveBeenCalled();
        } finally {
          localStorage.removeItem("auth_token");
        }
      });

      it("binds renewal dates to the current operator", async () => {
        localStorage.setItem("auth_token", tokenFor("synthetic-owner"));
        const session = readSessionIdentity()!;
        const data = { today: "2026-12-15", through: "2027-01-13", rows: [] };
        const requestWithCredential = vi
          .fn()
          .mockResolvedValue({ data, sentSub: session.sub });
        const bound = new CrmApi({
          ...mockClient,
          requestWithCredential,
        } as unknown as ApiClientBase);
        try {
          await expect(bound.getRenewalReview(session)).resolves.toEqual(data);
          expect(requestWithCredential).toHaveBeenCalledWith(
            "/api/crm/practices/renewals/review",
          );
          for (const sentSub of [null, "different-owner"]) {
            requestWithCredential.mockResolvedValueOnce({ data, sentSub });
            await expect(bound.getRenewalReview(session)).rejects.toMatchObject(
              { statusCode: 403 },
            );
          }
        } finally {
          localStorage.removeItem("auth_token");
        }
      });

      it("reads and validates the unified renewals list for the current operator", async () => {
        localStorage.setItem("auth_token", tokenFor("synthetic-owner"));
        const data = { today: "2027-01-02", window_days: 90, rows: [] };
        const requestWithCredential = vi
          .fn()
          .mockResolvedValue({ data, sentSub: "synthetic-owner" });
        const bound = new CrmApi({
          ...mockClient,
          requestWithCredential,
        } as unknown as ApiClientBase);
        try {
          await expect(bound.getRenewals("synthetic-owner")).resolves.toEqual(
            data,
          );
          expect(requestWithCredential).toHaveBeenCalledWith(
            "/api/crm/renewals",
          );
          requestWithCredential.mockResolvedValueOnce({
            data: {
              today: "2027-01-02",
              window_days: 90,
              rows: [{ bad: true }],
            },
            sentSub: "synthetic-owner",
          });
          await expect(
            bound.getRenewals("synthetic-owner"),
          ).rejects.toMatchObject({ statusCode: 502 });
          requestWithCredential.mockResolvedValueOnce({
            data,
            sentSub: "different-owner",
          });
          await expect(
            bound.getRenewals("synthetic-owner"),
          ).rejects.toMatchObject({ statusCode: 403 });
        } finally {
          localStorage.removeItem("auth_token");
        }
      });

      const waiting = {
        draft_id: 1,
        client_id: 101,
        practice_id: 501,
        client_name: "Anna Example",
        to: "anna@example.test",
        cc: "supervisor@example.test",
        kind: "invoice",
        facts: "f1",
        service: "C1 Tourism Visa",
        subject: "Invoice",
        body: "Dear Anna",
        language: "en",
        lead: "rio@example.test",
        lead_name: "Rio",
        mine: true,
        state: "ready",
      };
      const answered = (one: object, over: object = {}) => ({
        sender: "rio@example.test",
        mailbox: "ready",
        can_connect: true,
        messages: [{ ...waiting, ...one }],
        ...over,
      });
      const reading = async (
        call: "getClientMessages" | "getMailboxConnectUrl",
        data: unknown,
      ) => {
        localStorage.setItem("auth_token", tokenFor("lead-1"));
        const requestWithCredential = vi
          .fn()
          .mockResolvedValue({ data, sentSub: "lead-1" });
        const bound = new CrmApi({
          ...mockClient,
          requestWithCredential,
        } as unknown as ApiClientBase);
        return bound[call]("lead-1")
          .then(() => "read")
          .catch((e: ApiError) => e.statusCode)
          .finally(() => localStorage.removeItem("auth_token"));
      };

      it.each<[string, unknown]>([
        ["null", null],
        ["another shape", { success: true, data: {} }],
        ["messages that are no list", answered({}, { messages: {} })],
        ["an entry that is nothing", answered({}, { messages: [null] })],
        ...Object.keys(answered({})).map((field): [string, unknown] => [
          `an answer without ${field}`,
          answered({}, { [field]: undefined }),
        ]),
        ...Object.keys(waiting).map((field): [string, unknown] => [
          `a message without ${field}`,
          answered({ [field]: undefined }),
        ]),
        ["a state nobody knows", answered({ state: "gone" })],
        ["a mailbox nobody knows", answered({}, { mailbox: "?" })],
      ])("fails to read %s", async (_, data) => {
        expect(await reading("getClientMessages", data)).toBe(502);
      });

      it.each([
        ["no message", answered({}, { messages: [] })],
        [
          "everything that can be empty",
          answered({ practice_id: null, to: null, kind: null, service: null }),
        ],
        ["a reason that is new", answered({ kind: "birthday" })],
      ])("reads %s", async (_, data) => {
        expect(await reading("getClientMessages", data)).toBe("read");
      });

      it.each([{}, { auth_url: null }, { auth_url: "javascript:x" }])(
        "goes nowhere to connect a mailbox without an address (%j)",
        async (data) => {
          expect(await reading("getMailboxConnectUrl", data)).toBe(502);
        },
      );

      it.each([
        ["getClientMessages", "/api/crm/client-messages"],
        ["getMailboxConnectUrl", "/api/integrations/zoho/auth/url"],
      ] as const)(
        "takes an answer only for the person it was asked for (%s)",
        async (call, endpoint) => {
          localStorage.setItem("auth_token", tokenFor("lead-1"));
          const data =
            call === "getClientMessages"
              ? answered({})
              : { auth_url: "https://accounts.example.test/sign-in" };
          const requestWithCredential = vi
            .fn()
            .mockResolvedValue({ data, sentSub: "lead-1" });
          const bound = new CrmApi({
            ...mockClient,
            requestWithCredential,
          } as unknown as ApiClientBase);
          try {
            await expect(bound[call]("lead-1")).resolves.toEqual(data);
            expect(requestWithCredential).toHaveBeenCalledWith(endpoint);
            for (const sentSub of [null, "lead-2"]) {
              requestWithCredential.mockResolvedValueOnce({ data, sentSub });
              await expect(bound[call]("lead-1")).rejects.toMatchObject({
                statusCode: 403,
              });
            }
            // Asked for one person, answered after another signed in.
            localStorage.setItem("auth_token", tokenFor("lead-2"));
            await expect(bound[call]("lead-1")).rejects.toMatchObject({
              statusCode: 403,
            });
          } finally {
            localStorage.removeItem("auth_token");
          }
        },
      );

      it("waits for Zoho as long as the server does", async () => {
        mockClient.request.mockResolvedValue({});
        await crmApi.approveAndSendClientDraft(1, 2, { by_email: true });
        await crmApi.approveAndSendClientDraft(1, 2, { body: "note" });
        const deadlines = mockClient.request.mock.calls.map((call) => call[2]);
        expect(deadlines).toEqual([130_000, undefined]);
      });

      it("reads the desk with the bearer actually sent, and refuses another session's answer", async () => {
        localStorage.setItem("auth_token", tokenFor("board-owner"));
        const session = readSessionIdentity()!;
        const desk = {
          today: "2026-12-01",
          total: 0,
          columns: { ours: [], client: [], accounting: [], authority: [] },
        };
        const requestWithCredential = vi.fn().mockResolvedValue({
          data: desk,
          sentSub: session.sub,
          sentToken: null,
        });
        const bound = new CrmApi({
          ...mockClient,
          requestWithCredential,
        } as unknown as ApiClientBase);
        try {
          await expect(bound.getPracticeDesk({ session })).resolves.toEqual(
            desk,
          );
          expect(requestWithCredential).toHaveBeenCalledWith(
            "/api/crm/practices/desk",
          );
          requestWithCredential.mockResolvedValueOnce({
            data: desk,
            sentSub: "other-member",
          });
          await expect(
            bound.getPracticeDesk({ session }),
          ).rejects.toMatchObject({ statusCode: 403 });
        } finally {
          localStorage.removeItem("auth_token");
        }
      });

      it("should send the search text, encoded, with the other filters", async () => {
        mockClient.request.mockResolvedValue([]);

        await crmApi.getPractices({
          search: "m\u00fcller +62 812",
          month: "2026-11",
        });

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/practices?month=2026-11&search=m%C3%BCller+%2B62+812",
        );
      });

      it("should not send an empty search", async () => {
        mockClient.request.mockResolvedValue([]);

        await crmApi.getPractices({ search: "" });

        expect(mockClient.request).toHaveBeenCalledWith("/api/crm/practices");
      });
    });

    describe("createPractice", () => {
      it("should create a new practice", async () => {
        const newPractice = {
          client_id: 1,
          practice_type_code: "KITAS",
          status: "pending",
          quoted_price: 5000000,
        };

        const mockResponse = {
          id: 456,
          ...newPractice,
          created_at: "2026-02-04T10:00:00Z",
        };

        mockClient.request.mockResolvedValue(mockResponse);

        const result = await crmApi.createPractice(newPractice);

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/practices/",
          expect.objectContaining({
            method: "POST",
            body: JSON.stringify(newPractice),
          }),
          60000,
        );
        expect(result.id).toBe(456);
      });
    });

    describe("updatePractice", () => {
      it("should update practice status and payment", async () => {
        const updates = {
          status: "completed",
          payment_status: "paid",
          actual_price: 4500000,
        };

        const mockResponse = {
          id: 1,
          ...updates,
        };

        mockClient.request.mockResolvedValue(mockResponse);

        const result = await crmApi.updatePractice(1, updates);

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/practices/1/",
          expect.objectContaining({
            method: "PATCH",
            body: JSON.stringify(updates),
          }),
          60000,
        );
        expect(result.status).toBe("completed");
      });
    });

    describe("deletePractice", () => {
      it("should soft delete a practice", async () => {
        const mockResponse = {
          success: true,
          message: "Practice cancelled successfully",
        };

        mockClient.request.mockResolvedValue(mockResponse);

        const result = await crmApi.deletePractice(1, "admin@balizero.com");

        expect(mockClient.request).toHaveBeenCalledWith(
          expect.stringContaining(
            "/api/crm/practices/1?deleted_by=admin%40balizero.com",
          ),
          { method: "DELETE" },
        );
        expect(result.success).toBe(true);
      });
    });

    describe("getPractice", () => {
      it("should fetch single practice by ID", async () => {
        const mockPractice = {
          id: 1,
          practice_type: "KITAS",
          status: "active",
          client: { id: 1, full_name: "John Doe" },
        };

        mockClient.request.mockResolvedValue(mockPractice);

        const result = await crmApi.getPractice(1);

        expect(mockClient.request).toHaveBeenCalledWith("/api/crm/practices/1");
        expect(result).toEqual(mockPractice);
      });
    });
  });

  describe("Interaction Operations", () => {
    describe("createInteraction", () => {
      it("should create a new interaction", async () => {
        const newInteraction = {
          client_id: 1,
          interaction_type: "note" as const,
          summary: "Client called about visa status",
          team_member: "admin@balizero.com",
        };

        const mockResponse = {
          id: 789,
          ...newInteraction,
          direction: "outbound",
          channel: "in_person",
          created_at: "2026-02-04T10:00:00Z",
        };

        mockClient.request.mockResolvedValue(mockResponse);

        const result = await crmApi.createInteraction(newInteraction);

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/interactions/",
          expect.objectContaining({
            method: "POST",
            body: expect.stringContaining("Client called about visa status"),
          }),
        );
        expect(result.id).toBe(789);
      });
    });

    describe("deleteInteraction", () => {
      it("should delete an interaction", async () => {
        const mockResponse = { success: true };

        mockClient.request.mockResolvedValue(mockResponse);

        const result = await crmApi.deleteInteraction(1, "admin@balizero.com");

        expect(mockClient.request).toHaveBeenCalledWith(
          expect.stringContaining(
            "/api/crm/interactions/1?deleted_by=admin%40balizero.com",
          ),
          { method: "DELETE" },
        );
        expect(result.success).toBe(true);
      });
    });

    describe("getClientTimeline", () => {
      it("should fetch client interaction timeline", async () => {
        const mockTimeline = [
          { id: 1, interaction_type: "call", summary: "Initial consultation" },
          { id: 2, interaction_type: "email", summary: "Document request" },
        ];

        mockClient.request.mockResolvedValue({ timeline: mockTimeline });

        const result = await crmApi.getClientTimeline(1, 20);

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/interactions/client/1/timeline?limit=20",
          undefined,
          10000,
        );
        expect(result).toEqual(mockTimeline);
      });

      it("should handle empty timeline", async () => {
        mockClient.request.mockResolvedValue({ timeline: [] });

        const result = await crmApi.getClientTimeline(1);

        expect(result).toEqual([]);
      });
    });
  });

  describe("Document Management", () => {
    describe("getClientDocuments", () => {
      it("should fetch client documents", async () => {
        const mockDocs = [
          { id: 1, category: "passport", file_name: "passport.pdf" },
          { id: 2, category: "visa", file_name: "visa.pdf" },
        ];

        mockClient.request.mockResolvedValue(mockDocs);

        const result = await crmApi.getClientDocuments(1);

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/clients/1/documents",
        );
        expect(result).toEqual(mockDocs);
      });

      it("should filter documents by category", async () => {
        mockClient.request.mockResolvedValue([]);

        await crmApi.getClientDocuments(1, "passport", true);

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/clients/1/documents?category=passport&include_archived=true",
        );
      });
    });

    describe("createDocument", () => {
      it("should create a new document", async () => {
        const newDoc = {
          document_type: "passport",
          file_name: "passport.pdf",
          file_url: "https://example.com/passport.pdf",
        };

        const mockResponse = { id: 123, success: true };

        mockClient.request.mockResolvedValue(mockResponse);

        const result = await crmApi.createDocument(1, newDoc);

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/clients/1/documents",
          expect.objectContaining({
            method: "POST",
            body: JSON.stringify(newDoc),
          }),
        );
        expect(result.id).toBe(123);
      });
    });

    describe("updateDocument", () => {
      it("should update document status", async () => {
        const updates = { status: "verified", is_archived: false };

        mockClient.request.mockResolvedValue({ success: true });

        await crmApi.updateDocument(1, 10, updates);

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/clients/1/documents/10",
          expect.objectContaining({
            method: "PATCH",
            body: JSON.stringify(updates),
          }),
        );
      });
    });

    describe("deleteDocument", () => {
      it("should archive document by default", async () => {
        mockClient.request.mockResolvedValue({
          success: true,
          action: "archived",
        });

        const result = await crmApi.deleteDocument(1, 10);

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/clients/1/documents/10",
          {
            method: "DELETE",
          },
        );
        expect(result.action).toBe("archived");
      });

      it("should permanently delete when specified", async () => {
        mockClient.request.mockResolvedValue({
          success: true,
          action: "deleted",
        });

        await crmApi.deleteDocument(1, 10, true);

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/clients/1/documents/10?permanent=true",
          { method: "DELETE" },
        );
      });
    });
  });

  describe("Statistics and Analytics", () => {
    describe("getPracticeStats", () => {
      it("should fetch practice statistics", async () => {
        const mockStats = {
          total_practices: 100,
          active_practices: 50,
          by_status: { completed: 30, pending: 20 },
          by_type: [],
          revenue: {
            total_revenue: 0,
            paid_revenue: 0,
            outstanding_revenue: 0,
          },
        };

        mockClient.request.mockResolvedValue(mockStats);

        const result = await crmApi.getPracticeStats();

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/practices/stats/overview",
        );
        expect(result.total_practices).toBe(100);
      });
    });

    describe("getInteractionStats", () => {
      it("should fetch interaction statistics", async () => {
        const mockStats = {
          total_interactions: 500,
          last_7_days: 100,
          by_type: { call: 200, email: 150, whatsapp: 150 },
          by_sentiment: {},
          by_team_member: [],
        };

        mockClient.request.mockResolvedValue(mockStats);

        const result = await crmApi.getInteractionStats();

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/interactions/stats/overview",
        );
        expect(result.total_interactions).toBe(500);
      });
    });

    describe("getClientSummary", () => {
      it("should fetch complete client summary", async () => {
        const mockSummary = {
          client: { id: 1, full_name: "John Doe" },
          practices: [{ id: 1, practice_type: "KITAS" }],
          interactions_count: 10,
          total_revenue: 15000000,
        };

        mockClient.request.mockResolvedValue(mockSummary);

        const result = await crmApi.getClientSummary(1);

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/clients/1/summary",
          undefined,
          10000,
        );
        expect(result.client.id).toBe(1);
      });
    });
  });

  describe("Family Members CRUD", () => {
    describe("getFamilyMembers", () => {
      it("should get family members for a client", async () => {
        const mockMembers = [
          {
            id: 1,
            client_id: 1,
            full_name: "Jane Doe",
            relationship: "spouse",
            passport_number: "P123456",
          },
          {
            id: 2,
            client_id: 1,
            full_name: "Jimmy Doe",
            relationship: "child",
            date_of_birth: "2015-05-15",
          },
        ];

        mockClient.request.mockResolvedValue(mockMembers);

        const result = await crmApi.getFamilyMembers(1);

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/clients/1/family",
        );
        expect(result).toHaveLength(2);
        expect(result[0].relationship).toBe("spouse");
      });
    });

    describe("createFamilyMember", () => {
      it("should add a family member", async () => {
        const newMember = {
          full_name: "Jane Doe",
          relationship: "spouse",
          date_of_birth: "1990-01-15",
          nationality: "American",
          passport_number: "P123456",
          passport_expiry: "2030-01-15",
        };

        const mockResponse = { id: 10, success: true };

        mockClient.request.mockResolvedValue(mockResponse);

        const result = await crmApi.createFamilyMember(1, newMember);

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/clients/1/family",
          expect.objectContaining({
            method: "POST",
            body: JSON.stringify(newMember),
          }),
        );
        expect(result.id).toBe(10);
        expect(result.success).toBe(true);
      });
    });

    describe("updateFamilyMember", () => {
      it("should update a family member", async () => {
        const updates = {
          passport_expiry: "2031-01-15",
          visa_expiry: "2027-06-30",
        };

        mockClient.request.mockResolvedValue({ success: true });

        const result = await crmApi.updateFamilyMember(1, 10, updates);

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/clients/1/family/10",
          expect.objectContaining({
            method: "PATCH",
            body: JSON.stringify(updates),
          }),
        );
        expect(result.success).toBe(true);
      });
    });

    describe("deleteFamilyMember", () => {
      it("should delete a family member", async () => {
        mockClient.request.mockResolvedValue({ success: true });

        const result = await crmApi.deleteFamilyMember(1, 10);

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/clients/1/family/10",
          {
            method: "DELETE",
          },
        );
        expect(result.success).toBe(true);
      });
    });
  });

  describe("Expiry Alerts", () => {
    describe("getExpiryAlerts", () => {
      it("should get all expiry alerts", async () => {
        const mockAlerts = [
          {
            entity_type: "client",
            entity_id: 1,
            entity_name: "John Doe",
            client_id: 1,
            client_name: "John Doe",
            document_type: "Passport",
            expiry_date: "2026-03-15",
            days_until_expiry: 39,
            alert_color: "yellow",
            assigned_to: "admin@balizero.com",
          },
        ];

        mockClient.request.mockResolvedValue(mockAlerts);

        const result = await crmApi.getExpiryAlerts();

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/expiry-alerts",
        );
        expect(result).toHaveLength(1);
        expect(result[0].alert_color).toBe("yellow");
      });

      it("should filter expiry alerts by color and assigned user", async () => {
        mockClient.request.mockResolvedValue([]);

        await crmApi.getExpiryAlerts({
          alertColor: "red",
          assignedTo: "admin@balizero.com",
          limit: 50,
        });

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/expiry-alerts?alert_color=red&assigned_to=admin%40balizero.com&limit=50",
        );
      });
    });

    describe("getExpiryAlertsSummary", () => {
      it("should get expiry alerts summary for dashboard", async () => {
        const mockSummary = {
          counts: {
            expired: 2,
            red: 5,
            yellow: 10,
            green: 50,
          },
          urgent_alerts: [
            {
              client_name: "John Doe",
              entity_name: "John Doe",
              document_type: "Passport",
              expiry_date: "2026-02-10",
              days_until_expiry: 6,
              alert_color: "red",
            },
          ],
        };

        mockClient.request.mockResolvedValue(mockSummary);

        const result = await crmApi.getExpiryAlertsSummary();

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/expiry-alerts/summary",
        );
        expect(result.counts.expired).toBe(2);
        expect(result.counts.red).toBe(5);
        expect(result.urgent_alerts).toHaveLength(1);
      });
    });
  });

  describe("Client Profile (Enhanced)", () => {
    describe("getClientProfile", () => {
      it("should get enhanced client profile with family, documents, alerts", async () => {
        const mockProfile = {
          client: {
            id: 1,
            full_name: "John Doe",
            email: "john@example.com",
          },
          family_members: [
            { id: 1, full_name: "Jane Doe", relationship: "spouse" },
          ],
          documents: [{ id: 1, document_type: "Passport", status: "verified" }],
          expiry_alerts: [
            {
              entity_type: "client",
              document_type: "Passport",
              days_until_expiry: 30,
              alert_color: "yellow",
            },
          ],
          practices: [
            {
              id: 1,
              status: "active",
              practice_type_code: "KITAS",
              practice_type_name: "KITAS Work Permit",
            },
          ],
          stats: {
            family_count: 1,
            documents_count: 1,
            practices_count: 1,
            expired_count: 0,
            red_alerts: 0,
            yellow_alerts: 1,
          },
        };

        mockClient.request.mockResolvedValue(mockProfile);

        const result = await crmApi.getClientProfile(1);

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/clients/1/profile",
        );
        expect(result.client.id).toBe(1);
        expect(result.family_members).toHaveLength(1);
        expect(result.documents).toHaveLength(1);
        expect(result.stats.yellow_alerts).toBe(1);
      });
    });

    describe("updateClientProfile", () => {
      it("should update client profile information", async () => {
        const updates = {
          avatar_url: "https://example.com/avatar.jpg",
          google_drive_folder_id: "folder-123",
          date_of_birth: "1985-05-15",
          passport_expiry: "2030-05-15",
        };

        mockClient.request.mockResolvedValue({ success: true });

        const result = await crmApi.updateClientProfile(1, updates);

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/clients/1/profile",
          expect.objectContaining({
            method: "PATCH",
            body: JSON.stringify(updates),
          }),
        );
        expect(result.success).toBe(true);
      });
    });

    describe("getDocumentCategories", () => {
      it("should get document categories for dropdowns", async () => {
        const mockCategories = [
          {
            code: "PASSPORT",
            name: "Passport",
            category_group: "visas",
            has_expiry: true,
          },
          {
            code: "VISA",
            name: "Visa",
            category_group: "visas",
            has_expiry: true,
          },
        ];

        mockClient.request.mockResolvedValue(mockCategories);

        const result = await crmApi.getDocumentCategories();

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/document-categories",
        );
        expect(result).toHaveLength(2);
        expect(result[0].has_expiry).toBe(true);
      });
    });

    describe("getClientPractices", () => {
      it("should get practices for a specific client", async () => {
        const mockPractices = [
          { id: 1, practice_type_code: "KITAS", status: "active" },
          { id: 2, practice_type_code: "PMA", status: "completed" },
        ];

        mockClient.request.mockResolvedValue(mockPractices);

        const result = await crmApi.getClientPractices(1);

        expect(mockClient.request).toHaveBeenCalledWith(
          "/api/crm/practices/?client_id=1",
        );
        expect(result).toHaveLength(2);
      });
    });

    describe("getClient", () => {
      it("should get a single client by ID", async () => {
        const mockClient = {
          id: 1,
          full_name: "John Doe",
          email: "john@example.com",
          status: "active",
        };

        (crmApi as any).client.request.mockResolvedValue(mockClient);

        const result = await crmApi.getClient(1);

        expect((crmApi as any).client.request).toHaveBeenCalledWith(
          "/api/crm/clients/1",
          undefined,
          10000,
        );
        expect(result.id).toBe(1);
      });
    });

    describe("getInteractions", () => {
      it("should get interactions with filters", async () => {
        const mockInteractions = [
          { id: 1, interaction_type: "whatsapp", summary: "Initial contact" },
          { id: 2, interaction_type: "email", summary: "Document request" },
        ];

        (crmApi as any).client.request.mockResolvedValue(mockInteractions);

        const result = await crmApi.getInteractions({
          interaction_type: "whatsapp",
          limit: 50,
        });

        expect((crmApi as any).client.request).toHaveBeenCalledWith(
          "/api/crm/interactions/?interaction_type=whatsapp&limit=50",
        );
        expect(result).toHaveLength(2);
      });
    });
  });

  describe("getPortalMessages — backend team-route shape (from_team / is_read)", () => {
    const backendBody = {
      success: true,
      data: {
        total: 3,
        unread_count: 1,
        messages: [
          {
            id: 1,
            content: "From the client, unread",
            from_team: false,
            is_read: false,
            sent_by: "Client A",
            created_at: "2026-11-01T00:00:00+00:00",
          },
          {
            id: 2,
            content: "From the client, read",
            from_team: false,
            is_read: true,
            sent_by: "Client A",
            created_at: "2026-11-01T01:00:00+00:00",
          },
          {
            id: 3,
            content: "From the team",
            from_team: true,
            is_read: false,
            sent_by: "Team A",
            created_at: "2026-11-01T02:00:00+00:00",
          },
        ],
      },
    };

    it("GUILT: maps from_team to direction and keeps is_read, so client messages sit on the client side and unread ones are countable", async () => {
      mockClient.request.mockResolvedValue(backendBody);
      const { messages } = await crmApi.getPortalMessages(7);
      expect(messages.map((m) => m.direction)).toEqual([
        "client_to_team",
        "client_to_team",
        "team_to_client",
      ]);
      expect(messages.map((m) => m.is_read)).toEqual([false, true, false]);
      const unreadFromClient = messages.filter(
        (m) => m.direction === "client_to_team" && !m.is_read,
      );
      expect(unreadFromClient.map((m) => m.id)).toEqual([1]);
    });

    it("INNOCENCE: the legacy direction/read_at shape is still read as it was", async () => {
      mockClient.request.mockResolvedValue({
        success: true,
        data: {
          total: 1,
          messages: [
            {
              id: 9,
              content: "x",
              direction: "team_to_client",
              read_at: "2026-11-01T00:00:00Z",
              created_at: "2026-11-01T00:00:00Z",
            },
          ],
        },
      });
      const { messages } = await crmApi.getPortalMessages(7);
      expect(messages[0].direction).toBe("team_to_client");
      expect(messages[0].is_read).toBe(true);
    });
  });

  describe("extractPassportForClient", () => {
    const body = (i: number) =>
      JSON.parse(mockClient.request.mock.calls[i][1].body);
    it("sends confirm_name_mismatch only when asked", async () => {
      mockClient.request.mockResolvedValue({ success: true });
      await crmApi.extractPassportForClient("aGk=", "image/jpeg", 7);
      await crmApi.extractPassportForClient("aGk=", "image/jpeg", 7, {});
      await crmApi.extractPassportForClient("aGk=", "image/jpeg", 7, {
        confirmNameMismatch: false,
      });
      await crmApi.extractPassportForClient("aGk=", "image/jpeg", 7, {
        confirmNameMismatch: true,
      });
      const plain = {
        image_base64: "aGk=",
        mime_type: "image/jpeg",
        client_id: 7,
      };
      expect(body(0)).toEqual(plain);
      expect(body(1)).toEqual(plain);
      expect(body(2)).toEqual(plain);
      expect(body(3)).toEqual({ ...plain, confirm_name_mismatch: true });
      expect(mockClient.request.mock.calls[0][0]).toBe(
        "/api/crm/clients/extract-passport-enhanced",
      );
    });
  });

  describe("createInteraction channel", () => {
    const base = {
      client_id: 1,
      interaction_type: "call" as const,
      summary: "Call",
      team_member: "staff@example.test",
    };
    it("keeps in_person when no channel is given, sends the one given, and sends null for a note", async () => {
      mockClient.request.mockResolvedValue({});
      await crmApi.createInteraction(base);
      await crmApi.createInteraction({ ...base, channel: "phone" });
      await crmApi.createInteraction({ ...base, channel: null });
      const sent = mockClient.request.mock.calls.map(
        (c) => JSON.parse(c[1].body).channel,
      );
      expect(sent).toEqual(["in_person", "phone", null]);
    });
  });
});
