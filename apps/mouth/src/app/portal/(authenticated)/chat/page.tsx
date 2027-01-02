"use client";

/**
 * Portal Chat — client ↔ Bali Zero team messaging.
 *
 * WS3 slice 6 (GARUDA Day Edition, 2026-07-26): day-theme token alignment,
 * mirroring slices 1-4 (portal home / matters / billing / process).
 * - Masthead: copper rule + Cormorant serif (--font-serif) in --tx-pure.
 * - Team bubble: --bz-card warm-paper card + hairline --bz-border (+ concept
 *   .panel shadow); own bubble: --bz-accent-warm fill + --bz-on-warm fg
 *   (theme-aware — ink on sand dark 8.43:1, white on daylight-gold light
 *   4.86:1, both AA). Sender/team distinction is readable without color:
 *   alignment (left/right), avatar, sender label, delivery ticks.
 *
 * WhatsApp-familiar behaviour (2026-12-03):
 * - Optimistic send: the bubble appears the moment Enter is pressed, with a
 *   clock; it turns into ✓ (sent) when the API answers and ✓✓ when the team
 *   has read it. A failed send stays in the thread as "Not sent · Retry"
 *   instead of vanishing behind a toast.
 * - Composer is an auto-growing textarea: Enter sends, Shift+Enter is a new
 *   line, and it is never locked while a message is in flight.
 * - Consecutive messages from the same sender are grouped: one avatar, one
 *   name, one tail. No avatar on the client's own messages.
 * - The thread only auto-scrolls when the reader is already at the bottom
 *   (or just sent something) — a poll no longer yanks them out of history
 *   they are reading.
 * - The thread polls every CHAT_POLL_VISIBLE_MS (5 s) while the tab is
 *   visible, stops while hidden, and refetches once on return.
 * - Copper small text reads --bz-copper-text (5.04:1 on paper). The 12%-tint
 *   chip pattern is NOT used under small copper text (tint drops it to
 *   ~4.4:1 on BOTH themes) — chips/tabs get a hairline copper border on the
 *   page surface instead.
 * - No zantara/AI accent here: this is team messaging, not the AI assistant.
 */

import React, { useEffect, useState, useRef, useCallback } from "react";
import { readableSystemContent } from "@/lib/portal/legacy-profile-event";
import {
  AlertCircle,
  Check,
  CheckCheck,
  Clock,
  Loader2,
  Send,
  MessageCircle,
  Users,
  Pin,
  Search,
} from "lucide-react";
import ChatSearch from "@/components/portal/ChatSearch";
import PinnedBar from "@/components/portal/PinnedBar";
import {
  loadPins,
  savePins,
  togglePin,
  type PinnedRef,
} from "@/lib/portal/pinnedMessages";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import FileSendFlow from "@/components/portal/FileSendFlow";
import FileMessageCard from "@/components/portal/FileMessageCard";
import { parseFileMessage } from "@/lib/portal/fileMessage";
import { useQueryClient } from "@tanstack/react-query";
import { portalUnreadKey } from "@/hooks/usePortalUnreadMessages";
import { useToast } from "@/components/ui/toast";
import { cn } from "@/lib/utils";
import { logger } from "@/lib/logger";
import type {
  PortalMessage,
  MessagesResponse,
} from "@/lib/api/portal/portal.types";
import { Button } from "@/components/ui/button";
import { usePortalDateFormat } from "@/lib/format/usePortalDateFormat";
import { CHAT_POLL_VISIBLE_MS, useVisiblePolling } from "@/lib/chatPolling";
import { askTeamDraft } from "@/lib/portal/ask-team-context";

const PAGE_SIZE = 100;

/** Composer grows with its content up to this height, then scrolls. */
const COMPOSER_MAX_HEIGHT = 140;

/** Distance (px) from the bottom that still counts as "at the bottom". */
const NEAR_BOTTOM_PX = 120;

/** A message the client typed that the API has not confirmed yet. */
type LocalStatus = "sending" | "failed";
type ChatMessage = PortalMessage & { localStatus?: LocalStatus };

function isSameSender(a: ChatMessage, b: ChatMessage): boolean {
  if (a.isSystem || b.isSystem) return false;
  if (a.direction !== b.direction) return false;
  return a.direction === "client_to_team" || a.sentBy === b.sentBy;
}

function initialPracticeIdFromSearch(): number | null {
  if (typeof window === "undefined") return null;
  const raw = new URLSearchParams(window.location.search)
    .get("practice_id")
    ?.trim();
  if (!raw || !/^\d+$/.test(raw)) return null;
  const parsed = Number(raw);
  return Number.isSafeInteger(parsed) && parsed > 0 ? parsed : null;
}

export default function ChatPage() {
  const queryClient = useQueryClient();
  const router = useRouter();
  const { error } = useToast();
  const { formatDateTime: formatDateTimeLocale, formatDate: formatDateLocale } =
    usePortalDateFormat();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingMore, setIsLoadingMore] = useState(false);
  const [initialLoadFailed, setInitialLoadFailed] = useState(false);
  const [hasMore, setHasMore] = useState(false);
  const [pins, setPins] = useState<PinnedRef[]>([]);
  useEffect(() => setPins(loadPins()), []);
  const handleTogglePin = useCallback((message: ChatMessage) => {
    setPins((prev) => {
      const next = togglePin(prev, message);
      savePins(next);
      return next;
    });
  }, []);
  const jumpToMessage = useCallback((id: string) => {
    const el = document.querySelector<HTMLElement>(
      `[data-message-id="${CSS.escape(id)}"]`,
    );
    if (!el) return;
    el.scrollIntoView({ block: "center", behavior: "smooth" });
    el.dataset.flash = "true";
    window.setTimeout(() => delete el.dataset.flash, 1500);
  }, []);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchActiveId, setSearchActiveId] = useState<string | null>(null);
  const [searchMatches, setSearchMatches] = useState<ReadonlySet<string>>(
    () => new Set(),
  );
  const [offset, setOffset] = useState(0);
  const [newMessage, setNewMessage] = useState("");
  const [activeThread, setActiveThread] = useState<number | null>(
    initialPracticeIdFromSearch,
  );
  const activeThreadRef = useRef<number | null>(activeThread);
  activeThreadRef.current = activeThread;
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const messagesContainerRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  // WhatsApp only follows new messages when you are already at the bottom
  // (or you just sent one). A poll must not drag a reader out of history.
  const isNearBottomRef = useRef(true);
  const forceScrollRef = useRef(false);
  const hasInitialScrollRef = useRef(false);
  // Ref mirror of messages — lets markVisibleMessagesAsRead read current
  // messages without taking `messages` as a useCallback dep (which would
  // recreate the callback on every fetch and re-trigger the mark-as-read
  // effect, causing the infinite-fetch loop).
  const messagesRef = useRef<ChatMessage[]>([]);
  // useToast returns inline arrow functions — new identity on every render.
  // Mirror in a ref so loadMessages can have empty deps and stay stable.
  const errorRef = useRef(error);
  useEffect(() => {
    errorRef.current = error;
  });

  // Load messages
  const loadMessages = useCallback(
    async (silent = false) => {
      try {
        if (!silent) setIsLoading(true);
        const data: MessagesResponse = await api.portal.getMessages(
          PAGE_SIZE,
          0,
        );
        const sortedMessages = [...data.messages].sort(
          (a, b) =>
            new Date(a.createdAt).getTime() - new Date(b.createdAt).getTime(),
        );
        // Keep bubbles the API has not confirmed yet (sending / failed): a
        // poll that lands mid-send must not make them disappear.
        setMessages((prev) => {
          const local = prev.filter(
            (m) => m.localStatus && !sortedMessages.some((s) => s.id === m.id),
          );
          const next = [...sortedMessages, ...local];
          messagesRef.current = next;
          return next;
        });
        setInitialLoadFailed(false);
        setUnreadCount(data.unreadCount);
        setOffset(PAGE_SIZE);
        setHasMore(data.messages.length === PAGE_SIZE);
      } catch (err) {
        if (!silent) {
          setInitialLoadFailed(true);
          const is403 =
            (err as Error).message === "Forbidden" ||
            (err as Error).message.includes("HTTP 403");
          errorRef.current(
            "Failed to load messages",
            is403
              ? "Your account needs verification."
              : "Please try again later",
            is403
              ? {
                  label: "Contact your team",
                  onClick: () =>
                    window.open("https://wa.me/628213454721", "_blank"),
                }
              : {
                  label: "Chat with your team",
                  onClick: () => router.push("/portal/messages"),
                },
          );
        }
        logger.error("Failed to load portal messages", {}, err as Error);
      } finally {
        setIsLoading(false);
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [],
  );

  // Polling for new messages: every CHAT_POLL_VISIBLE_MS while visible, none
  // while hidden. `refreshThread` shares the poll's in-flight guard.
  const refreshThread = useVisiblePolling(
    () => loadMessages(true),
    CHAT_POLL_VISIBLE_MS,
  );

  // Load earlier messages (prepend)
  const loadMoreMessages = useCallback(async () => {
    try {
      setIsLoadingMore(true);
      const data: MessagesResponse = await api.portal.getMessages(
        PAGE_SIZE,
        offset,
      );
      if (data.messages.length === 0) {
        setHasMore(false);
        return;
      }
      const older = [...data.messages].sort(
        (a, b) =>
          new Date(a.createdAt).getTime() - new Date(b.createdAt).getTime(),
      );
      setMessages((prev) => {
        const next = [...older, ...prev];
        messagesRef.current = next;
        return next;
      });
      setOffset((prev) => prev + PAGE_SIZE);
      setHasMore(data.messages.length === PAGE_SIZE);
    } catch (err) {
      errorRef.current("Failed to load earlier messages", "Please try again");
      logger.error("Failed to load earlier messages", {}, err as Error);
    } finally {
      setIsLoadingMore(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [offset]);

  // Mark visible messages as read.
  // Reads from messagesRef (not from the `messages` state variable) so this
  // callback is stable and does NOT need `messages` in its dep array.
  // That breaks the cycle: messages → markVisibleMessagesAsRead → effect →
  // loadMessages → setMessages → messages → … (was causing ~1167 fetches).
  const markVisibleMessagesAsRead = useCallback(
    async (scope: "visible" | "all" = "visible") => {
      if (document.visibilityState === "hidden") return;
      const threadFilter = scope === "visible" ? activeThreadRef.current : null;
      const unreadMessages = messagesRef.current.filter(
        (msg) =>
          msg.direction === "team_to_client" &&
          !msg.readAt &&
          (threadFilter === null || (msg.practiceId ?? null) === threadFilter),
      );

      let readSucceeded = false;
      for (const msg of unreadMessages) {
        try {
          await api.portal.markMessageRead(parseInt(msg.id));
          readSucceeded = true;
        } catch (err) {
          logger.error("Failed to mark message as read", {}, err as Error);
        }
      }

      if (readSucceeded)
        void queryClient.invalidateQueries({ queryKey: portalUnreadKey });

      // Refresh to update read status
      if (unreadMessages.length > 0) {
        void refreshThread();
      }
    },
    [refreshThread, queryClient],
  );

  // Initial load
  useEffect(() => {
    loadMessages();
  }, [loadMessages]);

  // Auto-scroll: first paint jumps to the newest message; afterwards only
  // when the reader is at the bottom or has just sent something.
  useEffect(() => {
    if (messages.length === 0) return;
    if (!forceScrollRef.current && !isNearBottomRef.current) return;
    forceScrollRef.current = false;
    messagesEndRef.current?.scrollIntoView?.({
      behavior: hasInitialScrollRef.current ? "smooth" : "auto",
      block: "end",
    });
    hasInitialScrollRef.current = true;
  }, [messages]);

  const handleThreadScroll = () => {
    const el = messagesContainerRef.current;
    if (!el) return;
    isNearBottomRef.current =
      el.scrollHeight - el.scrollTop - el.clientHeight < NEAR_BOTTOM_PX;
  };

  // Arriving from the header help icon (?about=<section>): the page the
  // client was on becomes an editable draft. Never sent on its own.
  useEffect(() => {
    const draft = askTeamDraft(
      new URLSearchParams(window.location.search).get("about"),
    );
    if (!draft) return;
    setNewMessage((current) => current || draft);
    inputRef.current?.focus();
  }, []);

  // Composer grows with its content (WhatsApp), capped, then scrolls.
  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, COMPOSER_MAX_HEIGHT)}px`;
  }, [newMessage]);

  // Depend on unread IDs, not message object identity. A poll or read-refresh
  // with the same IDs cannot trigger the old fetch/read/fetch loop.
  const visibleUnreadIds = messages
    .filter(
      (message) =>
        message.direction === "team_to_client" &&
        !message.readAt &&
        (activeThread === null || (message.practiceId ?? null) === activeThread),
    )
    .map((message) => message.id)
    .join(",");
  useEffect(() => {
    if (!visibleUnreadIds) return;
    const timer = setTimeout(
      () => void markVisibleMessagesAsRead("visible"),
      1000,
    );
    return () => clearTimeout(timer);
  }, [visibleUnreadIds, markVisibleMessagesAsRead]);

  useEffect(() => {
    const onVisible = () => {
      if (document.visibilityState === "visible")
        void markVisibleMessagesAsRead("visible");
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, [markVisibleMessagesAsRead]);

  const replaceMessage = useCallback(
    (localId: string, update: (m: ChatMessage) => ChatMessage | null) => {
      setMessages((prev) => {
        const next: ChatMessage[] = [];
        for (const m of prev) {
          if (m.id !== localId) next.push(m);
          else {
            const u = update(m);
            if (u) next.push(u);
          }
        }
        messagesRef.current = next;
        return next;
      });
    },
    [],
  );

  const deliver = useCallback(
    async (localId: string, content: string, practiceId?: number) => {
      try {
        const sent = await api.portal.sendMessage({ content, practiceId });
        setMessages((prev) => {
          // A poll may already have brought the server copy in: keep one.
          const next = prev
            .filter((m) => m.id !== sent.id)
            .map((m) => (m.id === localId ? sent : m));
          messagesRef.current = next;
          return next;
        });
      } catch (err) {
        replaceMessage(localId, (m) => ({ ...m, localStatus: "failed" }));
        logger.error("Failed to send portal message", {}, err as Error);
      }
    },
    [replaceMessage],
  );

  // Send message — optimistic, like WhatsApp: the bubble is in the thread
  // before the network answers; the composer is free for the next one.
  const handleSendMessage = () => {
    const content = newMessage.trim();
    if (!content) return;
    setNewMessage("");
    sendContent(content, activeThread ?? undefined);
  };

  // Shared optimistic send: composer text and file-sent confirmations.
  const sendContent = (content: string, practiceId?: number) => {
    const localId = `local-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    const pending: ChatMessage = {
      id: localId,
      content,
      direction: "client_to_team",
      sentBy: "You",
      practiceId,
      createdAt: new Date().toISOString(),
      localStatus: "sending",
    };
    forceScrollRef.current = true;
    setMessages((prev) => {
      const next = [...prev, pending];
      messagesRef.current = next;
      return next;
    });
    inputRef.current?.focus();
    void deliver(localId, content, practiceId);
  };

  const handleRetry = (message: ChatMessage) => {
    replaceMessage(message.id, (m) => ({ ...m, localStatus: "sending" }));
    void deliver(message.id, message.content, message.practiceId);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.nativeEvent.isComposing) return;
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSendMessage();
    }
  };

  const formatTime = (dateString: string) => {
    return formatDateTimeLocale(dateString, {
      hour: "numeric",
      minute: "2-digit",
      hour12: true,
    });
  };

  const formatDate = (dateString: string) => {
    const date = new Date(dateString);
    const today = new Date();
    const yesterday = new Date(today);
    yesterday.setDate(yesterday.getDate() - 1);

    if (date.toDateString() === today.toDateString()) {
      return "Today";
    } else if (date.toDateString() === yesterday.toDateString()) {
      return "Yesterday";
    } else {
      return formatDateLocale(dateString, {
        month: "short",
        day: "numeric",
        year:
          date.getFullYear() !== today.getFullYear() ? "numeric" : undefined,
      });
    }
  };

  // Compute unique threads from messages
  const threads = React.useMemo(() => {
    const threadMap = new Map<
      number | null,
      { id: number | null; name: string; unread: number }
    >();
    threadMap.set(null, { id: null, name: "All", unread: 0 });

    for (const msg of messages) {
      const pid = msg.practiceId ?? null;
      if (pid !== null && !threadMap.has(pid)) {
        threadMap.set(pid, {
          id: pid,
          name: msg.practiceName || `Practice #${pid}`,
          unread: 0,
        });
      }
      if (msg.direction === "team_to_client" && !msg.readAt) {
        const t = threadMap.get(pid);
        if (t) t.unread++;
        const allT = threadMap.get(null);
        if (allT) allT.unread++;
      }
    }
    if (activeThread !== null && !threadMap.has(activeThread)) {
      threadMap.set(activeThread, {
        id: activeThread,
        name: `Matter #${activeThread}`,
        unread: 0,
      });
    }
    return Array.from(threadMap.values());
  }, [messages, activeThread]);

  // Filter messages by active thread
  const filteredMessages = React.useMemo(() => {
    if (activeThread === null) return messages;
    return messages.filter((m) => (m.practiceId ?? null) === activeThread);
  }, [messages, activeThread]);

  // Group messages by date
  const groupedMessages = filteredMessages.reduce(
    (groups, message: ChatMessage) => {
      const date = new Date(message.createdAt).toDateString();
      if (!groups[date]) {
        groups[date] = [];
      }
      groups[date].push(message);
      return groups;
    },
    {} as Record<string, ChatMessage[]>,
  );

  if (isLoading) {
    return (
      <div className="flex flex-col h-[calc(100vh-180px)] md:h-[calc(100vh-140px)] animate-in fade-in duration-500">
        <div
          className="flex-shrink-0 pb-4 border-b"
          style={{ borderColor: "var(--bz-border)" }}
        >
          <div
            className="h-6 w-32 rounded animate-pulse"
            style={{ background: "var(--bz-border)" }}
          />
          <div
            className="h-4 w-48 rounded mt-1 animate-pulse"
            style={{ background: "var(--bz-border)", opacity: 0.5 }}
          />
        </div>
        <div className="flex-1 py-4 space-y-4">
          {[1, 2, 3].map((i) => (
            <div
              key={i}
              className={`flex gap-3 ${i % 2 === 0 ? "flex-row-reverse" : ""}`}
            >
              <div
                className="w-8 h-8 rounded-full flex-shrink-0 animate-pulse"
                style={{ background: "var(--bz-border)" }}
              />
              <div
                className={`h-16 rounded-xl animate-pulse ${i % 2 === 0 ? "w-2/3" : "w-3/4"}`}
                style={{ background: "var(--bz-border)", opacity: 0.5 }}
              />
            </div>
          ))}
        </div>
        <div
          className="flex-shrink-0 pt-3 border-t"
          style={{ borderColor: "var(--bz-border)" }}
        >
          <div
            className="h-12 w-full rounded-xl animate-pulse"
            style={{ background: "var(--bz-border)", opacity: 0.4 }}
          />
        </div>
      </div>
    );
  }

  if (initialLoadFailed && messages.length === 0) {
    return (
      <section
        role="alert"
        aria-labelledby="messages-load-error-title"
        className="flex min-h-[50vh] flex-col items-center justify-center rounded-xl border p-8 text-center"
        style={{
          background: "var(--bz-card)",
          borderColor: "var(--bz-border)",
        }}
      >
        <AlertCircle
          aria-hidden="true"
          className="mb-4 h-12 w-12"
          style={{ color: "var(--bz-copper-text)" }}
        />
        <h1
          id="messages-load-error-title"
          className="text-xl font-semibold"
          style={{ color: "var(--tx-pure)" }}
        >
          Unable to load messages
        </h1>
        <p
          className="mt-2 max-w-sm text-sm"
          style={{ color: "var(--tx-secondary)" }}
        >
          Your messages are still safe. Check your connection and try again.
        </p>
        <Button className="mt-5" onClick={() => void loadMessages()}>
          Retry
        </Button>
      </section>
    );
  }

  return (
    <div className="flex flex-col h-[calc(100vh-180px)] md:h-[calc(100vh-140px)] animate-in fade-in duration-500">
      {/* Header */}
      <section
        className="flex-shrink-0 pb-4 border-b sticky top-0 z-10"
        style={{
          borderColor: "var(--bz-border)",
          background: "var(--bz-base)",
        }}
      >
        <div className="flex items-center justify-between">
          <div>
            {/* Day masthead: copper rule + Cormorant serif in --tx-pure */}
            <div
              aria-hidden="true"
              className="w-14 h-[3px] rounded-sm mb-3 bg-[var(--bz-copper)]"
            />
            <h1
              className="text-2xl font-semibold tracking-tight text-[var(--tx-pure)]"
              style={{ fontFamily: "var(--font-serif)" }}
            >
              Messages
            </h1>
            <p
              className="text-sm mt-1"
              style={{ color: "var(--tx-secondary)" }}
            >
              Chat with your Bali Zero team
            </p>
          </div>
          <div
            className="flex items-center gap-2 text-sm"
            style={{ color: "var(--bz-text-2)" }}
          >
            <button
              type="button"
              aria-label="Search messages"
              aria-expanded={searchOpen}
              data-testid="chat-search-toggle"
              onClick={() => setSearchOpen((v) => !v)}
              className="p-1.5 rounded-full hover:bg-[var(--bz-card)]"
            >
              <Search className="w-4 h-4" />
            </button>
            <Users className="w-4 h-4" />
            <span>Bali Zero Team</span>
          </div>
        </div>
        {searchOpen && (
          <ChatSearch
            messages={filteredMessages.filter((m) => !m.isSystem)}
            canLoadMore={hasMore}
            onChange={(id, ids) => {
              setSearchActiveId(id);
              setSearchMatches(ids);
            }}
            onClose={() => setSearchOpen(false)}
          />
        )}
        <PinnedBar
          pins={pins}
          onJump={jumpToMessage}
          onUnpin={(id) =>
            setPins((prev) => {
              const next = prev.filter((p) => p.id !== id);
              savePins(next);
              return next;
            })
          }
        />
        {unreadCount > 0 && (
          <div className="mt-2 flex items-center gap-2">
            <div
              className="px-3 py-1.5 text-sm rounded-full inline-flex items-center gap-1.5 border"
              style={{
                // Hairline copper border, NOT a 12% tint fill: small copper
                // text on a copper tint measures ~4.4:1 on both themes
                // (below the 4.5:1 AA floor); on the page surface
                // --bz-copper-text is 5.04:1 (paper) / 5.15:1 (anthracite).
                borderColor:
                  "color-mix(in srgb, var(--bz-copper) 40%, transparent)",
                color: "var(--bz-copper-text)",
              }}
            >
              <MessageCircle className="w-4 h-4" />
              {unreadCount} unread message{unreadCount !== 1 ? "s" : ""}
            </div>
            <button
              onClick={() => void markVisibleMessagesAsRead("all")}
              className="text-xs underline underline-offset-2 opacity-60 hover:opacity-100 transition-opacity"
              style={{ color: "var(--bz-text-2)" }}
            >
              Mark all as read
            </button>
          </div>
        )}
      </section>

      {/* Thread Tabs */}
      {threads.length > 1 && (
        <div
          className="flex-shrink-0 flex gap-1 py-2 overflow-x-auto scrollbar-hide border-b"
          style={{ borderColor: "var(--bz-border)" }}
        >
          {threads.map((thread) => (
            <button
              key={thread.id ?? "all"}
              onClick={() => setActiveThread(thread.id)}
              className="px-3 py-1.5 rounded-full text-xs font-medium whitespace-nowrap transition-colors flex items-center gap-1.5 border"
              style={
                activeThread === thread.id
                  ? {
                      borderColor:
                        "color-mix(in srgb, var(--bz-copper) 40%, transparent)",
                      color: "var(--bz-copper-text)",
                    }
                  : {
                      borderColor: "transparent",
                      color: "var(--bz-text-2)",
                    }
              }
            >
              {thread.name}
              {thread.unread > 0 && (
                <span
                  className="px-1.5 py-0.5 rounded-full text-[10px] font-bold"
                  style={{
                    background: "var(--bz-accent-warm)",
                    color: "var(--bz-on-warm)",
                  }}
                >
                  {thread.unread}
                </span>
              )}
            </button>
          ))}
        </div>
      )}

      {/* Messages Container */}
      <div
        ref={messagesContainerRef}
        onScroll={handleThreadScroll}
        className="flex-1 overflow-y-auto py-4 space-y-4 scrollbar-thin scrollbar-thumb-[var(--bz-border-hover)]"
      >
        {filteredMessages.length === 0 ? (
          <div className="flex flex-col items-center justify-center h-full text-center py-12">
            <MessageCircle
              className="w-16 h-16 mb-4"
              style={{ color: "var(--bz-text-3)" }}
            />
            <h3
              className="text-lg font-semibold"
              style={{ color: "var(--bz-text-2)" }}
            >
              No messages yet
            </h3>
            <p
              className="text-sm mt-1 max-w-xs"
              style={{ color: "var(--bz-text-3)" }}
            >
              Start a conversation with your Bali Zero team. We're here to help!
            </p>
          </div>
        ) : (
          <>
            {hasMore && (
              <div className="text-center py-2">
                <button
                  onClick={loadMoreMessages}
                  disabled={isLoadingMore}
                  className="text-xs px-3 py-1.5 rounded-full border transition-opacity hover:opacity-80 disabled:opacity-40"
                  style={{
                    borderColor: "var(--bz-border)",
                    color: "var(--bz-text-2)",
                    background: "var(--bz-card)",
                  }}
                >
                  {isLoadingMore ? (
                    <Loader2 className="w-3 h-3 animate-spin inline mr-1" />
                  ) : null}
                  Load earlier messages
                </button>
              </div>
            )}
            {Object.entries(groupedMessages).map(([date, dateMessages]) => (
              <div key={date}>
                {/* Date Separator */}
                <div
                  className="flex justify-center my-4"
                  data-testid="portal-day-separator"
                >
                  <span
                    className="text-xs font-medium px-3 py-1 rounded-full border"
                    style={{
                      background: "var(--bz-card)",
                      borderColor: "var(--bz-border)",
                      color: "var(--bz-text-2)",
                    }}
                  >
                    {formatDate(dateMessages[0].createdAt)}
                  </span>
                </div>

                {/* Messages for this date */}
                <div>
                  {dateMessages.map((message, i) => (
                    <MessageBubble
                      key={message.id}
                      message={message}
                      formatTime={formatTime}
                      startsGroup={
                        i === 0 || !isSameSender(dateMessages[i - 1], message)
                      }
                      onRetry={handleRetry}
                      pinned={pins.some((p) => p.id === message.id)}
                      onTogglePin={handleTogglePin}
                      searchState={
                        searchActiveId === message.id
                          ? "active"
                          : searchMatches.has(message.id)
                            ? "match"
                            : undefined
                      }
                    />
                  ))}
                </div>
              </div>
            ))}
          </>
        )}
        <div ref={messagesEndRef} />
      </div>

      {/* Input Area */}
      <div
        className="flex-shrink-0 pt-4 border-t"
        style={{ borderColor: "var(--bz-border)" }}
      >
        <div className="flex items-end gap-2">
          <FileSendFlow
            practiceId={activeThread ?? undefined}
            onSubmitMessage={sendContent}
          />
          <textarea
            ref={inputRef}
            rows={1}
            value={newMessage}
            onChange={(e) => setNewMessage(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Type a message..."
            aria-label="Type a message to Bali Zero team"
            id="message-input"
            enterKeyHint="send"
            className={cn(
              "flex-1 px-4 py-3 rounded-xl border resize-none leading-6 overflow-y-auto",
              "focus:outline-none focus:ring-2 focus:ring-[var(--bz-border-accent)]",
            )}
            style={{
              background: "var(--bz-card)",
              borderColor: "var(--bz-border)",
              color: "var(--tx-primary)",
              maxHeight: COMPOSER_MAX_HEIGHT,
            }}
          />
          <Button
            onClick={handleSendMessage}
            disabled={!newMessage.trim()}
            size="icon"
            className="h-12 w-12 rounded-xl flex-shrink-0"
            aria-label="Send message"
          >
            <Send className="w-5 h-5" />
          </Button>
        </div>
      </div>
    </div>
  );
}

// Delivery state of the client's own message, WhatsApp-style.
function DeliveryStatus({ message }: { message: ChatMessage }) {
  const cls = "w-3.5 h-3.5 flex-shrink-0";
  if (message.localStatus === "sending")
    return <Clock aria-label="Sending" role="img" className={cls} />;
  if (message.localStatus === "failed")
    return <AlertCircle aria-label="Not sent" role="img" className={cls} />;
  if (message.readAt)
    return <CheckCheck aria-label="Read" role="img" className={cls} />;
  return <Check aria-label="Sent" role="img" className={cls} />;
}

// Message Bubble Component
function MessageBubble({
  message,
  formatTime,
  startsGroup,
  onRetry,
  pinned = false,
  onTogglePin,
  searchState,
}: {
  message: ChatMessage;
  pinned?: boolean;
  onTogglePin?: (message: ChatMessage) => void;
  /** "match" = contains the search query; "active" = the result in focus. */
  searchState?: "match" | "active";
  formatTime: (date: string) => string;
  /** First of a run from the same sender: gets avatar, name and tail. */
  startsGroup: boolean;
  onRetry: (message: ChatMessage) => void;
}) {
  const bubbleRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (searchState === "active") {
      bubbleRef.current?.scrollIntoView({
        block: "center",
        behavior: "smooth",
      });
    }
  }, [searchState]);
  const isFromTeam = message.direction === "team_to_client";
  const fileMessage = parseFileMessage(message.content);
  const isUnread = isFromTeam && !message.readAt;
  const failed = message.localStatus === "failed";

  // Automatic notifications are events in the thread, not a person writing:
  // a small centred line with its time, no avatar, no name, no bubble
  // (DAI-217). The content carries the whole event ("Your profile has been
  // updated. Status: Active."), so the subject is not repeated.
  if (message.isSystem) {
    return (
      <div
        className="flex justify-center mt-3 first:mt-0"
        data-testid="portal-system-event"
      >
        <p
          className="max-w-[85%] text-center text-xs px-3 py-1 rounded-full border"
          style={{
            borderColor: "var(--bz-border)",
            color: "var(--tx-secondary)",
          }}
        >
          {readableSystemContent(message.content)}
          <span className="ml-2 text-[10px]">
            {formatTime(message.createdAt)}
          </span>
        </p>
      </div>
    );
  }

  return (
    <div
      ref={bubbleRef}
      data-pinned={pinned ? "true" : undefined}
      data-testid="portal-message"
      data-message-id={message.id}
      data-search={searchState}
      data-starts-group={startsGroup ? "true" : "false"}
      className={cn(
        "group flex gap-2 first:mt-0 rounded-2xl transition-colors data-[flash=true]:bg-[color-mix(in_srgb,var(--bz-copper)_12%,transparent)]",
        startsGroup ? "mt-3" : "mt-0.5",
        isFromTeam ? "justify-start" : "justify-end",
      )}
    >
      {/* Team avatar — once per run, a spacer keeps the run aligned. No
          avatar on the client's own messages, as in WhatsApp. */}
      {isFromTeam &&
        (startsGroup ? (
          <div
            className="flex-shrink-0 w-8 h-8 rounded-full flex items-center justify-center"
            style={{
              background:
                "color-mix(in srgb, var(--bz-copper) 10%, transparent)",
            }}
          >
            <Users className="w-4 h-4" style={{ color: "var(--bz-copper)" }} />
          </div>
        ) : (
          <div aria-hidden="true" className="flex-shrink-0 w-8" />
        ))}

      <div
        className={cn(
          "flex flex-col max-w-[80%] md:max-w-[70%]",
          isFromTeam ? "items-start" : "items-end",
        )}
      >
        {/* Message Content */}
        <div
          className={cn(
            "rounded-2xl px-4 py-2",
            isFromTeam && "border",
            startsGroup && (isFromTeam ? "rounded-tl-sm" : "rounded-tr-sm"),
            message.localStatus === "sending" && "opacity-80",
            searchState === "match" &&
              "ring-1 ring-[var(--bz-copper)] ring-offset-1",
            searchState === "active" &&
              "ring-2 ring-[var(--bz-copper)] ring-offset-2",
          )}
          style={
            isFromTeam
              ? {
                  background: "var(--bz-card)",
                  borderColor: "var(--bz-border)",
                  // Unread: hairline copper ring. Read: GARUDA Day concept
                  // .panel shadow (soft navy on paper, near-invisible on
                  // dark — same precedent as portal process page).
                  boxShadow: isUnread
                    ? "0 0 0 2px color-mix(in srgb, var(--bz-copper) 35%, transparent)"
                    : "0 14px 34px rgba(22, 33, 58, 0.07)",
                }
              : {
                  background: "var(--bz-accent-warm)",
                  color: "var(--bz-on-warm)",
                }
          }
        >
          {/* Sender name for team messages — once per run */}
          {isFromTeam && startsGroup && message.sentBy && (
            <p
              className="text-xs font-medium mb-1"
              style={{ color: "var(--bz-copper-text)" }}
            >
              {message.sentBy}
            </p>
          )}

          {/* Subject if present */}
          {message.subject && (
            <p
              className="text-sm font-semibold mb-1"
              style={{
                color: isFromTeam ? "var(--tx-primary)" : "var(--bz-on-warm)",
              }}
            >
              {message.subject}
            </p>
          )}

          {/* Message content: a file sent from chat renders as a file card */}
          {fileMessage ? (
            <FileMessageCard file={fileMessage} onWarm={!isFromTeam} />
          ) : (
            <p
              className="text-sm whitespace-pre-wrap break-words"
              style={{
                color: isFromTeam ? "var(--tx-primary)" : "var(--bz-on-warm)",
              }}
            >
              {message.content}
            </p>
          )}

          {/* Time + ticks bottom-right, as in WhatsApp. Full-strength fg on
              both bubble kinds: 60%-opacity ink measured 2.54:1 on daylight
              gold (AA fail); --bz-on-warm is 4.86:1 light / 8.43:1 dark. */}
          <p
            className="text-[10px] mt-1 flex items-center justify-end gap-1"
            style={{
              color: isFromTeam ? "var(--tx-secondary)" : "var(--bz-on-warm)",
            }}
          >
            {pinned && (
              <Pin aria-label="Pinned" role="img" className="w-3 h-3" />
            )}
            {formatTime(message.createdAt)}
            {!isFromTeam && <DeliveryStatus message={message} />}
          </p>
        </div>

        {onTogglePin && !message.id.startsWith("local-") && !failed && (
          <button
            type="button"
            data-testid="portal-message-pin"
            aria-label={pinned ? "Unpin message" : "Pin message"}
            aria-pressed={pinned}
            onClick={() => onTogglePin(message)}
            className="mt-1 inline-flex items-center gap-1 text-xs opacity-60 md:opacity-0 md:group-hover:opacity-100 focus-visible:opacity-100 transition-opacity"
            style={{ color: "var(--tx-secondary)" }}
          >
            {/* Text glyph, not an icon: the bubble's only svg stays the tick. */}
            <span aria-hidden="true">📌</span>
            {pinned ? "Unpin" : "Pin"}
          </button>
        )}

        {failed && (
          <button
            type="button"
            onClick={() => onRetry(message)}
            className="mt-1 text-xs underline underline-offset-2"
            style={{ color: "var(--bz-copper-text)" }}
          >
            Not sent · Tap to retry
          </button>
        )}
      </div>
    </div>
  );
}
