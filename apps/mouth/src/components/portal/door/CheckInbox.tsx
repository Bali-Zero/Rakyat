"use client";

import React, { useEffect, useState } from "react";

import { fill, useDoorCopy } from "./door-language";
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
  const copy = useDoorCopy();
  const [beforeEmail, afterEmail] = copy.inbox.hintEmail.split("{email}");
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
      <DoorTitle focus>{copy.inbox.title}</DoorTitle>
      <p className="r19-hint">
        {email ? (
          <>
            {beforeEmail}
            <strong>{email}</strong>
            {afterEmail}
          </>
        ) : (
          copy.inbox.hintOnFile
        )}{" "}
        {copy.inbox.once}
      </p>
      <button
        type="button"
        className="r19-btn"
        onClick={sendAgain}
        disabled={wait > 0 || isSending}
      >
        {wait > 0
          ? fill(copy.inbox.againIn, { seconds: wait })
          : copy.inbox.again}
      </button>
      {notice === "sent" && (
        <p className="r19-hint" role="status">
          {copy.inbox.asked}
        </p>
      )}
      {notice === "failed" && (
        <p className="r19-error" role="alert">
          {copy.inbox.failed}
        </p>
      )}
      <div className="r19-alt">
        <button type="button" className="r19-link" onClick={onUsePin}>
          {copy.usePin}
        </button>
        <button type="button" className="r19-link" onClick={onUseAnotherEmail}>
          {copy.inbox.anotherEmail}
        </button>
      </div>
      <p className="r19-note">{copy.inbox.note}</p>
    </>
  );
}
