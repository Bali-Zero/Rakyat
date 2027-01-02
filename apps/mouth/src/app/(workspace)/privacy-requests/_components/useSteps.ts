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
 * In both the page is locked: no button works, on any request. A second press would otherwise
 * land on something else, and a closed request cannot be opened again. Taking a notice away moves
 * the page too, and locks it for the same second.
 *
 * It is kept outside the page: the card itself sends a colleague to Clients, and they come back to
 * the page as they left it, with their words, and how a step on its way went meanwhile.
 */
interface Memory {
  sub: string;
  drafts: Record<string, Draft>;
  /** What locks the page: itself, so that a late answer changes nothing of a newer step. */
  busy: { reference: string } | null;
  sending: boolean;
}
const EMPTY: Memory = { sub: "", drafts: {}, busy: null, sending: false };
let memory = EMPTY;
const readers = new Set<() => void>();

// The words are in this tab only: whoever wrote them is asked before a reload loses them.
function askBeforeLosing(event: BeforeUnloadEvent) {
  if (readSessionIdentity()?.sub === memory.sub) event.preventDefault();
}

function put(next: Partial<Memory>) {
  memory = { ...memory, ...next };
  if (Object.values(memory.drafts).some(({ note }) => note.trim()))
    window.addEventListener("beforeunload", askBeforeLosing);
  else window.removeEventListener("beforeunload", askBeforeLosing);
  readers.forEach((read) => read());
}

/** An e-mail address opens the mail program, and the browser asks as if the page was left. */
export function openMail() {
  window.removeEventListener("beforeunload", askBeforeLosing);
  setTimeout(() => put({}), 500);
}

const keep = (reference: string, draft: Partial<Draft>) =>
  put({
    drafts: {
      ...memory.drafts,
      [reference]: { ...NOTHING, ...memory.drafts[reference], ...draft },
    },
  });

// SESSION.md, S4: nothing stays when the person changes or signs out, on whatever page.
if (typeof window !== "undefined")
  subscribeSessionChange(() => {
    if (readSessionIdentity()?.sub !== memory.sub)
      put({ ...EMPTY, sub: memory.sub });
  });

async function release(busy: Memory["busy"]) {
  await settle();
  if (memory.busy === busy) put({ busy: null });
}

async function take(
  sub: string,
  reference: string,
  step: Step,
  queries: QueryClient,
) {
  if (memory.busy) return;
  const busy = { reference };
  // How a step went is said until the next one: of requests that are gone it would pile up.
  for (const before of Object.keys(memory.drafts)) keep(before, { saved: "" });
  keep(reference, { problem: "" });
  put({ busy, sending: true });
  let went: Partial<Draft>;
  try {
    const now = await askPrivacyRequests<{ reference?: string }>(
      sub,
      `/${reference}`,
      { method: "PATCH", body: JSON.stringify(step) },
    );
    if (now.reference !== reference) throw new Error("Not about this request.");
    went = { saved: said(step), ...(step.note && { note: "" }) };
  } catch (failure) {
    went = { problem: reason(failure) };
  }
  if (memory.busy !== busy) return;
  keep(reference, went);
  put({ sending: false });
  void queries.invalidateQueries({
    queryKey: [...PRIVACY_REQUESTS, sub, "count"],
  });
  // A reading that began before the step would bring the request back as it was.
  const list = { queryKey: [...PRIVACY_REQUESTS, sub, "list"] };
  await queries.cancelQueries(list);
  await queries.invalidateQueries(list);
  await release(busy);
}

function remove(reference: string) {
  const { [reference]: _, ...drafts } = memory.drafts;
  const busy = { reference };
  put({ drafts, busy });
  void release(busy);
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
  const { drafts, busy, sending } = useSyncExternalStore(
    subscribe,
    () => (memory.sub === sub ? memory : EMPTY),
    () => EMPTY,
  );
  return {
    drafts,
    sending: sending && busy ? busy.reference : null,
    locked: busy !== null,
    keep,
    take: (reference: string, step: Step) =>
      void take(sub, reference, step, queries),
    remove,
  };
}
