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

describe("useRequiredDocuments card offers", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("reads the offers after the documents answered and exposes them", async () => {
    answer({ available: true, documents: [offer] });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() => expect(result.current.cardOffers).toEqual([offer]));
    expect(urlsRead()).toContain(OFFERS_URL);
    expect(urlsRead().indexOf(DOCS_URL)).toBeLessThan(
      urlsRead().indexOf(OFFERS_URL),
    );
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

  it("gives no offers for a body that is not the expected shape", async () => {
    answer([offer]);
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() => expect(urlsRead()).toContain(OFFERS_URL));
    await waitFor(() => expect(result.current.documents).toEqual([slot]));
    expect(result.current.cardOffers).toEqual([]);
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

  it("adds a card document, reloads quietly, re-reads the offers and tells the page once", async () => {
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
    expect(urlsRead()).toEqual(expect.arrayContaining([DOCS_URL, OFFERS_URL]));
    await waitFor(() => expect(result.current.cardOffers).toEqual([]));
    expect(onDocumentsChanged).toHaveBeenCalledTimes(1);
    expect(loading).not.toContain(true);
  });

  it("keeps isLoading false while the reload after an add is pending", async () => {
    answer({ available: true, documents: [offer] });
    apiMock.post.mockResolvedValue({ ...slot, id: 12 });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() => expect(result.current.cardOffers).toEqual([offer]));
    let release: (rows: RequiredDocument[]) => void = () => {};
    apiMock.get.mockImplementation(
      (url: string) =>
        new Promise((resolve) => {
          if (url === DOCS_URL) release = resolve as typeof release;
          else resolve({ available: true, documents: [] });
        }),
    );
    let pending: Promise<unknown> = Promise.resolve();
    act(() => {
      pending = result.current.addCardDocument("birth_certificate");
    });
    await waitFor(() => expect(release).not.toBe(undefined));
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 10));
    });
    expect(result.current.isLoading).toBe(false);
    await act(async () => {
      release([slot]);
      await pending;
    });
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
});
