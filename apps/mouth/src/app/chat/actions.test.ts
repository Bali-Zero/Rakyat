import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it, expect, vi, beforeEach } from "vitest";

const mockCookieGet = vi.fn();

vi.mock("next/headers", () => ({
  cookies: vi.fn(async () => ({
    get: mockCookieGet,
  })),
}));

import { deleteConversation, toggleClockStatus } from "./actions";

function makeJwt(payload: Record<string, unknown>): string {
  const header = Buffer.from(
    JSON.stringify({ alg: "HS256", typ: "JWT" }),
  ).toString("base64url");
  const body = Buffer.from(JSON.stringify(payload)).toString("base64url");
  return `${header}.${body}.sig`;
}

describe("chat actions toggleClockStatus", () => {
  const mockFetch = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
    global.fetch = mockFetch;
  });

  it("posts user_id and email JSON body to /api/team/clock-in when currently clocked out", async () => {
    const token = makeJwt({ sub: "user-42", email: "zero@balizero.com" });
    mockCookieGet.mockReturnValue({ value: token });
    mockFetch.mockResolvedValueOnce({ ok: true });

    const res = await toggleClockStatus(false);

    expect(res).toEqual({ isClockIn: true });
    expect(mockFetch).toHaveBeenCalledWith(
      expect.stringMatching(/\/api\/team\/clock-in$/),
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          user_id: "user-42",
          email: "zero@balizero.com",
        }),
      },
    );
  });

  it("posts user_id and email JSON body to /api/team/clock-out when currently clocked in", async () => {
    const token = makeJwt({ userId: 77, email: "team@balizero.com" });
    mockCookieGet.mockReturnValue({ value: token });
    mockFetch.mockResolvedValueOnce({ ok: true });

    const res = await toggleClockStatus(true);

    expect(res).toEqual({ isClockIn: false });
    expect(mockFetch).toHaveBeenCalledWith(
      expect.stringMatching(/\/api\/team\/clock-out$/),
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          user_id: "77",
          email: "team@balizero.com",
        }),
      },
    );
  });

  it("fails closed when cookie token is missing or lacks actor identity claims", async () => {
    mockCookieGet.mockReturnValue(undefined);
    expect(await toggleClockStatus(false)).toEqual({
      isClockIn: false,
      error: "Not authenticated",
    });

    mockCookieGet.mockReturnValue({ value: "opaque-non-jwt" });
    expect(await toggleClockStatus(true)).toEqual({
      isClockIn: true,
      error: "Not authenticated",
    });
    expect(mockFetch).not.toHaveBeenCalled();
  });
});

describe("chat actions deleteConversation", () => {
  const mockFetch = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
    global.fetch = mockFetch;
    mockCookieGet.mockReturnValue({ value: "session-token" });
  });

  it("asks the backend to delete that conversation, and only that", async () => {
    mockFetch.mockResolvedValueOnce({ ok: true });

    expect(await deleteConversation(9)).toEqual({ success: true });

    expect(mockFetch).toHaveBeenCalledTimes(1);
    expect(mockFetch).toHaveBeenCalledWith(
      expect.stringMatching(/\/api\/bali-zero\/conversations\/9$/),
      { method: "DELETE", headers: { Authorization: "Bearer session-token" } },
    );
  });

  it.each([1, Number.MAX_SAFE_INTEGER])(
    "sends the delete for %s, an edge of the conversation numbers",
    async (id) => {
      mockFetch.mockResolvedValueOnce({ ok: true });

      expect(await deleteConversation(id)).toEqual({ success: true });

      expect(mockFetch).toHaveBeenCalledTimes(1);
      expect(mockFetch.mock.calls[0][0]).toMatch(
        new RegExp(`/api/bali-zero/conversations/${id}$`),
      );
    },
  );

  it.each([
    ["a path", "../../team/clock-out"],
    ["a number and a path", "9/../../team/clock-out"],
    ["a query", "9?x=1"],
    ["a fragment", "9#x"],
    ["two dots", ".."],
    ["an empty string", ""],
    ["a number as text", "9"],
    ["a fraction", 1.5],
    ["NaN", Number.NaN],
    ["Infinity", Number.POSITIVE_INFINITY],
    ["zero", 0],
    ["a negative number", -1],
    ["a number past the safe integers", 2 ** 53],
    ["null", null],
    ["undefined", undefined],
    ["an object", {}],
    ["a list", [9]],
  ])("sends nothing when the id is %s", async (_name, id) => {
    expect(await deleteConversation(id as unknown as number)).toEqual({
      success: false,
    });
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it("sends nothing without a session", async () => {
    mockCookieGet.mockReturnValue(undefined);

    expect(await deleteConversation(9)).toEqual({ success: false });
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it("builds the address from the encoded id, the form the code scanner reads", () => {
    const source = readFileSync(path.join(__dirname, "actions.ts"), "utf8");

    expect(source).toContain(
      "/api/bali-zero/conversations/${encodeURIComponent(id)}`",
    );
  });
});
