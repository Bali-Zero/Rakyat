"use client";

import React, { useEffect, useState } from "react";

import { DoorTitle } from "./PortalDoor";

const RESEND_AFTER_SECONDS = 30;

/**
 * The state after a link was asked for. Without `email` the page never knew
 * the address (invitation renewal). `resend` rejects when nothing was sent.
 */
export function CheckInbox({
  email,
  resend,
  onUseAnotherEmail,
}: {
  email?: string;
  resend: () => Promise<void>;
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
            If <strong>{email}</strong> is registered with Bali Zero, a sign-in
            link is on its way.
          </>
        ) : (
          "A sign-in link is on its way to the email your Bali Zero contact has on file."
        )}{" "}
        It works once and expires in 15 minutes. If you don’t see it, look in
        spam.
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
          Sent again.
        </p>
      )}
      {notice === "failed" && (
        <p className="r19-error" role="alert">
          We couldn’t send it. Please try again.
        </p>
      )}
      <div className="r19-alt">
        <button type="button" className="r19-link" onClick={onUseAnotherEmail}>
          Use another email
        </button>
      </div>
    </>
  );
}
