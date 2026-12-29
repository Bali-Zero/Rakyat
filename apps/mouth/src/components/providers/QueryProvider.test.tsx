import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiClientBase } from "@/lib/api/client";
import { createQueryClient } from "./QueryProvider";

const tokenFor = (sub: string) => {
  const part = (o: object) =>
    Buffer.from(JSON.stringify(o)).toString("base64url");
  return `${part({ alg: "HS256" })}.${part({ sub, exp: 4102444800 })}.x`;
};

/** Runs one action as the app does, to the end of its retries. */
const act = async (action: () => Promise<unknown>) => {
  const client = createQueryClient();
  const run = client
    .getMutationCache()
    .build(client, { mutationFn: action })
    .execute(undefined)
    .catch(() => undefined);
  await vi.runAllTimersAsync();
  await run;
};

beforeEach(() => {
  vi.useFakeTimers();
  localStorage.clear();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("what the app does again by itself", () => {
  it("sends a refused action once, and never as who signed in since", async () => {
    localStorage.setItem("auth_token", tokenFor("a"));
    const fetch = vi.fn(async () => {
      localStorage.setItem("auth_token", tokenFor("b"));
      return new Response("{}", { status: 401 });
    });
    vi.stubGlobal("fetch", fetch);
    const api = new ApiClientBase("https://api.example.test");

    await act(() => api.request("/api/portal/x", { method: "PUT" }));

    expect(fetch).toHaveBeenCalledOnce();
    expect(localStorage.getItem("auth_token")).toBe(tokenFor("b"));
  });

  it.each([
    [400, 1, 1],
    [499, 1, 1],
    [500, 2, 4],
    [undefined, 2, 4],
  ])(
    "after a %s asks %i times to act and %i to read",
    async (status, acts, reads) => {
      const refuse = () =>
        Promise.reject(Object.assign(new Error("no"), { status }));
      const action = vi.fn(refuse);
      await act(action);
      expect(action).toHaveBeenCalledTimes(acts);

      const read = vi.fn(refuse);
      const asked = createQueryClient()
        .fetchQuery({ queryKey: ["x"], queryFn: read, ...reading() })
        .catch(() => undefined);
      await vi.runAllTimersAsync();
      await asked;
      expect(read).toHaveBeenCalledTimes(reads);
    },
  );
});

/** `fetchQuery` does not retry unless told: give it the app's own rule. */
function reading() {
  const { retry, retryDelay } =
    createQueryClient().getDefaultOptions().queries!;
  return { retry, retryDelay };
}
