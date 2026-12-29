"use client";

import { useEffect, useSyncExternalStore } from "react";
import { useIsMutating, useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import { useSessionIdentity } from "@/lib/auth/session-identity";

/** Bound to who is signed in: another person's list, or answer, is never theirs. */
export const clientMessagesKey = (sub: string) =>
  ["crm", "client-messages", sub] as const;
export const clientMessageDecisionKey = (sub: string) =>
  ["crm", "client-message-decision", sub] as const;

/** The list is the only memory of a send: while one is on its way it is read more often. */
export function useClientMessages() {
  const sub = useSessionIdentity()?.sub ?? "";
  return useQuery({
    queryKey: clientMessagesKey(sub),
    queryFn: () => api.crm.getClientMessages(sub),
    enabled: sub !== "",
    gcTime: 0,
    staleTime: 60_000,
    refetchInterval: ({ state }) =>
      state.data?.messages.some((m) => m.state === "sending")
        ? 15_000
        : 5 * 60_000,
    refetchIntervalInBackground: false,
    retry: false,
  });
}

/** What a person wrote over a message, and the facts of the message they wrote it on. */
export interface Written {
  client: string;
  facts: string;
  subject: string;
  body: string;
  /** It went with a send: when the message leaves the list, these words left with it. */
  sent?: true;
}

type AllWritten = Record<number, Written>;

const NOTHING: AllWritten = {};
let store: { sub: string; written: AllWritten } = { sub: "", written: NOTHING };
const readers = new Set<() => void>();
const writtenBy = (sub: string) =>
  store.sub === sub ? store.written : NOTHING;

function put(sub: string, written: AllWritten) {
  store = { sub, written };
  readers.forEach((read) => read());
}

function subscribe(read: () => void) {
  readers.add(read);
  return () => void readers.delete(read);
}

/**
 * Corrections not sent yet, by draft. In memory only: a look at another page does not lose them,
 * nor does signing in again as the same person.
 */
export function useWritten() {
  const sub = useSessionIdentity()?.sub ?? "";
  const written = useSyncExternalStore(
    subscribe,
    () => writtenBy(sub),
    () => NOTHING,
  );
  const write = (draftId: number, next: Written | null) => {
    const { [draftId]: before, ...others } = writtenBy(sub);
    if (next) put(sub, { ...others, [draftId]: next });
    else if (before) put(sub, others);
  };
  return [written, write] as const;
}

/**
 * How many messages wait for this member, for the rail: the team's are not counted. It lives in the
 * layout, so it also drops what the person before had written, and on every page the browser asks
 * before a reload loses a correction or the answer of a send.
 */
export function useClientMessageCount(): number {
  const { data } = useClientMessages();
  const sub = useSessionIdentity()?.sub ?? "";
  const [written] = useWritten();
  const deciding = useIsMutating({
    mutationKey: clientMessageDecisionKey(sub),
  });
  useEffect(() => {
    if (sub && store.sub !== sub) put(sub, NOTHING);
  }, [sub]);
  const back = (id: string) =>
    data?.messages.some(
      (m) => m.draft_id === Number(id) && m.state !== "sending",
    );
  const pending =
    deciding > 0 ||
    Object.entries(written).some(([id, words]) => !words.sent || back(id));
  useEffect(() => {
    if (!pending) return;
    const ask = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", ask);
    return () => window.removeEventListener("beforeunload", ask);
  }, [pending]);
  return (
    data?.messages.filter(
      (m) => m.mine && (m.state === "check" || (m.state === "ready" && m.to)),
    ).length ?? 0
  );
}
