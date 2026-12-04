import { renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { useReuseProposalsToConfirm } from "./useReuseProposalsToConfirm";
const mocks = vi.hoisted(() => ({ getProposals: vi.fn(), profile: vi.fn() }));
vi.mock("@/lib/api", () => ({
  api: {
    getUserProfile: mocks.profile,
    crm: { getReuseProposalsToConfirm: mocks.getProposals },
  },
}));
describe("useReuseProposalsToConfirm", () => {
  it.each([
    [{ id: "Zz User" }, "Zz User"],
    [null, "cookie-session"],
  ])("uses profile %s and configures the query", async (profile, identity) => {
    mocks.profile.mockReturnValue(profile);
    mocks.getProposals
      .mockReset()
      .mockResolvedValue({ practices: [], total_proposals: 0 });
    const client = new QueryClient();
    const { result, unmount } = renderHook(() => useReuseProposalsToConfirm(), {
      wrapper: ({ children }) => (
        <QueryClientProvider client={client}>{children}</QueryClientProvider>
      ),
    });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(mocks.getProposals).toHaveBeenCalledExactlyOnceWith();
    const query = client
      .getQueryCache()
      .find({ queryKey: ["crm", "reuse-proposals-to-confirm", identity] });
    expect(query).toBeDefined();
    const options = query?.observers[0].options;
    expect(options?.refetchInterval).toBe(30_000);
    expect(options?.refetchIntervalInBackground).toBe(false);
    expect(options?.refetchOnWindowFocus).toBe("always");
    expect(options?.refetchOnMount).toBe(true);
    expect(options?.staleTime).toBe(15_000);
    expect(options?.gcTime).toBe(0);
    expect(options?.retry).toBe(false);
    unmount();
    client.clear();
  });
});
