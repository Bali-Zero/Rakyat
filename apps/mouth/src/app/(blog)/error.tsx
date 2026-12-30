"use client";

import { useEffect, useRef, useTransition } from "react";
import { MessageBody } from "@/components/r19/NotFoundBody";
import { R19Presentation } from "@/components/r19/R19Presentation";
import { logger } from "@/lib/logger";

// The one error page of (blog): a failure in any segment below bubbles up to
// here, between the header and footer of its layout.
export default function BlogError({
  error,
  reset,
  retry,
}: {
  error: Error & { digest?: string };
  reset: () => void;
  retry?: () => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  const [loading, startTransition] = useTransition();

  useEffect(() => {
    logger.error("Blog Error", {}, error);
    // The failed page took the focus with it. On the heading, a screen reader
    // announces the error and the keyboard goes on from there.
    heading.current?.focus();
  }, [error]);

  return (
    // Forced: some paths under (blog), like /v/<slug>, are outside routePolicy.
    <R19Presentation force>
      <MessageBody
        eyebrow="Something went wrong"
        title="We couldn't load this page"
        text="Try again, or use one of the links below."
        headingRef={heading}
        // The router keeps the error on screen when only the query changes,
        // as from /news?page=2 to /news.
        fullPageLinks
        action={
          <button
            type="button"
            // `retry` fetches the page again. `reset` alone re-renders what
            // already failed, so it cannot recover a server-side error.
            onClick={() => {
              if (!loading) startTransition(() => (retry ?? reset)());
            }}
            aria-busy={loading}
            className="min-h-11 cursor-pointer rounded-full px-6 text-sm font-semibold"
            style={{
              background: "var(--r19-copper)",
              color: "var(--r19-cta-ink)",
            }}
          >
            {loading ? "Loading…" : "Try again"}
          </button>
        }
      />
    </R19Presentation>
  );
}
