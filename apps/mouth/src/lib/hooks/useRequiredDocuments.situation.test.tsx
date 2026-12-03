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
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe("useRequiredDocuments situation", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("notifies once before the accepted answer reload finishes", async () => {
    serve({ available: true, questions: [question] });
    apiMock.put.mockResolvedValue({
      key: "zz",
      value: "yes",
      added: [],
      no_longer_applies: [],
    });
    const listener = vi.fn();
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771, onSituationAnswered: listener }),
    );
    await waitFor(() => expect(result.current.documents).toEqual([slot]));
    const held = deferred<unknown>();
    apiMock.get.mockClear();
    apiMock.get.mockImplementation((url: string) =>
      url === DOCS_URL ? held.promise : Promise.resolve([]),
    );
    let pending: Promise<unknown> = Promise.resolve();
    act(() => {
      pending = result.current.answerSituation("zz", "yes");
    });
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledWith(DOCS_URL));
    expect(listener).toHaveBeenCalledTimes(1);
    await act(async () => {
      held.resolve([slot]);
      await pending;
    });
    expect(listener).toHaveBeenCalledTimes(1);
  });

  it("does not notify when the answer is refused", async () => {
    serve({ available: true, questions: [question] });
    apiMock.put.mockRejectedValue(new Error("Zz refusal"));
    const listener = vi.fn();
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771, onSituationAnswered: listener }),
    );
    await waitFor(() => expect(result.current.documents).toEqual([slot]));
    await act(async () => {
      await expect(result.current.answerSituation("zz", "yes")).rejects.toThrow(
        "Zz refusal",
      );
    });
    expect(listener).not.toHaveBeenCalled();
  });

  it("notifies the original listener if the practice changes during the answer", async () => {
    serve({ available: true, questions: [question] });
    const held = deferred<unknown>();
    apiMock.put.mockReturnValue(held.promise);
    const first = vi.fn();
    const second = vi.fn();
    const { result, rerender } = renderHook(
      ({ id, listener }) =>
        useRequiredDocuments({ practiceId: id, onSituationAnswered: listener }),
      { initialProps: { id: 771, listener: first } },
    );
    await waitFor(() => expect(result.current.documents).toEqual([slot]));
    let pending: Promise<unknown> = Promise.resolve();
    act(() => {
      pending = result.current.answerSituation("zz", "yes");
    });
    rerender({ id: 772, listener: second });
    await waitFor(() =>
      expect(apiMock.get).toHaveBeenCalledWith(
        "/api/crm/practices/772/required-documents",
      ),
    );
    apiMock.get.mockClear();
    const outcome = {
      key: "zz",
      value: "yes",
      added: [],
      no_longer_applies: [],
    };
    await act(async () => {
      held.resolve(outcome);
      expect(await pending).toEqual(outcome);
    });
    expect(first).toHaveBeenCalledTimes(1);
    expect(second).not.toHaveBeenCalled();
    expect(apiMock.get).not.toHaveBeenCalled();
  });

  it("reloads and reports an accepted answer even when its listener throws", async () => {
    serve({ available: true, questions: [question] });
    const outcome = {
      key: "zz",
      value: "yes",
      added: [],
      no_longer_applies: [],
    };
    apiMock.put.mockResolvedValue(outcome);
    const listener = vi.fn(() => {
      throw new Error("Zz listener");
    });
    const changed = vi.fn();
    const { result } = renderHook(() =>
      useRequiredDocuments({
        practiceId: 771,
        onSituationAnswered: listener,
        onDocumentsChanged: changed,
      }),
    );
    await waitFor(() => expect(result.current.documents).toEqual([slot]));
    apiMock.get.mockClear();
    await act(async () => {
      expect(await result.current.answerSituation("zz", "yes")).toEqual(
        outcome,
      );
    });
    expect(listener).toHaveBeenCalledTimes(1);
    expect(apiMock.get).toHaveBeenCalledWith(DOCS_URL);
    expect(changed).toHaveBeenCalledTimes(1);
  });

  it("does not notify for loads, rereads or other writes", async () => {
    serve({ available: true, questions: [question] });
    apiMock.post.mockResolvedValue({ ...slot, document: slot });
    apiMock.patch.mockResolvedValue({ ...slot, document: slot });
    apiMock.delete.mockResolvedValue(undefined);
    const listener = vi.fn();
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 771, onSituationAnswered: listener }),
    );
    await waitFor(() => expect(result.current.documents).toEqual([slot]));
    await act(async () => {
      await result.current.refreshQuietly(true);
      await result.current.addDocument({
        document_type: "zz",
        document_label: "Zz",
      });
      await result.current.requestDocument({
        document_label: "Zz",
        client_text: "Zz",
        reason: "Zz",
      });
      await result.current.correctRequestText(1, "Zz");
      await result.current.updateDocument(10, { status: "verified" });
      await result.current.deleteDocument(10);
      await result.current.uploadClientDocument({
        required_doc_id: 10,
        file: "zz",
        file_name: "zz.pdf",
      });
      await result.current.addCardDocument("zz");
    });
    expect(listener).not.toHaveBeenCalled();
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
            adds: {
              yes: [{ document_type: "family_card", also_needs: [] }],
              no: [],
            },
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
              no: [],
            },
          },
        ],
      },
    ],
    [
      "an adds value that is not a list",
      {
        available: true,
        questions: [{ ...question, adds: { yes: {}, no: [] } }],
      },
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

  describe("nothing of the old practice outlives it", () => {
    const outcomeBody = {
      key: "lives_with_family",
      value: "yes",
      added: [],
      no_longer_applies: [],
    };

    // Every read answers at once, except the documents of practice 771 once `hold` is set
    function serveWithHeldDocuments() {
      const reload = deferred<unknown>();
      let hold = false;
      apiMock.get.mockImplementation((url: string) => {
        if (url === DOCS_URL)
          return hold ? reload.promise : Promise.resolve([slot]);
        if (url.endsWith("/situation"))
          return Promise.resolve({ available: true, questions: [question] });
        if (url.endsWith("/card-documents"))
          return Promise.resolve({ available: true, documents: [] });
        return Promise.resolve([]);
      });
      return {
        reload,
        hold: () => {
          hold = true;
        },
      };
    }

    function mountPractice(onDocumentsChanged = vi.fn()) {
      return {
        onDocumentsChanged,
        ...renderHook(
          ({ id }: { id: number }) =>
            useRequiredDocuments({ practiceId: id, onDocumentsChanged }),
          { initialProps: { id: 771 } },
        ),
      };
    }

    it("does not tell the page when the practice changed during the reload of an answer", async () => {
      const held = serveWithHeldDocuments();
      apiMock.put.mockResolvedValue(outcomeBody);
      const { result, rerender, onDocumentsChanged } = mountPractice();
      await waitFor(() =>
        expect(result.current.situationQuestions).toEqual([question]),
      );
      held.hold();
      apiMock.get.mockClear();
      let pending: Promise<unknown> = Promise.resolve();
      act(() => {
        pending = result.current.answerSituation("lives_with_family", "yes");
      });
      await waitFor(() => expect(reads(DOCS_URL)).toBe(1));
      rerender({ id: 772 });
      await act(async () => {
        held.reload.resolve([slot]);
        await pending;
      });
      expect(onDocumentsChanged).not.toHaveBeenCalled();
    });

    it("reloads nothing and announces nothing when the practice changed during the POST of a card document", async () => {
      serveWithHeldDocuments();
      const post = deferred<unknown>();
      apiMock.post.mockReturnValue(post.promise);
      const { result, rerender, onDocumentsChanged } = mountPractice();
      await waitFor(() =>
        expect(result.current.situationQuestions).toEqual([question]),
      );
      let pending: Promise<unknown> = Promise.resolve();
      act(() => {
        pending = result.current.addCardDocument("family_card");
      });
      rerender({ id: 772 });
      await waitFor(() =>
        expect(urlsRead()).toContain("/api/crm/practices/772/situation"),
      );
      apiMock.get.mockClear();
      const created = { ...slot, id: 12 };
      let returned: unknown;
      await act(async () => {
        post.resolve(created);
        returned = await pending;
      });
      expect(returned).toEqual(created);
      expect(
        urlsRead().filter((url) => url.includes("/practices/771/")),
      ).toEqual([]);
      expect(onDocumentsChanged).not.toHaveBeenCalled();
    });

    it("announces nothing when the practice changed during the reload of a card document", async () => {
      const held = serveWithHeldDocuments();
      apiMock.post.mockResolvedValue({ ...slot, id: 12 });
      const { result, rerender, onDocumentsChanged } = mountPractice();
      await waitFor(() =>
        expect(result.current.situationQuestions).toEqual([question]),
      );
      held.hold();
      apiMock.get.mockClear();
      let pending: Promise<unknown> = Promise.resolve();
      act(() => {
        pending = result.current.addCardDocument("family_card");
      });
      await waitFor(() => expect(reads(DOCS_URL)).toBe(1));
      rerender({ id: 772 });
      await act(async () => {
        held.reload.resolve([slot]);
        await pending;
      });
      expect(onDocumentsChanged).not.toHaveBeenCalled();
    });

    it.each([
      [
        "resolves",
        (d: ReturnType<typeof deferred<unknown>>) => d.resolve([slot]),
      ],
      [
        "fails",
        (d: ReturnType<typeof deferred<unknown>>) =>
          d.reject(new Error("boom")),
      ],
    ])(
      "leaves the documents, the error and the request states of the new practice as they are when the old load %s late",
      async (_name, settle) => {
        const oldDocs = deferred<unknown>();
        const newSlot = { ...slot, id: 20, practice_id: 772 };
        const newRequest = {
          id: 5,
          required_document_id: 20,
          state: "pending",
          requested_by: "a@example.test",
          requested_at: "2026-12-01T10:00:00Z",
        };
        apiMock.get.mockImplementation((url: string) => {
          if (url === DOCS_URL) return oldDocs.promise;
          if (url === "/api/crm/practices/772/required-documents")
            return Promise.resolve([newSlot]);
          if (url === "/api/crm/practices/772/document-requests")
            return Promise.resolve([newRequest]);
          if (url.endsWith("/card-documents"))
            return Promise.resolve({ available: true, documents: [] });
          if (url.endsWith("/situation"))
            return Promise.resolve({ available: true, questions: [] });
          return Promise.resolve([]);
        });
        const { result, rerender } = mountPractice();
        await waitFor(() => expect(reads(DOCS_URL)).toBe(1));
        rerender({ id: 772 });
        await waitFor(() =>
          expect(result.current.documents).toEqual([newSlot]),
        );
        await waitFor(() =>
          expect(result.current.requestsBySlot[20]?.id).toBe(5),
        );
        const documents = result.current.documents;
        const requestsBySlot = result.current.requestsBySlot;
        await act(async () => {
          settle(oldDocs);
          await new Promise((resolve) => setTimeout(resolve, 10));
        });
        expect(result.current.documents).toBe(documents);
        expect(result.current.requestsBySlot).toBe(requestsBySlot);
        expect(result.current.error).toBeNull();
        expect(urlsRead()).not.toContain(
          "/api/crm/practices/771/document-requests",
        );
      },
    );

    it("updates nothing when an old questions read resolves while the new practice's documents are pending", async () => {
      const late = deferred<unknown>();
      apiMock.get.mockImplementation((url: string) => {
        if (url === SITUATION_URL) return late.promise;
        if (url === "/api/crm/practices/772/required-documents")
          return new Promise(() => undefined);
        if (url.endsWith("/card-documents"))
          return Promise.resolve({ available: true, documents: [] });
        return Promise.resolve([slot]);
      });
      const exposed: SituationQuestion[][] = [];
      const { rerender } = renderHook(
        ({ id }: { id: number }) => {
          const hook = useRequiredDocuments({ practiceId: id });
          exposed.push(hook.situationQuestions);
          return hook;
        },
        { initialProps: { id: 771 } },
      );
      await waitFor(() => expect(reads(SITUATION_URL)).toBe(1));
      rerender({ id: 772 });
      await waitFor(() =>
        expect(urlsRead()).toContain(
          "/api/crm/practices/772/required-documents",
        ),
      );
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 10));
      });
      const renders = exposed.length;
      await act(async () => {
        late.resolve({ available: true, questions: [question] });
        await new Promise((resolve) => setTimeout(resolve, 20));
      });
      expect(exposed.length).toBe(renders);
      expect(exposed.every((list) => list.length === 0)).toBe(true);
    });

    it("exposes no question of the old practice in any render after the change", async () => {
      const exposed: { id: number; list: SituationQuestion[] }[] = [];
      apiMock.get.mockImplementation((url: string) => {
        if (url === SITUATION_URL)
          return Promise.resolve({ available: true, questions: [question] });
        if (url === "/api/crm/practices/772/situation")
          return Promise.resolve({
            available: true,
            questions: [{ ...question, question: "Practice 772" }],
          });
        if (url.endsWith("/card-documents"))
          return Promise.resolve({ available: true, documents: [] });
        return Promise.resolve([slot]);
      });
      const { result, rerender } = renderHook(
        ({ id }: { id: number }) => {
          const hook = useRequiredDocuments({ practiceId: id });
          exposed.push({ id, list: hook.situationQuestions });
          return hook;
        },
        { initialProps: { id: 771 } },
      );
      await waitFor(() =>
        expect(result.current.situationQuestions).toEqual([question]),
      );
      rerender({ id: 772 });
      await waitFor(() =>
        expect(
          result.current.situationQuestions.map((q) => q.question),
        ).toEqual(["Practice 772"]),
      );
      const after = exposed.filter((entry) => entry.id === 772);
      expect(after.length).toBeGreaterThan(0);
      for (const entry of after)
        expect(entry.list.every((q) => q.question === "Practice 772")).toBe(
          true,
        );
    });

    it("does not let the request states launched by an old load replace the new practice's", async () => {
      const oldRequests = deferred<unknown>();
      const newRequest = {
        id: 5,
        required_document_id: 20,
        state: "pending",
        requested_by: "a@example.test",
        requested_at: "2026-12-01T10:00:00Z",
      };
      const oldRequest = { ...newRequest, id: 9, required_document_id: 10 };
      apiMock.get.mockImplementation((url: string) => {
        if (url === "/api/crm/practices/771/document-requests")
          return oldRequests.promise;
        if (url === "/api/crm/practices/772/document-requests")
          return Promise.resolve([newRequest]);
        if (url.endsWith("/required-documents")) return Promise.resolve([slot]);
        if (url.endsWith("/card-documents"))
          return Promise.resolve({ available: true, documents: [] });
        if (url.endsWith("/situation"))
          return Promise.resolve({ available: true, questions: [] });
        return Promise.resolve([]);
      });
      const { result, rerender } = mountPractice();
      // practice 771's documents resolved and launched its request-states read
      await waitFor(() =>
        expect(urlsRead()).toContain(
          "/api/crm/practices/771/document-requests",
        ),
      );
      rerender({ id: 772 });
      await waitFor(() =>
        expect(result.current.requestsBySlot[20]?.id).toBe(5),
      );
      const requestsBySlot = result.current.requestsBySlot;
      await act(async () => {
        oldRequests.resolve([oldRequest]);
        await new Promise((resolve) => setTimeout(resolve, 10));
      });
      expect(result.current.requestsBySlot).toBe(requestsBySlot);
      expect(result.current.requestsBySlot[10]).toBeUndefined();
    });

    it("makes a loader kept from before the switch do nothing after it", async () => {
      serveWithHeldDocuments();
      let renders = 0;
      const loadingSeen: boolean[] = [];
      const { result, rerender } = renderHook(
        ({ id }: { id: number }) => {
          const hook = useRequiredDocuments({ practiceId: id });
          renders += 1;
          loadingSeen.push(hook.isLoading);
          return hook;
        },
        { initialProps: { id: 771 } },
      );
      await waitFor(() =>
        expect(result.current.situationQuestions).toEqual([question]),
      );
      const oldRefresh = result.current.refreshQuietly;
      const oldRefetch = result.current.refetch;
      rerender({ id: 772 });
      await waitFor(() =>
        expect(result.current.situationQuestions).toEqual([question]),
      );
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 10));
      });
      const documents = result.current.documents;
      const situationQuestions = result.current.situationQuestions;
      const cardOffers = result.current.cardOffers;
      apiMock.get.mockClear();
      const rendersBefore = renders;
      const seenBefore = loadingSeen.length;
      await act(async () => {
        await oldRefresh(true);
        await oldRefetch();
        await new Promise((resolve) => setTimeout(resolve, 10));
      });
      expect(apiMock.get).not.toHaveBeenCalled();
      // not even the spinner: the kept loader neither renders nor starts a load
      expect(renders).toBe(rendersBefore);
      expect(loadingSeen.slice(seenBefore)).not.toContain(true);
      expect(result.current.documents).toBe(documents);
      expect(result.current.situationQuestions).toBe(situationQuestions);
      expect(result.current.cardOffers).toBe(cardOffers);
      expect(result.current.error).toBeNull();
    });

    it("makes every function the hook returns do nothing when it is an obsolete closure", async () => {
      serveWithHeldDocuments();
      const onDocumentsChanged = vi.fn();
      let renders = 0;
      const { result, rerender } = renderHook(
        ({ id }: { id: number }) => {
          renders += 1;
          return useRequiredDocuments({ practiceId: id, onDocumentsChanged });
        },
        { initialProps: { id: 771 } },
      );
      await waitFor(() =>
        expect(result.current.situationQuestions).toEqual([question]),
      );
      const old = result.current;
      rerender({ id: 772 });
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 20));
      });
      for (const mock of Object.values(apiMock)) mock.mockClear();
      const rendersBefore = renders;
      const calls: Record<string, () => Promise<unknown>> = {
        addDocument: () =>
          old.addDocument({ document_type: "o", document_label: "O" }),
        requestDocument: () =>
          old.requestDocument({
            document_label: "O",
            client_text: "t",
            reason: "r",
          }),
        addCardDocument: () => old.addCardDocument("family_card"),
        answerSituation: () => old.answerSituation("lives_with_family", "yes"),
        refreshQuietly: () => old.refreshQuietly(true),
        correctRequestText: () => old.correctRequestText(1, "text"),
        updateDocument: () => old.updateDocument(10, { status: "verified" }),
        deleteDocument: () => old.deleteDocument(10),
        uploadClientDocument: () =>
          old.uploadClientDocument({
            required_doc_id: 10,
            file: "x",
            file_name: "x.pdf",
          }),
        refetch: () => old.refetch(),
      };
      const readers = ["refreshQuietly", "refetch"];
      for (const [name, call] of Object.entries(calls)) {
        await act(async () => {
          let outcome: unknown;
          let thrown: unknown;
          try {
            outcome = await call();
          } catch (err) {
            thrown = err;
          }
          if (readers.includes(name)) {
            expect(thrown, name).toBeUndefined();
            expect(outcome, name).toBeUndefined();
          } else {
            expect(thrown, name).toBeInstanceOf(Error);
            expect((thrown as Error).message, name).toBe(
              "The practice changed",
            );
          }
        });
        expect(
          [
            apiMock.get,
            apiMock.post,
            apiMock.put,
            apiMock.patch,
            apiMock.delete,
          ].flatMap((mock) => mock.mock.calls),
          name,
        ).toEqual([]);
      }
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 20));
      });
      expect(renders).toBe(rendersBefore);
      expect(onDocumentsChanged).not.toHaveBeenCalled();
    });

    it("sends nothing and announces nothing for a one-click add in flight while the hook went A, B, A", async () => {
      serveWithHeldDocuments();
      const post = deferred<unknown>();
      apiMock.post.mockReturnValue(post.promise);
      const { result, rerender, onDocumentsChanged } = mountPractice();
      await waitFor(() =>
        expect(result.current.situationQuestions).toEqual([question]),
      );
      let pending: Promise<unknown> = Promise.resolve();
      act(() => {
        pending = result.current.addCardDocument("family_card");
      });
      rerender({ id: 772 });
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 20));
      });
      rerender({ id: 771 });
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 20));
      });
      for (const mock of Object.values(apiMock)) mock.mockClear();
      const created = { ...slot, id: 12 };
      let returned: unknown;
      await act(async () => {
        post.resolve(created);
        returned = await pending;
        await new Promise((resolve) => setTimeout(resolve, 20));
      });
      expect(returned).toEqual(created);
      expect(
        [
          apiMock.get,
          apiMock.post,
          apiMock.put,
          apiMock.patch,
          apiMock.delete,
        ].flatMap((mock) => mock.mock.calls),
      ).toEqual([]);
      expect(onDocumentsChanged).not.toHaveBeenCalled();
    });

    it("sends nothing, announces nothing and renders nothing for an answer in flight while the hook went A, B, A", async () => {
      serveWithHeldDocuments();
      const put = deferred<unknown>();
      apiMock.put.mockReturnValue(put.promise);
      const onDocumentsChanged = vi.fn();
      let renders = 0;
      const { result, rerender } = renderHook(
        ({ id }: { id: number }) => {
          renders += 1;
          return useRequiredDocuments({ practiceId: id, onDocumentsChanged });
        },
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
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 20));
      });
      rerender({ id: 771 });
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 20));
      });
      for (const mock of Object.values(apiMock)) mock.mockClear();
      const rendersBefore = renders;
      let returned: unknown;
      await act(async () => {
        put.resolve(outcomeBody);
        returned = await pending;
        await new Promise((resolve) => setTimeout(resolve, 20));
      });
      expect(returned).toEqual(outcomeBody);
      expect(
        [
          apiMock.get,
          apiMock.post,
          apiMock.put,
          apiMock.patch,
          apiMock.delete,
        ].flatMap((mock) => mock.mock.calls),
      ).toEqual([]);
      expect(onDocumentsChanged).not.toHaveBeenCalled();
      expect(renders).toBe(rendersBefore);
    });

    it("sends nothing and announces nothing for an upload in flight while the hook went A, B, A", async () => {
      serveWithHeldDocuments();
      const post = deferred<unknown>();
      apiMock.post.mockReturnValue(post.promise);
      const { result, rerender, onDocumentsChanged } = mountPractice();
      await waitFor(() =>
        expect(result.current.situationQuestions).toEqual([question]),
      );
      let pending: Promise<unknown> = Promise.resolve();
      act(() => {
        pending = result.current.uploadClientDocument({
          required_doc_id: 10,
          file: "x",
          file_name: "x.pdf",
        });
      });
      rerender({ id: 772 });
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 20));
      });
      rerender({ id: 771 });
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 20));
      });
      for (const mock of Object.values(apiMock)) mock.mockClear();
      await act(async () => {
        post.resolve({ ...slot, id: 12 });
        await pending;
        await new Promise((resolve) => setTimeout(resolve, 20));
      });
      expect(
        [
          apiMock.get,
          apiMock.post,
          apiMock.put,
          apiMock.patch,
          apiMock.delete,
        ].flatMap((mock) => mock.mock.calls),
      ).toEqual([]);
      expect(onDocumentsChanged).not.toHaveBeenCalled();
    });

    it("announces nothing when the practice changed during the reload of an upload", async () => {
      const held = serveWithHeldDocuments();
      apiMock.post.mockResolvedValue({ ...slot, id: 12 });
      const { result, rerender, onDocumentsChanged } = mountPractice();
      await waitFor(() =>
        expect(result.current.situationQuestions).toEqual([question]),
      );
      held.hold();
      apiMock.get.mockClear();
      let pending: Promise<unknown> = Promise.resolve();
      act(() => {
        pending = result.current.uploadClientDocument({
          required_doc_id: 10,
          file: "x",
          file_name: "x.pdf",
        });
      });
      await waitFor(() => expect(reads(DOCS_URL)).toBe(1));
      rerender({ id: 772 });
      await act(async () => {
        held.reload.resolve([slot]);
        await pending;
      });
      expect(onDocumentsChanged).not.toHaveBeenCalled();
    });

    it("does not let the request states read of the first A replace those of the second A", async () => {
      const firstRead = deferred<unknown>();
      let calls = 0;
      const request = (id: number, slotId: number) => ({
        id,
        required_document_id: slotId,
        state: "pending",
        requested_by: "a@example.test",
        requested_at: "2026-12-01T10:00:00Z",
      });
      apiMock.get.mockImplementation((url: string) => {
        if (url === "/api/crm/practices/771/document-requests") {
          calls += 1;
          return calls === 1
            ? firstRead.promise
            : Promise.resolve([request(5, 20)]);
        }
        if (url.endsWith("/card-documents"))
          return Promise.resolve({ available: true, documents: [] });
        if (url.endsWith("/situation"))
          return Promise.resolve({ available: true, questions: [] });
        if (url.endsWith("/required-documents")) return Promise.resolve([slot]);
        return Promise.resolve([]);
      });
      const { result, rerender } = mountPractice();
      await waitFor(() => expect(calls).toBe(1));
      rerender({ id: 772 });
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 20));
      });
      rerender({ id: 771 });
      await waitFor(() =>
        expect(result.current.requestsBySlot[20]?.id).toBe(5),
      );
      const requestsBySlot = result.current.requestsBySlot;
      await act(async () => {
        firstRead.resolve([request(9, 10)]);
        await new Promise((resolve) => setTimeout(resolve, 20));
      });
      expect(result.current.requestsBySlot).toBe(requestsBySlot);
      expect(result.current.requestsBySlot[10]).toBeUndefined();
    });

    it("keeps the request states of the second A when the read of the first A fails after A, B, A", async () => {
      const firstRead = deferred<unknown>();
      let calls = 0;
      const request = {
        id: 5,
        required_document_id: 20,
        state: "pending",
        requested_by: "a@example.test",
        requested_at: "2026-12-01T10:00:00Z",
      };
      apiMock.get.mockImplementation((url: string) => {
        if (url === "/api/crm/practices/771/document-requests") {
          calls += 1;
          return calls === 1 ? firstRead.promise : Promise.resolve([request]);
        }
        if (url.endsWith("/card-documents"))
          return Promise.resolve({ available: true, documents: [] });
        if (url.endsWith("/situation"))
          return Promise.resolve({ available: true, questions: [] });
        if (url.endsWith("/required-documents")) return Promise.resolve([slot]);
        return Promise.resolve([]);
      });
      const { result, rerender } = mountPractice();
      await waitFor(() => expect(calls).toBe(1));
      rerender({ id: 772 });
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 20));
      });
      rerender({ id: 771 });
      await waitFor(() =>
        expect(result.current.requestsBySlot[20]?.id).toBe(5),
      );
      const requestsBySlot = result.current.requestsBySlot;
      await act(async () => {
        firstRead.reject(new Error("boom"));
        await new Promise((resolve) => setTimeout(resolve, 20));
      });
      expect(result.current.requestsBySlot).toBe(requestsBySlot);
      expect(result.current.requestsBySlot[20]?.id).toBe(5);
      expect(result.current.error).toBeNull();
    });

    it.each([
      [
        "addDocument",
        (hook: ReturnType<typeof useRequiredDocuments>) =>
          hook.addDocument({ document_type: "o", document_label: "O" }),
      ],
      [
        "requestDocument",
        (hook: ReturnType<typeof useRequiredDocuments>) =>
          hook.requestDocument({
            document_label: "O",
            client_text: "t",
            reason: "r",
          }),
      ],
      [
        "correctRequestText",
        (hook: ReturnType<typeof useRequiredDocuments>) =>
          hook.correctRequestText(1, "text"),
      ],
      [
        "updateDocument",
        (hook: ReturnType<typeof useRequiredDocuments>) =>
          hook.updateDocument(10, { status: "verified" }),
      ],
      [
        "deleteDocument",
        (hook: ReturnType<typeof useRequiredDocuments>) =>
          hook.deleteDocument(10),
      ],
      [
        "uploadClientDocument",
        (hook: ReturnType<typeof useRequiredDocuments>) =>
          hook.uploadClientDocument({
            required_doc_id: 10,
            file: "x",
            file_name: "x.pdf",
          }),
      ],
    ])(
      "leaves the new practice's documents and request states as they are when %s resolves late",
      async (_name, call) => {
        const slotB = { ...slot, id: 20, practice_id: 772 };
        const requestB = {
          id: 5,
          required_document_id: 20,
          state: "pending",
          requested_by: "a@example.test",
          requested_at: "2026-12-01T10:00:00Z",
        };
        apiMock.get.mockImplementation((url: string) => {
          if (url.endsWith("/required-documents"))
            return Promise.resolve(url.includes("/772/") ? [slotB] : [slot]);
          if (url.endsWith("/document-requests"))
            return Promise.resolve(url.includes("/772/") ? [requestB] : []);
          if (url.endsWith("/card-documents"))
            return Promise.resolve({ available: true, documents: [] });
          if (url.endsWith("/situation"))
            return Promise.resolve({ available: true, questions: [] });
          return Promise.resolve([]);
        });
        const held = deferred<unknown>();
        apiMock.post.mockReturnValue(held.promise);
        apiMock.patch.mockReturnValue(held.promise);
        apiMock.delete.mockReturnValue(held.promise);
        const { result, rerender, onDocumentsChanged } = mountPractice();
        await waitFor(() => expect(result.current.documents).toEqual([slot]));
        let pending: Promise<unknown> = Promise.resolve();
        act(() => {
          pending = call(result.current).catch(() => undefined);
        });
        rerender({ id: 772 });
        await waitFor(() => expect(result.current.documents).toEqual([slotB]));
        await waitFor(() =>
          expect(result.current.requestsBySlot[20]?.id).toBe(5),
        );
        await act(async () => {
          await new Promise((resolve) => setTimeout(resolve, 20));
        });
        const documents = result.current.documents;
        const requestsBySlot = result.current.requestsBySlot;
        for (const mock of Object.values(apiMock)) mock.mockClear();
        await act(async () => {
          held.resolve({
            ...slot,
            id: 13,
            document: { ...slot, id: 13 },
          });
          await pending;
          await new Promise((resolve) => setTimeout(resolve, 20));
        });
        expect(result.current.documents).toBe(documents);
        expect(result.current.requestsBySlot).toBe(requestsBySlot);
        expect(
          [
            apiMock.get,
            apiMock.post,
            apiMock.put,
            apiMock.patch,
            apiMock.delete,
          ].flatMap((mock) => mock.mock.calls),
        ).toEqual([]);
        expect(onDocumentsChanged).not.toHaveBeenCalled();
      },
    );

    it("reads nothing again and announces nothing for a one-click add in flight when the page is left", async () => {
      serveWithHeldDocuments();
      const post = deferred<unknown>();
      apiMock.post.mockReturnValue(post.promise);
      const { result, unmount, onDocumentsChanged } = mountPractice();
      await waitFor(() =>
        expect(result.current.situationQuestions).toEqual([question]),
      );
      let pending: Promise<unknown> = Promise.resolve();
      act(() => {
        pending = result.current.addCardDocument("family_card");
      });
      unmount();
      for (const mock of Object.values(apiMock)) mock.mockClear();
      const created = { ...slot, id: 12 };
      let returned: unknown;
      await act(async () => {
        post.resolve(created);
        returned = await pending;
        await new Promise((resolve) => setTimeout(resolve, 20));
      });
      expect(returned).toEqual(created);
      expect(apiMock.get).not.toHaveBeenCalled();
      expect(onDocumentsChanged).not.toHaveBeenCalled();
    });

    it("changes nothing and launches no read for a document request in flight while the hook went A, B, A", async () => {
      serveWithHeldDocuments();
      const post = deferred<unknown>();
      apiMock.post.mockReturnValue(post.promise);
      const { result, rerender, onDocumentsChanged } = mountPractice();
      await waitFor(() =>
        expect(result.current.situationQuestions).toEqual([question]),
      );
      let pending: Promise<unknown> = Promise.resolve();
      act(() => {
        pending = result.current.requestDocument({
          document_label: "O",
          client_text: "t",
          reason: "r",
        });
      });
      rerender({ id: 772 });
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 20));
      });
      rerender({ id: 771 });
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 20));
      });
      const documents = result.current.documents;
      const requestsBySlot = result.current.requestsBySlot;
      for (const mock of Object.values(apiMock)) mock.mockClear();
      const outcome = { document: { ...slot, id: 13 } };
      let returned: unknown;
      await act(async () => {
        post.resolve(outcome);
        returned = await pending;
        await new Promise((resolve) => setTimeout(resolve, 20));
      });
      expect(returned).toEqual(outcome);
      expect(result.current.documents).toBe(documents);
      expect(result.current.requestsBySlot).toBe(requestsBySlot);
      expect(apiMock.get).not.toHaveBeenCalled();
      expect(onDocumentsChanged).not.toHaveBeenCalled();
    });

    it("still sends a delete started after the page was left, rereads and tells the page, as before", async () => {
      serveWithHeldDocuments();
      apiMock.delete.mockResolvedValue(undefined);
      const { result, unmount, onDocumentsChanged } = mountPractice();
      await waitFor(() =>
        expect(result.current.situationQuestions).toEqual([question]),
      );
      const keptDelete = result.current.deleteDocument;
      unmount();
      apiMock.get.mockClear();
      await act(async () => {
        await keptDelete(10);
      });
      expect(apiMock.delete).toHaveBeenCalledWith(
        "/api/crm/practices/771/required-documents/10",
      );
      await waitFor(() => {
        expect(reads(OFFERS_URL)).toBe(1);
        expect(reads(SITUATION_URL)).toBe(1);
      });
      expect(onDocumentsChanged).toHaveBeenCalledTimes(1);
    });

    it("sends a key that needs encoding encoded", async () => {
      serveWithHeldDocuments();
      apiMock.put.mockResolvedValue(outcomeBody);
      const { result } = mountPractice();
      await waitFor(() =>
        expect(result.current.situationQuestions).toEqual([question]),
      );
      await act(async () => {
        await result.current.answerSituation("a/b c", "yes");
      });
      expect(apiMock.put).toHaveBeenCalledWith(
        "/api/crm/practices/771/situation/a%2Fb%20c",
        { value: "yes" },
      );
    });
  });

  describe("the shape of a question", () => {
    it("shows an answer of a repeated value once, the first one, and keeps the read", async () => {
      const repeated = {
        ...question,
        answers: [
          { value: "yes", label: "Yes" },
          { value: "no", label: "No" },
          { value: "yes", label: "Yes again" },
        ],
      };
      serve({
        available: true,
        questions: [repeated, { ...question, key: "b" }],
      });
      const { result } = renderHook(() =>
        useRequiredDocuments({ practiceId: 771 }),
      );
      await waitFor(() =>
        expect(result.current.situationQuestions).toHaveLength(2),
      );
      expect(result.current.situationQuestions[0]).toEqual({
        ...repeated,
        answers: [
          { value: "yes", label: "Yes" },
          { value: "no", label: "No" },
        ],
      });
      expect(result.current.situationQuestions[1].answers).toEqual(
        question.answers,
      );
    });

    it("keeps the stored value and its source of a question whose answers repeat a value", async () => {
      const repeated = {
        ...question,
        value: "yes",
        source: "confirmed",
        answers: [
          { value: "yes", label: "Yes" },
          { value: "yes", label: "Yes again" },
          { value: "no", label: "No" },
        ],
      };
      serve({ available: true, questions: [repeated] });
      const { result } = renderHook(() =>
        useRequiredDocuments({ practiceId: 771 }),
      );
      await waitFor(() =>
        expect(result.current.situationQuestions).toHaveLength(1),
      );
      expect(result.current.situationQuestions[0]).toEqual({
        ...repeated,
        answers: [
          { value: "yes", label: "Yes" },
          { value: "no", label: "No" },
        ],
      });
      expect(result.current.situationQuestions[0].value).toBe("yes");
      expect(result.current.situationQuestions[0].source).toBe("confirmed");
    });

    it.each([
      [
        "no list in adds for one of its answers",
        { ...question, adds: { yes: question.adds.yes } },
      ],
      [
        "an adds entry that is not a list",
        { ...question, adds: { yes: question.adds.yes, no: "none" } },
      ],
    ])("gives no questions for %s", async (_name, bad) => {
      serve({ available: true, questions: [bad] });
      const { result } = renderHook(() =>
        useRequiredDocuments({ practiceId: 771 }),
      );
      await waitFor(() => expect(urlsRead()).toContain(SITUATION_URL));
      await waitFor(() => expect(result.current.documents).toEqual([slot]));
      expect(result.current.situationQuestions).toEqual([]);
      expect(result.current.error).toBeNull();
    });

    it("still accepts a stored value that is not among the answers", async () => {
      const stored = { ...question, value: "gone", source: "proposed" };
      serve({ available: true, questions: [stored] });
      const { result } = renderHook(() =>
        useRequiredDocuments({ practiceId: 771 }),
      );
      await waitFor(() =>
        expect(result.current.situationQuestions).toEqual([stored]),
      );
    });
  });

  it("refuses to answer without a practice", async () => {
    const { result } = renderHook(() => useRequiredDocuments({}));
    await expect(
      result.current.answerSituation("lives_with_family", "yes"),
    ).rejects.toThrow("Practice ID required");
    expect(apiMock.put).not.toHaveBeenCalled();
  });
});
