"use client";

import { useEffect, useRef, useState, type RefObject } from "react";
import { useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import { useSessionIdentity } from "@/lib/auth/session-identity";
import { cn } from "@/lib/utils";
import {
  EmptyState,
  FOCUS,
  Masthead,
  Notice,
  StatePill,
} from "@/components/workspace/r19";
import {
  askPrivacyRequests,
  PRIVACY_REQUESTS,
} from "@/lib/crm/privacy-requests";
import {
  BUTTON,
  RequestCard,
  type PrivacyRequest,
} from "./_components/RequestCard";
import {
  reason,
  RequestSteps,
  said,
  type Draft,
  type Step,
} from "./_components/RequestSteps";
import { settle } from "./_components/settle";

const NOTHING: Draft = { note: "", problem: "", saved: "" };

/** The time now, a minute at a time: a page left open must not show yesterday's hours. */
function useNow(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const tick = setInterval(() => setNow(Date.now()), 60_000);
    return () => clearInterval(tick);
  }, []);
  return now;
}

/** A request this person was working on, whose card is not on the page any more. */
function Left({
  reference,
  draft: { note, problem, saved },
  more,
  keyboard,
  locked,
  onRemove,
}: {
  reference: string;
  draft: Draft;
  /** There are requests further down that are not loaded. */
  more: boolean;
  /** The request whose card went away with the keyboard in it. */
  keyboard: RefObject<string | null>;
  locked: boolean;
  onRemove: () => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // It goes on from here. Who was reading elsewhere is not moved.
    if (keyboard.current !== reference) return;
    keyboard.current = null;
    if (document.activeElement === document.body) box.current?.focus();
  }, [keyboard, reference]);
  return (
    <div ref={box} tabIndex={-1} className="outline-none">
      <Notice
        role={note || problem ? "alert" : "status"}
        tone={note || problem ? "you" : "ok"}
        className="[overflow-wrap:anywhere]"
      >
        <p>
          {reference}: {problem || saved}{" "}
          {more
            ? "It is not among the requests shown here: look further down with Show more, or under Closed."
            : "It is not in this list any more: look under Closed, or ask the colleague who follows it now."}
        </p>
        {note && (
          <p className="mt-2 whitespace-pre-wrap">
            {problem ? "What you wrote" : "These words were not saved"}: {note}
          </p>
        )}
        <button
          type="button"
          className={cn(BUTTON, "mt-2")}
          aria-disabled={locked}
          onClick={() => !locked && onRemove()}
        >
          Remove {reference} from this page
        </button>
      </Notice>
    </div>
  );
}

export default function PrivacyRequestsPage() {
  const sub = useSessionIdentity()?.sub;
  if (!sub)
    return (
      <p role="status" className="p-6 text-sm text-[var(--tx-secondary)]">
        Sign in to see the data requests.
      </p>
    );
  // Another person starts from an empty page.
  return <Requests key={sub} sub={sub} />;
}

function Requests({ sub }: { sub: string }) {
  const queryClient = useQueryClient();
  const now = useNow();
  const [state, setState] = useState<"open" | "closed">("open");
  // By request, and kept here: a card comes and goes with the list, half written words must not.
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const keep = (reference: string, change: Partial<Draft>) =>
    setDrafts((all) => ({
      ...all,
      [reference]: { ...NOTHING, ...all[reference], ...change },
    }));
  const keyboard = useRef<string | null>(null);
  const filters = useRef<HTMLDivElement>(null);
  // The request whose step is on its way. One step at a time on the whole page: a card may go and
  // come back meanwhile, and when it goes the next one takes its place.
  const [saving, setSaving] = useState<string | null>(null);
  const locked = saving !== null;
  const busy = useRef(false);
  async function take(reference: string, step: Step) {
    if (busy.current) return;
    busy.current = true;
    setSaving(reference);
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
    // The buttons come back with the request as it is now, whatever happened. A reading that began
    // before the step would bring it back as it was.
    await queryClient.cancelQueries({ queryKey: PRIVACY_REQUESTS });
    await queryClient.invalidateQueries({ queryKey: PRIVACY_REQUESTS });
    await settle();
    busy.current = false;
    setSaving(null);
  }
  const {
    data,
    isError,
    errorUpdateCount,
    refetch,
    hasNextPage,
    isFetchingNextPage,
    fetchNextPage,
  } = useInfiniteQuery({
    // By person: on a shared browser nobody is shown what was loaded for somebody else.
    queryKey: [...PRIVACY_REQUESTS, sub, state],
    queryFn: ({ pageParam }) =>
      askPrivacyRequests<{ items: PrivacyRequest[]; more: boolean }>(
        sub,
        `?state=${state}&offset=${pageParam}`,
      ),
    initialPageParam: 0,
    getNextPageParam: (last, pages) =>
      last.more ? pages.reduce((n, p) => n + p.items.length, 0) : undefined,
    // A request that came in meanwhile must not stay unseen: nothing old is shown on opening,
    // and a page left open asks again by itself, more often than the number in the menu.
    gcTime: 0,
    staleTime: 0,
    refetchOnMount: true,
    refetchOnWindowFocus: true,
    refetchInterval: 60_000,
    // What could not be read is said at once, also without a network.
    retry: false,
    networkMode: "always",
  });
  // While it asks again after a failure, the query says "pending": the notice and its button stay.
  const failed = isError || (!data && errorUpdateCount > 0);
  // One card for each, also when a new request pushed one from a page to the next.
  const requests = data && [
    ...new Map(
      data.pages
        .flatMap((page) => page.items)
        .map((request) => [request.reference, request]),
    ).values(),
  ];
  // Closed or passed on, here or by a colleague; or pushed further down than what is loaded.
  const left =
    state === "open" && requests
      ? Object.entries(drafts).filter(
          ([reference, { note, problem, saved }]) =>
            // While a step is on its way nobody knows whether its words are saved.
            (problem || saved || (note && reference !== saving)) &&
            !requests.some((request) => request.reference === reference),
        )
      : [];

  return (
    <div className="space-y-5 p-4 md:p-6">
      <Masthead
        eyebrow="Compliance"
        title="Data requests"
        sub="People asking to see, correct or delete their own data. We answer within 3 x 24 hours."
      />
      <div
        ref={filters}
        role="group"
        aria-label="Which requests"
        tabIndex={-1}
        className="flex gap-2 outline-none"
      >
        {(["open", "closed"] as const).map((value) => (
          <StatePill
            key={value}
            tone="wait"
            label={value === "open" ? "Open" : "Closed"}
            pressed={state === value}
            onClick={() => setState(value)}
          />
        ))}
      </div>
      {failed && (
        <Notice role="alert">
          Could not load the requests.{" "}
          <button
            type="button"
            className={cn("underline", FOCUS)}
            onClick={() => void refetch()}
          >
            Try again
          </button>
        </Notice>
      )}
      {left.map(([reference, draft]) => (
        <Left
          key={reference}
          reference={reference}
          draft={draft}
          more={hasNextPage}
          keyboard={keyboard}
          locked={locked}
          onRemove={() => {
            keep(reference, NOTHING);
            filters.current?.focus();
          }}
        />
      ))}
      {requests?.length === 0 && !failed && (
        <EmptyState>
          {state === "open"
            ? "There are no open requests for you to follow."
            : "There are no closed requests to show."}
        </EmptyState>
      )}
      {!requests && !failed && (
        <p role="status" className="text-sm text-[var(--tx-secondary)]">
          Loading requests…
        </p>
      )}
      {requests && requests.length > 0 && (
        <ul aria-label="Data requests" className="space-y-4">
          {requests.map((request) => (
            <li key={request.reference}>
              <RequestCard request={request} now={now}>
                {!request.closed_at && (
                  <RequestSteps
                    request={request}
                    draft={drafts[request.reference] ?? NOTHING}
                    onDraft={(change) => keep(request.reference, change)}
                    saving={saving === request.reference}
                    locked={locked}
                    onStep={(step) => void take(request.reference, step)}
                    keyboard={keyboard}
                  />
                )}
              </RequestCard>
            </li>
          ))}
        </ul>
      )}
      {hasNextPage && (
        <button
          type="button"
          className={BUTTON}
          // While a step is being saved it would stop the reading that shows how the request is now.
          disabled={isFetchingNextPage || locked}
          onClick={() => void fetchNextPage()}
        >
          Show more
        </button>
      )}
    </div>
  );
}
