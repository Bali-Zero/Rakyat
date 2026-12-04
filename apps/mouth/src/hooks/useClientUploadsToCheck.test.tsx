import { renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { useClientUploadsToCheck } from "./useClientUploadsToCheck";
const mocks = vi.hoisted(() => ({ getUploads: vi.fn() }));
vi.mock("@/lib/api", () => ({
  api: {
    getUserProfile: () => ({ id: "Zz User" }),
    crm: { getClientUploadsToCheck: mocks.getUploads },
  },
}));
describe("useClientUploadsToCheck", () => {
  it("requests uploads once and configures a 30-second interval", async () => {
    mocks.getUploads.mockResolvedValue({ practices: [], total_slots: 0 });
    const client = new QueryClient();
    const { result, unmount } = renderHook(() => useClientUploadsToCheck(), {
      wrapper: ({ children }) => (
        <QueryClientProvider client={client}>{children}</QueryClientProvider>
      ),
    });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(mocks.getUploads).toHaveBeenCalledExactlyOnceWith();
    const query = client
      .getQueryCache()
      .find({ queryKey: ["crm", "client-uploads-to-check", "Zz User"] });
    expect(query).toBeDefined();
    const options = query?.observers[0].options;
    expect(options?.refetchInterval).toBe(30_000);
    expect(options?.refetchIntervalInBackground).toBe(false);
    expect(options?.refetchOnWindowFocus).toBe("always");
    expect(options?.gcTime).toBe(0);
    expect(options?.retry).toBe(false);
    expect(options?.staleTime).toBe(15_000);
    expect(options?.refetchOnMount).toBe(true);
    unmount();
    client.clear();
  });
});
