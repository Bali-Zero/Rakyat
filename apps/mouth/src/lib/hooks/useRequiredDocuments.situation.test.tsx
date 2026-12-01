import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/error-handler";
import type {
  RequiredDocument,
  SituationQuestion,
} from "@/lib/types/required-documents";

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

import { useRequiredDocuments } from "./useRequiredDocuments";

const DOCS_URL = "/api/crm/practices/771/required-documents";
const OFFERS_URL = "/api/crm/practices/771/card-documents";
const SITUATION_URL = "/api/crm/practices/771/situation";
const ANSWER_URL = "/api/crm/practices/771/situation/lives_with_family";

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

const question: SituationQuestion = {
  key: "lives_with_family",
  question: "Does the applicant live with family?",
  fact_of: "applicant",
  answers: [
    { value: "yes", label: "Yes" },
    { value: "no", label: "No" },
  ],
  value: null,
  source: null,
  adds: {
    yes: [
      { document_type: "family_card", label: "Family card", also_needs: [] },
    ],
    no: [],
  },
};

function serve(situation: unknown) {
  apiMock.get.mockImplementation(async (url: string) => {
    if (url === DOCS_URL) return [slot];
    if (url === OFFERS_URL) return { available: true, documents: [] };
    if (url === SITUATION_URL) return situation;
    return [];
  });
}

const urlsRead = () => apiMock.get.mock.calls.map(([url]) => url);
const reads = (url: string) => urlsRead().filter((u) => u === url).length;

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

describe("useRequiredDocuments situation", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("reads the questions with the documents and exposes them", async () => {
    serve({ available: true, questions: [question] });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() =>
      expect(result.current.situationQuestions).toEqual([question]),
    );
    expect(reads(SITUATION_URL)).toBe(1);
    expect(typeof result.current.answerSituation).toBe("function");
  });

  it("starts with no questions and reads none without a practice", async () => {
    const { result } = renderHook(() => useRequiredDocuments({}));
    expect(result.current.situationQuestions).toEqual([]);
    expect(apiMock.get).not.toHaveBeenCalled();
  });

  it("gives no questions when the card is not available", async () => {
    serve({ available: false, questions: [question] });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() => expect(urlsRead()).toContain(SITUATION_URL));
    await waitFor(() => expect(result.current.documents).toEqual([slot]));
    expect(result.current.situationQuestions).toEqual([]);
    expect(result.current.error).toBeNull();
  });

  it("gives no questions and no error when the read fails", async () => {
    apiMock.get.mockImplementation(async (url: string) => {
      if (url === DOCS_URL) return [slot];
      if (url === SITUATION_URL) throw new Error("500");
      return [];
    });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() => expect(result.current.documents).toEqual([slot]));
    await waitFor(() => expect(urlsRead()).toContain(SITUATION_URL));
    expect(result.current.situationQuestions).toEqual([]);
    expect(result.current.error).toBeNull();
  });

  it.each([
    ["a body that is a list", [question]],
    ["a null question", { available: true, questions: [null] }],
    [
      "a question without answers",
      { available: true, questions: [{ ...question, answers: undefined }] },
    ],
    [
      "a question with an empty list of answers",
      { available: true, questions: [{ ...question, answers: [] }] },
    ],
    [
      "an answer without a label",
      {
        available: true,
        questions: [
          {
            ...question,
            answers: [{ value: "yes" }, { value: "no", label: "No" }],
          },
        ],
      },
    ],
    [
      "an adds row without a label",
      {
        available: true,
        questions: [
          {
            ...question,
            adds: { yes: [{ document_type: "family_card", also_needs: [] }] },
          },
        ],
      },
    ],
    [
      "an adds row whose also_needs is not a list",
      {
        available: true,
        questions: [
          {
            ...question,
            adds: {
              yes: [
                {
                  document_type: "family_card",
                  label: "Family card",
                  also_needs: "x",
                },
              ],
            },
          },
        ],
      },
    ],
    [
      "an adds value that is not a list",
      { available: true, questions: [{ ...question, adds: { yes: {} } }] },
    ],
    [
      "a source that is not known",
      { available: true, questions: [{ ...question, source: "guessed" }] },
    ],
    [
      "a value that is a number",
      { available: true, questions: [{ ...question, value: 3 }] },
    ],
    [
      "two questions with the same key",
      { available: true, questions: [question, question] },
    ],
    [
      "one bad question among good ones",
      {
        available: true,
        questions: [question, { ...question, key: "other", question: "" }],
      },
    ],
  ])("gives no questions for %s and keeps the documents", async (_n, body) => {
    serve(body);
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() => expect(urlsRead()).toContain(SITUATION_URL));
    await waitFor(() => expect(result.current.documents).toEqual([slot]));
    expect(result.current.situationQuestions).toEqual([]);
    expect(result.current.error).toBeNull();
  });

  it("accepts a confirmed and a proposed answer", async () => {
    const answered: SituationQuestion[] = [
      { ...question, key: "a", value: "yes", source: "confirmed" },
      { ...question, key: "b", value: "no", source: "proposed" },
    ];
    serve({ available: true, questions: answered });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() =>
      expect(result.current.situationQuestions).toEqual(answered),
    );
  });

  it("does not let a stale read overwrite a newer one", async () => {
    const first = deferred<unknown>();
    const second = deferred<unknown>();
    const queue = [first, second];
    apiMock.get.mockImplementation((url: string) => {
      if (url === SITUATION_URL) return queue.shift()?.promise;
      if (url === DOCS_URL) return Promise.resolve([slot]);
      if (url === OFFERS_URL)
        return Promise.resolve({ available: true, documents: [] });
      return Promise.resolve([]);
    });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() => expect(reads(SITUATION_URL)).toBe(1));
    act(() => {
      void result.current.refreshQuietly();
    });
    await waitFor(() => expect(reads(SITUATION_URL)).toBe(2));
    const older = { ...question, question: "Older read" };
    const newer = { ...question, question: "Newer read" };
    await act(async () => {
      second.resolve({ available: true, questions: [newer] });
    });
    await waitFor(() =>
      expect(result.current.situationQuestions).toEqual([newer]),
    );
    await act(async () => {
      first.resolve({ available: true, questions: [older] });
    });
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 10));
    });
    expect(result.current.situationQuestions).toEqual([newer]);
  });

  it("drops a read that returns after the practice changed", async () => {
    const late = deferred<unknown>();
    apiMock.get.mockImplementation((url: string) => {
      if (url === "/api/crm/practices/771/situation") return late.promise;
      if (url === "/api/crm/practices/772/situation")
        return Promise.resolve({
          available: true,
          questions: [{ ...question, question: "Practice 772" }],
        });
      if (url.endsWith("/required-documents")) return Promise.resolve([slot]);
      if (url.endsWith("/card-documents"))
        return Promise.resolve({ available: true, documents: [] });
      return Promise.resolve([]);
    });
    const { result, rerender } = renderHook(
      ({ id }: { id: number }) => useRequiredDocuments({ practiceId: id }),
      { initialProps: { id: 771 } },
    );
    await waitFor(() => expect(reads(SITUATION_URL)).toBe(1));
    rerender({ id: 772 });
    await waitFor(() =>
      expect(result.current.situationQuestions.map((q) => q.question)).toEqual([
        "Practice 772",
      ]),
    );
    await act(async () => {
      late.resolve({
        available: true,
        questions: [{ ...question, question: "Practice 771" }],
      });
    });
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 10));
    });
    expect(result.current.situationQuestions.map((q) => q.question)).toEqual([
      "Practice 772",
    ]);
  });

  it("answers with the PUT, reads documents, offers and questions again, tells the page and returns the result", async () => {
    serve({ available: true, questions: [question] });
    const outcome = {
      key: "lives_with_family",
      value: "yes",
      added: [{ ...slot, id: 12, document_type: "family_card" }],
      no_longer_applies: [],
    };
    apiMock.put.mockResolvedValue(outcome);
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
    await waitFor(() =>
      expect(result.current.situationQuestions).toEqual([question]),
    );
    loading.length = 0;
    apiMock.get.mockClear();
    const answered = { ...question, value: "yes", source: "confirmed" };
    serve({ available: true, questions: [answered] });

    let returned: unknown;
    await act(async () => {
      returned = await result.current.answerSituation(
        "lives_with_family",
        "yes",
      );
    });

    expect(apiMock.put).toHaveBeenCalledTimes(1);
    expect(apiMock.put).toHaveBeenCalledWith(ANSWER_URL, { value: "yes" });
    expect(returned).toEqual(outcome);
    expect(reads(DOCS_URL)).toBe(1);
    expect(reads(OFFERS_URL)).toBe(1);
    expect(reads(SITUATION_URL)).toBe(1);
    expect(result.current.situationQuestions).toEqual([answered]);
    expect(onDocumentsChanged).toHaveBeenCalledTimes(1);
    expect(loading).not.toContain(true);
  });

  it("stays pending until the questions read of its reload settled", async () => {
    serve({ available: true, questions: [question] });
    apiMock.put.mockResolvedValue({
      key: "lives_with_family",
      value: "yes",
      added: [],
      no_longer_applies: [],
    });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() =>
      expect(result.current.situationQuestions).toEqual([question]),
    );
    const read = deferred<unknown>();
    apiMock.get.mockClear();
    apiMock.get.mockImplementation((url: string) =>
      url === SITUATION_URL ? read.promise : Promise.resolve([slot]),
    );
    let settled = false;
    let pending: Promise<unknown> = Promise.resolve();
    act(() => {
      pending = result.current
        .answerSituation("lives_with_family", "yes")
        .then(() => {
          settled = true;
        });
    });
    await waitFor(() => expect(reads(SITUATION_URL)).toBe(1));
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
    expect(settled).toBe(false);
    await act(async () => {
      read.resolve({ available: true, questions: [] });
      await pending;
    });
    expect(settled).toBe(true);
    expect(result.current.situationQuestions).toEqual([]);
  });

  it("rethrows a 409 and reloads nothing", async () => {
    serve({ available: true, questions: [question] });
    const refusal = new ApiError("conflict", 409, {
      detail: { code: "practice_closed", message: "closed" },
    });
    apiMock.put.mockRejectedValue(refusal);
    const onDocumentsChanged = vi.fn();
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771, onDocumentsChanged }),
    );
    await waitFor(() =>
      expect(result.current.situationQuestions).toEqual([question]),
    );
    apiMock.get.mockClear();

    let thrown: unknown;
    await act(async () => {
      try {
        await result.current.answerSituation("lives_with_family", "yes");
      } catch (err) {
        thrown = err;
      }
    });

    expect(thrown).toBe(refusal);
    expect(apiMock.get).not.toHaveBeenCalled();
    expect(onDocumentsChanged).not.toHaveBeenCalled();
  });

  it("reads the questions again after a card document was added", async () => {
    serve({ available: true, questions: [question] });
    apiMock.post.mockResolvedValue({ ...slot, id: 12 });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771 }),
    );
    await waitFor(() =>
      expect(result.current.situationQuestions).toEqual([question]),
    );
    apiMock.get.mockClear();
    const changed = { ...question, adds: { yes: [], no: [] } };
    serve({ available: true, questions: [changed] });

    await act(async () => {
      await result.current.addCardDocument("family_card");
    });

    expect(reads(SITUATION_URL)).toBe(1);
    expect(result.current.situationQuestions).toEqual([changed]);
  });

  describe.each([
    [
      "deleteDocument",
      async (hook: ReturnType<typeof useRequiredDocuments>) => {
        await hook.deleteDocument(10);
      },
    ],
    [
      "addDocument",
      async (hook: ReturnType<typeof useRequiredDocuments>) => {
        await hook.addDocument({
          document_type: "other",
          document_label: "Other",
        });
      },
    ],
    [
      "requestDocument",
      async (hook: ReturnType<typeof useRequiredDocuments>) => {
        await hook.requestDocument({
          document_label: "Other",
          client_text: "Please send it.",
          reason: "The case needs it.",
        });
      },
    ],
  ])("after %s", (_name, write) => {
    it("reads the questions once more and exposes the result", async () => {
      serve({ available: true, questions: [question] });
      const { result } = renderHook(() =>
        useRequiredDocuments({ practiceId: 771 }),
      );
      await waitFor(() =>
        expect(result.current.situationQuestions).toEqual([question]),
      );
      apiMock.get.mockClear();
      apiMock.delete.mockResolvedValue(undefined);
      apiMock.post.mockResolvedValue({
        ...slot,
        id: 13,
        document: { ...slot, id: 13 },
      });
      const changed = { ...question, adds: { yes: [], no: [] } };
      serve({ available: true, questions: [changed] });

      await act(async () => {
        await write(result.current);
      });

      await waitFor(() => expect(reads(SITUATION_URL)).toBe(1));
      await waitFor(() =>
        expect(result.current.situationQuestions).toEqual([changed]),
      );
    });

    it("reads nothing when the practice changed meanwhile", async () => {
      serve({ available: true, questions: [question] });
      const { result, rerender } = renderHook(
        ({ id }: { id: number }) => useRequiredDocuments({ practiceId: id }),
        { initialProps: { id: 771 } },
      );
      await waitFor(() =>
        expect(result.current.situationQuestions).toEqual([question]),
      );
      const inFlight = deferred<unknown>();
      apiMock.delete.mockReturnValue(inFlight.promise);
      apiMock.post.mockReturnValue(inFlight.promise);
      let pending: Promise<unknown> = Promise.resolve();
      act(() => {
        pending = write(result.current).catch(() => undefined);
      });
      rerender({ id: 772 });
      await waitFor(() =>
        expect(urlsRead()).toContain("/api/crm/practices/772/situation"),
      );
      apiMock.get.mockClear();
      await act(async () => {
        inFlight.resolve({ ...slot, id: 13, document: { ...slot, id: 13 } });
        await pending;
        await new Promise((resolve) => setTimeout(resolve, 10));
      });
      expect(reads(SITUATION_URL)).toBe(0);
    });
  });

  it.each([
    ["a failed read", () => Promise.reject(new Error("500"))],
    [
      "a card that is not available",
      () => Promise.resolve({ available: false, questions: [question] }),
    ],
    [
      "a malformed body",
      () =>
        Promise.resolve({
          available: true,
          questions: [{ ...question, answers: undefined }],
        }),
    ],
  ])(
    "gives no questions after a good read when the next one is %s",
    async (_name, bad) => {
      serve({ available: true, questions: [question] });
      const { result } = renderHook(() =>
        useRequiredDocuments({ practiceId: 771 }),
      );
      await waitFor(() =>
        expect(result.current.situationQuestions).toEqual([question]),
      );
      apiMock.get.mockImplementation((url: string) => {
        if (url === SITUATION_URL) return bad();
        if (url === DOCS_URL) return Promise.resolve([slot]);
        if (url === OFFERS_URL)
          return Promise.resolve({ available: true, documents: [] });
        return Promise.resolve([]);
      });
      await act(async () => {
        await result.current.refreshQuietly(true);
      });
      expect(result.current.situationQuestions).toEqual([]);
      expect(result.current.error).toBeNull();
    },
  );

  it("drops an old read that resolves while the new practice's documents are still pending", async () => {
    const oldRead = deferred<unknown>();
    const newDocs = deferred<unknown>();
    apiMock.get.mockImplementation((url: string) => {
      if (url === SITUATION_URL) return oldRead.promise;
      if (url === "/api/crm/practices/772/required-documents")
        return newDocs.promise;
      if (url.endsWith("/required-documents")) return Promise.resolve([slot]);
      if (url.endsWith("/card-documents"))
        return Promise.resolve({ available: true, documents: [] });
      return Promise.resolve([]);
    });
    const { result, rerender } = renderHook(
      ({ id }: { id: number }) => useRequiredDocuments({ practiceId: id }),
      { initialProps: { id: 771 } },
    );
    await waitFor(() => expect(reads(SITUATION_URL)).toBe(1));
    rerender({ id: 772 });
    await waitFor(() =>
      expect(urlsRead()).toContain("/api/crm/practices/772/required-documents"),
    );
    await act(async () => {
      oldRead.resolve({ available: true, questions: [question] });
    });
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 10));
    });
    expect(result.current.situationQuestions).toEqual([]);
    expect(urlsRead()).not.toContain("/api/crm/practices/772/situation");
  });

  it("never exposes one practice's questions on another, not even before its own read", async () => {
    serve({ available: true, questions: [question] });
    const { result, rerender } = renderHook(
      ({ id }: { id: number }) => useRequiredDocuments({ practiceId: id }),
      { initialProps: { id: 771 } },
    );
    await waitFor(() =>
      expect(result.current.situationQuestions).toEqual([question]),
    );
    const seen: SituationQuestion[][] = [];
    apiMock.get.mockImplementation(() => new Promise(() => undefined));
    rerender({ id: 772 });
    seen.push(result.current.situationQuestions);
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 10));
    });
    seen.push(result.current.situationQuestions);
    expect(seen).toEqual([[], []]);
  });

  it("issues the questions read before it tells the page", async () => {
    serve({ available: true, questions: [question] });
    apiMock.put.mockResolvedValue({
      key: "lives_with_family",
      value: "yes",
      added: [],
      no_longer_applies: [],
    });
    const order: string[] = [];
    const onDocumentsChanged = vi.fn(() => {
      order.push("changed");
    });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771, onDocumentsChanged }),
    );
    await waitFor(() =>
      expect(result.current.situationQuestions).toEqual([question]),
    );
    apiMock.get.mockImplementation(async (url: string) => {
      if (url === SITUATION_URL) {
        order.push("situation");
        return { available: true, questions: [question] };
      }
      if (url === DOCS_URL) return [slot];
      if (url === OFFERS_URL) return { available: true, documents: [] };
      return [];
    });
    await act(async () => {
      await result.current.answerSituation("lives_with_family", "yes");
    });
    expect(order).toEqual(["situation", "changed"]);
  });

  it("returns the result of an answer sent for a practice that changed meanwhile, and reads nothing for it", async () => {
    serve({ available: true, questions: [question] });
    const inFlight = deferred<unknown>();
    apiMock.put.mockReturnValue(inFlight.promise);
    const onDocumentsChanged = vi.fn();
    const { result, rerender } = renderHook(
      ({ id }: { id: number }) =>
        useRequiredDocuments({ practiceId: id, onDocumentsChanged }),
      { initialProps: { id: 771 } },
    );
    await waitFor(() =>
      expect(result.current.situationQuestions).toEqual([question]),
    );
    let pending: Promise<unknown> = Promise.resolve();
    act(() => {
      pending = result.current.answerSituation("lives_with_family", "yes");
    });
    rerender({ id: 772 });
    await waitFor(() =>
      expect(urlsRead()).toContain("/api/crm/practices/772/situation"),
    );
    apiMock.get.mockClear();
    const outcome = {
      key: "lives_with_family",
      value: "yes",
      added: [],
      no_longer_applies: [],
    };
    let returned: unknown;
    await act(async () => {
      inFlight.resolve(outcome);
      returned = await pending;
    });
    expect(returned).toEqual(outcome);
    expect(apiMock.get).not.toHaveBeenCalled();
    expect(onDocumentsChanged).not.toHaveBeenCalled();
  });

  it("refuses to answer without a practice", async () => {
    const { result } = renderHook(() => useRequiredDocuments({}));
    await expect(
      result.current.answerSituation("lives_with_family", "yes"),
    ).rejects.toThrow("Practice ID required");
    expect(apiMock.put).not.toHaveBeenCalled();
  });
});
