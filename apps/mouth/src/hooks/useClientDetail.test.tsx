import type { ReactNode } from "react";
import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "@/lib/api";
import {
  buildBusinessStorySearchTerms,
  clientDetailQueryKey,
  useInvalidateClient,
  useSetClientCache,
  clientTimelineQueryKey,
  useClientLeadsTo,
} from "./useClientDetail";
import type {
  Client,
  ClientCompanyLink,
  ClientProfile,
} from "@/lib/api/crm/crm.types";

vi.mock("@/lib/api", () => ({ api: { get: vi.fn() } }));

const leadsToAnswer = () => ({
  practices: [
    {
      id: 1,
      type: { code: null, name: "Zz type" },
      completed: false,
      company: null,
      unanswered: 1,
      suggested: 1,
    },
  ],
  rows: [
    {
      company: { id: 2, name: "Zz company" },
      to: { key: "zz", label: "Zz service" },
      reason: null,
      earliest: null,
      one_per: "case",
      period: null,
      state: "missing",
      from: [{ practice_id: 1, type_name: "Zz type", link_id: 2 }],
      has: [],
    },
  ],
});

describe("useClientLeadsTo", () => {
  beforeEach(() => vi.mocked(api.get).mockReset());

  it("fetches and parses the documented answer for client 7", async () => {
    const answer = leadsToAnswer();
    vi.mocked(api.get).mockResolvedValue(answer);
    const { result } = renderHook(() => useClientLeadsTo(7), {
      wrapper: wrapperFor(new QueryClient()),
    });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(api.get).toHaveBeenCalledTimes(1);
    expect(api.get).toHaveBeenCalledWith(
      "/api/crm/practices/leads-to/by-client/7",
    );
    expect(result.current.data).toEqual(answer);
  });

  it("registers the read under the client's key with retries off", async () => {
    vi.mocked(api.get).mockResolvedValue(leadsToAnswer());
    const client = new QueryClient();
    const { result } = renderHook(() => useClientLeadsTo(7), {
      wrapper: wrapperFor(client),
    });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    const query = client
      .getQueryCache()
      .find({ queryKey: ["client", "7", "leads-to"] });
    expect(query).toBeDefined();
    expect(query?.options.retry).toBe(false);
  });
  it("reuses a fresh answer on a second mount", async () => {
    const answer = leadsToAnswer();
    vi.mocked(api.get).mockResolvedValue(answer);
    const wrapper = wrapperFor(new QueryClient());
    const first = renderHook(() => useClientLeadsTo(7), { wrapper });
    await waitFor(() => expect(first.result.current.isSuccess).toBe(true));
    first.unmount();
    const second = renderHook(() => useClientLeadsTo(7), { wrapper });
    await waitFor(() => expect(second.result.current.isSuccess).toBe(true));
    expect(second.result.current.data).toEqual(answer);
    expect(api.get).toHaveBeenCalledTimes(1);
  });
  it("returns null for an invalid answer", async () => {
    const answer = leadsToAnswer();
    answer.rows[0].state = "done";
    vi.mocked(api.get).mockResolvedValue(answer);
    const { result } = renderHook(() => useClientLeadsTo(7), {
      wrapper: wrapperFor(new QueryClient()),
    });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data).toBeNull();
  });

  it.each([0, "0"])("does not request client id %s", async (id) => {
    const { result } = renderHook(() => useClientLeadsTo(id), {
      wrapper: wrapperFor(new QueryClient()),
    });
    await act(async () => {});
    expect(result.current.fetchStatus).toBe("idle");
    expect(api.get).not.toHaveBeenCalled();
  });
});

const makeClient = (status: Client["status"]): Client => ({
  id: 7,
  uuid: "synthetic-client-7",
  full_name: "Synthetic Cache Client",
  email: "synthetic.cache@example.test",
  status,
  client_type: "individual",
  created_at: "2026-07-27T00:00:00Z",
  updated_at: "2026-07-27T00:00:00Z",
});

const makeProfile = (status: Client["status"]): ClientProfile => ({
  client: makeClient(status),
  family_members: [],
  documents: [],
  expiry_alerts: [],
  practices: [],
  company_links: [],
  stats: {
    family_count: 0,
    documents_count: 0,
    practices_count: 0,
    expired_count: 0,
    red_alerts: 0,
    yellow_alerts: 0,
  },
});

const wrapperFor =
  (queryClient: QueryClient) =>
  ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );

describe("buildBusinessStorySearchTerms", () => {
  it("starts from the person and deduplicates linked company names", () => {
    const links: ClientCompanyLink[] = [
      {
        link_id: 1,
        company_id: 10,
        company_name: "Bimala Investments Bali PT",
        company_type: "PT PMA",
        role: "Shareholder",
        is_primary: true,
        status: "active",
      },
      {
        link_id: 2,
        company_id: 10,
        company_name: "  Bimala Investments Bali PT  ",
        company_type: "PT PMA",
        role: "Director",
        is_primary: false,
        status: "active",
      },
    ];

    expect(buildBusinessStorySearchTerms("Wefize Cej Cejuliv", links)).toEqual([
      "Wefize Cej Cejuliv",
      "Bimala Investments Bali PT",
    ]);
  });

  it("names only the client when no company is linked", () => {
    /* GUILT for portal audit F-06: the term list used to fall back to the
       two tax-pilot keys, which are REAL client companies — so viewing an
       unlinked client emitted two unrelated clients' company names into
       the evidence-dossiers query string. */
    expect(buildBusinessStorySearchTerms("Vabav Xukaqecox", [])).toEqual([
      "Vabav Xukaqecox",
    ]);
  });
});

describe("client detail cache transitions", () => {
  it("patches the client immediately while preserving the rest of the profile", () => {
    const queryClient = new QueryClient();
    const queryKey = clientDetailQueryKey(7);
    const activeProfile = makeProfile("active");
    queryClient.setQueryData(queryKey, activeProfile);

    const { result } = renderHook(() => useSetClientCache(7), {
      wrapper: wrapperFor(queryClient),
    });

    act(() => {
      result.current(makeClient("inactive"));
    });

    expect(queryClient.getQueryData<ClientProfile>(queryKey)).toEqual({
      ...activeProfile,
      client: makeClient("inactive"),
    });
  });

  it("refetches the exact client detail query even while it is inactive", async () => {
    const queryClient = new QueryClient();
    const queryKey = clientDetailQueryKey(7);
    const refreshedProfile = {
      ...makeProfile("active"),
      practices: [{ id: 71 }],
      stats: {
        ...makeProfile("active").stats,
        practices_count: 1,
      },
    } as ClientProfile;
    const refetchProfile = vi.fn().mockResolvedValue(refreshedProfile);
    queryClient.setQueryDefaults(queryKey, { queryFn: refetchProfile });
    queryClient.setQueryData(queryKey, makeProfile("active"));

    const { result } = renderHook(() => useInvalidateClient(7), {
      wrapper: wrapperFor(queryClient),
    });

    await act(async () => {
      await result.current();
    });

    expect(refetchProfile).toHaveBeenCalledTimes(1);
    expect(queryClient.getQueryData<ClientProfile>(queryKey)).toEqual(
      refreshedProfile,
    );
  });

  it("invalidates the profile and timeline without touching other client caches", async () => {
    const queryClient = new QueryClient();
    const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries");
    const profileKey = clientDetailQueryKey(7);
    const timelineKey = clientTimelineQueryKey(7);
    const businessStoryKey = [
      "client",
      "7",
      "business-story",
      ["Synthetic Cache Client"],
    ] as const;
    const otherClientKey = clientDetailQueryKey(8);
    const otherClientTimelineKey = clientTimelineQueryKey(8);

    queryClient.setQueryData(profileKey, makeProfile("active"));
    queryClient.setQueryData(timelineKey, []);
    queryClient.setQueryData(businessStoryKey, []);
    queryClient.setQueryData(otherClientKey, makeProfile("active"));
    queryClient.setQueryData(otherClientTimelineKey, []);

    const { result } = renderHook(() => useInvalidateClient(7), {
      wrapper: wrapperFor(queryClient),
    });

    await act(async () => {
      await result.current();
    });

    expect(invalidateSpy).toHaveBeenCalledWith({
      queryKey: profileKey,
      exact: true,
      refetchType: "all",
    });
    expect(invalidateSpy).toHaveBeenCalledWith({
      queryKey: timelineKey,
      exact: true,
      refetchType: "all",
    });
    expect(invalidateSpy).not.toHaveBeenCalledWith({
      queryKey: businessStoryKey,
      exact: true,
      refetchType: "all",
    });
    expect(invalidateSpy).not.toHaveBeenCalledWith({
      queryKey: otherClientKey,
      exact: true,
      refetchType: "all",
    });
    expect(invalidateSpy).not.toHaveBeenCalledWith({
      queryKey: otherClientTimelineKey,
      exact: true,
      refetchType: "all",
    });
  });

  it.each([0, Number.NaN, undefined])(
    "does not invalidate an invalid client id %s",
    async (clientId) => {
      const queryClient = new QueryClient();
      const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries");
      const { result } = renderHook(() => useInvalidateClient(clientId), {
        wrapper: wrapperFor(queryClient),
      });

      await act(async () => {
        await result.current();
      });

      expect(invalidateSpy).not.toHaveBeenCalled();
      expect(queryClient.getQueryData(clientDetailQueryKey(0))).toBeUndefined();
    },
  );
});
