import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";

/**
 * Query key factory for conversations
 */
export const conversationsKeys = {
  all: ["conversations"] as const,
  list: () => [...conversationsKeys.all, "list"] as const,
  stats: () => [...conversationsKeys.all, "stats"] as const,
  detail: (id: number) => [...conversationsKeys.all, "detail", id] as const,
};

/**
 * Hook for listing conversations with React Query
 */
export function useConversationsList(
  limit: number = 20,
  offset: number = 0,
  // Defaults to true so every existing caller keeps its current behaviour.
  // `/chat` passes the visitor's auth state: this endpoint is authenticated,
  // and firing it while logged out earns a 401 on every anonymous pageview
  // of a PUBLIC page — see the comment at the call site in `useChatPage.ts`.
  enabled: boolean = true,
) {
  return useQuery({
    queryKey: [...conversationsKeys.list(), limit, offset],
    queryFn: () => api.listConversations(limit, offset),
    staleTime: 1000 * 30, // 30 seconds
    select: (data) => data.conversations,
    enabled,
  });
}

/**
 * Combined hook with local state for current conversation selection
 * Maintains backward compatibility with the original API
 */
export function useConversations(enabled: boolean = true) {
  const [currentConversationId, setCurrentConversationId] = useState<
    number | null
  >(null);

  const {
    data: conversations = [],
    isLoading,
    refetch: loadConversationList,
  } = useConversationsList(20, 0, enabled);

  return {
    conversations,
    isLoading,
    currentConversationId,
    setCurrentConversationId,
    loadConversationList,
  };
}
