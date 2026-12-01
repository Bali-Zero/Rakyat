import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type {
  CardDocumentOffer,
  RequiredDocument,
} from "@/lib/types/required-documents";

const apiMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
  delete: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  api: apiMock,
}));

import { useRequiredDocuments } from "./useRequiredDocuments";

const DOCS_URL = "/api/crm/practices/771/required-documents";
const OFFERS_URL = "/api/crm/practices/771/card-documents";

const slot: RequiredDocument = {
  id: 10,
  practice_id: 771,
  document_type: "passport",
  document_label: "Passport",
  description: "Valid passport copy",
  is_required: true,
  uploaded_by_client: false,
  uploaded_file_id: null,
  uploaded_at: null,
  client_notes: null,
  team_member_notes: null,
  status: "pending",
  created_at: "2026-07-27T12:00:00Z",
  updated_at: "2026-07-27T12:00:00Z",
};

const offer: CardDocumentOffer = {
  document_type: "birth_certificate",
  label: "Birth certificate (child)",
  client_text: "Only if you are the child: your birth certificate.",
  condition_text: "only when the applicant is a child",
  provider: "client",
};

function answer(offers: unknown) {
  apiMock.get.mockImplementation(async (url: string) => {
    if (url === DOCS_URL) return [slot];
    if (url === OFFERS_URL) return offers;
    return [];
  });
}

const urlsRead = () => apiMock.get.mock.calls.map(([url]) => url);
const reads = (url: string) => urlsRead().filter((u) => u === url).length;

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe("useRequiredDocuments card offers", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("sends the offers request only after the documents answered, then exposes them", async () => {
    const docs = deferred<RequiredDocument[]>();
    apiMock.get.mockImplementation((url: string) => {
      if (url === DOCS_URL) return docs.promise;
      if (url === OFFERS_URL)
        return Promise.resolve({ available: true, documents: [offer] });
      return Promise.resolve([]);
    });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() => expect(reads(DOCS_URL)).toBe(1));
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 10));
    });
    expect(reads(OFFERS_URL)).toBe(0);
    await act(async () => {
      docs.resolve([slot]);
    });
    await waitFor(() => expect(result.current.cardOffers).toEqual([offer]));
    expect(reads(OFFERS_URL)).toBe(1);
  });

  it("gives no offers when the card is not available", async () => {
    answer({ available: false, documents: [offer] });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() => expect(urlsRead()).toContain(OFFERS_URL));
    await waitFor(() => expect(result.current.documents).toEqual([slot]));
    expect(result.current.cardOffers).toEqual([]);
  });

  it.each([
    ["a body that is not an object of the shape", [offer]],
    ["a null entry", { available: true, documents: [null] }],
    [
      "an entry without a label",
      { available: true, documents: [{ ...offer, label: undefined }] },
    ],
    [
      "an entry with an empty label",
      { available: true, documents: [{ ...offer, label: "" }] },
    ],
    [
      "an entry with an empty key",
      { available: true, documents: [{ ...offer, document_type: "" }] },
    ],
    [
      "a client text that is not a string",
      { available: true, documents: [{ ...offer, client_text: 3 }] },
    ],
    [
      "a wrong provider",
      { available: true, documents: [{ ...offer, provider: "bank" }] },
    ],
    [
      "a numeric condition",
      { available: true, documents: [{ ...offer, condition_text: 7 }] },
    ],
    [
      "two entries with the same key",
      { available: true, documents: [offer, { ...offer, label: "Other" }] },
    ],
    [
      "one bad entry among good ones",
      { available: true, documents: [offer, null, offer] },
    ],
  ])("gives no offers for %s and keeps the documents", async (_n, body) => {
    answer(body);
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() => expect(urlsRead()).toContain(OFFERS_URL));
    await waitFor(() => expect(result.current.documents).toEqual([slot]));
    expect(result.current.cardOffers).toEqual([]);
    expect(result.current.error).toBeNull();
  });

  it("accepts a condition of null and each of the three providers", async () => {
    const all = [
      { ...offer, document_type: "a", condition_text: null, provider: "us" },
      { ...offer, document_type: "b", provider: "sponsor" },
      { ...offer, document_type: "c", provider: "client" },
    ];
    answer({ available: true, documents: all });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() => expect(result.current.cardOffers).toEqual(all));
  });

  it("keeps the documents and says nothing when the offers read fails", async () => {
    apiMock.get.mockImplementation(async (url: string) => {
      if (url === DOCS_URL) return [slot];
      if (url === OFFERS_URL) throw new Error("404");
      return [];
    });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() => expect(result.current.documents).toEqual([slot]));
    await waitFor(() => expect(urlsRead()).toContain(OFFERS_URL));
    expect(result.current.cardOffers).toEqual([]);
    expect(result.current.error).toBeNull();
    expect(result.current.isLoading).toBe(false);
  });

  it("reads no offers without a practice", async () => {
    renderHook(() => useRequiredDocuments({}));
    expect(apiMock.get).not.toHaveBeenCalled();
  });

  it("adds a card document with exactly one documents reload and one offers read, quietly", async () => {
    answer({ available: true, documents: [offer] });
    const created = { ...slot, id: 12, document_type: "birth_certificate" };
    apiMock.post.mockResolvedValue(created);
    const onDocumentsChanged = vi.fn();
    const loading: boolean[] = [];
    const { result } = renderHook(() => {
      const hook = useRequiredDocuments({
        practiceId: 771,
        onDocumentsChanged,
      });
      loading.push(hook.isLoading);
      return hook;
    });
    await waitFor(() => expect(result.current.cardOffers).toEqual([offer]));
    loading.length = 0;
    apiMock.get.mockClear();
    answer({ available: true, documents: [] });

    let returned: unknown;
    await act(async () => {
      returned = await result.current.addCardDocument("birth_certificate");
    });

    expect(apiMock.post).toHaveBeenCalledTimes(1);
    expect(apiMock.post).toHaveBeenCalledWith(OFFERS_URL, {
      document_type: "birth_certificate",
    });
    expect(returned).toEqual(created);
    expect(reads(DOCS_URL)).toBe(1);
    expect(reads(OFFERS_URL)).toBe(1);
    expect(result.current.cardOffers).toEqual([]);
    expect(onDocumentsChanged).toHaveBeenCalledTimes(1);
    expect(loading).not.toContain(true);
  });

  it("stays pending until the offers read of its reload settled, with no second offers request", async () => {
    answer({ available: true, documents: [offer] });
    apiMock.post.mockResolvedValue({ ...slot, id: 12 });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() => expect(result.current.cardOffers).toEqual([offer]));
    const offersRead = deferred<unknown>();
    apiMock.get.mockClear();
    apiMock.get.mockImplementation((url: string) =>
      url === OFFERS_URL ? offersRead.promise : Promise.resolve([slot]),
    );
    let settled = false;
    let pending: Promise<unknown> = Promise.resolve();
    act(() => {
      pending = result.current.addCardDocument("birth_certificate").then(() => {
        settled = true;
      });
    });
    await waitFor(() => expect(reads(OFFERS_URL)).toBe(1));
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
    expect(settled).toBe(false);
    await act(async () => {
      offersRead.resolve({ available: true, documents: [] });
      await pending;
    });
    expect(settled).toBe(true);
    expect(result.current.cardOffers).toEqual([]);
    expect(reads(OFFERS_URL)).toBe(1);
  });

  it("keeps isLoading false while the reload after an add is pending", async () => {
    answer({ available: true, documents: [offer] });
    apiMock.post.mockResolvedValue({ ...slot, id: 12 });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() => expect(result.current.cardOffers).toEqual([offer]));
    const docsRead = deferred<RequiredDocument[]>();
    apiMock.get.mockClear();
    apiMock.get.mockImplementation((url: string) =>
      url === DOCS_URL
        ? docsRead.promise
        : Promise.resolve({ available: true, documents: [] }),
    );
    let pending: Promise<unknown> = Promise.resolve();
    act(() => {
      pending = result.current.addCardDocument("birth_certificate");
    });
    await waitFor(() => expect(reads(DOCS_URL)).toBe(1));
    expect(result.current.isLoading).toBe(false);
    await act(async () => {
      docsRead.resolve([slot]);
      await pending;
    });
    expect(result.current.isLoading).toBe(false);
  });

  it("lets only the newest offers read set the state, even when an older one answers last", async () => {
    answer({ available: true, documents: [offer] });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() => expect(result.current.cardOffers).toEqual([offer]));
    const older = deferred<unknown>();
    const newer = deferred<unknown>();
    const queue = [older, newer];
    apiMock.get.mockImplementation((url: string) =>
      url === OFFERS_URL ? queue.shift()!.promise : Promise.resolve([slot]),
    );
    await act(async () => {
      await result.current.refreshQuietly();
      await result.current.refreshQuietly();
    });
    await act(async () => {
      newer.resolve({ available: true, documents: [] });
    });
    await waitFor(() => expect(result.current.cardOffers).toEqual([]));
    await act(async () => {
      older.resolve({ available: true, documents: [offer] });
      await new Promise((resolve) => setTimeout(resolve, 10));
    });
    expect(result.current.cardOffers).toEqual([]);
  });

  it("sets nothing from an answer that arrives after the practice changed", async () => {
    answer({ available: true, documents: [offer] });
    const { result, rerender } = renderHook(
      ({ id }: { id?: number }) => useRequiredDocuments({ practiceId: id }),
      { initialProps: { id: 771 } as { id?: number } },
    );
    await waitFor(() => expect(result.current.cardOffers).toEqual([offer]));
    const late = deferred<unknown>();
    apiMock.get.mockImplementation((url: string) =>
      url === OFFERS_URL ? late.promise : Promise.resolve([slot]),
    );
    await act(async () => {
      await result.current.refreshQuietly();
    });
    rerender({ id: undefined });
    await act(async () => {
      late.resolve({ available: true, documents: [] });
      await new Promise((resolve) => setTimeout(resolve, 10));
    });
    expect(result.current.cardOffers).toEqual([offer]);
  });

  it("re-reads the offers once when the documents reload of an add fails", async () => {
    answer({ available: true, documents: [offer] });
    const created = { ...slot, id: 12, document_type: "birth_certificate" };
    apiMock.post.mockResolvedValue(created);
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() => expect(result.current.cardOffers).toEqual([offer]));
    apiMock.get.mockClear();
    apiMock.get.mockImplementation(async (url: string) => {
      if (url === DOCS_URL) throw new Error("reload failed");
      return { available: true, documents: [] };
    });
    let returned: unknown;
    await act(async () => {
      returned = await result.current.addCardDocument("birth_certificate");
    });
    expect(returned).toEqual(created);
    expect(reads(OFFERS_URL)).toBe(1);
    expect(result.current.cardOffers).toEqual([]);
    expect(result.current.error).toBe("reload failed");
  });

  it("stays pending until the offers read after a failed documents reload settled", async () => {
    answer({ available: true, documents: [offer] });
    apiMock.post.mockResolvedValue({ ...slot, id: 12 });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() => expect(result.current.cardOffers).toEqual([offer]));
    const offersRead = deferred<unknown>();
    apiMock.get.mockClear();
    apiMock.get.mockImplementation((url: string) =>
      url === DOCS_URL
        ? Promise.reject(new Error("reload failed"))
        : offersRead.promise,
    );
    let settled = false;
    let pending: Promise<unknown> = Promise.resolve();
    act(() => {
      pending = result.current.addCardDocument("birth_certificate").then(() => {
        settled = true;
      });
    });
    await waitFor(() => expect(reads(OFFERS_URL)).toBe(1));
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
    expect(settled).toBe(false);
    await act(async () => {
      offersRead.resolve({ available: true, documents: [] });
      await pending;
    });
    expect(settled).toBe(true);
    expect(result.current.cardOffers).toEqual([]);
    expect(reads(OFFERS_URL)).toBe(1);
  });

  it("launches no offers read for the old practice when the reload of an add fails after the practice changed", async () => {
    const reload = deferred<RequiredDocument[]>();
    const second = { ...slot, id: 20, practice_id: 2 };
    const offerTwo = { ...offer, document_type: "other_paper" };
    const oldDocs = "/api/crm/practices/1/required-documents";
    const oldOffers = "/api/crm/practices/1/card-documents";
    let oldDocsReads = 0;
    apiMock.get.mockImplementation((url: string) => {
      if (url === oldDocs)
        return ++oldDocsReads === 1 ? Promise.resolve([slot]) : reload.promise;
      if (url === oldOffers)
        return Promise.resolve({ available: true, documents: [offer] });
      if (url === "/api/crm/practices/2/required-documents")
        return Promise.resolve([second]);
      if (url === "/api/crm/practices/2/card-documents")
        return Promise.resolve({ available: true, documents: [offerTwo] });
      return Promise.resolve([]);
    });
    apiMock.post.mockResolvedValue({ ...slot, id: 12 });
    const { result, rerender } = renderHook(
      ({ id }: { id: number }) => useRequiredDocuments({ practiceId: id }),
      { initialProps: { id: 1 } },
    );
    await waitFor(() => expect(result.current.cardOffers).toEqual([offer]));
    let pending: Promise<unknown> = Promise.resolve();
    act(() => {
      pending = result.current.addCardDocument("birth_certificate");
    });
    await waitFor(() => expect(reads(oldDocs)).toBe(2));
    rerender({ id: 2 });
    await waitFor(() => expect(result.current.cardOffers).toEqual([offerTwo]));
    await act(async () => {
      reload.reject(new Error("reload failed"));
      await pending;
    });
    expect(reads(oldOffers)).toBe(1);
    expect(result.current.cardOffers).toEqual([offerTwo]);
  });

  it("launches no offers read when a plain documents reload fails", async () => {
    answer({ available: true, documents: [offer] });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() => expect(result.current.cardOffers).toEqual([offer]));
    apiMock.get.mockClear();
    apiMock.get.mockImplementation(async (url: string) => {
      if (url === DOCS_URL) throw new Error("reload failed");
      return { available: true, documents: [] };
    });
    await act(async () => {
      await result.current.refreshQuietly();
    });
    expect(reads(OFFERS_URL)).toBe(0);
    expect(result.current.cardOffers).toEqual([offer]);
  });

  it("sends no offers request for a practice whose documents answer after the practice changed", async () => {
    const first = deferred<RequiredDocument[]>();
    const second = { ...slot, id: 20, practice_id: 2 };
    const offerTwo = { ...offer, document_type: "other_paper" };
    apiMock.get.mockImplementation((url: string) => {
      if (url === "/api/crm/practices/1/required-documents")
        return first.promise;
      if (url === "/api/crm/practices/2/required-documents")
        return Promise.resolve([second]);
      if (url === "/api/crm/practices/2/card-documents")
        return Promise.resolve({ available: true, documents: [offerTwo] });
      return Promise.resolve([]);
    });
    const { result, rerender } = renderHook(
      ({ id }: { id: number }) => useRequiredDocuments({ practiceId: id }),
      { initialProps: { id: 1 } },
    );
    await waitFor(() =>
      expect(reads("/api/crm/practices/1/required-documents")).toBe(1),
    );
    rerender({ id: 2 });
    await waitFor(() => expect(result.current.cardOffers).toEqual([offerTwo]));
    await act(async () => {
      first.resolve([slot]);
      await new Promise((resolve) => setTimeout(resolve, 10));
    });
    expect(reads("/api/crm/practices/1/card-documents")).toBe(0);
    expect(result.current.cardOffers).toEqual([offerTwo]);
  });

  it("keeps the newer offers when the older read fails after them", async () => {
    answer({ available: false, documents: [] });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() => expect(reads(OFFERS_URL)).toBe(1));
    const older = deferred<unknown>();
    const newer = deferred<unknown>();
    const queue = [older, newer];
    apiMock.get.mockImplementation((url: string) =>
      url === OFFERS_URL ? queue.shift()!.promise : Promise.resolve([slot]),
    );
    await act(async () => {
      await result.current.refreshQuietly();
      await result.current.refreshQuietly();
    });
    await act(async () => {
      newer.resolve({ available: true, documents: [offer] });
    });
    await waitFor(() => expect(result.current.cardOffers).toEqual([offer]));
    await act(async () => {
      older.reject(new Error("late failure"));
      await new Promise((resolve) => setTimeout(resolve, 10));
    });
    expect(result.current.cardOffers).toEqual([offer]);
  });

  it("refreshQuietly(true) settles only after the offers read answered", async () => {
    answer({ available: true, documents: [offer] });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() => expect(result.current.cardOffers).toEqual([offer]));
    const offersRead = deferred<unknown>();
    apiMock.get.mockClear();
    apiMock.get.mockImplementation((url: string) =>
      url === OFFERS_URL ? offersRead.promise : Promise.resolve([slot]),
    );
    let settled = false;
    let pending: Promise<unknown> = Promise.resolve();
    act(() => {
      pending = result.current.refreshQuietly(true).then(() => {
        settled = true;
      });
    });
    await waitFor(() => expect(reads(OFFERS_URL)).toBe(1));
    await act(async () => {});
    expect(settled).toBe(false);
    await act(async () => {
      offersRead.resolve({ available: true, documents: [] });
      await pending;
    });
    expect(settled).toBe(true);
    expect(result.current.cardOffers).toEqual([]);
  });

  it("refreshQuietly() settles without waiting for the offers read", async () => {
    answer({ available: true, documents: [offer] });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() => expect(result.current.cardOffers).toEqual([offer]));
    const offersRead = deferred<unknown>();
    apiMock.get.mockClear();
    apiMock.get.mockImplementation((url: string) =>
      url === OFFERS_URL ? offersRead.promise : Promise.resolve([slot]),
    );
    let settled = false;
    let pending: Promise<unknown> = Promise.resolve();
    act(() => {
      pending = result.current.refreshQuietly().then(() => {
        settled = true;
      });
    });
    await waitFor(() => expect(reads(OFFERS_URL)).toBe(1));
    await waitFor(() => expect(settled).toBe(true), { timeout: 500 });
    expect(result.current.cardOffers).toEqual([offer]);
    await act(async () => {
      offersRead.resolve({ available: true, documents: [] });
      await pending;
    });
    await waitFor(() => expect(result.current.cardOffers).toEqual([]));
  });

  it("refreshes quietly: documents and offers re-read, isLoading false while the read is pending", async () => {
    answer({ available: true, documents: [offer] });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() => expect(result.current.cardOffers).toEqual([offer]));
    const docsRead = deferred<RequiredDocument[]>();
    apiMock.get.mockClear();
    apiMock.get.mockImplementation((url: string) =>
      url === DOCS_URL
        ? docsRead.promise
        : Promise.resolve({ available: true, documents: [offer] }),
    );
    let pending: Promise<unknown> = Promise.resolve();
    act(() => {
      pending = result.current.refreshQuietly();
    });
    await waitFor(() => expect(reads(DOCS_URL)).toBe(1));
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 10));
    });
    expect(result.current.isLoading).toBe(false);
    await act(async () => {
      docsRead.resolve([slot]);
      await pending;
    });
    await waitFor(() => expect(reads(OFFERS_URL)).toBe(1));
    expect(result.current.isLoading).toBe(false);
  });

  it("rethrows a rejected post, reads nothing again and tells nobody", async () => {
    answer({ available: true, documents: [offer] });
    const refused = new Error("refused");
    apiMock.post.mockRejectedValue(refused);
    const onDocumentsChanged = vi.fn();
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771, onDocumentsChanged }),
    );
    await waitFor(() => expect(result.current.cardOffers).toEqual([offer]));
    apiMock.get.mockClear();

    await act(async () => {
      await expect(
        result.current.addCardDocument("birth_certificate"),
      ).rejects.toBe(refused);
    });

    expect(apiMock.get).not.toHaveBeenCalled();
    expect(onDocumentsChanged).not.toHaveBeenCalled();
    expect(result.current.isLoading).toBe(false);
    expect(result.current.cardOffers).toEqual([offer]);
  });

  type Hook = ReturnType<typeof useRequiredDocuments>;
  const WRITES: [
    name: string,
    succeed: () => void,
    fail: () => void,
    hold: (promise: Promise<unknown>) => void,
    run: (hook: Hook) => Promise<unknown>,
  ][] = [
    [
      "deleteDocument",
      () => apiMock.delete.mockResolvedValue(undefined),
      () => apiMock.delete.mockRejectedValue(new Error("refused")),
      (promise) => apiMock.delete.mockReturnValue(promise),
      (hook) => hook.deleteDocument(10),
    ],
    [
      "requestDocument",
      () =>
        apiMock.post.mockResolvedValue({
          request_id: 5,
          document: { ...slot, id: 12 },
        }),
      () => apiMock.post.mockRejectedValue(new Error("refused")),
      (promise) => apiMock.post.mockReturnValue(promise),
      (hook) =>
        hook.requestDocument({
          document_label: "Proof of accommodation",
          client_text: "A hotel booking.",
          reason: "Asked at the counter.",
        }),
    ],
    [
      "addDocument",
      () => apiMock.post.mockResolvedValue({ ...slot, id: 13 }),
      () => apiMock.post.mockRejectedValue(new Error("refused")),
      (promise) => apiMock.post.mockReturnValue(promise),
      (hook) =>
        hook.addDocument({
          document_type: "photo",
          document_label: "Recent photo",
        }),
    ],
  ];

  describe.each(WRITES)("after %s", (_name, succeed, fail, hold, run) => {
    const other = { ...offer, document_type: "other_paper" };

    it("reads the offers once and exposes the answer", async () => {
      answer({ available: true, documents: [offer] });
      succeed();
      const { result } = renderHook(() =>
        useRequiredDocuments({ practiceId: 771 }),
      );
      await waitFor(() => expect(result.current.cardOffers).toEqual([offer]));
      apiMock.get.mockClear();
      answer({ available: true, documents: [offer, other] });
      await act(async () => {
        await run(result.current);
      });
      await waitFor(() =>
        expect(result.current.cardOffers).toEqual([offer, other]),
      );
      expect(reads(OFFERS_URL)).toBe(1);
    });

    it("reads no offers when the write fails, and rethrows", async () => {
      answer({ available: true, documents: [offer] });
      fail();
      const { result } = renderHook(() =>
        useRequiredDocuments({ practiceId: 771 }),
      );
      await waitFor(() => expect(result.current.cardOffers).toEqual([offer]));
      apiMock.get.mockClear();
      await act(async () => {
        await expect(run(result.current)).rejects.toThrow("refused");
      });
      expect(reads(OFFERS_URL)).toBe(0);
      expect(result.current.cardOffers).toEqual([offer]);
    });

    it("does not wait for the offers read", async () => {
      answer({ available: true, documents: [offer] });
      succeed();
      const { result } = renderHook(() =>
        useRequiredDocuments({ practiceId: 771 }),
      );
      await waitFor(() => expect(result.current.cardOffers).toEqual([offer]));
      const offersRead = deferred<unknown>();
      apiMock.get.mockClear();
      apiMock.get.mockImplementation((url: string) =>
        url === OFFERS_URL ? offersRead.promise : Promise.resolve([slot]),
      );
      let settled = false;
      await act(async () => {
        await run(result.current);
        settled = true;
      });
      expect(settled).toBe(true);
      expect(reads(OFFERS_URL)).toBe(1);
      await act(async () => {
        offersRead.resolve({ available: true, documents: [] });
      });
      await waitFor(() => expect(result.current.cardOffers).toEqual([]));
    });

    it("reads no offers for the old practice when it settles after the practice changed", async () => {
      const oldOffers = "/api/crm/practices/1/card-documents";
      apiMock.get.mockImplementation((url: string) => {
        if (url === oldOffers)
          return Promise.resolve({ available: true, documents: [offer] });
        if (url === "/api/crm/practices/2/card-documents")
          return Promise.resolve({ available: true, documents: [other] });
        return Promise.resolve([slot]);
      });
      const write = deferred<unknown>();
      hold(write.promise);
      const { result, rerender } = renderHook(
        ({ id }: { id: number }) => useRequiredDocuments({ practiceId: id }),
        { initialProps: { id: 1 } },
      );
      await waitFor(() => expect(result.current.cardOffers).toEqual([offer]));
      let pending: Promise<unknown> = Promise.resolve();
      act(() => {
        pending = run(result.current);
      });
      rerender({ id: 2 });
      await waitFor(() => expect(result.current.cardOffers).toEqual([other]));
      await act(async () => {
        write.resolve({
          request_id: 5,
          document: { ...slot, id: 12 },
          ...slot,
        });
        await pending;
      });
      expect(reads(oldOffers)).toBe(1);
      expect(result.current.cardOffers).toEqual([other]);
    });
  });
});
