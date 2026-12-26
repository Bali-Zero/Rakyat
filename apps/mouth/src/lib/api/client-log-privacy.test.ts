import { afterEach, expect, it, vi } from "vitest";

vi.mock("@sentry/nextjs", () => ({}));

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllEnvs();
  vi.resetModules();
});

const base = "https://api.example.test";
const path = "/api/admin/notifications/alerts";
const marker = "ZZQFixture";
const url = `${path}?offset=100&search=Private+Client+${marker}#${marker}`;
const headers = {
  "X-Api-Key": "headerFixture",
  Authorization: "Bearer authFixture",
};
const body = JSON.stringify({ text: "bodyFixture" });

async function setup() {
  // The logger selects its mode on import.
  vi.stubEnv("NODE_ENV", "development");
  vi.stubEnv("NEXT_PUBLIC_HIDE_QUERY_DEVTOOLS", "1");
  vi.resetModules();
  const output = vi.spyOn(console, "log").mockImplementation(() => {});
  const errors = vi.spyOn(console, "error").mockImplementation(() => {});
  const { logger } = await import("@/lib/logger");
  const debug = vi.spyOn(logger, "debug");
  const { ApiClientBase } = await import("./client");
  const { CrmApi } = await import("./crm/crm.api");
  const client = new ApiClientBase(base);
  client.setCsrfToken("csrfFixture");
  const crm = new CrmApi(client);
  const fetcher = vi
    .spyOn(globalThis, "fetch")
    .mockRejectedValue(new Error(url));
  const checkLogs = (err: Error) => {
    // Same error sink as the notifications dashboard, including the stack.
    logger.error("Failed to load notifications dashboard", {}, err);
    const history = logger.getHistory();
    expect(JSON.stringify(debug.mock.calls)).toContain(path);
    expect(errors).toHaveBeenCalled();
    for (const sink of [
      debug.mock.calls,
      history,
      output.mock.calls,
      errors.mock.calls,
      err,
      err.message,
      err.stack,
    ]) {
      expect(JSON.stringify(sink)).not.toMatch(
        /Fixture|search=|offset=|Private[ +]Client/,
      );
    }
  };
  return { crm, fetcher, checkLogs };
}

function echoed(status: number) {
  return Response.json(
    {
      detail: `${url} ${headers.Authorization} ${headers["X-Api-Key"]} ${body} csrfFixture`,
      code: "codeFixture",
      request_id: "idFixture",
    },
    {
      status,
      statusText: marker,
      headers: {
        "content-type": `application/json; extra=${marker}`,
        "set-cookie": marker,
      },
    },
  );
}

it.each([401, 405, 422, 500])(
  "keeps echoed data out of notification errors and logs on %i",
  async (status) => {
    const { crm, fetcher, checkLogs } = await setup();
    fetcher.mockResolvedValueOnce(echoed(status));
    const failure = crm.request(url, {
      method: "POST",
      headers,
      body,
      redirectOnUnauthorized: false,
    });
    await expect(failure).rejects.toMatchObject({ status, statusCode: status });
    const err = (await failure.catch((e: Error) => e)) as Error;
    checkLogs(err);
    expect(err).toHaveProperty("data", undefined);
    expect(fetcher).toHaveBeenCalledWith(
      base + url,
      expect.objectContaining({
        method: "POST",
        body,
        credentials: "include",
        headers: expect.objectContaining({
          ...headers,
          "X-CSRF-Token": "csrfFixture",
        }),
      }),
    );
  },
);

it("keeps network errors and invalid JSON out of the logger during real query retries", async () => {
  const { crm, fetcher, checkLogs } = await setup();
  const { renderHook } = await import("@testing-library/react/pure");
  const { useQueryClient } = await import("@tanstack/react-query");
  const { QueryProvider } =
    await import("@/components/providers/QueryProvider");
  const { result, unmount } = renderHook(() => useQueryClient(), {
    wrapper: QueryProvider,
  });
  const queries = result.current;
  const failures: Error[] = [];
  const queryFn = () =>
    crm.request(url).catch((err: Error) => {
      failures.push(err);
      throw err;
    });
  fetcher
    .mockRejectedValueOnce(new Error(url))
    .mockResolvedValueOnce(echoed(500))
    .mockResolvedValueOnce(
      new Response(marker, { headers: { "content-type": "application/json" } }),
    )
    .mockResolvedValueOnce(Response.json({ alerts: [marker] }))
    .mockResolvedValueOnce(echoed(422));
  try {
    await expect(
      queries.fetchQuery({ queryKey: ["retry"], queryFn, retryDelay: 0 }),
    ).resolves.toEqual({ alerts: [marker] });
    await expect(
      queries.fetchQuery({ queryKey: ["stop"], queryFn, retryDelay: 0 }),
    ).rejects.toMatchObject({ status: 422 });
    expect(fetcher.mock.calls.map(([target]) => target)).toEqual(
      Array(5).fill(base + url),
    );
    expect(failures).toHaveLength(4);
    for (const failure of failures) checkLogs(failure);
  } finally {
    queries.clear();
    unmount();
  }
});

it("keeps structured conflict details for unrelated CRM consumers", async () => {
  const { crm, fetcher } = await setup();
  const data = { detail: { message: "Conflict", code: "conflict" } };
  fetcher.mockResolvedValueOnce(Response.json(data, { status: 409 }));
  await expect(crm.request("/api/crm/clients")).rejects.toMatchObject({
    status: 409,
    message: "Conflict",
    data,
  });
});
