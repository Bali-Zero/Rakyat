"use client";

import React, { useState, useEffect, useRef, useCallback } from "react";
import {
  MessageSquare,
  Send,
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
  const [messages, setMessages] = useState<PortalMessageThread[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [newMessage, setNewMessage] = useState("");
  const [isSending, setIsSending] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const hasSeenData = useRef(false);
  const prevMessageCountRef = useRef(0);

  const loadMessages = useCallback(async () => {
    try {
      const data = await (takeEarly<
        Awaited<ReturnType<typeof api.crm.getPortalMessages>>
      >(earlyKey("portal-messages", clientId)) ??
        api.crm.getPortalMessages(clientId));
      setMessages(data.messages || []);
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
    const interval = setInterval(loadMessages, 30000); // Poll every 30s
    return () => clearInterval(interval);
  }, [loadMessages]);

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
      return;
    }

    if (messages.length > prevMessageCountRef.current) {
      messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
    }
    prevMessageCountRef.current = messages.length;
  }, [messages]);

  // One request per message: Enter fires on every keydown (and on key
  // auto-repeat), and isSending only reaches the button after a re-render, so
  // a synchronous ref is the guard. Client 10247, 6 Oct 2026: 21 identical
  // messages stored within 3.6s.
  const sendInFlight = useRef(false);

  const handleSend = async () => {
    if (sendInFlight.current || !newMessage.trim()) return;
    sendInFlight.current = true;
    setIsSending(true);
    try {
      await api.crm.sendPortalMessage(clientId, newMessage.trim());
      void queryClient.invalidateQueries({ queryKey: teamPortalUnreadKey });
      setNewMessage("");
      await loadMessages();
      toast.success("Message sent to client portal");
    } catch (err) {
      toast.error("Failed to send", { description: (err as Error).message });
    } finally {
      sendInFlight.current = false;
      setIsSending(false);
    }
  };

  const formatTime = (dateStr: string) => {
    const d = new Date(dateStr);
    const now = new Date();
    const diffMs = now.getTime() - d.getTime();
    const diffMins = Math.floor(diffMs / 60000);
    if (diffMins < 1) return "just now";
    if (diffMins < 60) return `${diffMins}m ago`;
    const diffHours = Math.floor(diffMins / 60);
    if (diffHours < 24) return `${diffHours}h ago`;
    return d.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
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
            {messages.map((msg) => {
              const isTeam = msg.direction === "team_to_client";
              return (
                <div
                  key={msg.id}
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
                      <span>{formatTime(msg.created_at)}</span>
                      {isTeam && msg.sent_by && (
                        <span>&middot; {msg.sent_by.split("@")[0]}</span>
                      )}
                      {isTeam && (
                        <CheckCheck
                          className={`w-3 h-3 ml-1 ${msg.is_read ? "text-[var(--state-info)]" : "text-[var(--bz-text-2)]"}`}
                        />
                      )}
                      {!isTeam && !msg.is_read && (
                        <span className="text-[var(--state-warning)] font-semibold ml-1">
                          NEW
                        </span>
                      )}
                    </div>
                  </div>
                  {isTeam && (
                    <div className="w-6 h-6 rounded-full bg-[var(--bz-card)] flex items-center justify-center shrink-0 mt-1">
                      <Bot className="w-3 h-3 text-[var(--tx-secondary)]" />
                    </div>
                  )}
                </div>
              );
            })}
          </>
        )}
        <div ref={messagesEndRef} />
      </div>

      {/* Input */}
      <div className="flex items-center gap-2 px-4 py-3 border-t border-[var(--bz-border)]">
        <input
          type="text"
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
              void handleSend();
            }
          }}
          placeholder={`Message ${clientName}...`}
          className="flex-1 bg-[var(--bz-surface)] border border-[var(--bz-border)] rounded-lg px-3 py-2 text-sm text-[var(--bz-text-1)] placeholder:text-[var(--bz-text-2)] focus:outline-none focus:border-[var(--line-control)]"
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
