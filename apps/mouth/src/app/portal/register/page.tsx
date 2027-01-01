"use client";

/**
 * Invitation landing. One press signs the client in; a PIN is optional.
 * `enter` runs only on that press: mail scanners open links.
 */

import React, {
  Suspense,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import { useSearchParams } from "next/navigation";
import { Loader2 } from "lucide-react";
import { api } from "@/lib/api";
import { logger } from "@/lib/logger";
import { CheckInbox } from "@/components/portal/door/CheckInbox";
import { DoorTitle, PortalDoor } from "@/components/portal/door/PortalDoor";
import { SignInForm } from "@/components/portal/door/SignInForm";
import { rememberDoorMethod } from "@/components/portal/door/remember-method";
import { useStillHere } from "@/components/portal/door/use-still-here";

const REGISTRATION_FAILED =
  "We couldn’t set your PIN. Please try again or write to us.";

const DEAD_LINKS = {
  expired: "This invitation has expired.",
  already_used: "This invitation has already been used.",
  already_registered: "Your portal account is already set up.",
  refused: "This invitation link no longer works.",
} as const;

type Screen =
  | { name: "checking" }
  | { name: "check_failed" }
  | { name: "welcome" }
  | { name: "set_pin" }
  | { name: "dead"; reason: keyof typeof DEAD_LINKS }
  | { name: "renewed" }
  | { name: "email" }
  | { name: "pin" }
  | { name: "pin_ready" };

/**
 * POST /api/portal/invite/complete answers a refusal the client can act on
 * with 400 and a sentence written for them (portal_invite.py,
 * invite_service.py). Only a 400 is passed through; 5xx, 422 and network
 * errors keep the generic line.
 */
function registrationErrorMessage(err: unknown): string {
  const status = (err as { statusCode?: unknown } | null)?.statusCode;
  if (status === 400 && err instanceof Error && err.message) {
    return err.message;
  }
  return REGISTRATION_FAILED;
}

function firstName(fullName: string): string {
  const words = fullName.trim().split(/\s+/);
  const first = /^(mr|mrs|ms|dr)\.?$/i.test(words[0]) ? words[1] : words[0];
  return first ?? "";
}

function Checking() {
  return (
    <>
      <DoorTitle>One moment.</DoorTitle>
      <p className="r19-hint" role="status">
        Checking your invitation…
      </p>
    </>
  );
}

function Busy() {
  return <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />;
}

function RegisterContent() {
  const token = useSearchParams()?.get("token") ?? "";
  const [screen, setScreen] = useState<Screen>(
    token ? { name: "checking" } : { name: "email" },
  );
  const [client, setClient] = useState({ name: "", email: "" });
  const [pin, setPin] = useState("");
  const [confirmPin, setConfirmPin] = useState("");
  const [isBusy, setIsBusy] = useState(false);
  const [error, setError] = useState<{
    field: "enter" | "pin" | "confirm" | "renew";
    message: string;
  } | null>(null);
  const inFlightRef = useRef(false);
  const stillHere = useStillHere();
  const pinRef = useRef<HTMLInputElement>(null);
  const confirmRef = useRef<HTMLInputElement>(null);

  const validate = useCallback(async () => {
    if (!token) return;
    setScreen({ name: "checking" });
    try {
      const result = await api.portal.validateInviteToken(token);
      if (result.valid) {
        setClient({
          name: firstName(result.clientName ?? ""),
          email: result.email ?? "",
        });
        setScreen({ name: "welcome" });
      } else if (result.error === "invalid_token") {
        setScreen({ name: "email" });
      } else if (
        result.error === "expired" ||
        result.error === "already_used" ||
        result.error === "already_registered"
      ) {
        setScreen({ name: "dead", reason: result.error });
      } else {
        setScreen({ name: "check_failed" });
      }
    } catch (err) {
      logger.error("Invitation check failed", {
        component: "RegisterPage",
        code: (err as { statusCode?: number } | null)?.statusCode ?? 0,
      });
      setScreen({ name: "check_failed" });
    }
  }, [token]);

  useEffect(() => {
    void validate();
  }, [validate]);

  // An action that answers "leaving" keeps the form busy while the portal
  // loads: a second press would spend a link that is already used.
  const run = async (action: () => Promise<"leaving" | void>) => {
    if (inFlightRef.current) return;
    inFlightRef.current = true;
    setIsBusy(true);
    setError(null);
    if ((await action()) === "leaving") return;
    inFlightRef.current = false;
    setIsBusy(false);
  };

  const enter = () =>
    run(async () => {
      try {
        await api.portal.enterWithInvite(token);
        rememberDoorMethod("link");
        if (stillHere.current) globalThis.location.replace("/portal");
        return "leaving";
      } catch (err) {
        if ((err as { statusCode?: number } | null)?.statusCode === 401) {
          setScreen({ name: "dead", reason: "refused" });
          return;
        }
        setError({
          field: "enter",
          message: "We couldn’t open your portal. Please try again.",
        });
      }
    });

  const renew = () =>
    run(async () => {
      try {
        await api.portal.renewInvite(token);
        setScreen({ name: "renewed" });
      } catch {
        setError({
          field: "renew",
          message: "We couldn’t send the link. Please try again.",
        });
      }
    });

  const submitPin = (e: React.FormEvent) => {
    e.preventDefault();
    if (!/^\d{4,6}$/.test(pin)) {
      setError({ field: "pin", message: "Choose a PIN of 4 to 6 digits." });
      pinRef.current?.focus();
      return;
    }
    if (pin !== confirmPin) {
      setError({ field: "confirm", message: "The two PINs don’t match." });
      confirmRef.current?.focus();
      return;
    }

    void run(async () => {
      try {
        const result = await api.portal.completeRegistration({ token, pin });
        if (!result.success) {
          setError({
            field: "confirm",
            message: result.message || REGISTRATION_FAILED,
          });
          return;
        }
      } catch (err) {
        logger.error("Registration failed", {
          component: "RegisterPage",
          code: (err as { statusCode?: number } | null)?.statusCode ?? 0,
        });
        setError({ field: "confirm", message: registrationErrorMessage(err) });
        return;
      }

      rememberDoorMethod("pin");
      try {
        await api.login(client.email, pin);
        if (stillHere.current) globalThis.location.replace("/portal");
        return "leaving";
      } catch {
        // The PIN is saved; only the automatic sign-in failed.
        setScreen({ name: "pin_ready" });
      }
    });
  };

  const inlineError = (field: NonNullable<typeof error>["field"]) =>
    error?.field === field ? (
      <p id={`invite-${field}-error`} className="r19-error" role="alert">
        {error.message}
      </p>
    ) : null;

  const renderScreen = () => {
    switch (screen.name) {
      case "checking":
        return <Checking />;

      case "check_failed":
        return (
          <>
            <DoorTitle focus>We couldn’t check your invitation.</DoorTitle>
            <p className="r19-hint" role="alert">
              Your link may still be fine. Check your connection and try again.
            </p>
            <button type="button" className="r19-btn" onClick={validate}>
              Try again
            </button>
          </>
        );

      case "email":
        return (
          <SignInForm
            title="Let’s get you in."
            hint="This invitation link isn’t valid. Enter the email your Bali Zero contact has on file."
            initialMethod="link"
            focusTitle
          />
        );

      case "pin":
        return <SignInForm initialMethod="pin" focusTitle />;

      case "pin_ready":
        return (
          <SignInForm
            title="Your PIN is set."
            hint="Sign in with your email and PIN."
            initialMethod="pin"
            focusTitle
          />
        );

      case "dead":
        return (
          <>
            <DoorTitle focus>{DEAD_LINKS[screen.reason]}</DoorTitle>
            <p className="r19-hint">
              We can send a fresh sign-in link to the email your Bali Zero
              contact has on file.
            </p>
            <button
              type="button"
              className="r19-btn"
              onClick={renew}
              aria-disabled={isBusy}
            >
              {isBusy && <Busy />}
              Email me a new link
            </button>
            {inlineError("renew")}
            <div className="r19-alt">
              <button
                type="button"
                className="r19-link"
                onClick={() => setScreen({ name: "pin" })}
                disabled={isBusy}
              >
                Use my PIN instead
              </button>
            </div>
          </>
        );

      case "renewed":
        return (
          <CheckInbox
            resend={() => api.portal.renewInvite(token)}
            onUsePin={() => setScreen({ name: "pin" })}
            onUseAnotherEmail={() => setScreen({ name: "email" })}
          />
        );

      case "welcome":
        return (
          <>
            <DoorTitle focus>
              {client.name ? `Welcome, ${client.name}.` : "Welcome."}
            </DoorTitle>
            <p className="r19-hint">
              Your portal is ready. One press signs you in.
            </p>
            <button
              type="button"
              className="r19-btn"
              onClick={enter}
              aria-disabled={isBusy}
            >
              {isBusy && <Busy />}
              Open my portal
            </button>
            {inlineError("enter")}
            <div className="r19-alt">
              <button
                type="button"
                className="r19-link"
                onClick={() => {
                  setError(null);
                  setScreen({ name: "set_pin" });
                }}
                disabled={isBusy}
              >
                I prefer to set a PIN
              </button>
            </div>
            <p className="r19-note">
              By continuing you agree to our Terms of Service and Privacy
              Policy.
            </p>
          </>
        );

      case "set_pin": {
        const pinField = (
          id: "pin" | "confirm",
          label: string,
          value: string,
          onChange: (next: string) => void,
          ref: React.RefObject<HTMLInputElement | null>,
        ) => (
          <div className="r19-field">
            <label className="r19-eyebrow" htmlFor={`invite-${id}`}>
              {label}
            </label>
            <input
              ref={ref}
              id={`invite-${id}`}
              type="password"
              inputMode="numeric"
              autoComplete="new-password"
              maxLength={6}
              value={value}
              onChange={(e) => {
                onChange(e.target.value.replace(/\D/g, ""));
                setError(null);
              }}
              placeholder="••••••"
              aria-invalid={error?.field === id}
              aria-describedby={
                error?.field === id ? `invite-${id}-error` : undefined
              }
              className="r19-input r19-pin"
            />
            {inlineError(id)}
          </div>
        );
        return (
          <form onSubmit={submitPin} noValidate>
            <DoorTitle focus>Set your PIN.</DoorTitle>
            <p className="r19-hint">4 to 6 digits. You’ll sign in with it.</p>
            {client.email && (
              <div className="r19-field">
                <label className="r19-eyebrow" htmlFor="invite-email">
                  Email
                </label>
                <input
                  id="invite-email"
                  type="email"
                  name="email"
                  autoComplete="username"
                  value={client.email}
                  readOnly
                  className="r19-input"
                />
              </div>
            )}
            {pinField("pin", "PIN", pin, setPin, pinRef)}
            {pinField(
              "confirm",
              "Repeat PIN",
              confirmPin,
              setConfirmPin,
              confirmRef,
            )}
            <button type="submit" className="r19-btn" disabled={isBusy}>
              {isBusy && <Busy />}
              Save PIN and open my portal
            </button>
            <div className="r19-alt">
              <button
                type="button"
                className="r19-link"
                onClick={() => {
                  setError(null);
                  setScreen({ name: "welcome" });
                }}
                disabled={isBusy}
              >
                Open without a PIN
              </button>
            </div>
            <p className="r19-note">
              By continuing you agree to our Terms of Service and Privacy
              Policy.
            </p>
          </form>
        );
      }
    }
  };

  // A new screen is a new heading: the key makes focus follow it.
  return <React.Fragment key={screen.name}>{renderScreen()}</React.Fragment>;
}

export default function RegisterPage() {
  return (
    <PortalDoor>
      <Suspense fallback={<Checking />}>
        <RegisterContent />
      </Suspense>
    </PortalDoor>
  );
}
