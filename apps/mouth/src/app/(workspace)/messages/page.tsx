"use client";

/**
 * Messages to clients, one at a time: the lead of a case reads what the
 * automations prepared, corrects it and sends it from their own mailbox. The
 * server decides who is copied, who may send, and whether the reason still
 * holds; a message whose reason is gone never gets here.
 */

import { useEffect, useState } from "react";
import {
  useMutation,
  useMutationState,
  useQueryClient,
} from "@tanstack/react-query";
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
  useWritten,
} from "@/hooks/useClientMessages";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/api/error-handler";
import {
  readSessionIdentity,
  useSessionIdentity,
} from "@/lib/auth/session-identity";
import type { ClientMessage, ClientMessages } from "@/lib/api/crm/crm.types";
import { cn } from "@/lib/utils";

import { MessageRow, PRIMARY, type Decision } from "./MessageRow";

type Returned = "connected" | "cancelled" | "other" | "failed";

/** What the address says, read once: ?mailbox= after connecting, ?draft= from a client's page. */
function useArrival(): { returned: Returned | null; draft: number | null } {
  const [arrival, setArrival] = useState<ReturnType<typeof useArrival>>({
    returned: null,
    draft: null,
  });
  useEffect(() => {
    const asked = new URLSearchParams(window.location.search);
    const mailbox = asked.get("mailbox") ?? "";
    const draft = Number(asked.get("draft"));
    if (!mailbox && !draft) return;
    window.history.replaceState(null, "", window.location.pathname);
    setArrival({
      returned: ["connected", "cancelled", "other", "failed"].includes(mailbox)
        ? (mailbox as Returned)
        : null,
      draft: draft || null,
    });
  }, []);
  return arrival;
}

function MailboxNotice({
  data,
  returned,
}: {
  data: ClientMessages;
  returned: Returned | null;
}) {
  const [leaving, setLeaving] = useState(false);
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
    setLeaving(true);
    try {
      const { auth_url } = await api.crm.getMailboxConnectUrl();
      window.location.assign(auth_url);
    } catch {
      setLeaving(false);
      toast.error("The connection page did not open. Try again.");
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
          disabled={leaving}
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
      : "Nothing was changed. Try again.";
  if (detail === "reason_gone")
    return "No longer needed: the case changed after this was written.";
  if (detail === "facts_changed")
    return "Not sent: something changed since you opened it. Read it again before you send it.";
  if (detail === "message_incomplete")
    return "Not sent. Write the documents you need in the list.";
  if (mayHaveLeft(error))
    return "We do not know yet whether it left. The message stays here until we do.";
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

/** What the person decided on one message, with the words on screen at that moment. */
interface Decided {
  message: ClientMessage;
  decision: Decision;
  subject: string;
  body: string;
  /** Opens when this one is settled. */
  next: number | null;
}

function useDecide(sub: string, onDone: (decided: Decided) => void) {
  const queryClient = useQueryClient();
  const [written, write] = useWritten();
  const key = clientMessagesKey(sub);
  const mutationKey = clientMessageDecisionKey(sub);
  // The answer may come after somebody else signed in: it is not theirs to see.
  const changed = () => readSessionIdentity()?.sub !== sub;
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
    onSuccess: async (_, decided) => {
      if (changed()) return;
      const { draft_id, client_name } = decided.message;
      toast.success(
        decided.decision === "aside"
          ? "Set aside."
          : decided.decision === "was-sent"
            ? "Noted as sent."
            : `Sent to ${client_name}.`,
      );
      write(draft_id, null);
      await update(draft_id, () => []);
      onDone(decided);
    },
    onError: async (error, { message, decision, subject, body }) => {
      if (changed()) return;
      toast.error(refusal(error, decision));
      if (!isSend(decision)) return;
      if (mayHaveLeft(error)) {
        // The list on screen still offers to send it: only a new one says how it ended.
        await update(message.draft_id, (m) => [{ ...m, state: "sending" }]);
      } else if (subject !== message.subject || body !== message.body) {
        write(message.draft_id, {
          client: message.client_name,
          facts: message.facts,
          subject,
          body,
        });
      }
    },
    onSettled: () => {
      if (!changed()) void queryClient.invalidateQueries({ queryKey: key });
    },
  });

  return (decided: Decided) => {
    const { draft_id } = decided.message;
    const already = queryClient.isMutating({
      mutationKey,
      predicate: ({ state }) =>
        (state.variables as Decided).message.draft_id === draft_id,
    });
    if (already) return;
    const words = written[draft_id];
    if (words && isSend(decided.decision))
      write(draft_id, { ...words, sent: true });
    mutate(decided);
  };
}

function Messages({ sub }: { sub: string }) {
  const { data, isPending, isRefetchError, refetch } = useClientMessages();
  const [written, write] = useWritten();
  const { returned, draft: asked } = useArrival();
  // undefined: nobody chose yet, so the first message of one's own is open.
  const [chosen, setChosen] = useState<number | null | undefined>(undefined);
  const [openLeads, setOpenLeads] = useState<Record<string, boolean>>({});
  const decide = useDecide(sub, ({ message, next }) =>
    // The next one opens by itself, unless the person went on to another.
    setChosen((now) =>
      now === undefined || now === message.draft_id ? next : now,
    ),
  );
  // It belongs to the query client: another page and back does not forget what is under way.
  const deciding = useMutationState({
    filters: { mutationKey: clientMessageDecisionKey(sub), status: "pending" },
    select: ({ state }) => state.variables as Decided,
  });
  const underWay = new Map(
    deciding.map(({ message, decision }) => [message.draft_id, decision]),
  );

  const messages = (data?.messages ?? []).map((m) =>
    isSend(underWay.get(m.draft_id)) ? { ...m, state: "sending" as const } : m,
  );
  const mine = messages.filter((m) => m.mine);
  const byLead = new Map<string, ClientMessage[]>();
  for (const m of messages)
    if (!m.mine) byLead.set(m.lead, [...(byLead.get(m.lead) ?? []), m]);
  const team = [...byLead.values()].sort((a, b) =>
    a[0].lead_name.localeCompare(b[0].lead_name),
  );
  const askedFor = messages.find((m) => m.draft_id === asked);
  const notHere = !!data && !!asked && !askedFor && chosen === undefined;
  const first = asked ? askedFor : mine[0];
  const openId = chosen === undefined ? (first?.draft_id ?? null) : chosen;
  // Written over a message that left the list before it was sent.
  const lost = Object.entries(written).filter(
    ([id, words]) =>
      data && !words.sent && !messages.some((m) => m.draft_id === Number(id)),
  );

  const settle = (message: ClientMessage, decision: Decision) => {
    const words = written[message.draft_id];
    const { subject, body } = words?.facts === message.facts ? words : message;
    const list = messages.filter((m) => m.lead === message.lead);
    const at = list.findIndex((m) => m.draft_id === message.draft_id);
    const next = (list[at + 1] ?? list[at - 1])?.draft_id ?? null;
    decide({ message, decision, subject, body, next });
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
        setChosen(openId === message.draft_id ? null : message.draft_id)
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
          <MailboxNotice data={data} returned={returned} />
          {lost.map(([id, words]) => (
            <Notice key={id} role="status" className="mb-5">
              <p>
                The message to {words.client} left your list before you sent it:
                it is no longer needed, or a colleague settled it.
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
