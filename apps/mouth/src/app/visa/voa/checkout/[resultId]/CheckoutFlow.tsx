"use client";

import Link from "next/link";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { AppFrame, AppWhatsAppCTA, useFunnelApp } from "@balizero/core";
import { formatIDR } from "@balizero/core/utils";
import { ContentLangSync } from "@/i18n/ContentLangSync";
import { buildWhatsAppLink } from "@/lib/whatsapp-utm";
import {
  clearCheckoutHandoff,
  readCheckoutHandoff,
} from "../../checkoutHandoff";
import { VOA_PRIMARY_ACTION_STYLE } from "../../voa-action-style";
import { messageFor } from "../../orders/messages";
import { isNewCheckoutUrl } from "../../orders/provider-checkout-url";
import { useCheckout } from "./useCheckout";
import { useVoaLocale } from "../../useVoaLocale";
import { voaCopy } from "../../voa-copy";
import type { Applicant } from "../../orders/types";

/** An `https:` URL the checkout returned that is NOT on the provider's own hosts. */
function isOffListHttpsUrl(url: string | null | undefined): boolean {
  if (!url || isNewCheckoutUrl(url)) return false;
  try {
    return new URL(url).protocol === "https:";
  } catch {
    return false;
  }
}

/** A new check always gets fresh form state. Assisted checkout never
 * mounts the applicant form, reads passport values or creates an order. */
export function CheckoutFlow({
  resultId,
  paymentsLive,
}: {
  resultId: string;
  paymentsLive: boolean;
}) {
  return paymentsLive ? (
    <OnlineCheckout key={resultId} resultId={resultId} />
  ) : (
    <AssistedCheckout key={resultId} resultId={resultId} />
  );
}

function OnlineCheckout({ resultId }: { resultId: string }) {
  const router = useRouter();
  const tracker = useFunnelApp("visa_voa");
  const { state, submit } = useCheckout(resultId);
  const [fullName, setFullName] = useState("");
  const [passportNumber, setPassportNumber] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [handoffPresent, setHandoffPresent] = useState(false);
  const [blockedOrderId, setBlockedOrderId] = useState<string | null>(null);

  // Checkout attempt: the funnel's money step. Never the applicant's own
  // values — field names only, matching the wizard/visa-match pattern.
  useEffect(() => {
    if (state.step === "error") {
      tracker.formSubmitFailed("/api/visa/voa/orders", state.httpStatus);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state]);

  useEffect(() => {
    const handoff = readCheckoutHandoff(resultId);
    if (handoff.full_name) setFullName(handoff.full_name);
    if (handoff.passport_number) setPassportNumber(handoff.passport_number);
    if (handoff.full_name && handoff.passport_number) {
      setHandoffPresent(true);
    }
  }, [resultId]);

  // A created order never stays on this page — awaiting_payment with a valid
  // provider https:// checkout URL hands off to the provider, while a resume
  // without a safe provider URL (e.g. checkout_url: null or an invalid scheme)
  // or any other state (paid/failed/expired/refunded) hands off cleanly to the
  // tracker, which is the only place order state is rendered from.
  useEffect(() => {
    if (state.step !== "created") return;
    const { order } = state;
    // The order exists: the traveller values have done their job. Cleared here
    // and not on first read, so a reload before this point still prefills.
    clearCheckoutHandoff(resultId);
    if (
      order.order_state === "awaiting_payment" &&
      isNewCheckoutUrl(order.checkout_url)
    ) {
      window.location.href = order.checkout_url;
      return;
    }
    if (
      order.order_state === "awaiting_payment" &&
      isOffListHttpsUrl(order.checkout_url)
    ) {
      setBlockedOrderId(order.order_id);
      return;
    }
    router.replace(`/visa/voa/orders/${order.order_id}`);
  }, [state, router, resultId]);

  // Back from the provider restores this page from the back-forward cache with
  // its state still `created`, a submit button that stays disabled. A created
  // order never stays on this page, so a cache restore goes to its tracker.
  useEffect(() => {
    if (state.step !== "created") return;
    const orderId = state.order.order_id;
    const onPageShow = (event: PageTransitionEvent) => {
      if (event.persisted) router.replace(`/visa/voa/orders/${orderId}`);
    };
    window.addEventListener("pageshow", onPageShow);
    return () => window.removeEventListener("pageshow", onPageShow);
  }, [state, router]);

  const applicant: Applicant = {
    full_name: fullName,
    email,
    phone,
    passport_number: passportNumber,
  };
  const canSubmit =
    fullName.trim().length > 0 &&
    passportNumber.trim().length > 0 &&
    email.trim().length > 0 &&
    phone.trim().length > 0 &&
    state.step !== "submitting" &&
    state.step !== "created";

  return (
    <AppFrame
      funnel="visa"
      title="Review your application"
      subtitle="Check your passport details and contact information before continuing to payment."
      footer="One all-inclusive price. Government fees, where they apply, are never billed separately from this figure."
    >
      <form
        className="voa-checkout-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (canSubmit) {
            tracker.formSubmitted(Object.keys(applicant));
            void submit(applicant);
          }
        }}
      >
        {handoffPresent ? (
          <>
            <ReadOnlyField label="Full name" value={fullName} />
            <ReadOnlyField label="Passport number" value={passportNumber} />
          </>
        ) : (
          <>
            <p
              style={{
                margin: 0,
                fontSize: "0.9rem",
                color: "var(--color-text-muted)",
              }}
            >
              No upload needed now — you&apos;ll send a photo of your passport
              page to our team after payment.
            </p>
            <label
              htmlFor="voa-checkout-full-name"
              style={{ display: "grid", gap: "0.3rem" }}
            >
              <span style={{ fontSize: "0.95rem", fontWeight: 600 }}>
                Full name (as in passport)
              </span>
              <input
                id="voa-checkout-full-name"
                autoComplete="name"
                type="text"
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                style={inputStyle}
              />
            </label>
            <label
              htmlFor="voa-checkout-passport-number"
              style={{ display: "grid", gap: "0.3rem" }}
            >
              <span style={{ fontSize: "0.95rem", fontWeight: 600 }}>
                Passport number
              </span>
              <input
                id="voa-checkout-passport-number"
                autoComplete="off"
                type="text"
                required
                value={passportNumber}
                onChange={(e) => setPassportNumber(e.target.value)}
                style={inputStyle}
              />
            </label>
          </>
        )}

        <label
          htmlFor="voa-checkout-email"
          style={{ display: "grid", gap: "0.3rem" }}
        >
          <span style={{ fontSize: "0.95rem", fontWeight: 600 }}>Email</span>
          <input
            id="voa-checkout-email"
            autoComplete="email"
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@example.com"
            style={inputStyle}
          />
        </label>

        <label
          htmlFor="voa-checkout-phone"
          style={{ display: "grid", gap: "0.3rem" }}
        >
          <span style={{ fontSize: "0.95rem", fontWeight: 600 }}>Phone</span>
          <input
            id="voa-checkout-phone"
            autoComplete="tel"
            type="tel"
            required
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            placeholder="+62…"
            style={inputStyle}
          />
        </label>

        {state.step === "error" ? (
          <p
            role="alert"
            style={{
              margin: 0,
              color: "var(--tx-pure)",
              borderLeft: "3px solid var(--bz-border)",
              paddingLeft: "0.75rem",
            }}
          >
            {state.message}{" "}
            {state.code === "PRICE_UNRESOLVABLE" && (
              <Link href="/visa/voa">Check the latest price</Link>
            )}
          </p>
        ) : null}

        {blockedOrderId !== null ? (
          <>
            <p
              role="alert"
              style={{
                margin: 0,
                color: "var(--tx-pure)",
                borderLeft: "3px solid var(--bz-border)",
                paddingLeft: "0.75rem",
              }}
            >
              {messageFor("PAYMENT_PROVIDER_UNAVAILABLE")}
            </p>
            <a href={`/visa/voa/orders/${encodeURIComponent(blockedOrderId)}`}>
              Open your order
            </a>
          </>
        ) : null}

        <button
          type="submit"
          disabled={!canSubmit}
          style={{
            padding: "0.9rem 1.4rem",
            borderRadius: 8,
            border: "none",
            ...VOA_PRIMARY_ACTION_STYLE,
            fontWeight: 600,
            cursor: canSubmit ? "pointer" : "default",
            opacity: canSubmit ? 1 : 0.5,
          }}
        >
          {state.step === "submitting" || state.step === "created"
            ? "Preparing checkout…"
            : "Continue to payment →"}
        </button>
      </form>
    </AppFrame>
  );
}

function AssistedCheckout({ resultId }: { resultId: string }) {
  const tracker = useFunnelApp("visa_voa");
  const locale = useVoaLocale();
  const t = voaCopy(locale);
  const [quote, setQuote] = useState<number | "loading" | "unavailable">(
    "loading",
  );
  const reference = resultId.slice(0, 8);
  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(() => {
      controller.abort();
      setQuote("unavailable");
    }, 10000);
    void (async () => {
      try {
        const res = await fetch(
          "/api/visa/voa/eligibility-checks/" + encodeURIComponent(resultId),
          {
            credentials: "include",
            cache: "no-store",
            signal: controller.signal,
          },
        );
        const data = res.ok ? await res.json() : null;
        if (!controller.signal.aborted) {
          setQuote(
            data?.verdict === "ACCEPT" &&
              Number.isSafeInteger(data.price_idr) &&
              data.price_idr > 0
              ? data.price_idr
              : "unavailable",
          );
        }
      } catch {
        if (!controller.signal.aborted) setQuote("unavailable");
      } finally {
        clearTimeout(timer);
      }
    })();
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [resultId]);

  const total = typeof quote === "number" ? formatIDR(quote) : null;
  return (
    <main className="voa-review" data-funnel="visa">
      <ContentLangSync locale={locale} />
      <h1>{t("quote.title")}</h1>
      <div className="voa-offer">
        <section className="voa-fare" role="status" aria-live="polite">
          {total ? (
            <>
              <h2>{t("quote.total")}</h2>
              <strong>{total}</strong>
              <p>
                {t("quote.inclusive")} {t("quote.about")}
              </p>
            </>
          ) : quote === "loading" ? (
            <p>{t("quote.loading")}</p>
          ) : (
            <>
              <p>{t("quote.missing")}</p>
              <Link href="/visa/voa">{t("quote.restart")}</Link>
            </>
          )}
        </section>
        <div className="voa-concierge">
          <AppWhatsAppCTA
            source="garuda_voa"
            headline={total ? t("quote.assist") : t("quote.help")}
            description={total ? t("payment.assisted") : t("quote.contact")}
            context={{ step: "payment_activating" }}
            whatsappContext={[
              { label: "Step", value: "Payment" },
              { label: "Ref", value: reference },
              ...(total ? [{ label: "Price", value: total }] : []),
            ]}
            defaultLabel={t("verdict.human.cta")}
            onCaptured={({ leadIntentId }) => {
              tracker.ctaClicked("voa_payment_activating_whatsapp", "wa.me");
              tracker.whatsappHandoff(leadIntentId);
            }}
          />
          <noscript>
            <a href={buildWhatsAppLink("visa", t("quote.message"))}>
              {t("verdict.human.cta")}
            </a>
          </noscript>
        </div>
      </div>
      <p className="voa-receipt">
        {t("quote.ref")} <bdi>{reference}</bdi> · {t("quote.noCharge")}
      </p>
    </main>
  );
}

function ReadOnlyField({ label, value }: { label: string; value: string }) {
  return (
    <div style={{ display: "grid", gap: "0.3rem" }}>
      <span style={{ fontSize: "0.95rem", fontWeight: 600 }}>{label}</span>
      <span
        style={{
          padding: "0.6rem 0.7rem",
          borderRadius: 4,
          border: "1px solid var(--tx-tertiary)",
          background: "var(--surface-raised)",
          color: "var(--text-primary)",
        }}
      >
        {value}
      </span>
    </div>
  );
}

/**
 * The boundary is `--tx-tertiary`, not the subtle divider token these used to
 * carry. `--color-border-subtle` resolves to `--bz-border` on this surface and
 * measures 1.42:1 against `--surface-raised`, under SC 1.4.11's 3:1 for the
 * boundary of a user-interface component — and the fill is itself 1.09:1
 * against the page ground, so the 1px rule is the only thing that says
 * "field". PR 6916 cured the same shape on the wizard and the verdict screen
 * but could not reach this form on production: payments are switched off, so
 * `AssistedCheckout` renders instead and these inputs never mount.
 * `ReadOnlyField` above takes the same value — it is not a control, but it
 * stands beside these inputs dressed as one, and a field that looks weaker
 * than its neighbours reads as disabled.
 */
const inputStyle: React.CSSProperties = {
  padding: "0.6rem 0.7rem",
  borderRadius: 4,
  border: "1px solid var(--tx-tertiary)",
  background: "var(--surface-raised)",
  color: "var(--text-primary)",
  fontSize: "1rem",
};
