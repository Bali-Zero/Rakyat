"use client";

import { useQuery } from "@tanstack/react-query";

import { useSessionIdentity } from "@/lib/auth/session-identity";
import {
  askPrivacyRequests,
  PRIVACY_REQUESTS,
} from "@/lib/crm/privacy-requests";

/**
 * The number beside Data requests in the menu: the open ones the person answers for (an admin
 * sees everybody's). What goes wrong leaves the last number, or none, never a menu that breaks.
 */
export function usePrivacyRequestCount(): number {
  const sub = useSessionIdentity()?.sub ?? "";
  const { data } = useQuery({
    queryKey: [...PRIVACY_REQUESTS, sub, "count"],
    queryFn: async () =>
      (await askPrivacyRequests<{ open: number; late: number }>(sub, "/count"))
        .open,
    enabled: sub !== "",
    staleTime: 60_000,
    refetchInterval: 5 * 60_000,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
    retry: false,
  });
  return data ?? 0;
}
