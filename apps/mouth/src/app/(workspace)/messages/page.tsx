"use client";

/**
 * Messages to clients, one at a time: the lead of a case reads what the
 * automations prepared, corrects it and sends it from their own mailbox. The
 * server decides who is copied, who may send, and whether the reason still
 * holds; a message whose reason is gone never gets here.
 */

import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  EmptyState,
  Masthead,
  Notice,
  SECTION_H2,
  SERIF_SECTION,
} from "@/components/workspace/r19";
import {
  clientMessageDecisionKey,
  clientMessagesKey,
  useClientMessages,
  useUnderWay,
  useWritten,
  type Decided,
  type Decision,
} from "@/hooks/useClientMessages";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";
import {
  readSessionIdentity,
  useSessionIdentity,
} from "@/lib/auth/session-identity";
import type { ClientMessage, ClientMessages } from "@/lib/api/crm/crm.types";
import { cn } from "@/lib/utils";

import { MessageRow, PRIMARY } from "./MessageRow";

type Returned = "connected" | "cancelled" | "other" | "failed";

interface Arrival {
  returned: Returned | null;
  draft: number | null;
}

/** What the address says, read once: ?mailbox= after connecting, ?draft= from a client's page. */
function useArrival(): Arrival | null {
  const [arrival, setArrival] = useState<Arrival | null>(null);
  useEffect(() => {
    const asked = new URLSearchParams(window.location.search);
    const mailbox = asked.get("mailbox") ?? "";
    const draft = Number(asked.get("draft"));
    if (mailbox || draft)
      window.history.replaceState(null, "", window.location.pathname);
    const read: Arrival = {
      returned: ["connected", "cancelled", "other", "failed"].includes(mailbox)
        ? (mailbox as Returned)
        : null,
      draft: draft || null,
    };
    setArrival((before) => before ?? read);
  }, []);
  return arrival;
}

/** An answer may come after somebody else signed in: it is not theirs to see, nor to act on. */
const isStill = (sub: string) => readSessionIdentity()?.sub === sub;

function MailboxNotice({
  sub,
  data,
  returned,
}: {
  sub: string;
  data: ClientMessages;
  returned: Returned | null;
}) {
  const [asking, setAsking] = useState(false);
  if (data.mailbox === "ready")
    return returned === "connected" ? (
      <Notice tone="ok" role="status" className="mb-5">
        Your mailbox is connected. Messages leave from {data.sender}.
      </Notice>
    ) : null;

  if (!data.can_connect)
    return (
      <Notice tone="wait" role="status" className="mb-5">
        Your mailbox cannot be connected yet, so sending is closed. You can
        already read the messages and set aside the ones you do not need.
      </Notice>
    );

  const connect = async () => {
    setAsking(true);
    try {
      const { auth_url } = await api.crm.getMailboxConnectUrl(sub);
      if (isStill(sub)) window.location.assign(auth_url);
    } catch {
      if (isStill(sub))
        toast.error("The connection page did not open. Try again.");
    } finally {
      // Whoever has unsaved words may choose to stay: the button waits for them.
      setAsking(false);
    }
  };
  return (
    <Notice role="status" className="mb-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <p>
          {returned === "other" || data.mailbox === "other"
            ? `A different mailbox was signed in. Sign in as ${data.sender}.`
            : returned === "failed"
              ? "The mailbox was not connected. Try once more."
              : `Connect your mailbox once: messages will leave from ${data.sender}.`}
        </p>
        <Button
          onClick={connect}
          disabled={asking}
          className={cn(PRIMARY, "shrink-0")}
        >
          Connect my mailbox
        </Button>
      </div>
    </Notice>
  );
}

/** The server could not tell, or the answer never came: the email may have left. */
function mayHaveLeft(error: unknown): boolean {
  if (!(error instanceof ApiError)) return true;
  const detail = String(error.detail);
  if (detail.endsWith("draft marked send_failed")) return false;
  return (
    error.statusCode === 0 ||
    error.statusCode >= 500 ||
    /verify_(zoho_)?sent|'approved_sending'/.test(detail)
  );
}

const isSend = (decision?: Decision) =>
  decision === "send" || decision === "send-again";

/** What to tell a person when the server refuses. */
function refusal(error: unknown, decision: Decision): string {
  const { detail, statusCode } =
    error instanceof ApiError
      ? error
      : { detail: undefined, statusCode: undefined };
  if (!isSend(decision))
    return statusCode === 409
      ? "Nothing was changed: this message is being sent, or was already settled."
      : mayHaveLeft(error)
        ? "We do not know whether it was saved. If the message is still here, try again."
        : "Nothing was changed. Try again.";
  if (detail === "reason_gone")
    return "No longer needed: the case changed after this was written.";
  if (detail === "facts_changed")
    return "Not sent: something changed since you opened it. Read it again before you send it.";
  if (detail === "message_incomplete")
    return "Not sent. Write the documents you need in the list.";
  if (mayHaveLeft(error))
    return "We do not know yet whether it left. If it needs you again, the list will say so.";
  // Nothing left: the mailbox is not connected, or did not answer just now.
  if (
    detail === "mailbox_missing" ||
    detail === "mailbox_other" ||
    statusCode === 400 ||
    (statusCode ?? 0) >= 500
  )
    return "Not sent: your mailbox is not ready. Connect it if this page asks for it, or try again in a minute.";
  if (statusCode === 422)
    return "Not sent. Check the client's email address, the subject and the message.";
  if (statusCode === 409)
    return "Not sent again: this message was already being handled.";
  return "Not sent. Open the message again and retry.";
}

export default function ClientMessagesPage() {
  const sub = useSessionIdentity()?.sub;
  if (!sub)
    return (
      <p role="status" className="p-6 text-sm text-[var(--tx-secondary)]">
        Sign in to read your messages.
      </p>
    );
  // Another person starts from an empty page.
  return <Messages key={sub} sub={sub} />;
}

/** A message on its way, with the words that are leaving, whatever a list says meanwhile. */
const leaving = (
  message: ClientMessage,
  subject: string,
  body: string,
): ClientMessage => ({ ...message, subject, body, state: "sending" });

function useDecide(sub: string) {
  const queryClient = useQueryClient();
  const [written, write] = useWritten();
  const key = clientMessagesKey(sub);
  const mutationKey = clientMessageDecisionKey(sub);
  const update = async (
    draftId: number,
    change: (message: ClientMessage) => ClientMessage[],
  ) => {
    await queryClient.cancelQueries({ queryKey: key });
    queryClient.setQueryData<ClientMessages>(
      key,
      (old) =>
        old && {
          ...old,
          messages: old.messages.flatMap((m) =>
            m.draft_id === draftId ? change(m) : [m],
          ),
        },
    );
  };

  const { mutate } = useMutation<unknown, unknown, Decided>({
    mutationKey,
    // An email never leaves twice, nor later than the click, because the network came back.
    retry: false,
    networkMode: "always",
    mutationFn: ({ message, decision, subject, body }) => {
      const { client_id, draft_id, facts } = message;
      // Another tab may have signed somebody else in: nobody decides with another's session.
      if (!isStill(sub)) throw new ApiError("Your session changed.", 403);
      const words = written[draft_id];
      if (words && isSend(decision)) write(draft_id, { ...words, tried: true });
      if (decision === "aside")
        return api.crm.dismissClientDraft(client_id, draft_id);
      return api.crm.approveAndSendClientDraft(client_id, draft_id, {
        by_email: true,
        ...(decision === "was-sent"
          ? { confirm_manual_sent: true }
          : { facts, subject: subject.trim(), body: body.trim() }),
        ...(decision === "send-again"
          ? { force_retry_after_reconciliation: true }
          : {}),
      });
    },
    onSuccess: async (_, { message, decision }) => {
      if (!isStill(sub)) return;
      const { draft_id, client_name } = message;
      toast.success(
        decision === "aside"
          ? "Set aside."
          : decision === "was-sent"
            ? "Noted as sent."
            : `Sent to ${client_name}.`,
      );
      write(draft_id, null);
      await update(draft_id, () => []);
    },
    onError: async (error, { message, decision, subject, body }) => {
      if (!isStill(sub)) return;
      toast.error(refusal(error, decision));
      const { draft_id, client_name: client, facts } = message;
      // What is on screen is no longer true: only a new list opens it again.
      if (isSend(decision) && mayHaveLeft(error)) {
        await update(draft_id, () => [leaving(message, subject, body)]);
        return;
      }
      const conflict = error instanceof ApiError && error.statusCode === 409;
      await update(draft_id, (m) => {
        // The list was read while this very send was on its way: it did not leave.
        if (m.state === "sending")
          return [isSend(decision) ? { ...message, outdated: true } : m];
        return [conflict ? { ...m, outdated: true } : m];
      });
      // Nothing left: these words are the person's to send or lose.
      if (
        isSend(decision) &&
        (subject !== message.subject || body !== message.body)
      )
        write(draft_id, { client, facts, subject, body });
    },
    onSettled: () => {
      if (isStill(sub)) void queryClient.invalidateQueries({ queryKey: key });
    },
  });

  return (decided: Decided) => {
    const { draft_id } = decided.message;
    const already = queryClient.isMutating({
      mutationKey,
      predicate: ({ state }) =>
        (state.variables as Decided).message.draft_id === draft_id,
    });
    if (!already) mutate(decided);
  };
}

function Messages({ sub }: { sub: string }) {
  const { data, isPending, isFetching, isRefetchError, refetch } =
    useClientMessages();
  const [arrivedAt] = useState(() => performance.now());
  const [written, write] = useWritten();
  const arrival = useArrival();
  const asked = arrival?.draft;
  const [openId, setOpenId] = useState<number | null | undefined>(undefined);
  const [openLeads, setOpenLeads] = useState<Record<string, boolean>>({});
  const decide = useDecide(sub);
  const underWay = useUnderWay(sub);

  // The list the menu keeps, or is waiting for, knows nothing of the last minutes: ask again.
  const fresh = !!data && data.askedAt >= arrivedAt;
  const stale = !!data && !fresh && !isFetching && !isRefetchError;
  useEffect(() => {
    if (stale) void refetch();
  }, [stale, refetch]);

  // A send without an answer stays on screen with its words, whatever the list says or leaves out.
  const sends = new Map(
    [...underWay.values()]
      .filter(({ decision }) => isSend(decision))
      .map(({ message, subject, body }) => [
        message.draft_id,
        leaving(message, subject, body),
      ]),
  );
  const listed = data?.messages ?? [];
  const messages = [
    ...listed.map((m) => sends.get(m.draft_id) ?? m),
    ...[...sends.values()].filter(
      (sent) => !listed.some((m) => m.draft_id === sent.draft_id),
    ),
  ];
  const mine = messages.filter((m) => m.mine);
  const byLead = new Map<string, ClientMessage[]>();
  for (const m of messages)
    if (!m.mine) byLead.set(m.lead, [...(byLead.get(m.lead) ?? []), m]);
  const team = [...byLead.values()].sort((a, b) =>
    a[0].lead_name.localeCompare(b[0].lead_name),
  );
  const askedFor = messages.find((m) => m.draft_id === asked);
  // Only a list asked for after the arrival can say that a message is not there.
  const settled = fresh && !!arrival && openId === undefined;
  const notHere = settled && !!asked && !askedFor;
  // One message opens by itself, once, on arrival. From then on only the person opens another:
  // a Send must never change under their hand, neither for a new list nor after a send.
  if (settled && !notHere)
    setOpenId((asked ? askedFor : mine[0])?.draft_id ?? null);
  // Written over a message that is not in the list any more, and not seen to leave.
  const lost = Object.entries(written).filter(
    ([id]) =>
      data &&
      !underWay.has(Number(id)) &&
      !messages.some((m) => m.draft_id === Number(id)),
  );

  const settle = (message: ClientMessage, decision: Decision) => {
    const words = written[message.draft_id];
    const { subject, body } = words?.facts === message.facts ? words : message;
    decide({ message, decision, subject, body });
  };

  const row = (message: ClientMessage) => (
    <MessageRow
      key={message.draft_id}
      message={message}
      written={written[message.draft_id]}
      sender={data?.sender ?? ""}
      closed={
        data?.mailbox === "ready"
          ? null
          : data?.can_connect
            ? "Connect your mailbox first, at the top of this page."
            : "Sending is closed for now."
      }
      open={openId === message.draft_id}
      busy={underWay.has(message.draft_id)}
      onToggle={() =>
        setOpenId(openId === message.draft_id ? null : message.draft_id)
      }
      onWrite={(next) => write(message.draft_id, next)}
      onDecide={(decision) => settle(message, decision)}
    />
  );

  return (
    <div className="mx-auto w-full max-w-[860px] px-4 py-6 md:px-6">
      <Masthead
        eyebrow="Client work"
        title="Client messages"
        sub="Already written for you. Read, correct if needed, send."
      />
      {isPending ? (
        <p role="status" className="py-9 text-sm text-[var(--tx-secondary)]">
          Loading the messages…
        </p>
      ) : !data ? (
        <Notice role="alert">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p>The messages did not load.</p>
            <Button
              variant="outline"
              className="min-h-11"
              onClick={() => void refetch()}
            >
              Try again
            </Button>
          </div>
        </Notice>
      ) : (
        <>
          {isRefetchError && (
            <Notice role="alert" className="mb-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <p>The list could not be refreshed: it may be out of date.</p>
                <Button
                  variant="outline"
                  className="min-h-11"
                  onClick={() => void refetch()}
                >
                  Try again
                </Button>
              </div>
            </Notice>
          )}
          <MailboxNotice
            sub={sub}
            data={data}
            returned={arrival?.returned ?? null}
          />
          {lost.map(([id, words]) => (
            <Notice key={id} role="status" className="mb-5">
              <p>
                {words.tried
                  ? `The message to ${words.client} is not in your list any more, and we did not see whether your words left. The Sent folder of your mailbox tells you.`
                  : `The message to ${words.client} left your list before you sent it: it is no longer needed, or a colleague settled it.`}
              </p>
              <p className="mt-3 font-semibold text-[var(--tx-pure)]">
                You had written:
              </p>
              <p className="mt-1 whitespace-pre-wrap break-words text-[var(--tx-pure)]">
                {words.subject}
                {"\n\n"}
                {words.body}
              </p>
              <Button
                variant="outline"
                className="mt-3 min-h-11"
                onClick={() => write(Number(id), null)}
              >
                Close
              </Button>
            </Notice>
          ))}
          {notHere && (
            <Notice tone="wait" role="status" className="mb-5">
              The message you opened is not in your list: it is no longer
              needed, or a colleague looks after it. If it is no longer needed,
              dismiss it on the client&apos;s page.
            </Notice>
          )}
          {mine.length > 0 ? (
            <section aria-label="Your messages">
              <ul className="border-t border-[var(--bz-border)]">
                {mine.map(row)}
              </ul>
            </section>
          ) : (
            lost.length === 0 && <EmptyState>Nothing waits for you.</EmptyState>
          )}
          {team.length > 0 && (
            <section aria-label="Your team" className="mt-10">
              <h2 className={SECTION_H2} style={SERIF_SECTION}>
                Your team
              </h2>
              <p className="mb-3 mt-1 text-sm text-[var(--tx-secondary)]">
                They send these themselves. If you send one, it leaves from your
                mailbox.
              </p>
              {team.map((list) => {
                const { lead, lead_name } = list[0];
                const shown =
                  openLeads[lead] ?? list.some((m) => m.draft_id === asked);
                return (
                  <div
                    key={lead}
                    className="border-t border-[var(--bz-border)] last:border-b"
                  >
                    <h3>
                      <button
                        type="button"
                        aria-expanded={shown}
                        onClick={() =>
                          setOpenLeads((all) => ({ ...all, [lead]: !shown }))
                        }
                        className="flex min-h-11 w-full items-center justify-between gap-3 py-2 text-left text-[15px] font-semibold text-[var(--tx-pure)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--bz-copper)]"
                      >
                        <span>{lead_name}</span>
                        <span className="text-sm font-normal tabular-nums text-[var(--tx-secondary)]">
                          {list.length}{" "}
                          {list.length === 1 ? "message" : "messages"}
                        </span>
                      </button>
                    </h3>
                    {shown && (
                      <ul className="border-t border-[var(--bz-border)] pl-3 md:pl-5">
                        {list.map(row)}
                      </ul>
                    )}
                  </div>
                );
              })}
            </section>
          )}
        </>
      )}
    </div>
  );
}
