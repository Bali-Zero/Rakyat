import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { RequiredDocument } from "@/lib/types/required-documents";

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

type Hook = ReturnType<typeof useRequiredDocuments>;

// Every way the hook changes the list of a practice, with the answer its route gives.
const CHANGES: [
  name: string,
  arrange: () => void,
  fail: () => void,
  run: (hook: Hook) => Promise<unknown>,
][] = [
  [
    "addDocument",
    () => apiMock.post.mockResolvedValue({ ...slot, id: 11 }),
    () => apiMock.post.mockRejectedValue(new Error("refused")),
    (hook) =>
      hook.addDocument({
        document_type: "photo",
        document_label: "Recent photo",
      } as Parameters<Hook["addDocument"]>[0]),
  ],
  [
    "requestDocument",
    () =>
      apiMock.post.mockResolvedValue({
        request_id: 5,
        document: { ...slot, id: 12 },
      }),
    () => apiMock.post.mockRejectedValue(new Error("refused")),
    (hook) =>
      hook.requestDocument({
        document_label: "Proof of accommodation",
        client_text: "A hotel booking.",
        reason: "Asked at the counter.",
      } as Parameters<Hook["requestDocument"]>[0]),
  ],
  [
    "correctRequestText",
    () =>
      apiMock.patch.mockResolvedValue({
        request_id: 5,
        document: { ...slot, description: "Corrected" },
      }),
    () => apiMock.patch.mockRejectedValue(new Error("refused")),
    (hook) => hook.correctRequestText(5, "Corrected"),
  ],
  [
    "updateDocument",
    () => apiMock.patch.mockResolvedValue({ ...slot, status: "verified" }),
    () => apiMock.patch.mockRejectedValue(new Error("refused")),
    (hook) => hook.updateDocument(10, { status: "verified" }),
  ],
  [
    "deleteDocument",
    () => apiMock.delete.mockResolvedValue(undefined),
    () => apiMock.delete.mockRejectedValue(new Error("refused")),
    (hook) => hook.deleteDocument(10),
  ],
  [
    "uploadClientDocument",
    () => apiMock.post.mockResolvedValue({ ...slot, status: "uploaded" }),
    () => apiMock.post.mockRejectedValue(new Error("refused")),
    (hook) =>
      hook.uploadClientDocument({
        document_id: 10,
      } as unknown as Parameters<Hook["uploadClientDocument"]>[0]),
  ],
];

async function mounted(onDocumentsChanged?: () => void) {
  const rendered = renderHook(() =>
    useRequiredDocuments({ practiceId: 771, onDocumentsChanged }),
  );
  await waitFor(() =>
    expect(rendered.result.current.documents).toEqual([slot]),
  );
  return rendered;
}

describe("useRequiredDocuments, the change callback", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    apiMock.get.mockImplementation(async (path: string) =>
      path.endsWith("/required-documents") ? [slot] : [],
    );
  });

  it("is not called by the first load of the list", async () => {
    const changed = vi.fn();
    await mounted(changed);
    expect(changed).not.toHaveBeenCalled();
  });

  it.each(CHANGES)(
    "is called once after a successful %s",
    async (_name, arrange, _fail, run) => {
      const changed = vi.fn();
      const { result } = await mounted(changed);
      arrange();
      await act(async () => {
        await run(result.current);
      });
      expect(changed).toHaveBeenCalledTimes(1);
    },
  );

  it.each(CHANGES)(
    "is not called when %s is refused",
    async (_name, _arrange, fail, run) => {
      const changed = vi.fn();
      const { result } = await mounted(changed);
      fail();
      await act(async () => {
        await expect(run(result.current)).rejects.toThrow("refused");
      });
      expect(changed).not.toHaveBeenCalled();
    },
  );

  it.each(CHANGES)(
    "leaves %s as it was for a caller that passes no callback",
    async (_name, arrange, _fail, run) => {
      const { result } = await mounted();
      arrange();
      await act(async () => {
        await expect(run(result.current)).resolves.not.toThrow();
      });
    },
  );
});
