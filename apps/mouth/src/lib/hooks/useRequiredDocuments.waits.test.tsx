import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { WaitingSlot } from "@/lib/types/required-documents";

const apiMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
  delete: vi.fn(),
}));
vi.mock("@/lib/api", () => ({ api: apiMock }));
import { useRequiredDocuments } from "./useRequiredDocuments";

const slot: WaitingSlot = {
  slot_id: 1,
  document_type: "zz_permit",
  document_label: "Zz Permit",
  from_practice_id: 2,
  from_service: "Zz Sponsor Permit",
  from_status: "on_process",
  from_person: "Zz Holder",
  from_is_client: true,
};
const body = (slots: unknown[]) => ({ available: true, slots });
const url = (id = 1) => `/api/crm/practices/${id}/waits-for`;
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}
function serve(value: unknown = body([slot])) {
  apiMock.get.mockImplementation(async (path: string) =>
    path.endsWith("/waits-for") ? value : [],
  );
}
beforeEach(() => {
  vi.resetAllMocks();
  serve();
});

describe("waiting slots", () => {
  it("reads the practice's waits with its documents", async () => {
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() => expect(result.current.waitingSlots).toEqual([slot]));
    expect(apiMock.get).toHaveBeenCalledWith(url());
  });
  it.each([
    ["unavailable", { available: false, slots: [slot] }],
    ["non-array", { available: true, slots: null }],
    ["invalid entry", body([slot, null])],
    ["slot zero", body([{ ...slot, slot_id: 0 }])],
    ["slot fractional", body([{ ...slot, slot_id: 1.5 }])],
    ["source zero", body([{ ...slot, from_practice_id: 0 }])],
    ["source fractional", body([{ ...slot, from_practice_id: 1.5 }])],
    ["invalid service", body([{ ...slot, from_service: 2 }])],
    ["invalid person", body([{ ...slot, from_person: 2 }])],
    ["invalid client mark", body([{ ...slot, from_is_client: "yes" }])],
    ["duplicate slot", body([slot, slot])],
  ])(
    "gives none for %s and accepts its valid mirror",
    async (_name, invalid) => {
      serve(invalid);
      const { result } = renderHook(() =>
        useRequiredDocuments({ practiceId: 1 }),
      );
      await waitFor(() => expect(apiMock.get).toHaveBeenCalledWith(url()));
      expect(result.current.waitingSlots).toEqual([]);
      serve(body([slot]));
      await act(async () => {
        await result.current.refreshQuietly(true);
      });
      expect(result.current.waitingSlots).toEqual([slot]);
    },
  );
  it("accepts a wait with no service and no person", async () => {
    const bare = {
      ...slot,
      from_service: null,
      from_person: null,
      from_is_client: false,
    };
    serve(body([bare]));
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() => expect(result.current.waitingSlots).toEqual([bare]));
  });
  it("gives none and keeps the documents when the read fails", async () => {
    const docs = [{ id: 1, status: "pending" }];
    apiMock.get.mockImplementation(async (path: string) => {
      if (path.endsWith("/waits-for")) throw new Error("zz down");
      return path.endsWith("/required-documents") ? docs : [];
    });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() => expect(result.current.documents).toEqual(docs));
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledWith(url()));
    expect(result.current.waitingSlots).toEqual([]);
    expect(result.current.error).toBeNull();
  });
  it("drops the waits it had when a later read fails", async () => {
    let fail = false;
    apiMock.get.mockImplementation(async (path: string) => {
      if (path === url()) {
        if (fail) throw new Error("zz down");
        return body([slot]);
      }
      return [];
    });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() => expect(result.current.waitingSlots).toEqual([slot]));
    fail = true;
    await act(async () => {
      await result.current.refreshQuietly(true);
    });
    expect(result.current.waitingSlots).toEqual([]);
  });
  it("reads the waits even when the documents read fails", async () => {
    let docsFail = false;
    apiMock.get.mockImplementation(async (path: string) => {
      if (path.endsWith("/required-documents")) {
        if (docsFail) throw new Error("zz down");
        return [];
      }
      return path === url() ? body(docsFail ? [slot] : []) : [];
    });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledWith(url()));
    docsFail = true;
    await act(async () => {
      await result.current.refreshQuietly(true);
    });
    expect(result.current.error).not.toBeNull();
    expect(result.current.waitingSlots).toEqual([slot]);
  });
  it("hides a practice's waits answered after the hook moved to another practice", async () => {
    const late = deferred<unknown>();
    apiMock.get.mockImplementation(async (path: string) =>
      path === url() ? late.promise : path === url(2) ? body([]) : [],
    );
    const { result, rerender } = renderHook(
      ({ id }) => useRequiredDocuments({ practiceId: id }),
      { initialProps: { id: 1 } },
    );
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledWith(url()));
    rerender({ id: 2 });
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledWith(url(2)));
    await act(async () => {
      late.resolve(body([slot]));
    });
    expect(result.current.waitingSlots).toEqual([]);
  });
  it("hides the waits of the practice it left before the new one answers", async () => {
    const never = new Promise<unknown>(() => {});
    apiMock.get.mockImplementation(async (path: string) =>
      path === url() ? body([slot]) : path === url(2) ? never : [],
    );
    const { result, rerender } = renderHook(
      ({ id }) => useRequiredDocuments({ practiceId: id }),
      { initialProps: { id: 1 } },
    );
    await waitFor(() => expect(result.current.waitingSlots).toEqual([slot]));
    rerender({ id: 2 });
    expect(result.current.waitingSlots).toEqual([]);
  });
  it("keeps the newest read", async () => {
    const slow = deferred<unknown>();
    let count = 0;
    apiMock.get.mockImplementation(async (path: string) =>
      path === url() ? (++count === 1 ? slow.promise : body([slot])) : [],
    );
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() => expect(count).toBe(1));
    await act(async () => {
      await result.current.refreshQuietly(true);
    });
    expect(result.current.waitingSlots).toEqual([slot]);
    await act(async () => {
      slow.resolve(body([]));
    });
    expect(result.current.waitingSlots).toEqual([slot]);
  });
  it("reads the waits again after a confirmed proposal, before notifying", async () => {
    const changed = vi.fn();
    const delayed = deferred<unknown>();
    let reads = 0;
    apiMock.get.mockImplementation(async (path: string) =>
      path === url() ? (++reads === 1 ? body([]) : delayed.promise) : [],
    );
    apiMock.post.mockResolvedValue({ available: true, proposals: [] });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1, onDocumentsChanged: changed }),
    );
    await waitFor(() => expect(reads).toBe(1));
    let write!: Promise<unknown>;
    act(() => {
      write = result.current.confirmReuse({
        slot_id: 1,
        document_type: "zz_permit",
        document_label: "Zz Permit",
        from_practice_id: 2,
        source: "case",
        from_service: null,
        document_id: null,
        file_name: null,
      });
    });
    await waitFor(() => expect(reads).toBe(2));
    expect(changed).not.toHaveBeenCalled();
    await act(async () => {
      delayed.resolve(body([slot]));
      await write;
    });
    expect(changed).toHaveBeenCalledTimes(1);
    expect(result.current.waitingSlots).toEqual([slot]);
  });
  it("reads the waits again after an upload and a deletion", async () => {
    apiMock.post.mockResolvedValue({});
    apiMock.delete.mockResolvedValue(undefined);
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() => expect(result.current.waitingSlots).toEqual([slot]));
    const reads = () =>
      apiMock.get.mock.calls.filter(([path]) => path === url()).length;
    const before = reads();
    await act(async () => {
      await result.current.uploadClientDocument({
        required_doc_id: 1,
        file: "Zz",
        file_name: "Zz file",
      });
    });
    await waitFor(() => expect(reads()).toBe(before + 1));
    await act(async () => {
      await result.current.deleteDocument(1);
    });
    await waitFor(() => expect(reads()).toBe(before + 2));
  });
  it("ignores a read made on an earlier visit of the same practice", async () => {
    const slow = deferred<unknown>();
    const never = new Promise<unknown>(() => {});
    let firstPracticeReads = 0;
    apiMock.get.mockImplementation((path: string) => {
      if (path === url()) return slow.promise;
      if (path === "/api/crm/practices/1/required-documents")
        return ++firstPracticeReads === 1 ? Promise.resolve([]) : never;
      if (path === "/api/crm/practices/2/required-documents") return never;
      return Promise.resolve([]);
    });
    const { result, rerender } = renderHook(
      ({ id }) => useRequiredDocuments({ practiceId: id }),
      { initialProps: { id: 1 } },
    );
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledWith(url()));
    rerender({ id: 2 });
    rerender({ id: 1 });
    await waitFor(() => expect(firstPracticeReads).toBe(2));
    await act(async () => {
      slow.resolve(body([slot]));
    });
    expect(result.current.waitingSlots).toEqual([]);
  });
});
