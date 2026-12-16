import type { ReactNode } from "react";
import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { QueryProvider } from "@/components/providers/QueryProvider";
import { api } from "@/lib/api";
import {
  buildBusinessStorySearchTerms,
  clientDetailQueryKey,
  clientLeadsToQueryKey,
  useInvalidateClientProfile,
  useInvalidateClient,
  useSetClientCache,
  clientTimelineQueryKey,
  useClientLeadsTo,
  useClientDetail,
} from "./useClientDetail";
import type {
  Client,
  ClientCompanyLink,
  ClientProfile,
} from "@/lib/api/crm/crm.types";

vi.mock("@/lib/api", () => ({
  api: { get: vi.fn(), crm: { getClientProfile: vi.fn() } },
}));

it("slows down for queued work and stops on the indexed result", async () => {
  vi.useFakeTimers();
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const getProfile = vi.mocked(api.crm.getClientProfile);
  const pending = {
    documents: [{ ocr_status: "pending", permit_reading: true }],
  } as ClientProfile;
  const settled = {
    documents: [
      { ocr_status: "pending" },
      { permit_code: "D12", permit_reading: false },
    ],
  } as ClientProfile;
  const delayed = {
    documents: [{ permit_reading: true, permit_delayed: true }],
  } as ClientProfile;
  getProfile
    .mockResolvedValueOnce(pending)
    .mockResolvedValueOnce(delayed)
    .mockResolvedValue(settled);
  const view = renderHook(() => useClientDetail(7), {
    wrapper: ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={cache}>{children}</QueryClientProvider>
    ),
  });
  try {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(100);
    });
    expect(getProfile).toHaveBeenCalledTimes(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(4100);
    });
    expect(view.result.current.data?.documents[0].permit_delayed).toBe(true);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(59_000);
    });
    expect(getProfile).toHaveBeenCalledTimes(2);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1100);
    });
    expect(view.result.current.data?.documents[1].permit_code).toBe("D12");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(16000);
    });
    expect(getProfile).toHaveBeenCalledTimes(3);
  } finally {
    view.unmount();
    cache.clear();
    vi.useRealTimers();
  }
});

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
      covered_periods: [],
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
    expect(clientLeadsToQueryKey(7)).toEqual(["client", "7", "leads-to"]);
    expect(clientLeadsToQueryKey("7")).toEqual(["client", "7", "leads-to"]);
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
  it("keeps an answer fresh for 60 seconds and refetches after 121 seconds", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    try {
      vi.setSystemTime(new Date("2026-01-01T00:00:00Z"));
      vi.mocked(api.get).mockResolvedValue(leadsToAnswer());
      const wrapper = wrapperFor(new QueryClient());
      const first = renderHook(() => useClientLeadsTo(7), { wrapper });
      await waitFor(() => expect(first.result.current.isSuccess).toBe(true));
      first.unmount();
      vi.setSystemTime(new Date("2026-01-01T00:01:00Z"));
      const second = renderHook(() => useClientLeadsTo(7), { wrapper });
      expect(api.get).toHaveBeenCalledTimes(1);
      second.unmount();
      vi.setSystemTime(new Date("2026-01-01T00:02:01Z"));
      const third = renderHook(() => useClientLeadsTo(7), { wrapper });
      await waitFor(() => expect(api.get).toHaveBeenCalledTimes(2));
      third.unmount();
    } finally {
      vi.useRealTimers();
    }
  });

  it("does not refetch a stale answer on a second mount under QueryProvider", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    try {
      vi.setSystemTime(new Date("2026-01-01T00:00:00Z"));
      vi.mocked(api.get).mockResolvedValue(leadsToAnswer());
      const first = renderHook(() => useClientLeadsTo(98765), {
        wrapper: QueryProvider,
      });
      await waitFor(() => expect(first.result.current.isSuccess).toBe(true));
      first.unmount();
      vi.setSystemTime(new Date("2026-01-01T00:02:01Z"));
      const second = renderHook(() => useClientLeadsTo(98765), {
        wrapper: QueryProvider,
      });
      await act(async () => {});
      expect(second.result.current.isSuccess).toBe(true);
      expect(api.get).toHaveBeenCalledTimes(1);
      second.unmount();
    } finally {
      vi.useRealTimers();
    }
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

  it.each([0, "0", -1, Number.NaN, "abc"])(
    "does not request client id %s",
    async (id) => {
      const { result } = renderHook(() => useClientLeadsTo(id), {
        wrapper: wrapperFor(new QueryClient()),
      });
      await act(async () => {});
      expect(result.current.fetchStatus).toBe("idle");
      expect(api.get).not.toHaveBeenCalled();
    },
  );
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
        company_name: "zz-test-company",
        company_type: "PT PMA",
        role: "Shareholder",
        is_primary: true,
        status: "active",
      },
      {
        link_id: 2,
        company_id: 10,
        company_name: "  zz-test-company  ",
        company_type: "PT PMA",
        role: "Director",
        is_primary: false,
        status: "active",
      },
    ];

    expect(buildBusinessStorySearchTerms("Wefize Cej Cejuliv", links)).toEqual([
      "Wefize Cej Cejuliv",
      "zz-test-company",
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
  it("keeps the invalidator identity until the client id changes", () => {
    const { result, rerender } = renderHook(
      ({ id }) => useInvalidateClient(id),
      { initialProps: { id: 7 }, wrapper: wrapperFor(new QueryClient()) },
    );
    const first = result.current;
    rerender({ id: 7 });
    expect(result.current).toBe(first);
    rerender({ id: 8 });
    expect(result.current).not.toBe(first);
  });

  it("waits for the services refetch before settling", async () => {
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    let resolve!: (value: ReturnType<typeof leadsToAnswer>) => void;
    const held = new Promise<ReturnType<typeof leadsToAnswer>>((done) => {
      resolve = done;
    });
    const services = vi.fn(() => held);
    const other = vi.fn(async () => []);
    client.setQueryDefaults(clientDetailQueryKey(7), { queryFn: other });
    client.setQueryDefaults(clientTimelineQueryKey(7), { queryFn: other });
    client.setQueryDefaults(clientLeadsToQueryKey(7), { queryFn: services });
    for (const key of [
      clientDetailQueryKey(7),
      clientTimelineQueryKey(7),
      clientLeadsToQueryKey(7),
    ])
      client.setQueryData(key, []);
    const { result } = renderHook(() => useInvalidateClient(7), {
      wrapper: wrapperFor(client),
    });
    let settled = false;
    let pending: Promise<void> = Promise.resolve();
    act(() => {
      pending = result.current().then(() => {
        settled = true;
      });
    });
    // The two other reads have answered; only the services read is still out.
    await waitFor(() => expect(other).toHaveBeenCalledTimes(2));
    await act(async () => {
      await new Promise((done) => setTimeout(done, 20));
    });
    expect(services).toHaveBeenCalledTimes(1);
    expect(settled).toBe(false);
    await act(async () => {
      resolve(leadsToAnswer());
      await pending;
    });
    expect(settled).toBe(true);
  });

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
    // The seeded reads have no query function: with the default retries their
    // refetch keeps the refresh pending for seven seconds.
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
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

  it("invalidates only the exact client keys including services", async () => {
    const client = new QueryClient();
    const spy = vi.spyOn(client, "invalidateQueries");
    client.setQueryData(clientLeadsToQueryKey(8), leadsToAnswer());
    const { result } = renderHook(() => useInvalidateClient(7), {
      wrapper: wrapperFor(client),
    });
    await act(async () => {
      await result.current();
    });
    expect(spy).toHaveBeenCalledTimes(3);
    for (const queryKey of [
      clientDetailQueryKey(7),
      clientTimelineQueryKey(7),
      clientLeadsToQueryKey(7),
    ])
      expect(spy).toHaveBeenCalledWith({
        queryKey,
        exact: true,
        refetchType: "all",
      });
    expect(client.getQueryState(clientLeadsToQueryKey(8))?.isInvalidated).toBe(
      false,
    );
  });

  it("refetches inactive client services", async () => {
    const client = new QueryClient();
    const key = clientLeadsToQueryKey(7);
    const fetch = vi.fn().mockResolvedValue(leadsToAnswer());
    client.setQueryDefaults(key, { queryFn: fetch });
    client.setQueryData(key, leadsToAnswer());
    const { result } = renderHook(() => useInvalidateClient(7), {
      wrapper: wrapperFor(client),
    });
    await act(async () => {
      await result.current();
    });
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("profile-only invalidation leaves services untouched", async () => {
    const client = new QueryClient();
    client.setQueryData(clientLeadsToQueryKey(7), leadsToAnswer());
    const spy = vi.spyOn(client, "invalidateQueries");
    const { result } = renderHook(() => useInvalidateClientProfile(7), {
      wrapper: wrapperFor(client),
    });
    await act(async () => {
      await result.current();
    });
    expect(spy).toHaveBeenCalledTimes(1);
    expect(client.getQueryState(clientLeadsToQueryKey(7))?.isInvalidated).toBe(
      false,
    );
  });

  it.each([0, -1, Number.NaN, undefined])(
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
