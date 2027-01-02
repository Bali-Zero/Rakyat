"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import { useSessionIdentity } from "@/lib/auth/session-identity";

/** Every query about these requests starts like this, then says whose they are. */
export const PRIVACY_REQUESTS = ["crm", "privacy-requests"] as const;

/**
 * The number beside Data requests in the menu: the open ones the person answers for (an admin
 * sees everybody's). What goes wrong leaves the last number, or none, never a menu that breaks.
 */
export function usePrivacyRequestCount(): number {
  const sub = useSessionIdentity()?.sub ?? "";
  const { data } = useQuery({
    queryKey: [...PRIVACY_REQUESTS, sub, "count"],
    queryFn: async () =>
      (
        await api.get<{ open: number; late: number }>(
          "/api/crm/privacy-requests/count",
        )
      ).open,
    enabled: sub !== "",
    staleTime: 60_000,
    refetchInterval: 5 * 60_000,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
    retry: false,
  });
  return data ?? 0;
}
