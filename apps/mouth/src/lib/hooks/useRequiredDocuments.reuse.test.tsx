import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ReuseProposal } from "@/lib/types/required-documents";

const apiMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
  delete: vi.fn(),
}));
vi.mock("@/lib/api", () => ({ api: apiMock }));
import { useRequiredDocuments } from "./useRequiredDocuments";

const proposal: ReuseProposal = {
  slot_id: 1,
  document_type: "zz type/1",
  document_label: "Zz paper",
  from_practice_id: 2,
  source: "case",
  from_service: "Zz service",
  document_id: null,
  file_name: null,
};
const intake: ReuseProposal = {
  ...proposal,
  from_practice_id: 0,
  source: "whatsapp",
  from_service: null,
  document_id: 7,
  file_name: "Zz scan",
};
const body = (proposals: unknown[]) => ({ available: true, proposals });
const url = (id = 1) => `/api/crm/practices/${id}/reuse-proposals`;
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}
function serve(value: unknown = body([proposal])) {
  apiMock.get.mockImplementation(async (path: string) =>
    path.endsWith("/reuse-proposals") ? value : [],
  );
}
beforeEach(() => {
  vi.resetAllMocks();
  serve();
});

describe("reuse proposals", () => {
  it.each([
    ["unavailable", { available: false, proposals: [proposal] }],
    ["non-array", { available: true, proposals: null }],
    ["invalid entry", body([proposal, null])],
    [
      "one bad entry beside a good one",
      body([proposal, { ...proposal, slot_id: 2, document_type: "" }]),
    ],
    ["slot zero", body([{ ...proposal, slot_id: 0 }])],
    ["slot fractional", body([{ ...proposal, slot_id: 1.5 }])],
    ["source zero", body([{ ...proposal, from_practice_id: 0 }])],
    ["source fractional", body([{ ...proposal, from_practice_id: 1.5 }])],
    ["empty type", body([{ ...proposal, document_type: "" }])],
    ["empty label", body([{ ...proposal, document_label: "" }])],
    ["invalid service", body([{ ...proposal, from_service: 2 }])],
    ["invalid filename", body([{ ...proposal, file_name: 2 }])],
    ["invalid document", body([{ ...proposal, document_id: 0 }])],
    ["fractional document", body([{ ...proposal, document_id: 1.5 }])],
    ["duplicate slot", body([proposal, proposal])],
    ["intake shape with no source", body([{ ...intake, source: undefined }])],
    ["unknown source", body([{ ...proposal, source: "email" }])],
    ["unknown intake source", body([{ ...intake, source: "email" }])],
    ["intake with a practice", body([{ ...intake, from_practice_id: 2 }])],
    ["intake with no file", body([{ ...intake, document_id: null }])],
    [
      "intake with fractional zero",
      body([{ ...intake, from_practice_id: 0.5 }]),
    ],
  ])(
    "gives none for %s and accepts its valid mirror",
    async (_name, invalid) => {
      serve(invalid);
      const { result } = renderHook(() =>
        useRequiredDocuments({ practiceId: 1 }),
      );
      await waitFor(() => expect(apiMock.get).toHaveBeenCalledWith(url()));
      expect(result.current.reuseProposals).toEqual([]);
      serve(body([proposal]));
      await act(async () => {
        await result.current.refreshQuietly(true);
      });
      expect(result.current.reuseProposals).toEqual([proposal]);
    },
  );
  it("accepts a proposal with a file and with no service", async () => {
    const withFile = {
      ...proposal,
      from_service: null,
      document_id: 7,
      file_name: "Zz file",
    };
    serve(body([withFile]));
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() =>
      expect(result.current.reuseProposals).toEqual([withFile]),
    );
  });
  it("reads a body with no source (a backend from before intake proposals) as proposals of the case", async () => {
    const { source: _source, ...old } = proposal;
    serve(body([old]));
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() =>
      expect(result.current.reuseProposals).toEqual([proposal]),
    );
  });
  it.each(["whatsapp", "drive", "intake"] as const)(
    "accepts an intake proposal of source %s with practice zero",
    async (source) => {
      const paper = { ...intake, source };
      serve(body([paper]));
      const { result } = renderHook(() =>
        useRequiredDocuments({ practiceId: 1 }),
      );
      await waitFor(() =>
        expect(result.current.reuseProposals).toEqual([paper]),
      );
    },
  );
  it("sends practice zero and the file it read when an intake proposal is decided", async () => {
    serve(body([intake]));
    apiMock.post.mockResolvedValue(body([]));
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() =>
      expect(result.current.reuseProposals).toEqual([intake]),
    );
    await act(async () => {
      await result.current.confirmReuse(intake);
    });
    expect(apiMock.post).toHaveBeenCalledWith(
      `${url()}/zz%20type%2F1/confirm`,
      { from_practice_id: 0, document_id: 7 },
    );
    await act(async () => {
      await result.current.declineReuse(intake);
    });
    expect(apiMock.post).toHaveBeenCalledWith(
      `${url()}/zz%20type%2F1/decline`,
      { from_practice_id: 0 },
    );
  });
  it("hides a practice's proposals answered after the hook moved to another practice", async () => {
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
      late.resolve(body([proposal]));
    });
    expect(result.current.reuseProposals).toEqual([]);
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
      slow.resolve(body([proposal]));
    });
    expect(result.current.reuseProposals).toEqual([]);
  });
  it("keeps the newest read and hides another practice's proposals", async () => {
    const slow = deferred<unknown>();
    let count = 0;
    apiMock.get.mockImplementation(async (path: string) =>
      path === url()
        ? ++count === 1
          ? slow.promise
          : body([proposal])
        : path === url(2)
          ? body([])
          : [],
    );
    const { result, rerender } = renderHook(
      ({ id }) => useRequiredDocuments({ practiceId: id }),
      { initialProps: { id: 1 } },
    );
    await waitFor(() => expect(count).toBe(1));
    await act(async () => {
      await result.current.refreshQuietly(true);
    });
    expect(result.current.reuseProposals).toEqual([proposal]);
    rerender({ id: 2 });
    expect(result.current.reuseProposals).toEqual([]);
    await act(async () => {
      slow.resolve(body([proposal]));
    });
    expect(result.current.reuseProposals).toEqual([]);
  });
  it("confirms with null and waits for every read before notifying", async () => {
    const changed = vi.fn();
    const delayed = deferred<unknown>();
    let reads = 0;
    apiMock.get.mockImplementation(async (path: string) =>
      path === url()
        ? ++reads === 1
          ? body([proposal])
          : delayed.promise
        : [],
    );
    apiMock.post.mockResolvedValue(body([]));
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1, onDocumentsChanged: changed }),
    );
    await waitFor(() =>
      expect(result.current.reuseProposals).toEqual([proposal]),
    );
    let write!: Promise<unknown>;
    act(() => {
      write = result.current.confirmReuse(proposal);
    });
    await waitFor(() => expect(reads).toBe(2));
    expect(changed).not.toHaveBeenCalled();
    expect(apiMock.post).toHaveBeenCalledWith(
      `${url()}/zz%20type%2F1/confirm`,
      { from_practice_id: 2, document_id: null },
    );
    await act(async () => {
      delayed.resolve(body([]));
      await write;
    });
    expect(changed).toHaveBeenCalledTimes(1);
  });
  it("reads the slots, the offers, the questions and the proposals again before notifying a confirmation", async () => {
    const order: string[] = [];
    const changed = vi.fn(() => order.push("notified"));
    apiMock.get.mockImplementation(async (path: string) => {
      order.push(path);
      return path === url() ? body([proposal]) : [];
    });
    apiMock.post.mockResolvedValue(body([]));
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1, onDocumentsChanged: changed }),
    );
    await waitFor(() =>
      expect(result.current.reuseProposals).toEqual([proposal]),
    );
    order.length = 0;
    await act(async () => {
      await result.current.confirmReuse(proposal);
    });
    const base = "/api/crm/practices/1";
    for (const path of [
      `${base}/required-documents`,
      `${base}/card-documents`,
      `${base}/situation`,
      url(),
    ])
      expect(order.indexOf(path)).toBeGreaterThanOrEqual(0);
    expect(order.filter((entry) => entry === "notified")).toHaveLength(1);
    expect(order[order.length - 1]).toBe("notified");
  });
  it("does not announce a confirmation whose reload ends after the hook moved", async () => {
    const changed = vi.fn();
    const reload = deferred<unknown>();
    let documentReads = 0;
    apiMock.get.mockImplementation(async (path: string) => {
      if (path === "/api/crm/practices/1/required-documents")
        return ++documentReads === 1 ? [] : reload.promise;
      return path.endsWith("/reuse-proposals") ? body([proposal]) : [];
    });
    apiMock.post.mockResolvedValue(body([]));
    const { result, rerender } = renderHook(
      ({ id }) =>
        useRequiredDocuments({ practiceId: id, onDocumentsChanged: changed }),
      { initialProps: { id: 1 } },
    );
    await waitFor(() =>
      expect(result.current.reuseProposals).toEqual([proposal]),
    );
    let write!: Promise<unknown>;
    act(() => {
      write = result.current.confirmReuse(proposal);
    });
    await waitFor(() => expect(documentReads).toBe(2));
    rerender({ id: 2 });
    await act(async () => {
      reload.resolve([]);
      await write;
    });
    expect(changed).not.toHaveBeenCalled();
  });
  it("rejects an old decline and ignores a late one", async () => {
    const pending = deferred<unknown>();
    apiMock.post.mockReturnValue(pending.promise);
    const changed = vi.fn();
    const { result, rerender } = renderHook(
      ({ id }) =>
        useRequiredDocuments({ practiceId: id, onDocumentsChanged: changed }),
      { initialProps: { id: 1 } },
    );
    await waitFor(() =>
      expect(result.current.reuseProposals).toEqual([proposal]),
    );
    const old = result.current.declineReuse;
    let write!: Promise<unknown>;
    act(() => {
      write = old(proposal);
    });
    rerender({ id: 2 });
    await expect(old(proposal)).rejects.toThrow("The practice changed");
    // Practice 2's own read has landed: every read of its load was made before it
    await waitFor(() =>
      expect(result.current.reuseProposals).toEqual([proposal]),
    );
    const count = apiMock.get.mock.calls.length;
    await act(async () => {
      pending.resolve(body([{ ...proposal, from_practice_id: 9 }]));
      await write;
    });
    expect(result.current.reuseProposals).toEqual([proposal]);
    expect(apiMock.get).toHaveBeenCalledTimes(count);
    expect(changed).not.toHaveBeenCalled();
    expect(apiMock.post).toHaveBeenCalledTimes(1);
  });
  it("declines without other reads and invalidates an older read", async () => {
    const slow = deferred<unknown>();
    let reads = 0;
    const changed = vi.fn();
    apiMock.get.mockImplementation(async (path: string) =>
      path === url() ? (++reads === 1 ? body([proposal]) : slow.promise) : [],
    );
    const next = { ...proposal, from_practice_id: 3 };
    apiMock.post.mockResolvedValue(body([next]));
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1, onDocumentsChanged: changed }),
    );
    await waitFor(() =>
      expect(result.current.reuseProposals).toEqual([proposal]),
    );
    act(() => {
      void result.current.refreshQuietly();
    });
    await waitFor(() => expect(reads).toBe(2));
    const count = apiMock.get.mock.calls.length;
    await act(async () => {
      await result.current.declineReuse(proposal);
    });
    expect(apiMock.post).toHaveBeenCalledWith(
      `${url()}/zz%20type%2F1/decline`,
      { from_practice_id: 2 },
    );
    expect(apiMock.get).toHaveBeenCalledTimes(count);
    await act(async () => {
      slow.resolve(body([proposal]));
    });
    expect(result.current.reuseProposals).toEqual([next]);
    expect(changed).not.toHaveBeenCalled();
  });
  it("rejects an old writer and ignores a late write", async () => {
    const pending = deferred<unknown>();
    apiMock.post.mockReturnValue(pending.promise);
    const changed = vi.fn();
    const { result, rerender } = renderHook(
      ({ id }) =>
        useRequiredDocuments({ practiceId: id, onDocumentsChanged: changed }),
      { initialProps: { id: 1 } },
    );
    await waitFor(() =>
      expect(result.current.reuseProposals).toEqual([proposal]),
    );
    const old = result.current.confirmReuse;
    let write!: Promise<unknown>;
    act(() => {
      write = old(proposal);
    });
    rerender({ id: 2 });
    await expect(old(proposal)).rejects.toThrow("The practice changed");
    // Practice 2's own read has landed: every read of its load was made before it
    await waitFor(() =>
      expect(result.current.reuseProposals).toEqual([proposal]),
    );
    const count = apiMock.get.mock.calls.length;
    await act(async () => {
      pending.resolve(body([]));
      await write;
    });
    expect(result.current.reuseProposals).toEqual([proposal]);
    expect(apiMock.get).toHaveBeenCalledTimes(count);
    expect(changed).not.toHaveBeenCalled();
    expect(apiMock.post).toHaveBeenCalledTimes(1);
  });
  it("keeps documents when a proposal read fails", async () => {
    const rows = [{ id: 1, document_label: "Zz paper" }];
    apiMock.get.mockImplementation(async (path: string) => {
      if (path.endsWith("/required-documents")) return rows;
      if (path === url()) throw new Error("Zz offline");
      return [];
    });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledWith(url()));
    expect(result.current.documents).toEqual(rows);
    expect(result.current.reuseProposals).toEqual([]);
  });
  it("reads proposals again after upload and deletion", async () => {
    apiMock.post.mockResolvedValue({});
    apiMock.delete.mockResolvedValue(undefined);
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() =>
      expect(result.current.reuseProposals).toEqual([proposal]),
    );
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
});
