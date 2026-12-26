import { afterEach, describe, expect, it, vi } from "vitest";

/**
 * Next.js hands the errors it catches itself to `onRequestError`. This runs the real SDK with the
 * options of the real configuration files and reads the event that would leave.
 */
const TYPED = "zetaquorum-fixture-search";
const COOKIE = "nz-fixture-session-value";
const TOKEN = "fixture-invitation-token";

type Sdk = typeof import("@sentry/nextjs");

async function eventFor(runtime: "nodejs" | "edge", path: string) {
  vi.resetModules();
  vi.stubEnv("NODE_ENV", "production");
  vi.stubEnv("NEXT_RUNTIME", runtime);
  vi.stubEnv("SENTRY_DSN", "https://public@sentry.invalid/1");
  const sent: string[] = [];
  const real = await vi.importActual<Sdk>("@sentry/nextjs");
  // The SDK ignores a second `init` in one process while a client is set.
  real.getCurrentScope().setClient(undefined);
  vi.doMock("@sentry/nextjs", () => ({
    ...real,
    init: (options: Parameters<Sdk["init"]>[0]) =>
      real.init({
        ...options,
        transport: () => ({
          send: async (envelope: unknown) => {
            sent.push(JSON.stringify(envelope));
            return { statusCode: 200 };
          },
          flush: async () => true,
        }),
      } as Parameters<Sdk["init"]>[0]),
  }));
  const { register, onRequestError } = await import("../instrumentation");
  await register();
  onRequestError(
    new Error("render failed"),
    {
      path,
      method: "GET",
      headers: {
        cookie: `nz_access_token=${COOKIE}`,
        authorization: `Bearer ${COOKIE}`,
        referer: `https://kita.example/clients?q=${TYPED}`,
      },
    },
    {
      routerKind: "App Router",
      routePath: "/clients/[id]",
      routeType: "render",
    },
  );
  await real.flush(2000);
  return sent.filter((line) => line.includes("render failed"));
}

describe("an error Next.js caught itself", () => {
  afterEach(() => {
    vi.doUnmock("@sentry/nextjs");
    vi.unstubAllEnvs();
  });

  it.each(["nodejs", "edge"] as const)(
    "leaves once with the %s configuration, with its route and without what was typed or the session",
    async (runtime) => {
      const events = await eventFor(runtime, `/clients/7?q=${TYPED}&tab=a`);

      expect(events).toHaveLength(1);
      expect(events[0]).toContain("/clients/[id]");
      expect(events[0]).toContain("on_request_error");
      expect(events[0]).not.toContain(TYPED);
      expect(events[0]).not.toContain(COOKIE);
    },
  );

  it("loses the token of an address that carries one", async () => {
    const [event] = await eventFor("nodejs", `/prime/proposal/${TOKEN}`);

    expect(event).toContain("/prime/proposal/");
    expect(event).not.toContain(TOKEN);
  });
});
