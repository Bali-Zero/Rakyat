"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type { ClientMessage } from "@/lib/api/crm/crm.types";
import { useSessionIdentity } from "@/lib/auth/session-identity";

export const clientMessageCountKey = (sub: string) =>
  ["crm", "client-message-count", sub] as const;

/** The person's own messages that need them: not their team's, nor one that is on its way. */
export const waitingFor = (messages: ClientMessage[]) =>
  messages.filter(
    (m) => m.mine && (m.state === "check" || (m.state === "ready" && m.to)),
  ).length;

/**
 * The number beside Messages in the menu of every page. It asks by itself and gets a number: what
 * goes wrong in between leaves the last one, or none, and never a menu that breaks.
 */
export function useClientMessageCount(): number {
  const sub = useSessionIdentity()?.sub ?? "";
  const { data } = useQuery({
    queryKey: clientMessageCountKey(sub),
    queryFn: async () =>
      waitingFor((await api.crm.getClientMessages(sub)).messages),
    enabled: sub !== "",
    staleTime: 60_000,
    refetchInterval: 5 * 60_000,
    refetchIntervalInBackground: false,
    // The app asks nothing on coming back to the tab: this number would be hours old.
    refetchOnWindowFocus: true,
    retry: false,
  });
  return data ?? 0;
}
