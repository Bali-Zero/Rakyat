import type { ReactNode } from "react";
import { renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { getDashboardSummary, listArticles } = vi.hoisted(() => ({
  getDashboardSummary: vi.fn(),
  listArticles: vi.fn(),
}));
vi.mock("@/lib/api/dashboard/dashboard.api", () => ({
  dashboardApi: { getDashboardSummary },
}));
// Only the two reads in scope exist on this api: if the early start ever
// reached for a desk-picker or HR-session endpoint, it would throw here.
vi.mock("@/lib/api", () => ({ api: { blog: { listArticles } } }));
vi.mock("@/lib/logger");

import { dashboardQueryKey, useDashboardData } from "@/hooks/useDashboardData";
import { useIntelFeed } from "./_lib/useIntelFeed";
import {
  dashboardIdentity,
  isDashboardPath,
  prefetchDashboard,
} from "./prefetch";

const ID = "viewer@example.test";

const wrapperFor =
  (queryClient: QueryClient) =>
  ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );

const cachedKeys = (qc: QueryClient) =>
  qc
    .getQueryCache()
    .getAll()
    .map((q) => q.queryKey);

describe("isDashboardPath", () => {
  it("matches the dashboard page only", () => {
    expect(isDashboardPath("/dashboard")).toBe(true);
    expect(isDashboardPath("/dashboard/")).toBe(true);
    expect(isDashboardPath("/dashboard/settings")).toBe(false);
    expect(isDashboardPath("/dashboards")).toBe(false);
    expect(isDashboardPath("/clients")).toBe(false);
    expect(isDashboardPath("/clients/12714")).toBe(false);
    expect(isDashboardPath("/")).toBe(false);
    expect(isDashboardPath(null)).toBe(false);
    expect(isDashboardPath(undefined)).toBe(false);
  });
});

describe("dashboardIdentity", () => {
  it("normalises the profile email the way the page keys its queries", () => {
    expect(dashboardIdentity({ email: "  Viewer@Example.TEST " })).toBe(ID);
    expect(dashboardIdentity({ email: null })).toBe("");
    expect(dashboardIdentity(null)).toBe("");
  });
});

describe("prefetchDashboard", () => {
  beforeEach(() => {
    getDashboardSummary.mockReset().mockResolvedValue({ user: { email: ID } });
    listArticles.mockReset().mockResolvedValue({ articles: [] });
  });

  it("starts the summary and the intel feed at once, nothing else", () => {
    // The summary never resolves: the feed must not be chained behind it.
    getDashboardSummary.mockReturnValue(new Promise(() => {}));
    const qc = new QueryClient();
    prefetchDashboard(qc, ID);

    expect(getDashboardSummary).toHaveBeenCalledTimes(1);
    expect(listArticles).toHaveBeenCalledWith(6, 0);
    expect(cachedKeys(qc)).toEqual([
      ["dashboard", ID],
      ["intel-feed", ID],
    ]);
  });

  it("fills the exact entries the page's hooks read — one request each", async () => {
    const qc = new QueryClient();
    prefetchDashboard(qc, ID);
    const keysAfterPrefetch = cachedKeys(qc);

    const wrapper = wrapperFor(qc);
    const summary = renderHook(() => useDashboardData(ID), { wrapper });
    const feed = renderHook(() => useIntelFeed(ID), { wrapper });

    await waitFor(() => expect(summary.result.current.user.email).toBe(ID));
    await waitFor(() => expect(feed.result.current.data).toEqual([]));

    // Same keys (one source), no new entries, no second request.
    expect(cachedKeys(qc)).toEqual(keysAfterPrefetch);
    expect(keysAfterPrefetch[0]).toEqual(dashboardQueryKey(ID));
    expect(getDashboardSummary).toHaveBeenCalledTimes(1);
    expect(listArticles).toHaveBeenCalledTimes(1);
  });

  it("does not fire twice when called again", () => {
    const qc = new QueryClient();
    prefetchDashboard(qc, ID);
    prefetchDashboard(qc, ID);
    expect(getDashboardSummary).toHaveBeenCalledTimes(1);
    expect(listArticles).toHaveBeenCalledTimes(1);
  });

  it("starts nothing without an identity", () => {
    const qc = new QueryClient();
    prefetchDashboard(qc, "");
    expect(getDashboardSummary).not.toHaveBeenCalled();
    expect(listArticles).not.toHaveBeenCalled();
    expect(cachedKeys(qc)).toEqual([]);
  });
});
