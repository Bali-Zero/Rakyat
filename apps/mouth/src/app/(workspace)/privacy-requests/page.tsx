"use client";

import { useEffect, useState } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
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
  const now = useNow();
  const [state, setState] = useState<"open" | "closed">("open");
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
  const requests = data?.pages.flatMap((page) => page.items);

  return (
    <div className="space-y-5 p-4 md:p-6">
      <Masthead
        eyebrow="Compliance"
        title="Data requests"
        sub="People asking to see, correct or delete their own data. We answer within 3 x 24 hours."
      />
      <div role="group" aria-label="Which requests" className="flex gap-2">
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
      {requests?.length === 0 && !isError && (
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
      {requests && requests.length > 0 && (
        <ul aria-label="Data requests" className="space-y-4">
          {requests.map((request) => (
            <li key={request.reference}>
              <RequestCard request={request} now={now} />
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
