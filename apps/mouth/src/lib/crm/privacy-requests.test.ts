import { beforeEach, describe, expect, it, vi } from "vitest";

import { askPrivacyRequests } from "./privacy-requests";

const { send } = vi.hoisted(() => ({ send: vi.fn() }));
vi.mock("@/lib/api", () => ({ api: { requestWithCredential: send } }));

const signIn = (sub: string) => {
  const part = (value: object) =>
    btoa(JSON.stringify(value)).replace(/=+$/, "");
  localStorage.setItem(
    "auth_token",
    [
      part({ alg: "none" }),
      part({ sub, exp: Math.floor(Date.now() / 1000) + 3600 }),
      "x",
    ].join("."),
  );
};

beforeEach(() => {
  localStorage.clear();
  send.mockReset();
});

describe("asking about people's requests as one person", () => {
  it("gives the answer that was sent with that person's sign-in", async () => {
    signIn("u-1");
    send.mockResolvedValue({ data: { open: 2 }, sentSub: "u-1" });
    await expect(askPrivacyRequests("u-1", "/count")).resolves.toEqual({
      open: 2,
    });
    expect(send).toHaveBeenCalledExactlyOnceWith(
      "/api/crm/privacy-requests/count",
      undefined,
    );
  });

  it("sends nothing when somebody else is signed in, or nobody", async () => {
    await expect(askPrivacyRequests("u-1", "/count")).rejects.toMatchObject({
      status: 403,
    });
    signIn("u-2");
    await expect(askPrivacyRequests("u-1", "/count")).rejects.toMatchObject({
      status: 403,
    });
    expect(send).not.toHaveBeenCalled();
  });

  it("refuses an answer sent with the cookie alone or another sign-in", async () => {
    signIn("u-1");
    for (const sentSub of [null, "u-2"]) {
      send.mockResolvedValue({ data: { open: 9 }, sentSub });
      await expect(askPrivacyRequests("u-1", "/count")).rejects.toThrow(
        "session changed",
      );
    }
  });

  it("refuses an answer that arrives after somebody else signed in", async () => {
    signIn("u-1");
    send.mockImplementation(async () => {
      signIn("u-2");
      return { data: { open: 9 }, sentSub: "u-1" };
    });
    await expect(askPrivacyRequests("u-1", "/count")).rejects.toThrow(
      "session changed",
    );
  });
});
