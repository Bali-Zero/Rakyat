"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ThreadList } from "@/components/omnichannel/ThreadList";
import { ThreadView } from "@/components/omnichannel/ThreadView";
import { CRMPanel } from "@/components/omnichannel/CRMPanel";
import type {
  CRMContext,
  Thread,
  ThreadFilter,
  ThreadMessage,
} from "@/lib/api/omnichannel/omnichannel.types";
import { api } from "@/lib/api";
import { logger } from "@/lib/logger";

interface FailedSend {
  content: string;
  isNote: boolean;
  channel?: string;
}

export default function OmnichannelPage() {
  // Thread list state
  const [threads, setThreads] = useState<Thread[]>([]);
  const [totalThreads, setTotalThreads] = useState(0);
  const [filters, setFilters] = useState<ThreadFilter>({
    limit: 50,
    offset: 0,
  });
  const [isLoadingThreads, setIsLoadingThreads] = useState(true);

  // Selected thread state
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedThread, setSelectedThread] = useState<Thread | null>(null);
  const [messages, setMessages] = useState<ThreadMessage[]>([]);
  const [isLoadingMessages, setIsLoadingMessages] = useState(false);

  // CRM context
  const [crmContext, setCrmContext] = useState<CRMContext | null>(null);
  const [isLoadingContext, setIsLoadingContext] = useState(false);

  // A send that failed, kept per thread so its text can come back
  const [failedSends, setFailedSends] = useState<Record<string, FailedSend>>(
    {},
  );

  // Panel visibility
  const [showCRM, setShowCRM] = useState(true);

  // Current user
  const userProfile = api.getUserProfile();
  const currentUserEmail = userProfile?.email || "";

  // Late answers must not reach the screen: the selected id and one counter
  // per fetch kind tell a response whether it is still the one wanted.
  const selectedIdRef = useRef<string | null>(null);
  const threadsRequestRef = useRef(0);
  const messagesRequestRef = useRef(0);
  const contextRequestRef = useRef(0);

  // Fetch threads (only the latest call writes)
  const fetchThreads = useCallback(async () => {
    const requestId = ++threadsRequestRef.current;
    setIsLoadingThreads(true);
    try {
      const data = await api.request<{
        threads: Thread[];
        total: number;
      }>(`/api/omnichannel/threads?${buildQueryString(filters)}`);
      if (requestId !== threadsRequestRef.current) return;
      setThreads(data.threads);
      setTotalThreads(data.total);
    } catch (err) {
      if (requestId !== threadsRequestRef.current) return;
      logger.error("Failed to fetch threads", {}, err as Error);
    } finally {
      if (requestId === threadsRequestRef.current) {
        setIsLoadingThreads(false);
      }
    }
  }, [filters]);

  // Fetch thread detail (only for the selected thread, only the latest call)
  const fetchThread = useCallback(async (threadId: string) => {
    if (selectedIdRef.current !== threadId) return;
    const requestId = ++messagesRequestRef.current;
    const isCurrent = () =>
      selectedIdRef.current === threadId &&
      requestId === messagesRequestRef.current;
    setIsLoadingMessages(true);
    try {
      const data = await api.request<{
        thread: Thread;
        messages: ThreadMessage[];
      }>(`/api/omnichannel/threads/${threadId}?message_limit=100`);
      if (!isCurrent()) return;
      setSelectedThread(data.thread);
      setMessages(data.messages);
    } catch (err) {
      if (!isCurrent()) return;
      logger.error("Failed to fetch thread", {}, err as Error);
    } finally {
      if (isCurrent()) setIsLoadingMessages(false);
    }
  }, []);

  // Fetch CRM context (only for the selected thread, only the latest call)
  const fetchContext = useCallback(async (threadId: string) => {
    if (selectedIdRef.current !== threadId) return;
    const requestId = ++contextRequestRef.current;
    const isCurrent = () =>
      selectedIdRef.current === threadId &&
      requestId === contextRequestRef.current;
    setIsLoadingContext(true);
    try {
      const data = await api.request<CRMContext>(
        `/api/omnichannel/threads/${threadId}/context`,
      );
      if (!isCurrent()) return;
      setCrmContext(data);
    } catch (err) {
      if (!isCurrent()) return;
      logger.error("Failed to fetch context", {}, err as Error);
    } finally {
      if (isCurrent()) setIsLoadingContext(false);
    }
  }, []);

  // Select a thread: drop the previous thread's view first, so a failed fetch
  // of the new one never shows the old conversation.
  const handleSelect = useCallback((id: string) => {
    if (selectedIdRef.current === id) return;
    selectedIdRef.current = id;
    setSelectedThread(null);
    setMessages([]);
    setCrmContext(null);
    setSelectedId(id);
  }, []);

  // The thread on screen: loaded, and the one that is selected
  const onScreenId =
    selectedThread && String(selectedThread.id) === selectedId
      ? selectedId
      : null;

  // Post-action refreshes must use the filters as they are NOW, not as they
  // were when the action started.
  const fetchThreadsRef = useRef(fetchThreads);
  useEffect(() => {
    fetchThreadsRef.current = fetchThreads;
  }, [fetchThreads]);

  // Load threads on mount and filter change
  useEffect(() => {
    fetchThreads();
  }, [fetchThreads]);

  // Load thread detail on selection
  useEffect(() => {
    if (selectedId) {
      fetchThread(selectedId);
      fetchContext(selectedId);
    }
  }, [selectedId, fetchThread, fetchContext]);

  const handleRestored = useCallback((threadId: string) => {
    setFailedSends((prev) => {
      if (!(threadId in prev)) return prev;
      const { [threadId]: _restored, ...rest } = prev;
      return rest;
    });
  }, []);

  const hasOffScreenFailure = Object.keys(failedSends).some(
    (id) => id !== onScreenId,
  );

  // Handlers
  const handleFilterChange = useCallback((partial: Partial<ThreadFilter>) => {
    setFilters((prev) => ({ ...prev, ...partial, offset: 0 }));
  }, []);

  const handleSendMessage = useCallback(
    async (
      content: string,
      opts: { channel?: string; isNote?: boolean },
    ): Promise<boolean> => {
      if (!onScreenId) {
        logger.warn("Send skipped: no loaded thread on screen", {
          itemId: selectedId ?? undefined,
        });
        return false;
      }
      try {
        await api.request(`/api/omnichannel/threads/${onScreenId}/messages`, {
          method: "POST",
          body: JSON.stringify({
            content,
            channel: opts.channel,
            is_internal_note: opts.isNote ?? false,
          }),
        });
      } catch (err) {
        logger.error("Failed to send message", {}, err as Error);
        setFailedSends((prev) => ({
          ...prev,
          [onScreenId]: {
            content,
            isNote: opts.isNote ?? false,
            channel: opts.channel,
          },
        }));
        return false;
      }
      // The message is sent: the composer is free now; the refresh goes on
      // without blocking it, and a failed refresh does not undo the send.
      setFailedSends((prev) => {
        if (!(onScreenId in prev)) return prev;
        const { [onScreenId]: _sent, ...rest } = prev;
        return rest;
      });
      void (async () => {
        try {
          // Refresh messages
          await fetchThread(onScreenId);
          // Refresh thread list (preview/activity changed)
          await fetchThreadsRef.current();
        } catch (err) {
          logger.error("Failed to refresh after send", {}, err as Error);
        }
      })();
      return true;
    },
    [onScreenId, selectedId, fetchThread],
  );

  const handleUpdateThread = useCallback(
    async (update: { status?: string; priority?: string }) => {
      if (!onScreenId) {
        logger.warn("Update skipped: no loaded thread on screen", {
          itemId: selectedId ?? undefined,
        });
        return;
      }
      try {
        await api.request(`/api/omnichannel/threads/${onScreenId}`, {
          method: "PATCH",
          body: JSON.stringify(update),
        });
        await fetchThread(onScreenId);
        await fetchThreadsRef.current();
      } catch (err) {
        logger.error("Failed to update thread", {}, err as Error);
      }
    },
    [onScreenId, selectedId, fetchThread],
  );

  const handleAssign = useCallback(
    async (email: string) => {
      if (!onScreenId) {
        logger.warn("Assign skipped: no loaded thread on screen", {
          itemId: selectedId ?? undefined,
        });
        return;
      }
      try {
        await api.request(`/api/omnichannel/threads/${onScreenId}/assign`, {
          method: "POST",
          body: JSON.stringify({ assignee: email }),
        });
        await fetchThread(onScreenId);
        await fetchThreadsRef.current();
      } catch (err) {
        logger.error("Failed to assign thread", {}, err as Error);
      }
    },
    [onScreenId, selectedId, fetchThread],
  );

  return (
    <div className="h-[calc(100vh-8rem)] -m-4 md:-m-6 lg:-m-8 flex">
      {/* Pane A: Thread List */}
      <div className="w-96 border-r border-[var(--border)] bg-[var(--background)] flex flex-col flex-shrink-0">
        <ThreadList
          threads={threads}
          selectedId={selectedId}
          onSelect={handleSelect}
          onFilterChange={handleFilterChange}
          currentUserEmail={currentUserEmail}
        />
      </div>

      {/* Pane B: Thread View */}
      <div className="flex-1 flex flex-col min-w-0">
        {hasOffScreenFailure && (
          <p
            role="alert"
            className="px-4 py-2 text-xs text-red-500 border-b border-[var(--border)]"
          >
            A message was not sent. Open its conversation: the text is back in
            the composer.
          </p>
        )}
        {isLoadingMessages && selectedId && !onScreenId ? (
          <div className="flex-1 flex items-center justify-center text-[var(--foreground-muted)]">
            Loading...
          </div>
        ) : (
          <ThreadView
            key={selectedThread?.id ?? "none"}
            thread={selectedThread}
            messages={messages}
            onSendMessage={handleSendMessage}
            onUpdateThread={handleUpdateThread}
            restore={onScreenId ? (failedSends[onScreenId] ?? null) : null}
            onRestored={handleRestored}
          />
        )}
      </div>

      {/* Pane C: CRM Panel (collapsible) */}
      {showCRM && (
        <div className="w-80 border-l border-[var(--border)] bg-[var(--background)] flex-shrink-0 hidden xl:flex flex-col">
          <div className="flex items-center justify-between px-4 py-3 border-b border-[var(--border)]">
            <h4 className="text-xs font-semibold text-[var(--foreground-muted)] uppercase tracking-wider">
              Intelligence
            </h4>
            <button
              type="button"
              onClick={() => setShowCRM(false)}
              className="text-xs text-[var(--foreground-muted)] hover:text-[var(--foreground)]"
            >
              Hide
            </button>
          </div>
          <CRMPanel
            thread={selectedThread}
            context={crmContext}
            isLoading={isLoadingContext}
            onAssign={handleAssign}
          />
        </div>
      )}

      {/* Show CRM toggle (when hidden) */}
      {!showCRM && (
        <button
          type="button"
          onClick={() => setShowCRM(true)}
          className="absolute right-2 top-2 text-xs px-2 py-1 rounded bg-[var(--background-secondary)] text-[var(--foreground-muted)] hover:text-[var(--foreground)] hidden xl:block"
        >
          Show Panel
        </button>
      )}
    </div>
  );
}

function buildQueryString(filters: ThreadFilter): string {
  const params = new URLSearchParams();
  if (filters.status) params.set("status", filters.status);
  if (filters.priority) params.set("priority", filters.priority);
  if (filters.assigned_to) params.set("assigned_to", filters.assigned_to);
  if (filters.channel) params.set("channel", filters.channel);
  if (filters.search) params.set("search", filters.search);
  params.set("limit", String(filters.limit ?? 50));
  params.set("offset", String(filters.offset ?? 0));
  return params.toString();
}
