"use client";

/**
 * Messages to clients, one at a time: the lead of a case reads what the
 * automations prepared, corrects it and sends it from their own mailbox. The
 * server decides who is copied, who may send, and whether the reason still
 * holds; a message whose reason is gone never gets here.
 */

import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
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
  clientMessageCountKey,
  waitingFor,
} from "@/hooks/useClientMessageCount";
import { api } from "@/lib/api";
import { useSessionIdentity } from "@/lib/auth/session-identity";
import type { ClientMessages } from "@/lib/api/crm/crm.types";
import { cn } from "@/lib/utils";

import { decide, isStill } from "./decide";
import {
  isAsRead,
  lastEnd,
  memoryOf,
  moment,
  onScreen,
  useMemory,
  write,
  type Shown,
  type Written,
} from "./memory";
import { MessageRow, PRIMARY } from "./MessageRow";
import { useMeant } from "./useMeant";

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
  const here = useRef(false);
  useEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
    };
  }, []);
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
      if (here.current && isStill(sub)) window.location.assign(auth_url);
    } catch {
      if (here.current && isStill(sub))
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

/** What the person wrote over a message that is not in the list any more: the only copy. */
function LostWords({
  words,
  mayHaveLeft,
  onClose,
}: {
  words: Written;
  mayHaveLeft: boolean;
  onClose: () => void;
}) {
  // It can appear under a finger that was going back to the text.
  const meant = useMeant(() => "here");
  return (
    <Notice role="status" className="mb-5">
      <p>
        {mayHaveLeft
          ? `The message to ${words.client} is not in your list any more. Maybe it left with your words: look in the Sent folder of your mailbox. If it is not there, a colleague settled it or looks after it now, or it is no longer needed.`
          : `The message to ${words.client} left your list before you sent it. A colleague settled it or looks after it now, or it is no longer needed.`}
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
        onClick={meant(onClose)}
      >
        Close
      </Button>
    </Notice>
  );
}

/** The messages of `sub`, read again more often while one of them is on its way. */
function useMessages(sub: string) {
  const { decided } = useMemory(sub);
  const list = useQuery({
    queryKey: ["crm", "client-messages", sub],
    queryFn: async () => {
      const askedAt = moment();
      return { ...(await api.crm.getClientMessages(sub)), askedAt };
    },
    gcTime: 0,
    staleTime: 60_000,
    refetchInterval: ({ state: { data } }) =>
      data &&
      onScreen(data, memoryOf(sub).decided).some((m) => m.state === "sending")
        ? 15_000
        : 5 * 60_000,
    refetchIntervalInBackground: false,
    // On coming back to the tab, together with the number in the menu.
    refetchOnWindowFocus: true,
    retry: false,
    // Without a network the page says that it could not read, instead of waiting in silence.
    networkMode: "always",
  });
  const { refetch } = list;
  const askedAt = list.data?.askedAt;
  const endedAt = lastEnd(decided);
  useEffect(() => {
    if (askedAt !== undefined && endedAt > askedAt) void refetch();
  }, [askedAt, endedAt, refetch]);
  return list;
}

function Messages({ sub }: { sub: string }) {
  const { data, isPending, isRefetchError, refetch } = useMessages(sub);
  const { written, decided } = useMemory(sub);
  const arrival = useArrival();
  const asked = arrival?.draft;
  // The message that is open, as the person read it: it stays theirs wherever its row moves.
  const [read, setRead] = useState<Shown | null | undefined>(undefined);
  const [openLeads, setOpenLeads] = useState<Record<string, boolean>>({});

  const messages = data ? onScreen(data, decided) : [];
  // The menu follows this page at once, instead of at its next question. Until there is a list
  // here, its own question goes on.
  const queryClient = useQueryClient();
  const waiting = data && waitingFor(messages);
  const askedAt = data?.askedAt;
  const page = JSON.stringify(messages);
  useEffect(() => {
    if (waiting === undefined) return;
    const queryKey = clientMessageCountKey(sub);
    void queryClient
      .cancelQueries({ queryKey })
      .then(() => queryClient.setQueryData(queryKey, waiting));
    // With every list, the same number too: then both grow old, and ask again, together.
  }, [queryClient, sub, waiting, askedAt]);
  const mine = messages.filter((m) => m.mine);
  const byLead = new Map<string, Shown[]>();
  for (const m of messages)
    if (!m.mine) byLead.set(m.lead, [...(byLead.get(m.lead) ?? []), m]);
  const team = [...byLead.values()].sort((a, b) =>
    a[0].lead_name.localeCompare(b[0].lead_name),
  );
  const askedFor = messages.find((m) => m.draft_id === asked);
  const settled = !!data && !!arrival && read === undefined;
  const notHere = settled && !!asked && !askedFor;
  // One message opens by itself, once, on arrival. From then on only the person opens another:
  // a Send must never change under their hand, neither for a new list nor after a send.
  if (settled && !notHere) setRead((asked ? askedFor : mine[0]) ?? null);
  const now = messages.find((m) => m.draft_id === read?.draft_id);
  if (read && now && (read.mine !== now.mine || read.lead !== now.lead)) {
    // Somebody else looks after it now: it stays in sight, in their group.
    setRead({ ...read, mine: now.mine, lead: now.lead });
    if (!now.mine) setOpenLeads((all) => ({ ...all, [now.lead]: true }));
  } else if (read && now && isAsRead(read, now) && read.facts !== now.facts)
    // With the same words again, its first facts are not a change: from there on they tell.
    setRead(now);
  // Written over a message that is not in the list any more, and not seen to leave.
  const lost = Object.entries(written).filter(
    ([id]) => data && !messages.some((m) => m.draft_id === Number(id)),
  );

  const row = (message: Shown) => (
    <MessageRow
      key={message.draft_id}
      message={message}
      written={written[message.draft_id]}
      sender={data?.sender ?? ""}
      page={page}
      closed={
        data?.mailbox === "ready"
          ? null
          : data?.can_connect
            ? "Connect your mailbox first, at the top of this page."
            : "Sending is closed for now."
      }
      read={read?.draft_id === message.draft_id ? read : null}
      busy={decided[message.draft_id]?.ended === null}
      onRead={setRead}
      onWrite={(words) => write(sub, message.draft_id, words)}
      onDecide={(decision) => {
        const words = written[message.draft_id];
        const { subject, body } =
          words?.facts === message.facts ? words : message;
        // The menu asks again at the end: this page may not be there any more to tell it.
        void decide(sub, { message, decision, subject, body }).then(() =>
          queryClient.invalidateQueries({
            queryKey: clientMessageCountKey(sub),
          }),
        );
      }}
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
            <LostWords
              key={id}
              words={words}
              mayHaveLeft={!!decided[Number(id)]?.mayHaveLeft}
              onClose={() => write(sub, Number(id), null)}
            />
          ))}
          {notHere && (
            <Notice tone="wait" role="status" className="mb-5">
              The message you opened is not in your list: it was already
              settled, is no longer needed, or a colleague looks after it. If
              you know that it is no longer needed, and the client&apos;s page
              still shows Dismiss, press Dismiss there.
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
