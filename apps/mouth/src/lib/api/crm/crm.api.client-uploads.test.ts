import { describe, expect, it, vi } from "vitest";
import { CrmApi } from "./crm.api";
import type { ApiClientBase } from "../client";

describe("CrmApi.getClientUploadsToCheck", () => {
  const read = async (limit?: number) => {
    const request = vi
      .fn()
      .mockResolvedValue({ practices: [], total_slots: 0 });
    const crm = new CrmApi({ request } as Pick<
      ApiClientBase,
      "request"
    > as ApiClientBase);
    await (limit === undefined
      ? crm.getClientUploadsToCheck()
      : crm.getClientUploadsToCheck(limit));
    return request;
  };

  it("reads the client-uploads route with ten practices by default", async () => {
    expect(await read()).toHaveBeenCalledExactlyOnceWith(
      "/api/crm/notifications/client-uploads?limit=10",
    );
  });

  it("passes a given limit", async () => {
    expect(await read(4)).toHaveBeenCalledExactlyOnceWith(
      "/api/crm/notifications/client-uploads?limit=4",
    );
  });
});
