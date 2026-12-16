import { describe, expect, it, vi } from "vitest";
import { CrmApi, type ReuseProposalsToConfirm } from "./crm.api";
import type { ApiClientBase } from "../client";

describe("CrmApi.getReuseProposalsToConfirm", () => {
  it.each([
    [undefined, 10],
    [4, 4],
  ])(
    "requests the limit %s and passes the answer through",
    async (limit, expected) => {
      const answer: ReuseProposalsToConfirm = {
        practices: [
          {
            practice_id: 3,
            client_id: 4,
            client_name: "Zz Client",
            service: "Zz Service",
            proposals: [
              {
                slot_id: 5,
                document_type: "passport",
                label: "Zz Passport",
                from_practice_id: 0,
                from_service: null,
                source: "whatsapp",
              },
            ],
          },
        ],
        total_proposals: 1,
      };
      const request = vi.fn().mockResolvedValue(answer);
      const crm = new CrmApi({ request } as Pick<
        ApiClientBase,
        "request"
      > as ApiClientBase);
      const result =
        limit === undefined
          ? await crm.getReuseProposalsToConfirm()
          : await crm.getReuseProposalsToConfirm(limit);
      expect(request).toHaveBeenCalledExactlyOnceWith(
        `/api/crm/notifications/reuse-proposals?limit=${expected}`,
      );
      expect(result).toBe(answer);
    },
  );
});
