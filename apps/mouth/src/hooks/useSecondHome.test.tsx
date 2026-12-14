import { renderHook, waitFor, act } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import {
  useAddSecondHomeEvidence,
  useAdvanceSecondHomeCase,
  useCreateSecondHomeCase,
} from "./useSecondHome";

const mocks = vi.hoisted(() => ({ request: vi.fn() }));

vi.mock("@/lib/api", async () => {
  const { SecondHomeApi } = await import("@/lib/api/secondhome/secondhome.api");
  return {
    api: { secondHome: new SecondHomeApi({ request: mocks.request } as never) },
  };
});

/** Same mutation defaults as components/providers/QueryProvider.tsx. */
function makeClient() {
  return new QueryClient({
    defaultOptions: { mutations: { retry: 1, retryDelay: 1 } },
  });
}

function wrapperFor(client: QueryClient) {
  return function Wrapper({ children }: { children: React.ReactNode }) {
    return (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );
  };
}

describe("Second Home write mutations are never retried automatically", () => {
  const cases = [
    {
      name: "createCase",
      path: "/api/e33/cases",
      run: () => {
        const client = makeClient();
        const hook = renderHook(() => useCreateSecondHomeCase(), {
          wrapper: wrapperFor(client),
        });
        return {
          client,
          hook,
          fire: () =>
            hook.result.current.mutateAsync({
              client_id: 1,
              basis: "deposit",
            }),
        };
      },
    },
    {
      name: "advanceCase",
      path: "/api/e33/cases/case-1/advance",
      run: () => {
        const client = makeClient();
        const hook = renderHook(() => useAdvanceSecondHomeCase("case-1"), {
          wrapper: wrapperFor(client),
        });
        return {
          client,
          hook,
          fire: () => hook.result.current.mutateAsync({ to_stage: "entry" }),
        };
      },
    },
    {
      name: "addEvidence",
      path: "/api/e33/cases/case-1/evidence",
      run: () => {
        const client = makeClient();
        const hook = renderHook(() => useAddSecondHomeEvidence("case-1"), {
          wrapper: wrapperFor(client),
        });
        return {
          client,
          hook,
          fire: () =>
            hook.result.current.mutateAsync({
              kind: "other",
              document_ref: "doc-1",
            }),
        };
      },
    },
  ];

  for (const c of cases) {
    it(`${c.name}: a timed-out POST is sent exactly once and the error reaches the caller`, async () => {
      mocks.request.mockReset();
      mocks.request.mockRejectedValue(new Error("Request timeout"));
      const { client, hook, fire } = c.run();

      let caught: unknown;
      await act(async () => {
        try {
          await fire();
        } catch (e) {
          caught = e;
        }
      });
      await waitFor(() => expect(hook.result.current.isError).toBe(true));
      // Give any (wrongly) scheduled retry time to fire.
      await new Promise((r) => setTimeout(r, 50));

      expect(caught).toBeInstanceOf(Error);
      expect((caught as Error).message).toBe("Request timeout");
      expect(mocks.request).toHaveBeenCalledTimes(1);
      expect(mocks.request.mock.calls[0][0]).toBe(c.path);
      expect(mocks.request.mock.calls[0][1]).toMatchObject({ method: "POST" });
      hook.unmount();
      client.clear();
    });
  }
});
