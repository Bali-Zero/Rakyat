import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/error-handler";

const apiMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  patch: vi.fn(),
  delete: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  api: apiMock,
}));

import { usePracticeGroup } from "./usePracticeGroup";

const URL_A = "/api/crm/practices/10/case";
const URL_B = "/api/crm/practices/20/case";
const OBSOLETE = { ok: false, code: null, status: 0 };

function member(id: number, over: Record<string, unknown> = {}) {
  return {
    practice_id: id,
    practice_type_name: `Service ${id}`,
    status: "in_progress",
    state: "open",
    for: null,
    is_this: false,
    ...over,
  };
}

const groupOfA = {
  id: 5,
  title: "Group A",
  done: 1,
  total: 3,
  members: [
    member(10, { is_this: true }),
    member(11, { state: "done", status: "completed", for: "Dependent One" }),
    member(12),
  ],
};

const groupOfB = {
  id: 8,
  title: "Group B",
  done: 0,
  total: 2,
  members: [member(20, { is_this: true }), member(21)],
};

const proposal = {
  declined: false,
  cases: [{ id: 5, title: "Group A", total: 2 }],
  candidates: [
    {
      practice_id: 11,
      practice_type_name: "Service 11",
      status: "in_progress",
      for: null,
    },
  ],
};

const readOf = (group: unknown, proposalOf: unknown = null) => ({
  case: group,
  proposal: proposalOf,
});

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

function conflict(code: string) {
  return new ApiError("Conflict", 409, { detail: { code, message: "m" } });
}

const getsOf = (url: string) =>
  apiMock.get.mock.calls.filter(([called]) => called === url).length;

function serve() {
  apiMock.get.mockImplementation(async (url: string) =>
    url === URL_A ? readOf(groupOfA) : readOf(groupOfB),
  );
}

interface Seen {
  id: number;
  state: string;
  groupId: number | null;
}

function renderGroup(initialId: number) {
  const seen: Seen[] = [];
  const view = renderHook(
    ({ id }: { id: number }) => {
      const hook = usePracticeGroup(id);
      seen.push({ id, state: hook.state, groupId: hook.group?.id ?? null });
      return hook;
    },
    { initialProps: { id: initialId } },
  );
  return { ...view, seen };
}

describe("usePracticeGroup", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  describe("the read", () => {
    it("reads when it mounts and exposes the group once it is read", async () => {
      serve();
      const { result } = renderGroup(10);
      expect(result.current.state).toBe("loading");
      expect(result.current.group).toBeNull();
      await waitFor(() => expect(result.current.state).toBe("ready"));
      expect(apiMock.get).toHaveBeenCalledTimes(1);
      expect(apiMock.get).toHaveBeenCalledWith(URL_A);
      expect(result.current.group).toEqual(groupOfA);
      expect(result.current.proposal).toBeNull();
    });

    it("exposes a proposal when there is no group", async () => {
      apiMock.get.mockResolvedValue(readOf(null, proposal));
      const { result } = renderGroup(10);
      await waitFor(() => expect(result.current.state).toBe("ready"));
      expect(result.current.group).toBeNull();
      expect(result.current.proposal).toEqual(proposal);
    });

    it("accepts a practice without a service: a null name and a null status", async () => {
      const nameless = { practice_type_name: null, status: null };
      const body = readOf(
        {
          ...groupOfA,
          members: [
            member(10, { is_this: true, ...nameless, state: "open" }),
            member(11, nameless),
          ],
        },
        null,
      );
      apiMock.get.mockResolvedValue(body);
      const first = renderGroup(10);
      await waitFor(() => expect(first.result.current.state).toBe("ready"));
      expect(
        first.result.current.group?.members[1].practice_type_name,
      ).toBeNull();
      first.unmount();

      apiMock.get.mockResolvedValue(
        readOf(null, {
          ...proposal,
          candidates: [{ ...proposal.candidates[0], ...nameless }],
        }),
      );
      const second = renderGroup(10);
      await waitFor(() => expect(second.result.current.state).toBe("ready"));
      expect(
        second.result.current.proposal?.candidates[0].practice_type_name,
      ).toBeNull();
    });

    it("gives unavailable for a group to join without a title", async () => {
      apiMock.get.mockResolvedValue(
        readOf(null, {
          ...proposal,
          cases: [{ id: 5, title: null, total: 2 }],
        }),
      );
      const { result } = renderGroup(10);
      await waitFor(() => expect(result.current.state).toBe("unavailable"));
    });

    it("is ready with neither a group nor a proposal", async () => {
      apiMock.get.mockResolvedValue(readOf(null));
      const { result } = renderGroup(10);
      await waitFor(() => expect(result.current.state).toBe("ready"));
      expect(result.current.group).toBeNull();
      expect(result.current.proposal).toBeNull();
    });

    it("reads again when the practice changes and never shows one practice's group on another", async () => {
      serve();
      const { result, rerender, seen } = renderGroup(10);
      await waitFor(() => expect(result.current.group?.id).toBe(5));
      rerender({ id: 20 });
      await waitFor(() => expect(result.current.group?.id).toBe(8));
      expect(getsOf(URL_A)).toBe(1);
      expect(getsOf(URL_B)).toBe(1);
      for (const entry of seen.filter((s) => s.id === 20))
        expect(entry.groupId === null || entry.groupId === 8).toBe(true);
      const firstOfB = seen.find((s) => s.id === 20);
      expect(firstOfB?.state).toBe("loading");
    });

    it.each([
      ["a body that is a list", [readOf(null)]],
      ["a body that is not an object", "ok"],
      ["a body without the case key", { proposal: null }],
      ["a body without the proposal key", { case: null }],
      [
        "a member without an id",
        readOf({
          ...groupOfA,
          members: [
            { ...member(10, { is_this: true }), practice_id: undefined },
          ],
        }),
      ],
      [
        "a member whose id is not a number",
        readOf({
          ...groupOfA,
          members: [member(10, { practice_id: "10", is_this: true })],
        }),
      ],
      [
        "a member state outside open, done and cancelled",
        readOf({ ...groupOfA, members: [member(10, { state: "paused" })] }),
      ],
      [
        "a member without a service name",
        readOf({
          ...groupOfA,
          members: [member(10, { practice_type_name: undefined })],
        }),
      ],
      [
        "a member without the for key",
        readOf({
          ...groupOfA,
          members: [{ ...member(10), for: undefined }],
        }),
      ],
      [
        "a member whose is_this is not a boolean",
        readOf({ ...groupOfA, members: [member(10, { is_this: "yes" })] }),
      ],
      ["a negative done", readOf({ ...groupOfA, done: -1 })],
      ["a done that is not an integer", readOf({ ...groupOfA, done: 1.5 })],
      ["a total that is a string", readOf({ ...groupOfA, total: "3" })],
      ["a group without a title", readOf({ ...groupOfA, title: undefined })],
      ["a group without an id", readOf({ ...groupOfA, id: undefined })],
      [
        "two members with the same id",
        readOf({ ...groupOfA, members: [member(11), member(11)] }),
      ],
      [
        "two members that are this one",
        readOf({
          ...groupOfA,
          members: [
            member(10, { is_this: true }),
            member(11, { is_this: true }),
          ],
        }),
      ],
      [
        "a proposal whose declined is not a boolean",
        readOf(null, { ...proposal, declined: "no" }),
      ],
      [
        "a proposal offering a group without a total",
        readOf(null, {
          ...proposal,
          cases: [{ id: 5, title: "Group A" }],
        }),
      ],
      [
        "a proposal with the same candidate twice",
        readOf(null, {
          ...proposal,
          candidates: [proposal.candidates[0], proposal.candidates[0]],
        }),
      ],
      [
        "a candidate without an id",
        readOf(null, {
          ...proposal,
          candidates: [{ ...proposal.candidates[0], practice_id: null }],
        }),
      ],
    ])("gives unavailable for %s", async (_name, body) => {
      apiMock.get.mockResolvedValue(body);
      const { result } = renderGroup(10);
      await waitFor(() => expect(result.current.state).toBe("unavailable"));
      expect(result.current.group).toBeNull();
      expect(result.current.proposal).toBeNull();
    });

    it("gives unavailable when the read fails with a status", async () => {
      apiMock.get.mockRejectedValue(new ApiError("Server error", 500));
      const { result } = renderGroup(10);
      await waitFor(() => expect(result.current.state).toBe("unavailable"));
    });

    it("gives unavailable when the read cannot even be sent", async () => {
      apiMock.get.mockImplementation(() => {
        throw new TypeError("api.get is not a function");
      });
      const { result } = renderGroup(10);
      await waitFor(() => expect(result.current.state).toBe("unavailable"));
    });

    it("reads nothing without a practice", async () => {
      const { result } = renderHook(() => usePracticeGroup(null));
      expect(result.current.state).toBe("loading");
      expect(apiMock.get).not.toHaveBeenCalled();
      await expect(result.current.leave()).resolves.toEqual(OBSOLETE);
      expect(apiMock.delete).not.toHaveBeenCalled();
    });

    it("lets a read that returns after the practice changed set nothing", async () => {
      const a = deferred<unknown>();
      const b = deferred<unknown>();
      apiMock.get.mockImplementation((url: string) =>
        url === URL_A ? a.promise : b.promise,
      );
      const { result, rerender, seen } = renderGroup(10);
      rerender({ id: 20 });
      await act(async () => {
        b.resolve(readOf(groupOfB));
      });
      await waitFor(() => expect(result.current.group?.id).toBe(8));
      await act(async () => {
        a.resolve(readOf(groupOfA));
      });
      expect(result.current.state).toBe("ready");
      expect(result.current.group?.id).toBe(8);
      for (const entry of seen.filter((s) => s.id === 20))
        expect(entry.groupId === null || entry.groupId === 8).toBe(true);
      for (const entry of seen.filter((s) => s.id === 10))
        expect(entry.groupId).toBeNull();
    });

    it("lets only the newest read of a practice set its state", async () => {
      const first = deferred<unknown>();
      let calls = 0;
      apiMock.get.mockImplementation(async () => {
        calls += 1;
        return calls === 1 ? first.promise : readOf(groupOfA);
      });
      apiMock.post.mockResolvedValue({});
      const { result } = renderGroup(10);
      await act(async () => {
        await result.current.decline();
      });
      await waitFor(() => expect(result.current.group?.title).toBe("Group A"));
      await act(async () => {
        first.resolve(readOf({ ...groupOfA, title: "Old title" }));
      });
      expect(result.current.group?.title).toBe("Group A");
    });
  });

  describe("the actions", () => {
    it("sends a create with the title and the practices, and reads again", async () => {
      serve();
      apiMock.post.mockResolvedValue({});
      const { result } = renderGroup(10);
      await waitFor(() => expect(result.current.state).toBe("ready"));
      let outcome: unknown;
      await act(async () => {
        outcome = await result.current.create("Group A", [11, 12]);
      });
      expect(outcome).toEqual({ ok: true });
      expect(apiMock.post).toHaveBeenCalledTimes(1);
      expect(apiMock.post).toHaveBeenCalledWith(URL_A, {
        title: "Group A",
        practice_ids: [11, 12],
      });
      expect(getsOf(URL_A)).toBe(2);
    });

    it("sends a join with the group id, and reads again", async () => {
      serve();
      apiMock.post.mockResolvedValue({});
      const { result } = renderGroup(10);
      await waitFor(() => expect(result.current.state).toBe("ready"));
      let outcome: unknown;
      await act(async () => {
        outcome = await result.current.join(5);
      });
      expect(outcome).toEqual({ ok: true });
      expect(apiMock.post).toHaveBeenCalledWith(URL_A, { case_id: 5 });
      expect(getsOf(URL_A)).toBe(2);
    });

    it("sends a leave as a DELETE, and reads again", async () => {
      serve();
      apiMock.delete.mockResolvedValue({ left: true });
      const { result } = renderGroup(10);
      await waitFor(() => expect(result.current.state).toBe("ready"));
      let outcome: unknown;
      await act(async () => {
        outcome = await result.current.leave();
      });
      expect(outcome).toEqual({ ok: true });
      expect(apiMock.delete).toHaveBeenCalledTimes(1);
      expect(apiMock.delete).toHaveBeenCalledWith(URL_A);
      expect(getsOf(URL_A)).toBe(2);
    });

    it("sends a decline to its own route, and reads again", async () => {
      serve();
      apiMock.post.mockResolvedValue({ declined: true });
      const { result } = renderGroup(10);
      await waitFor(() => expect(result.current.state).toBe("ready"));
      let outcome: unknown;
      await act(async () => {
        outcome = await result.current.decline();
      });
      expect(outcome).toEqual({ ok: true });
      expect(apiMock.post).toHaveBeenCalledWith(`${URL_A}/decline`);
      expect(getsOf(URL_A)).toBe(2);
    });

    it("gives the code and reads again after a 409", async () => {
      serve();
      apiMock.post.mockRejectedValue(conflict("not_available"));
      const { result } = renderGroup(10);
      await waitFor(() => expect(result.current.state).toBe("ready"));
      let outcome: unknown;
      await act(async () => {
        outcome = await result.current.create("Group A", [11]);
      });
      expect(outcome).toEqual({
        ok: false,
        code: "not_available",
        status: 409,
      });
      expect(getsOf(URL_A)).toBe(2);
    });

    it.each([
      [new ApiError("Forbidden", 403, { detail: "no" }), 403],
      [new ApiError("Not found", 404), 404],
    ])(
      "gives the status and reads again after a %#: the picture is stale",
      async (failure, status) => {
        serve();
        apiMock.delete.mockRejectedValue(failure);
        const { result } = renderGroup(10);
        await waitFor(() => expect(result.current.state).toBe("ready"));
        let outcome: unknown;
        await act(async () => {
          outcome = await result.current.leave();
        });
        expect(outcome).toEqual({ ok: false, code: null, status });
        expect(getsOf(URL_A)).toBe(2);
      },
    );

    it.each([
      [new ApiError("Server error", 500), 500],
      [new ApiError("Unprocessable", 422), 422],
      [new Error("network down"), 0],
    ])(
      "gives the status and does not read again after a failure that says nothing is stale (%#)",
      async (failure, status) => {
        serve();
        apiMock.delete.mockRejectedValue(failure);
        const { result } = renderGroup(10);
        await waitFor(() => expect(result.current.state).toBe("ready"));
        let outcome: unknown;
        await act(async () => {
          outcome = await result.current.leave();
        });
        expect(outcome).toEqual({ ok: false, code: null, status });
        expect(getsOf(URL_A)).toBe(1);
        expect(result.current.state).toBe("ready");
      },
    );

    it("gives an unavailable block after a success whose re-read is malformed", async () => {
      let calls = 0;
      apiMock.get.mockImplementation(async () => {
        calls += 1;
        return calls === 1 ? readOf(groupOfA) : { nonsense: true };
      });
      apiMock.delete.mockResolvedValue({ left: true });
      const { result } = renderGroup(10);
      await waitFor(() => expect(result.current.state).toBe("ready"));
      await act(async () => {
        await result.current.leave();
      });
      expect(result.current.state).toBe("unavailable");
    });
  });

  describe("nothing of a practice outlives it", () => {
    it("settles an action that returns after the practice changed with nothing set and nothing read", async () => {
      serve();
      const sent = deferred<unknown>();
      apiMock.post.mockReturnValue(sent.promise);
      const { result, rerender, seen } = renderGroup(10);
      await waitFor(() => expect(result.current.group?.id).toBe(5));
      let pending!: Promise<unknown>;
      act(() => {
        pending = result.current.create("Group A", [11]);
      });
      rerender({ id: 20 });
      await waitFor(() => expect(result.current.group?.id).toBe(8));
      const readsBefore = apiMock.get.mock.calls.length;
      await act(async () => {
        sent.resolve({});
        await pending;
      });
      await expect(pending).resolves.toEqual(OBSOLETE);
      expect(apiMock.get).toHaveBeenCalledTimes(readsBefore);
      expect(getsOf(URL_A)).toBe(1);
      expect(result.current.group?.id).toBe(8);
      for (const entry of seen.filter((s) => s.id === 20))
        expect(entry.groupId === null || entry.groupId === 8).toBe(true);
    });

    it("settles a read chained after an action that returns after the practice changed with nothing set", async () => {
      const chained = deferred<unknown>();
      let readsOfA = 0;
      apiMock.get.mockImplementation(async (url: string) => {
        if (url === URL_B) return readOf(groupOfB);
        readsOfA += 1;
        return readsOfA === 1 ? readOf(groupOfA) : chained.promise;
      });
      apiMock.delete.mockResolvedValue({ left: true });
      const { result, rerender, seen } = renderGroup(10);
      await waitFor(() => expect(result.current.group?.id).toBe(5));
      let pending!: Promise<unknown>;
      act(() => {
        pending = result.current.leave();
      });
      await waitFor(() => expect(getsOf(URL_A)).toBe(2));
      rerender({ id: 20 });
      await waitFor(() => expect(result.current.group?.id).toBe(8));
      await act(async () => {
        chained.resolve(readOf(null));
        await pending;
      });
      await expect(pending).resolves.toEqual(OBSOLETE);
      expect(result.current.group?.id).toBe(8);
      expect(result.current.state).toBe("ready");
      for (const entry of seen.filter((s) => s.id === 20))
        expect(entry.groupId === null || entry.groupId === 8).toBe(true);
    });

    it("settles an action that returns after the unmount with nothing set and nothing read", async () => {
      serve();
      const sent = deferred<unknown>();
      apiMock.delete.mockReturnValue(sent.promise);
      const { result, unmount } = renderGroup(10);
      await waitFor(() => expect(result.current.state).toBe("ready"));
      let pending!: Promise<unknown>;
      act(() => {
        pending = result.current.leave();
      });
      unmount();
      await act(async () => {
        sent.resolve({ left: true });
        await pending;
      });
      await expect(pending).resolves.toEqual(OBSOLETE);
      expect(getsOf(URL_A)).toBe(1);
    });

    it("does nothing when a function returned for another practice is called", async () => {
      serve();
      apiMock.post.mockResolvedValue({});
      apiMock.delete.mockResolvedValue({ left: true });
      const { result, rerender } = renderGroup(10);
      await waitFor(() => expect(result.current.group?.id).toBe(5));
      const old = {
        create: result.current.create,
        join: result.current.join,
        leave: result.current.leave,
        decline: result.current.decline,
      };
      rerender({ id: 20 });
      await waitFor(() => expect(result.current.group?.id).toBe(8));
      const reads = apiMock.get.mock.calls.length;
      await expect(old.leave()).resolves.toEqual(OBSOLETE);
      await expect(old.create("Group A", [11])).resolves.toEqual(OBSOLETE);
      await expect(old.join(5)).resolves.toEqual(OBSOLETE);
      await expect(old.decline()).resolves.toEqual(OBSOLETE);
      expect(apiMock.delete).not.toHaveBeenCalled();
      expect(apiMock.post).not.toHaveBeenCalled();
      expect(apiMock.get).toHaveBeenCalledTimes(reads);
      expect(result.current.group?.id).toBe(8);
    });

    it("lets an action of the first A that completes after A, B, A set, read and announce nothing", async () => {
      serve();
      const sent = deferred<unknown>();
      apiMock.post.mockReturnValue(sent.promise);
      const { result, rerender } = renderGroup(10);
      await waitFor(() => expect(result.current.group?.id).toBe(5));
      let pending!: Promise<unknown>;
      act(() => {
        pending = result.current.create("Group A", [11]);
      });
      rerender({ id: 20 });
      await waitFor(() => expect(result.current.group?.id).toBe(8));
      rerender({ id: 10 });
      await waitFor(() => expect(getsOf(URL_A)).toBe(2));
      await waitFor(() => expect(result.current.group?.id).toBe(5));
      const reads = apiMock.get.mock.calls.length;
      await act(async () => {
        sent.resolve({});
        await pending;
      });
      await expect(pending).resolves.toEqual(OBSOLETE);
      expect(apiMock.get).toHaveBeenCalledTimes(reads);
    });

    it("lets a read of the first A that completes after A, B, A set nothing", async () => {
      const first = deferred<unknown>();
      let readsOfA = 0;
      apiMock.get.mockImplementation(async (url: string) => {
        if (url === URL_B) return readOf(groupOfB);
        readsOfA += 1;
        return readsOfA === 1
          ? first.promise
          : readOf({ ...groupOfA, title: "Second read" });
      });
      const { result, rerender } = renderGroup(10);
      rerender({ id: 20 });
      await waitFor(() => expect(result.current.group?.id).toBe(8));
      rerender({ id: 10 });
      await waitFor(() =>
        expect(result.current.group?.title).toBe("Second read"),
      );
      await act(async () => {
        first.resolve(readOf({ ...groupOfA, title: "First read" }));
      });
      expect(result.current.group?.title).toBe("Second read");
    });

    it("does nothing when a function is called after the unmount", async () => {
      serve();
      apiMock.delete.mockResolvedValue({ left: true });
      const { result, unmount } = renderGroup(10);
      await waitFor(() => expect(result.current.state).toBe("ready"));
      const { leave } = result.current;
      unmount();
      await expect(leave()).resolves.toEqual(OBSOLETE);
      expect(apiMock.delete).not.toHaveBeenCalled();
      expect(getsOf(URL_A)).toBe(1);
    });
  });
});
