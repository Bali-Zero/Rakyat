import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";
import { parseDutyDesk, type DutyDesk } from "@/lib/types/duty-desk";

// ── The desk's due duties (`GET /api/crm/duties/due`) ─────────────────

export const DUTY_DESK_URL = "/api/crm/duties/due";

export function dutyDeskKey(identity: string) {
  return ["duty-desk", identity] as const;
}

/**
 * The duty-desk query as one value. The result is the parsed read, or `null` when the viewer's
 * grant is none (the API answers 404: a state, not a failure, so it is never retried and never
 * thrown). A body that does not parse throws, and so does every other failure.
 */
export function dutyDeskQueryOptions(identity: string) {
  return {
    queryKey: dutyDeskKey(identity),
    queryFn: async (): Promise<DutyDesk | null> => {
      let raw: unknown;
      try {
        raw = await api.get<unknown>(DUTY_DESK_URL);
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) return null;
        throw err;
      }
      const desk = parseDutyDesk(raw);
      if (desk === null) throw new Error("The duty desk could not be read");
      return desk;
    },
    staleTime: 60_000,
  };
}

export function useDutyDesk(identity: string) {
  return useQuery<DutyDesk | null>({
    ...dutyDeskQueryOptions(identity),
    enabled: Boolean(identity),
  });
}
