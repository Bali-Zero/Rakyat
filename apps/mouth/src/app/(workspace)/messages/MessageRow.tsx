"use client";

import { useEffect, useLayoutEffect, useRef, type MouseEvent } from "react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { CARD, EYEBROW, Notice, StatePill } from "@/components/workspace/r19";
import type { ClientMessageKind } from "@/lib/api/crm/crm.types";
import { cn } from "@/lib/utils";

import { isAsRead, type Decision, type Shown, type Written } from "./memory";

const REASON: Record<ClientMessageKind, string> = {
  invoice: "Invoice not paid yet",
  documents: "Documents missing",
  progress: "Update on the work",
  inquiry: "Question to follow up",
  expiry: "Visa about to expire",
};

const LANGUAGE: Record<string, string> = { it: "Italian", id: "Indonesian" };

/** A list item with nothing after the dash: the same rule as the server's. */
export const hasBlankItem = (body: string) => /^[ \t]*-[ \t]*$/m.test(body);

/** The one filled button of a message: forest, never copper. */
export const PRIMARY =
  "min-h-11 px-6 bg-[var(--state-success)] text-[var(--bz-on-warm)] hover:bg-[var(--state-success)] hover:brightness-110";

/** Tall enough to read the whole message without scrolling inside it. */
const linesOf = (body: string) =>
  body
    .split("\n")
    .reduce(
      (total, line) => total + Math.max(1, Math.ceil(line.length / 78)),
      1,
    );

export function MessageRow({
  message,
  written,
  sender,
  page,
  closed,
  read,
  busy,
  onRead,
  onWrite,
  onDecide,
}: {
  message: Shown;
  /** What the person wrote over it, if anything. */
  written?: Written;
  sender: string;
  /** All that the list has on the page now: when it changes, the page may have moved. */
  page: string;
  /** Why nothing can be sent at all, in words; null when it can. */
  closed: string | null;
  /** The message as the person read it; null while it is closed. */
  read: Shown | null;
  /** The person's decision on this message is under way. */
  busy: boolean;
  /** Opens the message, or takes it as read; null closes it. */
  onRead: (message: Shown | null) => void;
  onWrite: (written: Written | null) => void;
  onDecide: (decision: Decision) => void;
}) {
  const id = `message-${message.draft_id}`;
  const check = message.state === "check";
  // On its way: the words are the ones that are leaving, and there is nothing to decide.
  const sending = message.state === "sending";
  const open = read !== null;
  const outdated =
    written && message.kind && written.facts !== message.facts ? written : null;
  // When it changes while it is open, or under a correction, nothing can leave until the person
  // has read the new words.
  const changed =
    !sending &&
    !!message.kind &&
    (written ? outdated !== null : open && !isAsRead(read, message));
  const words =
    written && !outdated && message.kind && !sending ? written : message;
  const settle = (next: Written | null) => {
    onRead(message);
    onWrite(next);
  };

  const noSubject = !words.subject.trim();
  const noBody = !words.body.trim();
  const wrong = noSubject
    ? "Write the subject."
    : noBody
      ? "Write the message."
      : hasBlankItem(words.body)
        ? "Write the documents you need after the dash."
        : null;
  // One reason at a time, the one to settle first.
  const old = message.outdated
    ? "This message may have changed. It opens again once the list is refreshed."
    : null;
  const hint =
    changed || sending
      ? null
      : (old ??
        (message.kind ? (closed ?? (message.to ? wrong : null)) : null));
  const locked =
    busy || changed || !message.to || !!old || closed !== null || !!wrong;
  const fixed = sending || changed || !!old || closed !== null || !message.kind;
  const facts = [
    message.kind ? REASON[message.kind] : check && "Sent or not?",
    message.service,
    LANGUAGE[message.language] && `in ${LANGUAGE[message.language]}`,
  ].filter(Boolean);
  // Closing the message above pulls this one up under the header.
  const row = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (open && row.current && row.current.getBoundingClientRect().top < 56)
      row.current.scrollIntoView({ block: "start" });
  }, [open]);
  // When it opened, or anything around it changed: every button may be in another place.
  const place = useRef<string | null>(null);
  const movedAt = useRef(0);
  useLayoutEffect(() => {
    const now = open ? `${row.current?.offsetTop} ${page}` : null;
    if (now !== null && now !== place.current)
      movedAt.current = performance.now();
    place.current = now;
  });
  // The page moves under a double click, and its second click can land here: it does nothing.
  // Nor does a click within a second of a change: it was meant for what was there before.
  const meant = (act: () => void) => (click: MouseEvent) => {
    if (click.detail > 1 || performance.now() - movedAt.current < 1000) return;
    act();
  };
  const decide = (decision: Decision) => meant(() => onDecide(decision));
  const quiet = "min-h-11";

  return (
    <li ref={row} className="scroll-mt-16 border-b border-[var(--bz-border)]">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => onRead(open ? null : message)}
        className="flex min-h-[60px] w-full items-center justify-between gap-3 py-2.5 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--bz-copper)]"
      >
        <span className="min-w-0">
          <span className="block truncate text-[15px] font-semibold text-[var(--tx-pure)]">
            {message.client_name}
          </span>
          <span className="block text-[13px] text-[var(--tx-secondary)]">
            {facts.join(" · ")}
          </span>
        </span>
        {sending ? (
          <StatePill tone="wait" label="Sending" />
        ) : check ? (
          <StatePill tone="you" label="Check" />
        ) : !message.to ? (
          <StatePill tone="wait" label="No email" />
        ) : null}
      </button>

      {open && (
        <div id={id} className={cn(CARD, "mb-5 p-4 md:p-6")}>
          {check && (
            <Notice className="mb-4">
              An email to {message.client_name} may already have left. Look for
              it in the Sent folder of whoever sent it
              {message.kind
                ? ": its subject and its words may not be the ones below."
                : ": these are its subject and its words."}
            </Notice>
          )}
          {sending && (
            <Notice role="status" tone="wait" className="mb-4">
              This message is being sent: there is nothing to do now. If it
              needs you again, it will say so here.
            </Notice>
          )}
          {changed && (
            <Notice role="status" className="mb-4">
              <p>
                Something changed after you opened this message, so it was
                written again. Read it once more before you send it.
              </p>
              {outdated && (
                <>
                  <p className="mt-3 font-semibold text-[var(--tx-pure)]">
                    You had written:
                  </p>
                  <p className="mt-1 whitespace-pre-wrap break-words text-[var(--tx-pure)]">
                    {outdated.subject}
                    {"\n\n"}
                    {outdated.body}
                  </p>
                </>
              )}
              <div className="mt-3 flex flex-wrap gap-2">
                <Button
                  variant="outline"
                  className={quiet}
                  onClick={meant(() => settle(null))}
                >
                  {outdated ? "Use the new one" : "I have read it"}
                </Button>
                {outdated && (
                  <Button
                    variant="outline"
                    className={quiet}
                    onClick={meant(() =>
                      settle({ ...outdated, facts: message.facts }),
                    )}
                  >
                    Keep mine
                  </Button>
                )}
              </div>
            </Notice>
          )}
          {check && message.kind && (
            <p className="mb-3 text-sm font-semibold text-[var(--tx-pure)]">
              If it is not there, this is the message for today:
            </p>
          )}
          {/* What a send from here would use: not what an earlier one, or a colleague's, used. */}
          {!sending && message.kind && (
            <dl className="mb-4 grid grid-cols-[auto_1fr] items-baseline gap-x-3 gap-y-1 text-[13px]">
              {[
                ["From", sender],
                ["To", message.to ?? "No email address"],
                ["Copy to", message.cc],
              ].map(([label, value]) => (
                <div key={label} className="contents">
                  <dt className={EYEBROW}>{label}</dt>
                  <dd className="min-w-0 break-words text-[var(--tx-pure)]">
                    {value}
                  </dd>
                </div>
              ))}
            </dl>
          )}
          <label htmlFor={`${id}-subject`} className={EYEBROW}>
            Subject
          </label>
          <input
            id={`${id}-subject`}
            value={words.subject}
            maxLength={200}
            disabled={busy}
            readOnly={fixed}
            aria-describedby={hint && noSubject ? `${id}-hint` : undefined}
            onChange={(e) =>
              onWrite({
                client: message.client_name,
                facts: message.facts,
                subject: e.target.value,
                body: words.body,
              })
            }
            className="mb-4 mt-1 h-11 w-full border-0 border-b border-[var(--line-control)] bg-transparent px-0.5 text-[15px] font-semibold text-[var(--tx-pure)] focus:border-[var(--bz-copper)] focus:outline-none"
          />
          <label htmlFor={`${id}-body`} className={EYEBROW}>
            Message
          </label>
          <textarea
            id={`${id}-body`}
            value={words.body}
            maxLength={4000}
            rows={linesOf(words.body)}
            disabled={busy}
            readOnly={fixed}
            aria-describedby={hint && !noSubject ? `${id}-hint` : undefined}
            onChange={(e) =>
              onWrite({
                client: message.client_name,
                facts: message.facts,
                subject: words.subject,
                body: e.target.value,
              })
            }
            className="mt-1 w-full resize-y rounded border border-[var(--line-control)] bg-transparent p-3 text-[15px] leading-[1.6] text-[var(--tx-pure)] [field-sizing:content] focus:border-[var(--bz-copper)] focus:outline-none"
          />
          {hint && (
            <p
              id={`${id}-hint`}
              className="mt-2 text-sm text-[var(--bz-copper-text)]"
            >
              {hint}
            </p>
          )}
          {!message.to && !sending && (
            <p className="mt-2 text-sm text-[var(--bz-copper-text)]">
              This client has no email address.{" "}
              <Link
                href={`/clients/${message.client_id}`}
                className="underline underline-offset-2"
              >
                Add it on the client page
              </Link>
              .
            </p>
          )}
          <div className="mt-5 flex flex-wrap items-center gap-2">
            {sending ? (
              <Button className={PRIMARY} disabled>
                Sending…
              </Button>
            ) : check ? (
              <>
                <Button
                  className={PRIMARY}
                  disabled={busy || !!old}
                  onClick={decide("was-sent")}
                >
                  It was sent
                </Button>
                {message.kind && (
                  <Button
                    variant="outline"
                    className={quiet}
                    disabled={locked}
                    onClick={decide("send-again")}
                  >
                    It is not there, send it
                  </Button>
                )}
              </>
            ) : (
              <Button
                className={PRIMARY}
                disabled={locked}
                onClick={decide("send")}
              >
                Send
              </Button>
            )}
            {!sending && (
              <Button
                variant="outline"
                className={quiet}
                disabled={busy || !!old}
                onClick={decide("aside")}
              >
                {check ? "It is not there, set it aside" : "Not needed"}
              </Button>
            )}
            {busy && !sending && (
              <p role="status" className="text-sm text-[var(--tx-secondary)]">
                Saving…
              </p>
            )}
            {message.to && (
              <Link
                href={`/clients/${message.client_id}`}
                className="ml-auto inline-flex min-h-11 items-center text-sm text-[var(--tx-secondary)] underline underline-offset-2"
              >
                Open the client
              </Link>
            )}
          </div>
        </div>
      )}
    </li>
  );
}
