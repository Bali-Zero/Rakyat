import { useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  askPrivacyRequests,
  PRIVACY_REQUESTS,
} from "@/lib/crm/privacy-requests";
import { reason, said, type Step } from "./RequestSteps";
import { settle } from "./settle";

/** What only this page has of a request: words not saved yet, and how the last step went. */
export interface Draft {
  note: string;
  problem: string;
  saved: string;
}
export const NOTHING: Draft = { note: "", problem: "", saved: "" };

/**
 * The steps taken on this page, one at a time. A step goes through two phases:
 *
 * 1. `sending`: nobody knows whether its words are saved. They cannot be changed, and nothing is
 *    said of them if the request leaves the list.
 * 2. Answered: how it went is said, and words can be written again. The list is read again and the
 *    page moves: a button goes away, or a whole card, and another comes under the finger.
 *
 * In both the page is `locked`: no button works, on any request. A second press would otherwise
 * land on something else, and a closed request cannot be opened again.
 */
export function useSteps(sub: string) {
  const queryClient = useQueryClient();
  // By request, and kept here: a card comes and goes with the list, half written words must not.
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const keep = (reference: string, change: Partial<Draft>) =>
    setDrafts((all) => ({
      ...all,
      [reference]: { ...NOTHING, ...all[reference], ...change },
    }));
  const [sending, setSending] = useState<string | null>(null);
  const [locked, setLocked] = useState(false);
  const busy = useRef(false);

  async function take(reference: string, step: Step) {
    if (busy.current) return;
    busy.current = true;
    setLocked(true);
    setSending(reference);
    keep(reference, { problem: "", saved: "" });
    try {
      await askPrivacyRequests(sub, `/${reference}`, {
        method: "PATCH",
        body: JSON.stringify(step),
      });
      keep(reference, { saved: said(step), ...(step.note && { note: "" }) });
    } catch (failure) {
      keep(reference, { problem: reason(failure) });
    }
    setSending(null);
    const mine = { queryKey: [...PRIVACY_REQUESTS, sub] };
    // A reading that began before the step would bring the request back as it was.
    await queryClient.cancelQueries(mine);
    await queryClient.invalidateQueries(mine);
    await settle();
    busy.current = false;
    setLocked(false);
  }

  return { drafts, keep, take, sending, locked };
}
