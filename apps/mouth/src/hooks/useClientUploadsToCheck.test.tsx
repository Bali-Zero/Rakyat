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
    expect(mocks.getUploads).toHaveBeenCalledOnce();
    const query = client
      .getQueryCache()
      .find({ queryKey: ["crm", "client-uploads-to-check", "Zz User"] });
    expect(query).toBeDefined();
    expect(query?.observers[0].options.refetchInterval).toBe(30_000);
    unmount();
    client.clear();
  });
});
