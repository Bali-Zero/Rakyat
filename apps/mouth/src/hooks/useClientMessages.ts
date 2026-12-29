"use client";

import { useEffect, useSyncExternalStore } from "react";
import { useMutationState, useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type { ClientMessage } from "@/lib/api/crm/crm.types";
import { useSessionIdentity } from "@/lib/auth/session-identity";

/** Bound to who is signed in: another person's list, or answer, is never theirs. */
export const clientMessagesKey = (sub: string) =>
  ["crm", "client-messages", sub] as const;
export const clientMessageDecisionKey = (sub: string) =>
  ["crm", "client-message-decision", sub] as const;

/**
 * The list is the only memory of a send: while one is on its way it is read more often. It says
 * when it was asked for: an answer can be new and still not know what happened after the question.
 */
export function useClientMessages() {
  const sub = useSessionIdentity()?.sub ?? "";
  return useQuery({
    queryKey: clientMessagesKey(sub),
    queryFn: async () => {
      const askedAt = performance.now();
      return { ...(await api.crm.getClientMessages(sub)), askedAt };
    },
    enabled: sub !== "",
    gcTime: 0,
    staleTime: 60_000,
    refetchInterval: ({ state }) =>
      state.data?.messages.some((m) => m.state === "sending")
        ? 15_000
        : 5 * 60_000,
    refetchIntervalInBackground: false,
    retry: false,
    // Without a network the page says that it could not read, instead of waiting in silence.
    networkMode: "always",
  });
}

export type Decision = "send" | "send-again" | "was-sent" | "aside";

/** What the person decided on one message, with the words on screen at that moment. */
export interface Decided {
  message: ClientMessage;
  decision: Decision;
  subject: string;
  body: string;
}

/** Decisions waiting for an answer. The query client keeps them: another page forgets nothing. */
export function useUnderWay(sub: string): Map<number, Decided> {
  const decided = useMutationState({
    filters: { mutationKey: clientMessageDecisionKey(sub), status: "pending" },
    select: ({ state }) => state.variables as Decided,
  });
  return new Map(decided.map((one) => [one.message.draft_id, one]));
}

/** What a person wrote over a message, and the facts of the message they wrote it on. */
export interface Written {
  client: string;
  facts: string;
  subject: string;
  body: string;
  /** A send went with these words, and nobody saw yet how it ended. */
  tried?: true;
}

type AllWritten = Record<number, Written>;

const NOTHING: AllWritten = {};
let store: { sub: string; written: AllWritten } = { sub: "", written: NOTHING };
const readers = new Set<() => void>();
const writtenBy = (sub: string) =>
  store.sub === sub ? store.written : NOTHING;

// As long as somebody's words are here, whatever page or session is on screen.
const askBeforeLosing = (event: BeforeUnloadEvent) => event.preventDefault();

function put(sub: string, written: AllWritten) {
  store = { sub, written };
  if (Object.keys(written).length > 0)
    window.addEventListener("beforeunload", askBeforeLosing);
  else window.removeEventListener("beforeunload", askBeforeLosing);
  readers.forEach((read) => read());
}

function subscribe(read: () => void) {
  readers.add(read);
  return () => void readers.delete(read);
}

/**
 * Corrections, by draft, until their message has left. In memory only: another page does not lose
 * them, nor does signing in again as the same person, and the browser asks before a reload does.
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
 * layout, so it also drops what the person before had written.
 */
export function useClientMessageCount(): number {
  const { data } = useClientMessages();
  const sub = useSessionIdentity()?.sub ?? "";
  const underWay = useUnderWay(sub);
  useEffect(() => {
    if (sub && store.sub !== sub) put(sub, NOTHING);
  }, [sub]);
  return (
    data?.messages.filter(
      (m) =>
        m.mine &&
        !underWay.has(m.draft_id) &&
        (m.state === "check" || (m.state === "ready" && m.to)),
    ).length ?? 0
  );
}
