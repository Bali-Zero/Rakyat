"use client";

import React, { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Loader2 } from "lucide-react";
import { publicAuth } from "@/lib/api/public-auth";
import { sanitizeRedirect } from "@/lib/auth/sanitizeRedirect";
import { logger } from "@/lib/logger";

import { CheckInbox } from "./CheckInbox";
import type { DoorCopy } from "./door-copy";
import { fill, useDoorCopy } from "./door-language";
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

// Map HTTP status code → error sentence. Unknown → server_error (5xx) or
// network_error (anything else, including status=0 from opaque fetch failures).
function errorKeyFor(status: number): keyof DoorCopy["errors"] {
  switch (status) {
    case 401:
      return "invalid_credentials";
    case 403:
      return "portal_unavailable";
    case 404:
      return "email_not_found";
    case 422:
      return "invalid_2fa";
    case 429:
      return "rate_limited";
    case 503:
      return "maintenance";
    default:
      return status >= 500 ? "server_error" : "network_error";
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

// The sentence is picked when shown, so it follows a change of language.
type FieldError = { field: "email" | "pin"; say: (copy: DoorCopy) => string };

export interface SignInFormProps {
  title?: string;
  hint?: string;
  initialMethod?: DoorMethod;
  /** Set when this form replaces another screen, so focus follows. */
  focusTitle?: boolean;
}

export function SignInForm({
  title,
  hint,
  initialMethod,
  focusTitle = false,
}: SignInFormProps) {
  const router = useRouter();
  const copy = useDoorCopy();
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

  const fail = (field: FieldError["field"], say: FieldError["say"]) => {
    setError({ field, say });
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
      fail("email", ({ signIn }) =>
        status === 429 ? signIn.tooMany : signIn.linkFailed,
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
        reason: `portal.login.errors.${errorKeyFor(status)}`,
      } as const;
      if (status >= 400 && status < 500) {
        logger.info("Login denied", telemetryContext);
      } else {
        logger.error("Login failed", telemetryContext);
      }

      const retryAfter = (
        cause as {
          response?: { headers?: { get?: (k: string) => string | null } };
        }
      )?.response?.headers?.get?.("retry-after");
      const seconds = retryAfter ? parseInt(retryAfter, 10) : 60;
      fail("pin", ({ errors }) =>
        fill(errors[errorKeyFor(status)], {
          seconds: Number.isFinite(seconds) ? seconds : 60,
        }),
      );
      return false;
    }
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (inFlightRef.current) return;
    const address = email.trim();
    if (!/^[^\s@]+@[^\s@]+$/.test(address)) {
      fail("email", ({ signIn }) => signIn.emailInvalid);
      return;
    }
    if (method === "pin" && (pin.length < 4 || pin.length > 8)) {
      fail("pin", ({ signIn }) => signIn.pinInvalid);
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
        {error.say(copy)}
      </p>
    ) : null;
  const describedBy = (field: FieldError["field"]) =>
    error?.field === field ? `portal-${field}-error` : undefined;

  return (
    <form onSubmit={submit} noValidate>
      <DoorTitle focus={focusTitle}>{title ?? copy.signIn.title}</DoorTitle>
      <p className="r19-hint">
        {hint ??
          (method === "pin" ? copy.signIn.hintPin : copy.signIn.hintLink)}
      </p>
      <div className="r19-field">
        <label className="r19-eyebrow" htmlFor="portal-email">
          {copy.email}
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
            ? copy.signIn.signingIn
            : copy.signIn.submitPin
          : isBusy
            ? copy.signIn.sending
            : copy.signIn.submitLink}
      </button>
      <div className="r19-alt">
        <button
          type="button"
          className="r19-link"
          onClick={switchMethod}
          disabled={!isHydrated || isBusy}
        >
          {method === "pin" ? copy.signIn.useLink : copy.usePin}
        </button>
      </div>
      <p className="r19-note">{copy.signIn.note}</p>
    </form>
  );
}
