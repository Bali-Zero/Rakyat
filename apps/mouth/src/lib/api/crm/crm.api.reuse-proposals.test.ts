import { describe, expect, it, vi } from "vitest";
import { CrmApi } from "./crm.api";
import type { ApiClientBase } from "../client";

describe("CrmApi.getReuseProposalsToConfirm", () => {
  it.each([
    [undefined, 10],
    [4, 4],
  ])(
    "requests the limit %s and passes the answer through",
    async (limit, expected) => {
      const answer = { practices: [], total_proposals: 1 };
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
