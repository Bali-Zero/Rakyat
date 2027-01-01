"use client";

import React, { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Loader2 } from "lucide-react";
import { publicAuth } from "@/lib/api/public-auth";
import { sanitizeRedirect } from "@/lib/auth/sanitizeRedirect";
import { logger } from "@/lib/logger";
import { I18nProvider, useTranslation } from "@/i18n";

import { CheckInbox } from "./CheckInbox";
import { DoorTitle } from "./PortalDoor";
import {
  readDoorMethod,
  rememberDoorMethod,
  type DoorMethod,
} from "./remember-method";
import { useStillHere } from "./use-still-here";

// A staff account signing in on the PORTAL gate wants the portal, and only a
// superuser can use it (every /api/portal call answers 422 to anyone else).
// The backend's own destination (/dashboard) stays right for the rest: on this
// domain it bounces to kita, which is where a non-superuser belongs.
async function resolveStaffRedirect(
  requestedRedirect: string | null,
  backendRedirect: string | null,
): Promise<string> {
  if (!(await publicAuth.isPortalSuperuser())) {
    return backendRedirect ?? "/dashboard";
  }
  return requestedRedirect?.startsWith("/portal") &&
    !requestedRedirect.startsWith("/portal/partner")
    ? requestedRedirect
    : "/portal";
}

// Map HTTP status code → i18n error key. Unknown → server_error (5xx) or
// network_error (anything else, including status=0 from opaque fetch failures).
function errorKeyFor(status: number): string {
  switch (status) {
    case 401:
      return "portal.login.errors.invalid_credentials";
    case 403:
      return "portal.login.errors.portal_unavailable";
    case 404:
      return "portal.login.errors.email_not_found";
    case 422:
      return "portal.login.errors.invalid_2fa";
    case 429:
      return "portal.login.errors.rate_limited";
    case 503:
      return "portal.login.errors.maintenance";
    default:
      return status >= 500
        ? "portal.login.errors.server_error"
        : "portal.login.errors.network_error";
  }
}

class LinkRequestError extends Error {
  constructor(readonly status: number) {
    super("Sign-in link request failed");
  }
}

// The backend answers 200 whether or not the address is registered.
async function requestSignInLink(email: string): Promise<void> {
  const response = await fetch("/api/auth/request-magic-link", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email }),
    credentials: "include",
  });
  if (!response.ok) throw new LinkRequestError(response.status);
}

type FieldError = { field: "email" | "pin"; message: string };

export interface SignInFormProps {
  title?: string;
  hint?: string;
  initialMethod?: DoorMethod;
  /** Set when this form replaces another screen, so focus follows. */
  focusTitle?: boolean;
}

export function SignInForm(props: SignInFormProps) {
  // `useTranslation` requires an I18nProvider ancestor; the root layout does
  // not wrap one (only (blog) does). Wrap locally so the door screens can
  // consume the shared locale JSON without touching global providers.
  return (
    <I18nProvider>
      <SignInFormInner {...props} />
    </I18nProvider>
  );
}

function SignInFormInner({
  title = "Welcome back.",
  hint,
  initialMethod,
  focusTitle = false,
}: SignInFormProps) {
  const router = useRouter();
  const { t } = useTranslation();
  const [isHydrated, setIsHydrated] = useState(false);
  const [method, setMethod] = useState<DoorMethod>(initialMethod ?? "link");
  const [email, setEmail] = useState("");
  const [pin, setPin] = useState("");
  const [isBusy, setIsBusy] = useState(false);
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [error, setError] = useState<FieldError | null>(null);
  const [focusOn, setFocusOn] = useState<"email" | "pin" | null>(null);
  const inFlightRef = useRef(false);
  const stillHere = useStillHere();
  const emailRef = useRef<HTMLInputElement>(null);
  const pinRef = useRef<HTMLInputElement>(null);

  // Keep the controlled fields inert until React owns them. Without this
  // guard, a fast user (or WebKit restoring form state) can update the native
  // input before hydration while React still holds an empty email, leaving the
  // visible value and the form state out of sync.
  useEffect(() => {
    setIsHydrated(true);
    if (!initialMethod) setMethod(readDoorMethod());
    // A touch keyboard must not cover the screen before the person asks.
    if (!focusTitle && window.matchMedia?.("(pointer: fine)").matches) {
      setFocusOn("email");
    }
  }, [initialMethod, focusTitle]);

  useEffect(() => {
    if (!focusOn || !isHydrated || isBusy) return;
    (focusOn === "pin" ? pinRef : emailRef).current?.focus();
    setFocusOn(null);
  }, [focusOn, isHydrated, isBusy, method, sentTo]);

  const fail = (field: FieldError["field"], message: string) => {
    setError({ field, message });
    setFocusOn(field);
  };

  const switchMethod = () => {
    const next = method === "pin" ? "link" : "pin";
    setMethod(next);
    setError(null);
    setPin("");
    setFocusOn(next === "pin" && email.trim() ? "pin" : "email");
  };

  const sendLink = async (address: string) => {
    try {
      await requestSignInLink(address);
      rememberDoorMethod("link");
      setSentTo(address);
    } catch (cause) {
      const status = cause instanceof LinkRequestError ? cause.status : 0;
      fail(
        "email",
        status === 429
          ? "Too many requests. Wait a minute, then try again."
          : "We couldn’t send the link. Please try again.",
      );
    }
  };

  const signInWithPin = async (address: string) => {
    logger.info("Login process started", {
      component: "UpgradedLoginPage",
      action: "handleLogin",
    });
    try {
      const loginResult = await publicAuth.login(address, pin);
      rememberDoorMethod("pin");

      const urlParams = new URLSearchParams(globalThis.location.search);
      const requestedRedirect = sanitizeRedirect(urlParams.get("redirect"));
      const backendRedirect = sanitizeRedirect(loginResult.redirectTo ?? null);
      const role = loginResult.user.role;
      const redirectTo =
        role === "partner"
          ? requestedRedirect?.startsWith("/portal/partner/")
            ? requestedRedirect
            : "/portal/partner/dashboard"
          : role === "client"
            ? requestedRedirect?.startsWith("/portal/partner/")
              ? "/portal"
              : (requestedRedirect ?? "/portal")
            : await resolveStaffRedirect(requestedRedirect, backendRedirect);

      if (stillHere.current) router.replace(redirectTo);
      return true;
    } catch (cause) {
      // Extract HTTP status from error shape (best-effort — covers both
      // fetch Response-shaped errors and axios-style { response: { status } }).
      const status =
        (cause as { response?: { status?: number } })?.response?.status ??
        (cause as { status?: number })?.status ??
        0;

      // Auth telemetry is deliberately limited to non-sensitive diagnostics.
      // Never pass credentials, addresses, the current URL, or the raw HTTP
      // error (which may embed a request body) to the logger/Sentry pipeline.
      const telemetryContext = {
        component: "UpgradedLoginPage",
        action: "handleLogin",
        code: status,
        reason: errorKeyFor(status),
      } as const;
      if (status >= 400 && status < 500) {
        logger.info("Login denied", telemetryContext);
      } else {
        logger.error("Login failed", telemetryContext);
      }

      let message = t(errorKeyFor(status));
      if (status === 429) {
        const retryAfter = (
          cause as {
            response?: { headers?: { get?: (k: string) => string | null } };
          }
        )?.response?.headers?.get?.("retry-after");
        const seconds = retryAfter ? parseInt(retryAfter, 10) : 60;
        message = t("portal.login.errors.rate_limited", {
          seconds: String(Number.isFinite(seconds) ? seconds : 60),
        });
      }
      fail("pin", message);
      return false;
    }
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (inFlightRef.current) return;
    const address = email.trim();
    if (!/^[^\s@]+@[^\s@]+$/.test(address)) {
      fail("email", "Enter your email address.");
      return;
    }
    if (method === "pin" && (pin.length < 4 || pin.length > 8)) {
      fail("pin", "Enter your PIN (4 to 8 digits).");
      return;
    }
    inFlightRef.current = true;
    setIsBusy(true);
    setError(null);
    // A successful sign-in leaves the form busy while the portal loads.
    if (method === "pin" && (await signInWithPin(address))) return;
    if (method === "link") await sendLink(address);
    inFlightRef.current = false;
    setIsBusy(false);
  };

  if (sentTo) {
    return (
      <CheckInbox
        email={sentTo}
        resend={() => requestSignInLink(sentTo)}
        onUsePin={() => {
          setSentTo(null);
          setMethod("pin");
          setFocusOn("pin");
        }}
        onUseAnotherEmail={() => {
          setSentTo(null);
          setEmail("");
          setFocusOn("email");
        }}
      />
    );
  }

  const errorFor = (field: FieldError["field"]) =>
    error?.field === field ? (
      <p id={`portal-${field}-error`} className="r19-error" role="alert">
        {error.message}
      </p>
    ) : null;
  const describedBy = (field: FieldError["field"]) =>
    error?.field === field ? `portal-${field}-error` : undefined;

  return (
    <form onSubmit={submit} noValidate>
      <DoorTitle focus={focusTitle}>{title}</DoorTitle>
      <p className="r19-hint">
        {hint ??
          (method === "pin"
            ? "Sign in with your email and PIN."
            : "We’ll email you a link that signs you in. No password needed.")}
      </p>
      <div className="r19-field">
        <label className="r19-eyebrow" htmlFor="portal-email">
          Email
        </label>
        <input
          ref={emailRef}
          id="portal-email"
          type="email"
          name="email"
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          value={email}
          onChange={(e) => {
            setEmail(e.target.value);
            setError(null);
          }}
          disabled={!isHydrated || isBusy}
          placeholder="client@example.com"
          aria-invalid={error?.field === "email"}
          aria-describedby={describedBy("email")}
          className="r19-input"
        />
        {errorFor("email")}
      </div>
      {method === "pin" && (
        <div className="r19-field">
          <label className="r19-eyebrow" htmlFor="portal-pin">
            PIN
          </label>
          <input
            ref={pinRef}
            id="portal-pin"
            type="password"
            name="password"
            autoComplete="current-password"
            inputMode="numeric"
            value={pin}
            onChange={(e) => {
              setPin(e.target.value);
              setError(null);
            }}
            disabled={!isHydrated || isBusy}
            placeholder="••••••"
            minLength={4}
            maxLength={8}
            aria-invalid={error?.field === "pin"}
            aria-describedby={describedBy("pin")}
            className="r19-input r19-pin"
          />
          {errorFor("pin")}
        </div>
      )}
      <button
        type="submit"
        className="r19-btn"
        disabled={!isHydrated || isBusy}
      >
        {isBusy && (
          <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />
        )}
        {method === "pin"
          ? isBusy
            ? "Signing in…"
            : "Sign in"
          : isBusy
            ? "Sending…"
            : "Email me a sign-in link"}
      </button>
      <div className="r19-alt">
        <button
          type="button"
          className="r19-link"
          onClick={switchMethod}
          disabled={!isHydrated || isBusy}
        >
          {method === "pin"
            ? "Email me a sign-in link instead"
            : "Use my PIN instead"}
        </button>
      </div>
      <p className="r19-note">
        New here? Your Bali Zero contact sends the invitation — there is nothing
        to register.
      </p>
    </form>
  );
}
