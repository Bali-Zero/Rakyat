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

const option = (id: number, extra: Record<string, unknown> = {}) => ({
  company_document_id: id,
  company_document_type: "akta_pendirian",
  file_name: `Zz deed ${id}`,
  fiscal_year: null,
  expiry_date: null,
  ...extra,
});
const group = (slot: number, extra: Record<string, unknown> = {}) => ({
  slot_id: slot,
  document_type: "zz type/1",
  label: "Zz paper",
  company_id: 9,
  options: [option(5), option(6)],
  total: 2,
  amendments: [],
  ...extra,
});
const confirmed = (slot: number, extra: Record<string, unknown> = {}) => ({
  slot_id: slot,
  document_type: "zz type/1",
  company_id: 9,
  company_document_id: 5,
  company_document_type: "akta_pendirian",
  file_name: "Zz deed 5",
  removed: false,
  ...extra,
});
const withCompany = (
  proposals: unknown[],
  company_proposals: unknown,
  company_confirmed: unknown = [],
) => ({ available: true, proposals, company_proposals, company_confirmed });

describe("company file", () => {
  it("reads a body with no company keys as none, and does not let a bad company list touch the case proposals", async () => {
    serve(body([proposal]));
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() =>
      expect(result.current.reuseProposals).toEqual([proposal]),
    );
    expect(result.current.companyProposals).toEqual([]);
    expect(result.current.companyConfirmed).toEqual([]);
    serve(withCompany([proposal], [group(2), null], [confirmed(3)]));
    await act(async () => {
      await result.current.refreshQuietly(true);
    });
    expect(result.current.reuseProposals).toEqual([proposal]);
    expect(result.current.companyProposals).toEqual([]);
    expect(result.current.companyConfirmed).toEqual([confirmed(3)]);
  });
  it.each([
    ["a repeated slot", [group(2), group(2)]],
    ["an empty options list", [group(2, { options: [] })]],
    ["a bad option", [group(2, { options: [option(5, { file_name: 3 })] })]],
    ["a repeated paper", [group(2, { options: [option(5), option(5)] })]],
    ["a total below the options", [group(2, { total: 1 })]],
    ["a bad company", [group(2, { company_id: 0 })]],
    ["a bad amendment", [group(2, { amendments: [{}] })]],
  ])("empties the company proposals for %s", async (_name, list) => {
    serve(withCompany([], list));
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledWith(url()));
    await act(async () => {
      await result.current.refreshQuietly(true);
    });
    expect(result.current.companyProposals).toEqual([]);
    serve(withCompany([], [group(2)]));
    await act(async () => {
      await result.current.refreshQuietly(true);
    });
    expect(result.current.companyProposals).toEqual([group(2)]);
  });
  it("empties the confirmed list on a repeated slot, and leaves the proposals alone", async () => {
    serve(withCompany([], [group(2)], [confirmed(3), confirmed(3)]));
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() =>
      expect(result.current.companyProposals).toEqual([group(2)]),
    );
    expect(result.current.companyConfirmed).toEqual([]);
  });
  it("keeps one line per slot: the case wins over the company, the company over the intake", async () => {
    const caseTwo = { ...proposal, slot_id: 2 };
    const intakeThree = { ...intake, slot_id: 3 };
    const intakeFour = { ...intake, slot_id: 4 };
    serve(
      withCompany([caseTwo, intakeThree, intakeFour], [group(2), group(3)]),
    );
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() =>
      expect(result.current.reuseProposals).toEqual([caseTwo, intakeFour]),
    );
    expect(result.current.companyProposals).toEqual([group(3)]);
  });
  it("sends the company and the paper the person picked, and reads everything again", async () => {
    serve(withCompany([], [group(2)]));
    apiMock.post.mockResolvedValue(withCompany([], []));
    const changed = vi.fn();
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1, onDocumentsChanged: changed }),
    );
    await waitFor(() =>
      expect(result.current.companyProposals).toEqual([group(2)]),
    );
    const count = apiMock.get.mock.calls.length;
    await act(async () => {
      await result.current.confirmCompanyReuse(group(2) as never, 6);
    });
    expect(apiMock.post).toHaveBeenCalledWith(
      `/api/crm/practices/1/company-reuse/zz%20type%2F1/confirm`,
      { company_id: 9, company_document_id: 6 },
    );
    expect(apiMock.get.mock.calls.length).toBeGreaterThan(count);
    expect(changed).toHaveBeenCalledTimes(1);
  });
  it("declines the paper picked and takes the state from the answer, with no other read", async () => {
    serve(withCompany([], [group(2)]));
    apiMock.post.mockResolvedValue(
      withCompany([], [group(2, { options: [option(5)], total: 1 })]),
    );
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() =>
      expect(result.current.companyProposals).toEqual([group(2)]),
    );
    const count = apiMock.get.mock.calls.length;
    await act(async () => {
      await result.current.declineCompanyReuse(group(2) as never, 6);
    });
    expect(apiMock.post).toHaveBeenCalledWith(
      `/api/crm/practices/1/company-reuse/zz%20type%2F1/decline`,
      { company_id: 9, company_document_id: 6 },
    );
    expect(apiMock.get).toHaveBeenCalledTimes(count);
    expect(result.current.companyProposals).toEqual([
      group(2, { options: [option(5)], total: 1 }),
    ]);
  });
  it("rejects a company writer called after the hook moved", async () => {
    serve(withCompany([], [group(2)]));
    const { result, rerender } = renderHook(
      ({ id }) => useRequiredDocuments({ practiceId: id }),
      { initialProps: { id: 1 } },
    );
    await waitFor(() =>
      expect(result.current.companyProposals).toEqual([group(2)]),
    );
    const old = result.current.confirmCompanyReuse;
    rerender({ id: 2 });
    await expect(old(group(2) as never, 5)).rejects.toThrow();
    expect(apiMock.post).not.toHaveBeenCalled();
  });
  // P6: the old decline route answers without the two company keys.
  it("keeps the company lists when the old decline route answers without them, then reads again", async () => {
    let reads = 0;
    const slow = deferred<unknown>();
    const next = { ...proposal, from_practice_id: 3 };
    const later = withCompany(
      [next],
      [group(2, { options: [option(8)] })],
      [confirmed(3)],
    );
    apiMock.get.mockImplementation(async (path: string) => {
      if (path !== url()) return [];
      return ++reads === 1
        ? withCompany([proposal], [group(2)], [confirmed(3)])
        : slow.promise;
    });
    apiMock.post.mockResolvedValue(body([next]));
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() =>
      expect(result.current.companyProposals).toEqual([group(2)]),
    );
    await act(async () => {
      await result.current.declineReuse(proposal);
    });
    await waitFor(() => expect(reads).toBe(2));
    expect(result.current.reuseProposals).toEqual([next]);
    expect(result.current.companyProposals).toEqual([group(2)]);
    expect(result.current.companyConfirmed).toEqual([confirmed(3)]);
    await act(async () => {
      slow.resolve(later);
    });
    expect(result.current.companyProposals).toEqual(later.company_proposals);
  });
  it("behaves as before when the last read had no company keys: no extra read", async () => {
    serve(body([proposal]));
    apiMock.post.mockResolvedValue(body([]));
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() =>
      expect(result.current.reuseProposals).toEqual([proposal]),
    );
    const count = apiMock.get.mock.calls.length;
    await act(async () => {
      await result.current.declineReuse(proposal);
    });
    expect(apiMock.get).toHaveBeenCalledTimes(count);
    expect(result.current.reuseProposals).toEqual([]);
  });
  it.each([
    "a failed read",
    "a keyless read",
    "an old-route decline answer",
    "a company decline answer",
  ])(
    "does not bring the company lists back after %s emptied them",
    async (how) => {
      const failed = () => {
        throw new Error("offline");
      };
      let answer: () => unknown = () =>
        withCompany([proposal], [group(2)], [confirmed(3)]);
      apiMock.get.mockImplementation(async (path: string) =>
        path === url() ? answer() : [],
      );
      const { result } = renderHook(() =>
        useRequiredDocuments({ practiceId: 1 }),
      );
      await waitFor(() =>
        expect(result.current.companyProposals).toEqual([group(2)]),
      );
      apiMock.post.mockResolvedValue(withCompany([proposal], [], []));
      await act(async () => {
        if (how.startsWith("an old-route")) {
          await result.current.declineReuse(proposal);
        } else if (how.startsWith("a company")) {
          await result.current.declineCompanyReuse(group(2) as never, 6);
        } else {
          answer = how === "a failed read" ? failed : () => body([proposal]);
          await result.current.refreshQuietly(true);
        }
      });
      expect(result.current.companyProposals).toEqual([]);
      expect(result.current.companyConfirmed).toEqual([]);
      // from here reads fail, so none of them can cover what the decline sets
      answer = failed;
      apiMock.post.mockResolvedValue(body([]));
      await act(async () => {
        await result.current.declineReuse(proposal);
      });
      expect(result.current.companyProposals).toEqual([]);
      expect(result.current.companyConfirmed).toEqual([]);
    },
  );
});

// A later read that overtakes a write or an older read, and what a failed read may drop.
describe("company file, late answers", () => {
  const docsUrl = (id = 1) => `/api/crm/practices/${id}/required-documents`;
  const slot = (status: string) => ({ id: 2, status });
  const paperOf = (company: number) =>
    group(2, { company_id: company, options: [option(company)], total: 1 });
  const reuseReads = () =>
    apiMock.get.mock.calls.filter(([path]) => path === url()).length;
  /** Serves the proposals read from `current`, which a test replaces as the subject changes. */
  function serveLive(first: unknown) {
    const state = { reuse: first };
    apiMock.get.mockImplementation(async (path: string) =>
      path === url() ? state.reuse : [],
    );
    return state;
  }

  it("keeps the company proposals gated on available", async () => {
    serve({
      available: false,
      proposals: [],
      company_proposals: [group(2)],
      company_confirmed: [confirmed(3)],
    });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() =>
      expect(result.current.companyConfirmed).toEqual([confirmed(3)]),
    );
    expect(result.current.companyProposals).toEqual([]);
  });

  it("drops a company decline answered after a newer read, and reads again", async () => {
    const live = serveLive(withCompany([], [paperOf(9)]));
    const write = deferred<unknown>();
    apiMock.post.mockReturnValue(write.promise);
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() =>
      expect(result.current.companyProposals).toEqual([paperOf(9)]),
    );
    let declined!: Promise<unknown>;
    act(() => {
      declined = result.current.declineCompanyReuse(paperOf(9) as never, 9);
    });
    // the subject changes while the write is in flight, and its read lands first
    live.reuse = withCompany([], [paperOf(11)]);
    await act(async () => {
      await result.current.refreshQuietly(true);
    });
    const before = reuseReads();
    await act(async () => {
      write.resolve(withCompany([], [paperOf(9)]));
      await declined;
    });
    await waitFor(() => expect(reuseReads()).toBe(before + 1));
    expect(result.current.companyProposals).toEqual([paperOf(11)]);
  });

  it("drops an old-route decline answered after a newer read, and reads again", async () => {
    const live = serveLive(withCompany([proposal], [paperOf(9)]));
    const write = deferred<unknown>();
    apiMock.post.mockReturnValue(write.promise);
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() =>
      expect(result.current.reuseProposals).toEqual([proposal]),
    );
    let declined!: Promise<unknown>;
    act(() => {
      declined = result.current.declineReuse(proposal);
    });
    const fresh = { ...proposal, from_practice_id: 4 };
    live.reuse = withCompany([fresh], [paperOf(11)]);
    await act(async () => {
      await result.current.refreshQuietly(true);
    });
    const before = reuseReads();
    // the read again stays open, so a stale answer that was installed would still show
    live.reuse = new Promise(() => {});
    await act(async () => {
      write.resolve(body([{ ...proposal, from_practice_id: 3 }]));
      await declined;
    });
    await waitFor(() => expect(reuseReads()).toBe(before + 1));
    expect(result.current.reuseProposals).toEqual([fresh]);
    expect(result.current.companyProposals).toEqual([paperOf(11)]);
  });

  it("ignores an older documents answer that lands after a newer one, and ends the spinner", async () => {
    const older = deferred<unknown>();
    let documentReads = 0;
    apiMock.get.mockImplementation(async (path: string) => {
      if (path === url()) return withCompany([], [paperOf(11)]);
      if (path !== docsUrl()) return [];
      return ++documentReads === 1 ? older.promise : [slot("pending")];
    });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() => expect(documentReads).toBe(1));
    expect(result.current.isLoading).toBe(true);
    await act(async () => {
      await result.current.refreshQuietly(true);
    });
    const before = reuseReads();
    await act(async () => {
      older.resolve([slot("verified")]);
    });
    expect(result.current.documents).toEqual([slot("pending")]);
    expect(result.current.companyProposals).toEqual([paperOf(11)]);
    expect(reuseReads()).toBe(before);
    expect(result.current.isLoading).toBe(false);
  });

  it("shows no error for an older documents failure, and ends the spinner", async () => {
    const older = deferred<unknown>();
    let documentReads = 0;
    apiMock.get.mockImplementation(async (path: string) => {
      if (path !== docsUrl()) return [];
      return ++documentReads === 1
        ? older.promise.then(() => Promise.reject(new Error("Zz failed")))
        : [slot("pending")];
    });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() => expect(documentReads).toBe(1));
    await act(async () => {
      await result.current.refreshQuietly(true);
    });
    await act(async () => {
      older.resolve(null);
    });
    expect(result.current.error).toBeNull();
    expect(result.current.documents).toEqual([slot("pending")]);
    expect(result.current.isLoading).toBe(false);
  });

  /** Documents reads answered by hand, in the order they start; the other reads by `rest`. */
  function heldDocuments(rest: (path: string) => unknown = () => []) {
    const held: ReturnType<typeof deferred<unknown>>[] = [];
    apiMock.get.mockImplementation(async (path: string) => {
      if (path !== docsUrl()) return rest(path);
      const read = deferred<unknown>();
      held.push(read);
      const answer = await read.promise;
      if (answer instanceof Error) throw answer;
      return answer;
    });
    return held;
  }
  const offersUrl = "/api/crm/practices/1/card-documents";

  it.each(["confirmReuse", "confirmCompanyReuse"] as const)(
    "%s ends with its own rows on screen when a newer documents read is still in flight",
    async (write) => {
      const held = heldDocuments((path) =>
        path === url() ? withCompany([proposal], [paperOf(9)]) : [],
      );
      apiMock.post.mockResolvedValue(withCompany([], []));
      const changed = vi.fn();
      const { result } = renderHook(() =>
        useRequiredDocuments({ practiceId: 1, onDocumentsChanged: changed }),
      );
      await act(async () => held[0].resolve([slot("pending")]));
      let confirmed = false;
      act(() => {
        void (
          write === "confirmReuse"
            ? result.current.confirmReuse(proposal)
            : result.current.confirmCompanyReuse(paperOf(9) as never, 9)
        ).then(() => {
          confirmed = true;
        });
      });
      await waitFor(() => expect(held).toHaveLength(2));
      act(() => void result.current.refreshQuietly());
      await waitFor(() => expect(held).toHaveLength(3));
      expect(confirmed).toBe(false);
      await act(async () => held[1].resolve([slot("verified")]));
      await waitFor(() => expect(confirmed).toBe(true));
      expect(result.current.documents).toEqual([slot("verified")]);
      expect(changed).toHaveBeenCalledTimes(1);
      await act(async () => held[2].resolve([slot("uploaded")]));
      expect(result.current.documents).toEqual([slot("uploaded")]);
      expect(changed).toHaveBeenCalledTimes(1);
    },
  );

  it.each([
    ["answers", [slot("verified")]],
    ["fails", new Error("Zz failed")],
  ])(
    "a settled read that %s after a newer one waits for the reads of the newer one and launches none",
    async (_name, late) => {
      const offers = deferred<unknown>();
      let offersReads = 0;
      const held = heldDocuments((path) => {
        if (path !== offersUrl) return [];
        offersReads += 1;
        return offersReads === 2 ? offers.promise : [];
      });
      const { result } = renderHook(() =>
        useRequiredDocuments({ practiceId: 1 }),
      );
      await act(async () => held[0].resolve([slot("pending")]));
      expect(offersReads).toBe(1);
      let settled = false;
      act(() => {
        void result.current.refreshQuietly(true).then(() => {
          settled = true;
        });
      });
      act(() => void result.current.refreshQuietly());
      await waitFor(() => expect(held).toHaveLength(3));
      await act(async () => held[2].resolve([slot("uploaded")]));
      await act(async () => held[1].resolve(late));
      expect(settled).toBe(false);
      await act(async () => offers.resolve([]));
      await waitFor(() => expect(settled).toBe(true));
      expect(offersReads).toBe(2);
      expect(result.current.documents).toEqual([slot("uploaded")]);
      expect(result.current.error).toBeNull();
    },
  );

  it("keeps the error of the newest read when an older one answers after it, and settles the caller", async () => {
    const offers = deferred<unknown>();
    let offersReads = 0;
    const held = heldDocuments((path) => {
      if (path !== offersUrl) return [];
      offersReads += 1;
      return offers.promise;
    });
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    // the reads of the first answer stay open: nobody may wait for them after the failure
    await act(async () => held[0].resolve([slot("pending")]));
    let settled = false;
    act(() => {
      void result.current.refreshQuietly(true).then(() => {
        settled = true;
      });
    });
    act(() => void result.current.refreshQuietly());
    await waitFor(() => expect(held).toHaveLength(3));
    await act(async () => held[2].resolve(new Error("Zz newest")));
    expect(result.current.error).toBe("Zz newest");
    await act(async () => held[1].resolve([slot("verified")]));
    await waitFor(() => expect(settled).toBe(true));
    expect(result.current.error).toBe("Zz newest");
    expect(result.current.documents).toEqual([slot("pending")]);
    expect(offersReads).toBe(1);
  });

  it("leaves the error to the newer read when an older one fails before it", async () => {
    const held = heldDocuments();
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() => expect(held).toHaveLength(1));
    act(() => void result.current.refreshQuietly());
    await waitFor(() => expect(held).toHaveLength(2));
    await act(async () => held[0].resolve(new Error("Zz older")));
    expect(result.current.error).toBeNull();
    expect(result.current.isLoading).toBe(false);
    await act(async () => held[1].resolve([slot("pending")]));
    expect(result.current.error).toBeNull();
    expect(result.current.documents).toEqual([slot("pending")]);
  });

  it.each([
    ["answer", [slot("verified")]],
    ["failure", new Error("Zz old practice")],
  ])(
    "never shows the late %s of the practice before, even when it lands before the new one's",
    async (_name, late) => {
      const held: Record<string, ReturnType<typeof deferred<unknown>>> = {};
      apiMock.get.mockImplementation(async (path: string) => {
        if (path !== docsUrl(1) && path !== docsUrl(2)) return [];
        held[path] = deferred<unknown>();
        const answer = await held[path].promise;
        if (answer instanceof Error) throw answer;
        return answer;
      });
      const view = renderHook(
        ({ id }) => useRequiredDocuments({ practiceId: id }),
        { initialProps: { id: 1 } },
      );
      await waitFor(() => expect(held[docsUrl(1)]).toBeDefined());
      view.rerender({ id: 2 });
      await waitFor(() => expect(held[docsUrl(2)]).toBeDefined());
      const before = apiMock.get.mock.calls.length;
      await act(async () => held[docsUrl(1)].resolve(late));
      expect(view.result.current.documents).toEqual([]);
      expect(view.result.current.error).toBeNull();
      expect(apiMock.get).toHaveBeenCalledTimes(before);
      await act(async () => held[docsUrl(2)].resolve([slot("pending")]));
      expect(view.result.current.documents).toEqual([slot("pending")]);
      expect(view.result.current.error).toBeNull();
    },
  );

  it("says nothing of a practice that is no longer shown, with no other in its place", async () => {
    const held = heldDocuments();
    const view = renderHook(
      ({ id }: { id?: number }) => useRequiredDocuments({ practiceId: id }),
      { initialProps: { id: 1 } as { id?: number } },
    );
    await waitFor(() => expect(held).toHaveLength(1));
    view.rerender({ id: undefined });
    await act(async () => held[0].resolve(new Error("Zz gone")));
    expect(view.result.current.error).toBeNull();
    expect(held).toHaveLength(1);
  });

  it("keeps the company lists when the read after an old-route decline fails, and empties them when a later read fails", async () => {
    let failing = false;
    const read = withCompany([proposal], [group(2)], [confirmed(3)]);
    apiMock.get.mockImplementation(async (path: string) => {
      if (path !== url()) return [];
      if (failing) throw new Error("offline");
      return read;
    });
    apiMock.post.mockResolvedValue(body([]));
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() =>
      expect(result.current.companyProposals).toEqual([group(2)]),
    );
    failing = true;
    const before = reuseReads();
    await act(async () => {
      await result.current.declineReuse(proposal);
    });
    await waitFor(() => expect(reuseReads()).toBe(before + 1));
    await act(async () => {});
    expect(result.current.reuseProposals).toEqual([]);
    expect(result.current.companyProposals).toEqual([group(2)]);
    expect(result.current.companyConfirmed).toEqual([confirmed(3)]);
    // the read after a change of subject fails: old lists would be wrong ones
    await act(async () => {
      await result.current.refreshQuietly(true);
    });
    expect(result.current.companyProposals).toEqual([]);
    expect(result.current.companyConfirmed).toEqual([]);
  });

  it("keeps the company lists of a read that landed in the same tick as the old-route decline answer", async () => {
    const older = withCompany([proposal], [group(2)], [confirmed(3)]);
    const newer = withCompany(
      [proposal],
      [group(2, { options: [option(8)] })],
      [confirmed(4)],
    );
    const landing = deferred<unknown>();
    const again = deferred<unknown>();
    const answers = [Promise.resolve(older), landing.promise, again.promise];
    // not async: the held promise itself, so the two answers land in the order resolved
    apiMock.get.mockImplementation((path: string) =>
      path === url() ? answers.shift() : Promise.resolve([]),
    );
    const write = deferred<unknown>();
    apiMock.post.mockReturnValue(write.promise);
    const { result } = renderHook(() =>
      useRequiredDocuments({ practiceId: 1 }),
    );
    await waitFor(() =>
      expect(result.current.companyConfirmed).toEqual([confirmed(3)]),
    );
    let refreshed!: Promise<unknown>;
    act(() => {
      refreshed = result.current.refreshQuietly(true);
    });
    await waitFor(() => expect(reuseReads()).toBe(2));
    let declined!: Promise<unknown>;
    act(() => {
      declined = result.current.declineReuse(proposal);
    });
    const next = { ...proposal, from_practice_id: 3 };
    await act(async () => {
      landing.resolve(newer);
      write.resolve(body([next]));
      await Promise.all([refreshed, declined]);
    });
    expect(reuseReads()).toBe(3);
    expect(result.current.reuseProposals).toEqual([next]);
    expect(result.current.companyProposals).toEqual(newer.company_proposals);
    expect(result.current.companyConfirmed).toEqual([confirmed(4)]);
  });

  it.each(["moves to another practice", "unmounts"])(
    "changes and reads nothing when a company decline is answered after the hook %s",
    async (what) => {
      apiMock.get.mockImplementation(async (path: string) =>
        path.endsWith("/reuse-proposals")
          ? withCompany([], [path === url() ? paperOf(9) : paperOf(11)])
          : [],
      );
      const write = deferred<unknown>();
      apiMock.post.mockReturnValue(write.promise);
      const view = renderHook(
        ({ id }) => useRequiredDocuments({ practiceId: id }),
        { initialProps: { id: 1 } },
      );
      await waitFor(() =>
        expect(view.result.current.companyProposals).toEqual([paperOf(9)]),
      );
      let declined!: Promise<unknown>;
      act(() => {
        declined = view.result.current.declineCompanyReuse(
          paperOf(9) as never,
          9,
        );
      });
      if (what === "unmounts") view.unmount();
      else {
        view.rerender({ id: 2 });
        await waitFor(() =>
          expect(view.result.current.companyProposals).toEqual([paperOf(11)]),
        );
      }
      const before = apiMock.get.mock.calls.length;
      await act(async () => {
        write.resolve(withCompany([], []));
        await declined;
      });
      expect(apiMock.get).toHaveBeenCalledTimes(before);
      if (what !== "unmounts")
        expect(view.result.current.companyProposals).toEqual([paperOf(11)]);
    },
  );
});
