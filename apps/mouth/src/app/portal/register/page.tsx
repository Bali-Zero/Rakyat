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
import { DOOR_COPY, type DoorCopy } from "@/components/portal/door/door-copy";
import { fill, useDoorCopy } from "@/components/portal/door/door-language";
import { rememberDoorMethod } from "@/components/portal/door/remember-method";
import { useStillHere } from "@/components/portal/door/use-still-here";

type DeadReason = Exclude<keyof DoorCopy["dead"], "hint" | "renew">;

type Screen =
  | { name: "checking" }
  | { name: "check_failed" }
  | { name: "welcome" }
  | { name: "set_pin" }
  | { name: "dead"; reason: DeadReason }
  | { name: "renewed" }
  | { name: "email" }
  | { name: "pin" }
  | { name: "pin_ready" };

/**
 * POST /api/portal/invite/complete answers a refusal the client can act on
 * with 400 and a sentence written for them (portal_invite.py,
 * invite_service.py). Only a 400 is passed through; 5xx, 422 and network
 * errors give null, for the generic line.
 */
function registrationRefusal(err: unknown): string | null {
  const status = (err as { statusCode?: unknown } | null)?.statusCode;
  if (status === 400 && err instanceof Error && err.message) {
    return err.message;
  }
  return null;
}

function firstName(fullName: string): string {
  const words = fullName.trim().split(/\s+/);
  const first = /^(mr|mrs|ms|dr)\.?$/i.test(words[0]) ? words[1] : words[0];
  return first ?? "";
}

function Checking() {
  const copy = useDoorCopy();
  return (
    <>
      <DoorTitle>{copy.checking.title}</DoorTitle>
      <p className="r19-hint" role="status">
        {copy.checking.hint}
      </p>
    </>
  );
}

function Busy() {
  return <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />;
}

function RegisterContent() {
  const copy = useDoorCopy();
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
    // Picked when shown, so it follows a change of language.
    say: (copy: DoorCopy) => string;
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
          say: ({ welcome }) => welcome.failed,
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
          say: ({ signIn }) => signIn.linkFailed,
        });
      }
    });

  const submitPin = (e: React.FormEvent) => {
    e.preventDefault();
    if (!/^\d{4,6}$/.test(pin)) {
      setError({ field: "pin", say: ({ setPin }) => setPin.invalid });
      pinRef.current?.focus();
      return;
    }
    if (pin !== confirmPin) {
      setError({ field: "confirm", say: ({ setPin }) => setPin.mismatch });
      confirmRef.current?.focus();
      return;
    }

    // The server writes its reasons in English only.
    const refusal = (reason: string | null | undefined) => (words: DoorCopy) =>
      (words === DOOR_COPY.en && reason) || words.setPin.failed;

    void run(async () => {
      try {
        const result = await api.portal.completeRegistration({ token, pin });
        if (!result.success) {
          setError({
            field: "confirm",
            say: refusal(result.message),
          });
          return;
        }
      } catch (err) {
        logger.error("Registration failed", {
          component: "RegisterPage",
          code: (err as { statusCode?: number } | null)?.statusCode ?? 0,
        });
        setError({
          field: "confirm",
          say: refusal(registrationRefusal(err)),
        });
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
        {error.say(copy)}
      </p>
    ) : null;

  const renderScreen = () => {
    switch (screen.name) {
      case "checking":
        return <Checking />;

      case "check_failed":
        return (
          <>
            <DoorTitle focus>{copy.checkFailed.title}</DoorTitle>
            <p className="r19-hint" role="alert">
              {copy.checkFailed.hint}
            </p>
            <button type="button" className="r19-btn" onClick={validate}>
              {copy.tryAgain}
            </button>
          </>
        );

      case "email":
        return (
          <SignInForm
            title={copy.badLink.title}
            hint={copy.badLink.hint}
            initialMethod="link"
            focusTitle
          />
        );

      case "pin":
        return <SignInForm initialMethod="pin" focusTitle />;

      case "pin_ready":
        return (
          <SignInForm
            title={copy.setPin.readyTitle}
            hint={copy.signIn.hintPin}
            initialMethod="pin"
            focusTitle
          />
        );

      case "dead":
        return (
          <>
            <DoorTitle focus>{copy.dead[screen.reason]}</DoorTitle>
            <p className="r19-hint">{copy.dead.hint}</p>
            <button
              type="button"
              className="r19-btn"
              onClick={renew}
              aria-disabled={isBusy}
            >
              {isBusy && <Busy />}
              {copy.dead.renew}
            </button>
            {inlineError("renew")}
            <div className="r19-alt">
              <button
                type="button"
                className="r19-link"
                onClick={() => setScreen({ name: "pin" })}
                disabled={isBusy}
              >
                {copy.usePin}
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
              {client.name
                ? fill(copy.welcome.titleName, { name: client.name })
                : copy.welcome.title}
            </DoorTitle>
            <p className="r19-hint">{copy.welcome.hint}</p>
            <button
              type="button"
              className="r19-btn"
              onClick={enter}
              aria-disabled={isBusy}
            >
              {isBusy && <Busy />}
              {copy.welcome.open}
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
                {copy.welcome.preferPin}
              </button>
            </div>
            <p className="r19-note">{copy.agree}</p>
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
            <DoorTitle focus>{copy.setPin.title}</DoorTitle>
            <p className="r19-hint">{copy.setPin.hint}</p>
            {client.email && (
              <div className="r19-field">
                <label className="r19-eyebrow" htmlFor="invite-email">
                  {copy.email}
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
              copy.setPin.repeat,
              confirmPin,
              setConfirmPin,
              confirmRef,
            )}
            <button type="submit" className="r19-btn" disabled={isBusy}>
              {isBusy && <Busy />}
              {copy.setPin.save}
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
                {copy.setPin.skip}
              </button>
            </div>
            <p className="r19-note">{copy.agree}</p>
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
