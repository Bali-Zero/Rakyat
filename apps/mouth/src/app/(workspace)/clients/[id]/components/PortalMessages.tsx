"use client";

import React, { useState, useEffect, useRef, useCallback } from "react";
import {
  AlertCircle,
  MessageSquare,
  Send,
  Check,
  CheckCheck,
  Clock,
  User,
  Bot,
  ShieldAlert,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { toast } from "sonner";
import { earlyKey, takeEarly } from "./early-fetch";
import { api } from "@/lib/api";
import { useQueryClient } from "@tanstack/react-query";
import { teamPortalUnreadKey } from "@/hooks/usePortalUnreadMessages";
import type { PortalMessageThread } from "@/lib/api/crm/crm.types";
import { formatDate, formatDateTime } from "@/lib/format/date";
import { WORK_DAY_TIME_ZONE, workDayOf } from "@/lib/format/work-day";
import { CHAT_POLL_VISIBLE_MS, useVisiblePolling } from "@/lib/chatPolling";

/**
 * The thread reads like the client's own portal chat (`portal/(authenticated)
 * /chat/page.tsx`, same `@/lib/format/date` helpers): a clock time on every
 * message and a separator where the day changes — not "12m ago", which goes
 * stale on screen and cannot be matched against the client's copy of the
 * thread. Times are the team's Bali time (WITA) whatever zone the browser is
 * in, and the separator says so.
 *
 * WhatsApp-familiar (2026-12-03), matching the client's portal chat:
 * - Oldest at the top, newest at the bottom — the API answers newest-first,
 *   so the thread sorts it; the panel opens scrolled to the latest message.
 * - Optimistic send: the reply shows at once with a clock, then ✓ (sent) and
 *   ✓✓ in the info colour once the client has read it. A failed send stays
 *   in place as "Not sent · Retry"; no success toast.
 * - Composer is a growing textarea: Enter sends, Shift+Enter is a new line.
 * - New client messages arrive within CHAT_POLL_VISIBLE_MS (5 s) while the
 *   tab is visible; no polling while hidden, one refetch on return.
 * - Automatic notifications (`is_system`) are a centred event line, not a
 *   bubble signed by whoever triggered them (same rule as DAI-217 portal-side).
 */

const COMPOSER_MAX_HEIGHT = 120;

type LocalStatus = "sending" | "failed";
type ThreadMessage = PortalMessageThread & { localStatus?: LocalStatus };

function byCreatedAt(a: ThreadMessage, b: ThreadMessage): number {
  return new Date(a.created_at).getTime() - new Date(b.created_at).getTime();
}
const MESSAGE_TIME_OPTIONS: Intl.DateTimeFormatOptions = {
  timeZone: WORK_DAY_TIME_ZONE,
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
};

const DAY_MS = 24 * 60 * 60 * 1000;

function messageDay(dateStr: string): string {
  const d = new Date(dateStr);
  return Number.isNaN(d.getTime()) ? "" : workDayOf(d);
}

function formatMessageTime(dateStr: string): string {
  return formatDateTime(dateStr, "en", MESSAGE_TIME_OPTIONS);
}

function formatDayLabel(dateStr: string, now: Date = new Date()): string {
  const day = messageDay(dateStr);
  if (!day) return "";
  if (day === workDayOf(now)) return "Today";
  // WITA has no daylight saving, so 24h back is always the previous day.
  if (day === workDayOf(new Date(now.getTime() - DAY_MS))) return "Yesterday";
  return formatDate(dateStr, "en", {
    timeZone: WORK_DAY_TIME_ZONE,
    weekday: "short",
    day: "numeric",
    month: "short",
    year:
      day.slice(0, 4) !== workDayOf(now).slice(0, 4) ? "numeric" : undefined,
  });
}

export function PortalMessages({
  clientId,
  clientName,
  embedded = false,
  expanded = false,
}: {
  clientId: number;
  clientName: string;
  /** Inside the vault card: no panel chrome of its own. */
  embedded?: boolean;
  /** The whole thread, not the 300px preview (vault card "Open messages"). */
  expanded?: boolean;
}) {
  const queryClient = useQueryClient();
  const threadRef = useRef<HTMLDivElement>(null);
  const [messages, setMessages] = useState<ThreadMessage[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [newMessage, setNewMessage] = useState("");
  const [isSending, setIsSending] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const hasSeenData = useRef(false);
  const prevMessageCountRef = useRef(0);

  const loadMessages = useCallback(async () => {
    try {
      const data = await (takeEarly<
        Awaited<ReturnType<typeof api.crm.getPortalMessages>>
      >(earlyKey("portal-messages", clientId)) ??
        api.crm.getPortalMessages(clientId));
      const server = [...(data.messages || [])].sort(byCreatedAt);
      // Keep replies the API has not confirmed yet across a poll.
      setMessages((prev) => [
        ...server,
        ...prev.filter(
          (m) => m.localStatus && !server.some((s) => s.id === m.id),
        ),
      ]);
      setLoadError(false);
      setIsLoading(false);
      if (document.visibilityState === "hidden") return;
      const unread = (data.messages || []).filter(
        (msg) => msg.direction === "client_to_team" && !msg.is_read,
      );
      const readResults = await Promise.all(
        unread.map((msg) =>
          api.crm
            .markPortalMessageRead(clientId, msg.id)
            .then(() => true)
            .catch(() => false),
        ),
      );
      if (readResults.some(Boolean)) {
        void queryClient.invalidateQueries({ queryKey: teamPortalUnreadKey });
      }
    } catch {
      // A failed load must not present as "no messages" — an operator reading
      // that as "this client never wrote" when the fetch just failed is worse
      // than a visible error. If messages are already on screen from a prior
      // load, a poll failure keeps them and only flags them as possibly stale.
      setLoadError(true);
    } finally {
      setIsLoading(false);
    }
  }, [clientId, queryClient]);

  useEffect(() => {
    loadMessages();
  }, [loadMessages]);
  useVisiblePolling(loadMessages, CHAT_POLL_VISIBLE_MS);

  useEffect(() => {
    if (!isLoading && window.location.hash === "#portal-messages") {
      threadRef.current?.scrollIntoView({ block: "start" });
    }
  }, [isLoading, clientId]);

  useEffect(() => {
    if (messages.length === 0) return;

    if (!hasSeenData.current) {
      hasSeenData.current = true;
      prevMessageCountRef.current = messages.length;
      // Open on the newest message, like WhatsApp. Scroll the thread box
      // itself, never the page (scrollIntoView would move the whole desk).
      const list = listRef.current;
      if (list) list.scrollTop = list.scrollHeight;
      return;
    }

    if (messages.length > prevMessageCountRef.current) {
      messagesEndRef.current?.scrollIntoView({
        behavior: "smooth",
        block: "nearest",
      });
    }
    prevMessageCountRef.current = messages.length;
  }, [messages]);

  // One request per message: Enter fires on every keydown (and on key
  // auto-repeat), and isSending only reaches the button after a re-render, so
  // a synchronous ref is the guard. Client 10247, 6 Oct 2026: 21 identical
  // messages stored within 3.6s.
  const sendInFlight = useRef(false);

  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, COMPOSER_MAX_HEIGHT)}px`;
  }, [newMessage]);

  const deliver = async (localId: number, content: string) => {
    if (sendInFlight.current) return;
    sendInFlight.current = true;
    setIsSending(true);
    try {
      await api.crm.sendPortalMessage(clientId, content);
      void queryClient.invalidateQueries({ queryKey: teamPortalUnreadKey });
      await loadMessages();
      setMessages((prev) => prev.filter((m) => m.id !== localId));
    } catch (err) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === localId ? { ...m, localStatus: "failed" } : m,
        ),
      );
      toast.error("Failed to send", { description: (err as Error).message });
    } finally {
      sendInFlight.current = false;
      setIsSending(false);
    }
  };

  const handleSend = () => {
    const content = newMessage.trim();
    if (sendInFlight.current || !content) return;
    // Negative ids never collide with the API's positive ones.
    const localId = -Date.now();
    setMessages((prev) => [
      ...prev,
      {
        id: localId,
        content,
        direction: "team_to_client",
        created_at: new Date().toISOString(),
        localStatus: "sending",
      },
    ]);
    setNewMessage("");
    inputRef.current?.focus();
    void deliver(localId, content);
  };

  const handleRetry = (msg: ThreadMessage) => {
    if (sendInFlight.current) return;
    setMessages((prev) =>
      prev.map((m) => (m.id === msg.id ? { ...m, localStatus: "sending" } : m)),
    );
    void deliver(msg.id, msg.content);
  };

  const unreadCount = messages.filter(
    (m) => m.direction === "client_to_team" && !m.is_read,
  ).length;

  return (
    <div
      ref={threadRef}
      id="portal-messages"
      className={`scroll-mt-20 overflow-hidden flex flex-col ${
        embedded
          ? "rounded-lg border border-[var(--bz-border)] bg-[var(--bz-base)]"
          : "bz-product-panel"
      }`}
    >
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-[var(--bz-border)]">
        <div className="flex items-center gap-2">
          <MessageSquare
            className="w-4 h-4"
            style={{ color: "var(--tx-secondary)" }}
          />
          <h3 className="font-semibold text-sm text-[var(--bz-text-1)]">
            {embedded ? "Messages" : "Portal Messages"}
          </h3>
          {unreadCount > 0 && (
            <span
              className="bg-[var(--state-warning)] text-white text-[10px] font-bold px-1.5 py-0.5 rounded-full"
              data-testid="portal-unread"
              aria-label={`${unreadCount} unread`}
            >
              {unreadCount}
            </span>
          )}
        </div>
        <span className="text-[11px] text-[var(--bz-text-2)]">
          {clientName} &middot; my.balizero.com
        </span>
      </div>

      {/* Messages */}
      <div
        ref={listRef}
        data-testid="portal-thread"
        className={`flex-1 ${expanded ? "max-h-[70vh]" : "max-h-[300px]"} overflow-y-auto px-4 py-3 space-y-3`}
      >
        {isLoading ? (
          <div className="flex items-center justify-center py-8">
            <div className="w-5 h-5 border-2 border-[var(--line-control)] border-t-transparent rounded-full animate-spin" />
          </div>
        ) : loadError && messages.length === 0 ? (
          <div
            role="alert"
            className="text-center py-8 text-[var(--bz-text-2)] text-sm"
          >
            <ShieldAlert className="w-8 h-8 mx-auto mb-2 opacity-30" />
            <p>Messages could not be loaded.</p>
            <Button
              size="sm"
              variant="outline"
              onClick={loadMessages}
              className="mt-2"
            >
              Retry
            </Button>
          </div>
        ) : messages.length === 0 ? (
          <div className="text-center py-8 text-[var(--bz-text-2)] text-sm">
            <MessageSquare className="w-8 h-8 mx-auto mb-2 opacity-30" />
            <p>No portal messages yet</p>
            <p className="text-xs mt-1 text-[var(--bz-text-2)]">
              Send a message visible on {clientName}&apos;s portal
            </p>
          </div>
        ) : (
          <>
            {loadError && (
              <div className="flex items-center justify-between gap-2 rounded-lg border border-[var(--bz-border)] bg-[var(--bz-card)] px-3 py-2 text-xs text-[var(--bz-text-2)]">
                <span>Message list may be out of date.</span>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={loadMessages}
                  className="h-6 px-2 text-xs"
                >
                  Retry
                </Button>
              </div>
            )}
            {messages.map((msg, index) => {
              const isTeam = msg.direction === "team_to_client";
              const day = messageDay(msg.created_at);
              const startsDay =
                index === 0 ||
                day !== messageDay(messages[index - 1].created_at);
              return (
                <React.Fragment key={msg.id}>
                  {startsDay && day && (
                    <div
                      role="separator"
                      data-testid="portal-day-separator"
                      className="flex items-center gap-2 text-[10px] text-[var(--bz-text-2)]"
                    >
                      <span className="h-px flex-1 bg-[var(--bz-border)]" />
                      <span>
                        {formatDayLabel(msg.created_at)} &middot; WITA
                      </span>
                      <span className="h-px flex-1 bg-[var(--bz-border)]" />
                    </div>
                  )}
                  {msg.is_system ? (
                    <div
                      data-testid="portal-system-event"
                      className="flex justify-center"
                    >
                      <p className="max-w-[85%] text-center text-[11px] px-3 py-1 rounded-full border border-[var(--bz-border)] text-[var(--bz-text-2)]">
                        {msg.content}
                        <time dateTime={msg.created_at} className="ml-2">
                          {formatMessageTime(msg.created_at)}
                        </time>
                      </p>
                    </div>
                  ) : (
                    <div
                      className={`flex gap-2 ${isTeam ? "justify-end" : "justify-start"}`}
                    >
                      {!isTeam && (
                        <div className="w-6 h-6 rounded-full bg-[color-mix(in_srgb,var(--state-info)_18%,transparent)] flex items-center justify-center shrink-0 mt-1">
                          <User className="w-3 h-3 text-[var(--state-info)]" />
                        </div>
                      )}
                      <div
                        className={`max-w-[80%] rounded-lg px-3 py-2 text-sm ${
                          isTeam
                            ? "bg-[var(--bz-card)] text-[var(--bz-text-1)]"
                            : "bg-[color-mix(in_srgb,var(--state-info)_9%,transparent)] text-[var(--bz-text-1)]"
                        }`}
                      >
                        {msg.subject && (
                          <p className="text-xs font-semibold mb-1 opacity-70">
                            {msg.subject}
                          </p>
                        )}
                        <p className="whitespace-pre-wrap">{msg.content}</p>
                        <div className="flex items-center gap-1 mt-1 text-[10px] text-[var(--bz-text-2)]">
                          <time dateTime={msg.created_at}>
                            {formatMessageTime(msg.created_at)}
                          </time>
                          {isTeam && msg.sent_by && (
                            <span>&middot; {msg.sent_by.split("@")[0]}</span>
                          )}
                          {isTeam && msg.localStatus === "sending" && (
                            <Clock
                              role="img"
                              aria-label="Sending"
                              className="w-3 h-3 ml-1"
                            />
                          )}
                          {isTeam && msg.localStatus === "failed" && (
                            <AlertCircle
                              role="img"
                              aria-label="Not sent"
                              className="w-3 h-3 ml-1 text-[var(--state-warning)]"
                            />
                          )}
                          {isTeam && !msg.localStatus && msg.is_read && (
                            <CheckCheck
                              role="img"
                              aria-label="Read"
                              className="w-3 h-3 ml-1 text-[var(--state-info)]"
                            />
                          )}
                          {isTeam && !msg.localStatus && !msg.is_read && (
                            <Check
                              role="img"
                              aria-label="Sent"
                              className="w-3 h-3 ml-1 text-[var(--bz-text-2)]"
                            />
                          )}
                          {!isTeam && !msg.is_read && (
                            <span className="text-[var(--state-warning)] font-semibold ml-1">
                              NEW
                            </span>
                          )}
                        </div>
                        {msg.localStatus === "failed" && (
                          <button
                            type="button"
                            onClick={() => handleRetry(msg)}
                            className="mt-1 text-[11px] underline underline-offset-2 text-[var(--state-warning)]"
                          >
                            Not sent · Retry
                          </button>
                        )}
                      </div>
                      {isTeam && (
                        <div className="w-6 h-6 rounded-full bg-[var(--bz-card)] flex items-center justify-center shrink-0 mt-1">
                          <Bot className="w-3 h-3 text-[var(--tx-secondary)]" />
                        </div>
                      )}
                    </div>
                  )}
                </React.Fragment>
              );
            })}
          </>
        )}
        <div ref={messagesEndRef} />
      </div>

      {/* Input */}
      <div className="flex items-end gap-2 px-4 py-3 border-t border-[var(--bz-border)]">
        <textarea
          ref={inputRef}
          rows={1}
          enterKeyHint="send"
          aria-label={`Message ${clientName}`}
          style={{ maxHeight: COMPOSER_MAX_HEIGHT }}
          value={newMessage}
          onChange={(e) => setNewMessage(e.target.value)}
          onKeyDown={(e) => {
            if (
              e.key === "Enter" &&
              !e.shiftKey &&
              !e.repeat &&
              !e.nativeEvent.isComposing
            ) {
              e.preventDefault();
              handleSend();
            }
          }}
          placeholder={`Message ${clientName}...`}
          className="flex-1 resize-none overflow-y-auto leading-5 bg-[var(--bz-surface)] border border-[var(--bz-border)] rounded-lg px-3 py-2 text-sm text-[var(--bz-text-1)] placeholder:text-[var(--bz-text-2)] focus:outline-none focus:border-[var(--line-control)]"
        />
        {/* Secondary/utility action (repeatable, no alternative alongside
            it) — ghost per Masthead.tsx's law, not the shadcn default's
            copper fill. */}
        <Button
          size="sm"
          variant="ghost"
          onClick={handleSend}
          disabled={isSending || !newMessage.trim()}
          className="gap-1"
        >
          <Send className="w-3.5 h-3.5" />
          {isSending ? "Sending..." : "Send"}
        </Button>
      </div>
    </div>
  );
}
