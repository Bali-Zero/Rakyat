"use client";

import React, { useEffect, useState } from "react";

import { DoorTitle } from "./PortalDoor";

const RESEND_AFTER_SECONDS = 30;

/**
 * The state after a link was asked for. Without `email` the page never knew
 * the address (invitation renewal). The server never says whether it sent
 * one, so the words promise nothing and the PIN stays one press away.
 */
export function CheckInbox({
  email,
  resend,
  onUsePin,
  onUseAnotherEmail,
}: {
  email?: string;
  resend: () => Promise<void>;
  onUsePin: () => void;
  onUseAnotherEmail: () => void;
}) {
  const [wait, setWait] = useState(RESEND_AFTER_SECONDS);
  const [isSending, setIsSending] = useState(false);
  const [notice, setNotice] = useState<"sent" | "failed" | null>(null);

  useEffect(() => {
    if (wait <= 0) return;
    const id = setTimeout(() => setWait((seconds) => seconds - 1), 1000);
    return () => clearTimeout(id);
  }, [wait]);

  const sendAgain = async () => {
    setIsSending(true);
    setNotice(null);
    try {
      await resend();
      setNotice("sent");
      setWait(RESEND_AFTER_SECONDS);
    } catch {
      setNotice("failed");
    } finally {
      setIsSending(false);
    }
  };

  return (
    <>
      <DoorTitle focus>Check your inbox.</DoorTitle>
      <p className="r19-hint">
        {email ? (
          <>
            If <strong>{email}</strong> opens a client portal, a sign-in link is
            on its way.
          </>
        ) : (
          "Look for our sign-in link in the email your Bali Zero contact has on file."
        )}{" "}
        It works once and expires in 15 minutes.
      </p>
      <button
        type="button"
        className="r19-btn"
        onClick={sendAgain}
        disabled={wait > 0 || isSending}
      >
        {wait > 0 ? `Send it again in ${wait} s` : "Send it again"}
      </button>
      {notice === "sent" && (
        <p className="r19-hint" role="status">
          Asked again. An earlier link that is still unused works too.
        </p>
      )}
      {notice === "failed" && (
        <p className="r19-error" role="alert">
          We couldn’t send it. Please try again.
        </p>
      )}
      <div className="r19-alt">
        <button type="button" className="r19-link" onClick={onUsePin}>
          Use my PIN instead
        </button>
        <button type="button" className="r19-link" onClick={onUseAnotherEmail}>
          Use another email
        </button>
      </div>
      <p className="r19-note">
        Nothing yet? Look in spam. Partners and team members sign in with their
        PIN.
      </p>
    </>
  );
}
