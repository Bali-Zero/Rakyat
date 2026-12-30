"use client";

import { useEffect } from "react";
import { MessageBody } from "@/components/r19/NotFoundBody";
import { R19Presentation } from "@/components/r19/R19Presentation";
import { logger } from "@/lib/logger";

// The one error page of the public site: a failure in any segment below
// (blog) bubbles up to here, between the header and footer of its layout.
export default function BlogError({
  error,
  reset,
  retry,
}: {
  error: Error & { digest?: string };
  reset: () => void;
  retry?: () => void;
}) {
  useEffect(() => {
    logger.error("Blog Error", {}, error);
  }, [error]);

  return (
    // Forced: some paths under (blog), like /v/<slug>, are outside routePolicy.
    <R19Presentation force>
      <MessageBody
        eyebrow="Something went wrong"
        title="We couldn't load this page"
        text="Try again, or use one of the links below."
        action={
          <button
            type="button"
            // `retry` fetches the page again. `reset` alone re-renders what
            // already failed, so it cannot recover a server-side error.
            onClick={() => (retry ?? reset)()}
            className="min-h-11 cursor-pointer rounded-full px-6 text-sm font-semibold"
            style={{
              background: "var(--r19-copper)",
              color: "var(--r19-cta-ink)",
            }}
          >
            Try again
          </button>
        }
      />
    </R19Presentation>
  );
}
