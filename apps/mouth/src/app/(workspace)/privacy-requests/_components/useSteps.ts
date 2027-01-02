import { useEffect, useSyncExternalStore } from "react";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import {
  readSessionIdentity,
  subscribeSessionChange,
} from "@/lib/auth/session-identity";
import {
  askPrivacyRequests,
  PRIVACY_REQUESTS,
} from "@/lib/crm/privacy-requests";
import { reason, said, type Step } from "./RequestSteps";
import { settle } from "./settle";

/** What only this tab has of a request: words not saved yet, and how the last step went. */
export interface Draft {
  note: string;
  problem: string;
  saved: string;
}
export const NOTHING: Draft = { note: "", problem: "", saved: "" };

/**
 * The steps of one person in this tab, one at a time. A step goes through two phases:
 *
 * 1. `sending`: nobody knows whether its words are saved. They cannot be changed, and nothing is
 *    said of them if the request leaves the list.
 * 2. Answered: how it went is said, and words can be written again. The list is read again and the
 *    page moves: a button goes away, or a whole card, and another comes under the finger.
 *
 * In both the page is `locked`: no button works, on any request. A second press would otherwise
 * land on something else, and a closed request cannot be opened again. Taking a notice away moves
 * the page too, and locks it for the same second.
 *
 * It is kept outside the page: the card itself sends a colleague to Clients, and they come back to
 * the page as they left it, with their words, and how a step on its way went meanwhile.
 */
interface Memory {
  sub: string;
  drafts: Record<string, Draft>;
  sending: string | null;
  locked: boolean;
}
const EMPTY: Memory = { sub: "", drafts: {}, sending: null, locked: false };
let memory = EMPTY;
const readers = new Set<() => void>();

// The words are in this tab only: whoever wrote them is asked before a reload loses them.
const askBeforeLosing = (event: BeforeUnloadEvent) => event.preventDefault();

function put(next: Memory) {
  memory = next;
  if (Object.values(next.drafts).some(({ note }) => note.trim()))
    window.addEventListener("beforeunload", askBeforeLosing);
  else window.removeEventListener("beforeunload", askBeforeLosing);
  readers.forEach((read) => read());
}

/** What comes back for somebody who is not signed in any more changes nothing. */
function change(sub: string, next: (now: Memory) => Partial<Memory>) {
  if (memory.sub === sub) put({ ...memory, ...next(memory) });
}

const keep = (sub: string, reference: string, draft: Partial<Draft>) =>
  change(sub, ({ drafts }) => ({
    drafts: {
      ...drafts,
      [reference]: { ...NOTHING, ...drafts[reference], ...draft },
    },
  }));

// SESSION.md, S4: nothing stays when the person changes or signs out, on whatever page.
if (typeof window !== "undefined")
  subscribeSessionChange(() => {
    if (readSessionIdentity()?.sub !== memory.sub)
      put({ ...memory, drafts: {} });
  });

async function take(
  sub: string,
  reference: string,
  step: Step,
  queries: QueryClient,
) {
  if (memory.locked) return;
  change(sub, () => ({ sending: reference, locked: true }));
  keep(sub, reference, { problem: "", saved: "" });
  try {
    const now = await askPrivacyRequests<{ reference?: string }>(
      sub,
      `/${reference}`,
      { method: "PATCH", body: JSON.stringify(step) },
    );
    if (now.reference !== reference) throw new Error("Not about this request.");
    keep(sub, reference, { saved: said(step), ...(step.note && { note: "" }) });
  } catch (failure) {
    keep(sub, reference, { problem: reason(failure) });
  }
  change(sub, () => ({ sending: null }));
  void queries.invalidateQueries({
    queryKey: [...PRIVACY_REQUESTS, sub, "count"],
  });
  // A reading that began before the step would bring the request back as it was.
  const list = { queryKey: [...PRIVACY_REQUESTS, sub, "list"] };
  await queries.cancelQueries(list);
  await queries.invalidateQueries(list);
  await settle();
  change(sub, () => ({ locked: false }));
}

async function remove(sub: string, reference: string) {
  change(sub, ({ drafts: { [reference]: _, ...drafts } }) => ({
    drafts,
    locked: true,
  }));
  await settle();
  change(sub, () => ({ locked: false }));
}

function subscribe(read: () => void) {
  readers.add(read);
  return () => void readers.delete(read);
}

export function useSteps(sub: string) {
  const queries = useQueryClient();
  useEffect(() => {
    if (memory.sub !== sub) put({ ...EMPTY, sub });
  }, [sub]);
  const { drafts, sending, locked } = useSyncExternalStore(
    subscribe,
    () => (memory.sub === sub ? memory : EMPTY),
    () => EMPTY,
  );
  return {
    drafts,
    sending,
    locked,
    keep: (reference: string, draft: Partial<Draft>) =>
      keep(sub, reference, draft),
    take: (reference: string, step: Step) =>
      void take(sub, reference, step, queries),
    remove: (reference: string) => void remove(sub, reference),
  };
}
