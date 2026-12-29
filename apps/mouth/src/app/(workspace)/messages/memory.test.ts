import { describe, expect, it, vi } from "vitest";

import type { ClientMessage } from "@/lib/api/crm/crm.types";

import {
  isAsRead,
  lastEnd,
  onScreen,
  type Decided,
  type Decision,
  type ListRead,
} from "./memory";

vi.mock("@/lib/auth/session-identity", () => ({
  readSessionIdentity: () => null,
}));

const message = (over: Partial<ClientMessage> = {}) =>
  ({
    draft_id: 1,
    subject: "written for them",
    body: "written for them",
    facts: "before",
    state: "ready",
    ...over,
  }) as ClientMessage;

const other = message({ draft_id: 2 });
const read = (askedAt: number, ...messages: ClientMessage[]) =>
  ({ askedAt, messages }) as ListRead;

type How = NonNullable<Decided["ended"]>["how"];
const decided = (decision: Decision, how?: How): Record<number, Decided> => ({
  1: {
    message: message(),
    decision,
    subject: "my words",
    body: "my words",
    ended: how ? { how, at: 100 } : null,
  },
});

const leaving = message({
  subject: "my words",
  body: "my words",
  state: "sending",
});
const closed = { ...message(), outdated: true };

/** What a list can say of the message meanwhile: nothing it says matters until it is newer. */
const says: [string, ClientMessage | null][] = [
  ["ready", message()],
  ["changed", message({ facts: "after", body: "written again" })],
  ["sending", message({ state: "sending" })],
  ["check", message({ state: "check", facts: "after" })],
  ["nothing", null],
];

const covered: [Decision, How | undefined, object | null][] = [
  ["send", undefined, leaving],
  ["send", "unsure", leaving],
  ["send", "refused", closed],
  ["send", "done", null],
  ["send-again", undefined, leaving],
  ["send-again", "unsure", leaving],
  ["send-again", "refused", closed],
  ["send-again", "done", null],
  ["was-sent", undefined, message()],
  ["was-sent", "refused", closed],
  ["was-sent", "done", null],
  ["aside", undefined, message()],
  ["aside", "refused", closed],
  ["aside", "done", null],
];

describe("what the page shows over the list", () => {
  describe.each(covered)("after %s, ended: %s", (decision, how, shown) => {
    it.each(says)(
      "covers the message while an older list says %s",
      (_, listed) => {
        const list = read(99, ...(listed ? [listed] : []), other);
        const all = onScreen(list, decided(decision, how));
        expect(all.filter((m) => m.draft_id === 1)).toEqual(
          shown ? [shown] : [],
        );
        expect(all).toContain(other);
      },
    );

    it.each(says)("believes a newer list that says %s", (_, listed) => {
      const list = read(101, other, ...(listed ? [listed] : []));
      const now = onScreen(list, decided(decision, how));
      // Without an answer no list is newer: the decision still covers it.
      expect(now.filter((m) => m.draft_id === 1)).toEqual(
        how ? (listed ? [listed] : []) : shown ? [shown] : [],
      );
    });
  });

  it.each([
    ["nothing", {}, {}, true],
    ["the facts", {}, { facts: "new" }, false],
    ["the subject", {}, { subject: "New" }, false],
    ["the words", {}, { body: "New" }, false],
    ["the first facts", { facts: "" }, {}, true],
    [
      "the first facts and the subject",
      { facts: "" },
      { subject: "New" },
      false,
    ],
    ["the state", {}, { state: "check" as const }, true],
  ])(
    "tells whether it is what the person read: %s changed",
    (_, read, now, same) => {
      expect(isAsRead(message(read), message(now))).toBe(same);
    },
  );

  it("knows when the last decision ended", () => {
    expect(lastEnd({})).toBe(0);
    expect(lastEnd(decided("send"))).toBe(0);
    const { 1: one } = decided("send", "done");
    const later = { ...one, ended: { how: "refused" as const, at: 200 } };
    expect(lastEnd({ 1: later, 2: one })).toBe(200);
  });

  it("keeps the message in its place", () => {
    const list = read(99, other, message(), message({ draft_id: 3 }));
    expect(onScreen(list, decided("send")).map((m) => m.draft_id)).toEqual([
      2, 1, 3,
    ]);
  });
});
