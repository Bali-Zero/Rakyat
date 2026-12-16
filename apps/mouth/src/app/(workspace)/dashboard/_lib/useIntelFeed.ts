import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { DashboardNewsArticle } from "../DashboardNewsCarousel";

// ── Intel feed (latest 6 published articles) ──────────────

/**
 * The intel-feed query as one value, read by both `useIntelFeed` and the
 * workspace layout's early start (`../prefetch.ts`), so the early request and
 * the page's useQuery land on the same cache entry.
 */
export function intelFeedQueryOptions(identity: string) {
  return {
    queryKey: ["intel-feed", identity] as const,
    queryFn: async (): Promise<DashboardNewsArticle[]> => {
      const data = await api.blog.listArticles(6, 0);
      return ((data.articles ?? []) as DashboardNewsArticle[]).slice(0, 6);
    },
    staleTime: 5 * 60_000,
  };
}

export function useIntelFeed(identity: string) {
  return useQuery<DashboardNewsArticle[]>({
    ...intelFeedQueryOptions(identity),
    refetchInterval: 10 * 60_000,
    enabled: Boolean(identity),
  });
}
