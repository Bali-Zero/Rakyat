import { afterEach, expect, it, vi } from "vitest";

vi.mock("@sentry/nextjs", () => ({}));

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllEnvs();
  vi.resetModules();
});

it("keeps an alert search out of development logs on failure and retry", async () => {
  // The logger selects its mode on import. Exercise its actual history and
  // console formatter, which would both be silent under NODE_ENV=test.
  vi.stubEnv("NODE_ENV", "development");
  vi.resetModules();
  const output = vi.spyOn(console, "log").mockImplementation(() => {});
  const { logger } = await import("@/lib/logger");
  const debug = vi.spyOn(logger, "debug");
  const { ApiClientBase } = await import("./client");
  const { CrmApi } = await import("./crm/crm.api");
  const base = "https://api.example.test";
  const path = "/api/admin/notifications/alerts";
  const marker = "ZZQFixture";
  const url = `${path}?offset=100&search=Private+Client+${marker}#${marker}`;
  const crm = new CrmApi(new ApiClientBase(base));
  const fetcher = vi
    .spyOn(globalThis, "fetch")
    .mockRejectedValue(new Error("Unexpected request"))
    .mockRejectedValueOnce(new Error(url))
    .mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: url }), {
        status: 422,
        statusText: marker,
        headers: {
          "content-type": `application/json; extra=${marker}`,
          "set-cookie": marker,
        },
      }),
    )
    .mockResolvedValueOnce(Response.json({ alerts: [] }));

  await expect(crm.request(url)).rejects.toThrow(url);
  await expect(crm.request(url)).rejects.toMatchObject({ status: 422 });
  await expect(crm.request(url)).resolves.toEqual({ alerts: [] });
  expect(fetcher.mock.calls.map(([target]) => target)).toEqual(
    Array(3).fill(base + url),
  );
  const history = logger.getHistory();
  expect(history.map((entry) => entry.context.action)).toEqual([
    "request",
    "request",
    "response",
    "request",
    "response",
  ]);
  expect(output).toHaveBeenCalledTimes(5);
  for (const sink of [debug.mock.calls, history, output.mock.calls]) {
    const text = JSON.stringify(sink);
    expect(text).toContain(path);
    expect(text).not.toContain(marker);
    expect(text).not.toContain("search=");
    expect(text).not.toContain("offset=");
  }
});
