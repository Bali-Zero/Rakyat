"use client";

import { useEffect, useState } from "react";
import { formatIDR } from "@balizero/core/utils";
import { CheckoutFlow } from "./CheckoutFlow";

// Read only the original check. A new device may have an account session but
// no original check cookie. The server remains the authority for the amount.
function QuoteReminder({ resultId }: { resultId: string }) {
  const [price, setPrice] = useState<number | "loading" | null>("loading");
  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      controller.abort();
      setPrice(null);
    }, 8000);
    async function load() {
      try {
        const response = await fetch(
          "/api/visa/voa/eligibility-checks/" + encodeURIComponent(resultId),
          {
            credentials: "include",
            cache: "no-store",
            signal: controller.signal,
          },
        );
        const quote = response.ok ? await response.json() : null;
        if (!controller.signal.aborted) {
          setPrice(
            quote?.verdict === "ACCEPT" &&
              Number.isSafeInteger(quote.price_idr) &&
              quote.price_idr > 0
              ? quote.price_idr
              : null,
          );
        }
      } catch {
        if (!controller.signal.aborted) setPrice(null);
      } finally {
        window.clearTimeout(timer);
      }
    }
    void load();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [resultId]);

  return (
    <aside className="voa-quote-reminder" aria-label="Your quote">
      <div role="status">
        {price === "loading" ? (
          "Looking up your quote…"
        ) : price === null ? (
          <p>
            We can’t show the original quote in this browser. Review the total
            on the payment page before you pay.
          </p>
        ) : (
          <>
            <span>Quoted total</span>
            <strong>{formatIDR(price)}</strong>
            <p>This includes our service and applicable government charges.</p>
          </>
        )}
      </div>
      <p>
        Check the amount before you authorise payment. If it differs from your
        quote, stop and contact our team.
      </p>
    </aside>
  );
}

export function CheckoutReview({
  resultId,
  paymentsLive,
}: {
  resultId: string;
  paymentsLive: boolean;
}) {
  const form = <CheckoutFlow resultId={resultId} paymentsLive={paymentsLive} />;
  if (!paymentsLive) return form;
  return (
    <div className="voa-online">
      <QuoteReminder key={resultId} resultId={resultId} />
      {form}
    </div>
  );
}
