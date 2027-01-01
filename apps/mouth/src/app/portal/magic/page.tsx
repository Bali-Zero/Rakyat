"use client";

import { Suspense, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { api } from "@/lib/api";
import { DoorTitle, PortalDoor } from "@/components/portal/door/PortalDoor";
import { SignInForm } from "@/components/portal/door/SignInForm";
import { rememberDoorMethod } from "@/components/portal/door/remember-method";
import { useStillHere } from "@/components/portal/door/use-still-here";

function Verifying() {
  return (
    <>
      <DoorTitle>Signing you in…</DoorTitle>
      <p className="r19-hint" role="status">
        One moment while we check your link.
      </p>
    </>
  );
}

/**
 * Magic-link landing: exchanges the single-use `?token=` for a session
 * (`GET /api/auth/verify-magic/{token}` sets the httpOnly cookie).
 */
function MagicVerify() {
  const token = useSearchParams().get("token");
  const [failed, setFailed] = useState(false);
  // StrictMode double-invoke must not consume a single-use token twice.
  const ran = useRef(false);
  const stillHere = useStillHere();

  useEffect(() => {
    if (ran.current) return;
    ran.current = true;

    if (!token) {
      setFailed(true);
      return;
    }
    (async () => {
      try {
        await api.verifyMagicLink(token);
        rememberDoorMethod("link");
        if (stillHere.current) globalThis.location.replace("/portal");
      } catch {
        setFailed(true);
      }
    })();
  }, [token, stillHere]);

  return failed ? (
    <SignInForm
      title="That link no longer works."
      hint="Sign-in links work once and last 15 minutes. Ask for a new one."
      initialMethod="link"
      focusTitle
    />
  ) : (
    <Verifying />
  );
}

export default function MagicVerifyPage() {
  return (
    <PortalDoor>
      <Suspense fallback={<Verifying />}>
        <MagicVerify />
      </Suspense>
    </PortalDoor>
  );
}
