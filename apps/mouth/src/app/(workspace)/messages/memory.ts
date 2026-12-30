import { useEffect, useSyncExternalStore } from "react";

import type { ClientMessage, ClientMessages } from "@/lib/api/crm/crm.types";
import { readSessionIdentity } from "@/lib/auth/session-identity";

/**
 * What this tab remembers for one person: the words they wrote, and what they decided. The server
 * is the memory of a send. Here one rule holds: a decision covers its message until a list asked
 * for after it ended.
 */

export type Decision = "send" | "send-again" | "was-sent" | "aside";

export const isSend = (decision: Decision) =>
  decision === "send" || decision === "send-again";

/** What a person wrote over a message, and the facts of the message they wrote it on. */
export interface Written {
  client: string;
  facts: string;
  subject: string;
  body: string;
}

/** What a person decided on a message, with the words on screen at that moment. */
export interface Decided {
  message: ClientMessage;
  decision: Decision;
  subject: string;
  body: string;
  /** Null while there is no answer. `unsure`: a send that may have left. */
  ended: { how: "done" | "unsure" | "refused"; at: number } | null;
  /** This send, or one before it from here, may have left whatever was said since. */
  mayHaveLeft?: boolean;
}

let moments = 0;
/** The order in which things happen in this tab: a clock can give two of them the same time. */
export const moment = () => (moments += 1);

/** A list and when it was asked for: a new answer can still be older than a decision. */
export type ListRead = ClientMessages & { askedAt: number };

/** A message as the page shows it. `outdated`: closed until the list is read again. */
export type Shown = ClientMessage & { outdated?: true };

/**
 * Whether a message still is what the person read. It has no facts while it is on its way, or when
 * only an earlier send is left to settle: then its words alone tell.
 */
export const isAsRead = (read: ClientMessage, now: ClientMessage) =>
  read.subject === now.subject &&
  read.body === now.body &&
  (!read.facts || read.facts === now.facts);

interface Memory {
  sub: string;
  written: Record<number, Written>;
  decided: Record<number, Decided>;
}

/** Whether something was decided that this list cannot know yet. */
const isNewer = ({ ended }: Decided, list: ListRead) =>
  !ended || ended.at > list.askedAt;

function covering({ message, decision, subject, body, ended }: Decided) {
  if (ended?.how === "done") return [];
  const shown: Shown =
    isSend(decision) && ended?.how !== "refused"
      ? { ...message, subject, body, state: "sending" }
      : ended
        ? { ...message, outdated: true }
        : message;
  return [shown];
}

/** The messages to show: the list, and over it what was decided here and it cannot know. */
export function onScreen(
  list: ListRead,
  decided: Record<number, Decided>,
): Shown[] {
  const newer = Object.values(decided).filter((one) => isNewer(one, list));
  const over = new Map(newer.map((one) => [one.message.draft_id, one]));
  const listed = new Set(list.messages.map((m) => m.draft_id));
  return [
    ...list.messages.flatMap((m) => {
      const one = over.get(m.draft_id);
      return one ? covering(one) : [m];
    }),
    ...newer
      .filter((one) => !listed.has(one.message.draft_id))
      .flatMap(covering),
  ];
}

/** When the last decision ended: a list asked for before that has to be read again. */
export const lastEnd = (decided: Record<number, Decided>) =>
  Math.max(0, ...Object.values(decided).map(({ ended }) => ended?.at ?? 0));

const NOTHING: Memory = { sub: "", written: {}, decided: {} };
let memory = NOTHING;
const readers = new Set<() => void>();

export const memoryOf = (sub: string) =>
  memory.sub === sub ? memory : NOTHING;

// The words are in this tab only: whoever wrote them is asked before a reload loses them.
function askBeforeLosing(event: BeforeUnloadEvent) {
  const now = readSessionIdentity()?.sub;
  if (now === undefined || now === memory.sub) event.preventDefault();
}

function put(next: Memory) {
  memory = next;
  if (Object.keys(next.written).length > 0)
    window.addEventListener("beforeunload", askBeforeLosing);
  else window.removeEventListener("beforeunload", askBeforeLosing);
  readers.forEach((read) => read());
}

/** Keeps, or with null forgets, the words of a person on a message. */
export function write(sub: string, draftId: number, words: Written | null) {
  const before = memoryOf(sub);
  const { [draftId]: _, ...written } = before.written;
  if (words) written[draftId] = words;
  put({ ...before, sub, written });
}

export function remember(sub: string, one: Decided) {
  const before = memoryOf(sub);
  const decided = { ...before.decided, [one.message.draft_id]: one };
  put({ ...before, sub, decided });
}

function subscribe(read: () => void) {
  readers.add(read);
  return () => void readers.delete(read);
}

/** Another page, or an expired session of the same person, forgets nothing; another person does. */
export function useMemory(sub: string) {
  useEffect(() => {
    if (memory.sub !== sub) put({ ...NOTHING, sub });
  }, [sub]);
  return useSyncExternalStore(
    subscribe,
    () => memoryOf(sub),
    () => NOTHING,
  );
}
