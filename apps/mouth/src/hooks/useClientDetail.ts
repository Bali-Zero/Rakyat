"use client";

import { useCallback } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { parseClientLeadsTo } from "@/lib/types/client-leads-to";
import type {
  Client,
  ClientCompanyLink,
  ClientProfile,
  Interaction,
  DocumentCategory,
  TaxCompanyPilotMap,
} from "@/lib/api/crm/crm.types";

export const clientDetailQueryKey = (clientId: string | number) =>
  ["client", String(clientId)] as const;

// Shared by the timeline query and its invalidation, so the key that is
// refreshed is always the key that is read.
export const clientTimelineQueryKey = (clientId: string | number) =>
  ["client", String(clientId), "timeline"] as const;

export const clientLeadsToQueryKey = (clientId: string | number) =>
  ["client", String(clientId), "leads-to"] as const;

export function buildBusinessStorySearchTerms(
  clientName: string,
  companyLinks: ClientCompanyLink[] | undefined,
): string[] {
  const normalizedClientName = clientName.trim();
  const companyNames =
    companyLinks
      ?.map((link) => link.company_name.trim())
      .filter((companyName) => companyName.length > 0) ?? [];
  /* A client with no linked company searches for THEMSELVES and nothing
     else. This used to append the two curated pilot
     keys of the standalone /clients/tax-pilot demo, which are real client
     companies, not placeholders. So opening any unlinked client's page
     fired
       GET /api/crm/intelligence/evidence-dossiers?company=<this client>
           &company=<real company A>&company=<real company B>
     naming two unrelated clients' companies in a URL, an access log and
     whatever analytics observes them (portal audit finding F-06). Nothing
     was ever displayed from it: BusinessStoryPanel filters the response
     down to maps matching THIS client's own name or companies, which for
     an unlinked client is always empty. The fallback bought no UI and
     leaked two names on every such page view. */
  const rawTerms = [normalizedClientName, ...companyNames].filter(
    (term) => term.length > 0,
  );

  const seen = new Set<string>();
  return rawTerms.filter((term) => {
    const key = term.toLowerCase();
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/**
 * Fetches the full client profile (client, family, documents, practices,
 * expiry_alerts, company_links, stats) with React Query caching.
 */
/**
 * The profile query's key, fetcher and freshness in one place, so the hook and
 * the early prefetch the workspace layout starts (clients/[id]/prefetch.ts)
 * read and write the SAME cache entry.
 */
export const clientDetailQueryOptions = (clientId: string | number) => ({
  queryKey: clientDetailQueryKey(clientId),
  queryFn: () => api.crm.getClientProfile(Number(clientId)),
  staleTime: 2 * 60 * 1000,
});

export function useClientDetail(clientId: string | number) {
  return useQuery<ClientProfile>({
    ...clientDetailQueryOptions(clientId),
    // Keep watching a real backlog at lower frequency. Legacy pending scans have no timer.
    refetchInterval: (query) => {
      const active = query.state.data?.documents?.filter(
        (doc) => doc.permit_reading,
      );
      if (!active?.length) return false;
      return active.every((doc) => doc.permit_delayed) ? 60_000 : 4000;
    },
    refetchOnWindowFocus: true,
    enabled: !!clientId && Number(clientId) > 0,
  });
}

/**
 * Fetches the client timeline (interactions) with React Query caching.
 * Kept separate from the profile so it can be invalidated independently.
 */
export const clientTimelineQueryOptions = (clientId: string | number) => ({
  queryKey: clientTimelineQueryKey(clientId),
  queryFn: () => api.crm.getClientTimeline(Number(clientId), 50),
  staleTime: 2 * 60 * 1000,
});

export function useClientTimeline(clientId: string | number) {
  return useQuery<Interaction[]>({
    ...clientTimelineQueryOptions(clientId),
    refetchOnWindowFocus: true,
    enabled: !!clientId && Number(clientId) > 0,
  });
}

/**
 * Fetches document categories (static reference data).
 * Long staleTime since categories rarely change.
 */
export const documentCategoriesQueryOptions = () => ({
  queryKey: ["document-categories"] as const,
  queryFn: () => api.crm.getDocumentCategories(),
  staleTime: 10 * 60 * 1000,
});

export function useDocumentCategories() {
  return useQuery<DocumentCategory[]>({
    ...documentCategoriesQueryOptions(),
    refetchOnWindowFocus: false,
  });
}

export function useClientBusinessStory(
  clientId: string | number,
  clientName: string,
  companyLinks: ClientCompanyLink[] | undefined,
) {
  const searchTerms = buildBusinessStorySearchTerms(clientName, companyLinks);

  return useQuery<TaxCompanyPilotMap[]>({
    queryKey: ["client", String(clientId), "business-story", searchTerms],
    queryFn: () =>
      api.crm.getEvidenceDossiers({
        companies: searchTerms,
        limit: Math.max(searchTerms.length, 2),
      }),
    staleTime: 2 * 60 * 1000,
    refetchOnWindowFocus: false,
    enabled: !!clientId && Number(clientId) > 0 && searchTerms.length > 0,
  });
}

export function useClientLeadsTo(clientId: string | number) {
  return useQuery({
    queryKey: clientLeadsToQueryKey(clientId),
    queryFn: async () =>
      parseClientLeadsTo(
        await api.get<unknown>(
          `/api/crm/practices/leads-to/by-client/${clientId}`,
        ),
      ),
    staleTime: 2 * 60 * 1000,
    refetchOnWindowFocus: false,
    retry: false,
    enabled: Number(clientId) > 0,
  });
}

/**
 * Returns a function that invalidates the client profile, timeline and services queries,
 * refetching them even when they are currently inactive.
 */
export function useInvalidateClient(clientId?: string | number | null) {
  const queryClient = useQueryClient();
  return useCallback(() => {
    if (!clientId || Number(clientId) <= 0) {
      return Promise.resolve();
    }
    return Promise.all([
      queryClient.invalidateQueries({
        queryKey: clientDetailQueryKey(clientId),
        exact: true,
        refetchType: "all",
      }),
      queryClient.invalidateQueries({
        queryKey: clientTimelineQueryKey(clientId),
        exact: true,
        refetchType: "all",
      }),
      queryClient.invalidateQueries({
        queryKey: clientLeadsToQueryKey(clientId),
        exact: true,
        refetchType: "all",
      }),
    ]).then(() => undefined);
  }, [queryClient, clientId]);
}

/**
 * Invalidates ONLY the client profile query. The card's WitaClock calls it
 * when the browser's WITA day has moved past the payload's `as_of`, so the
 * next payload carries the new day.
 */
export function useInvalidateClientProfile(clientId?: string | number | null) {
  const queryClient = useQueryClient();
  return () => {
    if (!clientId || Number(clientId) <= 0) return Promise.resolve();
    return queryClient.invalidateQueries({
      queryKey: clientDetailQueryKey(clientId),
      exact: true,
      refetchType: "all",
    });
  };
}

export function useSetClientCache(clientId: string | number) {
  const queryClient = useQueryClient();
  return (client: Client) =>
    queryClient.setQueryData<ClientProfile>(
      clientDetailQueryKey(clientId),
      (profile) => (profile ? { ...profile, client } : profile),
    );
}
