"use client";

import { useEffect, useState } from "react";
import { useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useSessionIdentity } from "@/lib/auth/session-identity";
import { cn } from "@/lib/utils";
import {
  EmptyState,
  FOCUS,
  Masthead,
  Notice,
  StatePill,
} from "@/components/workspace/r19";
import { PRIVACY_REQUESTS } from "@/hooks/usePrivacyRequestCount";
import {
  BUTTON,
  RequestCard,
  type PrivacyRequest,
} from "./_components/RequestCard";

/** The time now, a minute at a time: a page left open must not show yesterday's hours. */
function useNow(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const tick = setInterval(() => setNow(Date.now()), 60_000);
    return () => clearInterval(tick);
  }, []);
  return now;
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
  // Requests with something only this page has: words not saved yet, or why a step was refused.
  const [held, setHeld] = useState<PrivacyRequest[]>([]);
  const {
    data,
    isError,
    refetch,
    hasNextPage,
    isFetchingNextPage,
    fetchNextPage,
  } = useInfiniteQuery({
    // By person: on a shared browser nobody is shown what was loaded for somebody else.
    queryKey: [...PRIVACY_REQUESTS, sub, state],
    queryFn: ({ pageParam }) =>
      api.get<{ items: PrivacyRequest[]; more: boolean }>(
        `/api/crm/privacy-requests?state=${state}&offset=${pageParam}`,
      ),
    initialPageParam: 0,
    getNextPageParam: (last, pages) =>
      last.more ? pages.reduce((n, p) => n + p.items.length, 0) : undefined,
    // The app keeps what it has on both; a request that came in meanwhile would stay unseen.
    refetchOnMount: "always",
    refetchOnWindowFocus: "always",
  });
  const requests = data?.pages.flatMap((page) => page.items);
  // A colleague closed it or passed it on meanwhile: the list lost it, the person must not.
  const gone = held.filter(
    (h) => requests && !requests.some((r) => r.reference === h.reference),
  );

  return (
    <div className="space-y-5 p-4 md:p-6">
      <Masthead
        eyebrow="Compliance"
        title="Data requests"
        sub="People asking to see, correct or delete their own data. The law gives us 3 x 24 hours to answer."
      />
      <div role="group" aria-label="Which requests" className="flex gap-2">
        {(["open", "closed"] as const).map((value) => (
          <StatePill
            key={value}
            tone="wait"
            label={value === "open" ? "Open" : "Closed"}
            pressed={state === value}
            onClick={() => {
              setHeld([]);
              setState(value);
            }}
          />
        ))}
      </div>
      {isError && (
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
      {requests?.length === 0 && !gone.length && (
        <EmptyState>
          {state === "open"
            ? "There are no open requests for you to follow."
            : "There are no closed requests to show."}
        </EmptyState>
      )}
      {!requests && !isError && (
        <p role="status" className="text-sm text-[var(--tx-secondary)]">
          Loading requests…
        </p>
      )}
      {/* Stays when a later load fails: an answer half written must not go with it. */}
      {requests && requests.length + gone.length > 0 && (
        <ul aria-label="Data requests" className="space-y-4">
          {[...gone, ...requests].map((request) => (
            <li key={request.reference}>
              <RequestCard
                request={request}
                now={now}
                gone={gone.includes(request)}
                onHold={(hold) =>
                  setHeld((all) => [
                    ...all.filter((h) => h.reference !== request.reference),
                    ...(hold ? [request] : []),
                  ])
                }
                onChanged={() =>
                  queryClient.invalidateQueries({ queryKey: PRIVACY_REQUESTS })
                }
              />
            </li>
          ))}
        </ul>
      )}
      {hasNextPage && (
        <button
          type="button"
          className={BUTTON}
          disabled={isFetchingNextPage}
          onClick={() => void fetchNextPage()}
        >
          Show more
        </button>
      )}
    </div>
  );
}
